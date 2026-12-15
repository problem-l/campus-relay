"""M3：履约状态机（取件、送达、核验结算与订单评价）。

所有写操作均通过 ``app.modules.orders_common`` 生成对外 JSON、通过
``app.modules.ledger`` 完成分账/资金流水/订单日志/信用变更，并在
``BEGIN IMMEDIATE`` 写事务内保证状态机与账本原子一致。
"""

import sqlite3

from app.auth import require_approved_runner
from app.config import now_str
from app.db import immediate_tx
from app.errors import AppError
from app.modules.ledger import (
    change_credit,
    compute_settlement,
    insert_fund_tx,
    insert_order_log,
    pool_balance,
    round_money,
)
from app.modules.orders_common import (
    fetch_order_joined,
    fetch_review,
    order_detail_by_id,
)


def _payload_dict(payload) -> dict:
    """统一请求体为空/非对象的容错，非法类型按参数错误处理。"""
    if payload is None:
        return {}
    if not isinstance(payload, dict):
        raise AppError(400, "INVALID_PARAMS", "请求体必须为 JSON 对象")
    return payload


def pickup_order(
    db: sqlite3.Connection,
    user: sqlite3.Row,
    order_id: int,
    payload: dict,
) -> dict:
    """中标骑手在 ACCEPTED 状态取件，记录凭证并进入 PICKED_UP。"""
    require_approved_runner(user)
    data = _payload_dict(payload)
    now = now_str()

    with immediate_tx(db):
        order_row = fetch_order_joined(db, order_id)
        if order_row["runner_id"] != user["id"]:
            raise AppError(403, "FORBIDDEN", "仅本单中标骑手可执行取件操作")
        if order_row["status"] != "ACCEPTED":
            raise AppError(
                409, "INVALID_STATE_TRANSITION", "仅已接单待取件（ACCEPTED）的订单可以取件"
            )
        proof_raw = data.get("pickup_proof")
        if not isinstance(proof_raw, str) or not proof_raw.strip():
            raise AppError(400, "INVALID_PARAMS", "请填写取件凭证说明或模拟凭证编号")
        pickup_proof = proof_raw.strip()

        cur = db.execute(
            """
            UPDATE orders
            SET status = 'PICKED_UP', picked_up_at = ?, pickup_proof = ?, version = version + 1
            WHERE id = ? AND status = 'ACCEPTED' AND runner_id = ?
            """,
            (now, pickup_proof, order_id, user["id"]),
        )
        if cur.rowcount != 1:
            raise AppError(409, "INVALID_STATE_TRANSITION", "订单状态已变化，请刷新后重试")
        insert_order_log(
            db,
            order_id,
            user["id"],
            "pickup",
            "ACCEPTED",
            "PICKED_UP",
            f"骑手已取件：{pickup_proof}",
            now,
        )

    return order_detail_by_id(db, order_id, user)


def deliver_order(
    db: sqlite3.Connection,
    user: sqlite3.Row,
    order_id: int,
) -> dict:
    """中标骑手在 PICKED_UP 状态确认送达，进入 DELIVERED 待核验。"""
    require_approved_runner(user)
    now = now_str()

    with immediate_tx(db):
        order_row = fetch_order_joined(db, order_id)
        if order_row["runner_id"] != user["id"]:
            raise AppError(403, "FORBIDDEN", "仅本单中标骑手可执行送达操作")
        if order_row["status"] != "PICKED_UP":
            raise AppError(
                409, "INVALID_STATE_TRANSITION", "仅配送中（PICKED_UP）的订单可以确认送达"
            )

        cur = db.execute(
            """
            UPDATE orders
            SET status = 'DELIVERED', delivered_at = ?, version = version + 1
            WHERE id = ? AND status = 'PICKED_UP' AND runner_id = ?
            """,
            (now, order_id, user["id"]),
        )
        if cur.rowcount != 1:
            raise AppError(409, "INVALID_STATE_TRANSITION", "订单状态已变化，请刷新后重试")
        insert_order_log(
            db,
            order_id,
            user["id"],
            "deliver",
            "PICKED_UP",
            "DELIVERED",
            "骑手已送达指定楼栋，等待发单人核验",
            now,
        )

    return order_detail_by_id(db, order_id, user)


def verify_order(
    db: sqlite3.Connection,
    user: sqlite3.Row,
    order_id: int,
    payload: dict,
) -> dict:
    """发单人或中标骑手提交核验码，完成原子分账结算与信用判定。"""
    data = _payload_dict(payload)
    now = now_str()

    with immediate_tx(db):
        order_row = fetch_order_joined(db, order_id)
        if user["id"] not in (order_row["creator_id"], order_row["runner_id"]):
            raise AppError(403, "FORBIDDEN", "仅本单发单人或中标骑手可提交核验码")
        if order_row["status"] != "DELIVERED":
            if order_row["status"] == "COMPLETED":
                raise AppError(
                    409, "INVALID_STATE_TRANSITION", "订单已完成核验结算，请勿重复提交"
                )
            raise AppError(
                409, "INVALID_STATE_TRANSITION", "仅已送达待核验（DELIVERED）的订单可以核验结算"
            )
        submitted = data.get("verify_code")
        if not isinstance(submitted, str):
            raise AppError(400, "INVALID_PARAMS", "请提供字符串类型的收货核验码")
        submitted = submitted.strip()
        if submitted != str(order_row["verify_code"]):
            raise AppError(400, "INVALID_VERIFY_CODE", "核验码错误，请与发单人确认后重试")

        runner_id = order_row["runner_id"]
        if runner_id is None:
            raise AppError(409, "INVALID_STATE_TRANSITION", "订单缺少中标骑手，无法结算")
        runner = db.execute(
            "SELECT id, balance FROM users WHERE id = ?", (runner_id,)
        ).fetchone()
        if runner is None:
            raise AppError(404, "NOT_FOUND", "订单中标骑手不存在")

        # 分账费率取结算时（信用变更前）骑手当前信用档位。
        settlement = compute_settlement(db, order_row)
        platform_fee = settlement["platform_fee"]
        insurance_fee = settlement["insurance_fee"]
        runner_income = settlement["runner_income"]

        cur = db.execute(
            """
            UPDATE orders
            SET status = 'COMPLETED', platform_fee = ?, insurance_fee = ?, runner_income = ?,
                completed_at = ?, pickup_code = '', version = version + 1
            WHERE id = ? AND status = 'DELIVERED'
            """,
            (platform_fee, insurance_fee, runner_income, now, order_id),
        )
        if cur.rowcount != 1:
            raise AppError(409, "INVALID_STATE_TRANSITION", "订单状态已变化，请刷新后重试")

        runner_balance_after = round_money(float(runner["balance"]) + runner_income)
        db.execute(
            "UPDATE users SET balance = ? WHERE id = ?",
            (runner_balance_after, runner_id),
        )
        platform_after = round_money(pool_balance(db, "platform") + platform_fee)
        insurance_after = round_money(pool_balance(db, "insurance") + insurance_fee)

        insert_fund_tx(
            db, order_id, runner_id, "runner", "RUNNER_SETTLE", runner_income,
            runner_balance_after, "订单核验结算骑手净收益", now,
        )
        insert_fund_tx(
            db, order_id, None, "platform", "PLATFORM_FEE", platform_fee,
            platform_after, "平台技术服务抽成", now,
        )
        insert_fund_tx(
            db, order_id, None, "insurance", "INSURANCE_IN", insurance_fee,
            insurance_after, "计提风险保障金", now,
        )
        insert_order_log(
            db,
            order_id,
            user["id"],
            "verify",
            "DELIVERED",
            "COMPLETED",
            "核验码通过，原子分账结算并销毁取件码",
            now,
        )

        delivered_at = order_row["delivered_at"]
        deadline_at = order_row["deadline_at"]
        on_time = delivered_at is not None and str(delivered_at) <= str(deadline_at)
        if on_time:
            change_credit(db, runner_id, 1, "按时送达核验结算", now, order_id)
        else:
            change_credit(db, runner_id, -8, "配送超时送达扣分", now, order_id)

    return order_detail_by_id(db, order_id, user)


def review_order(
    db: sqlite3.Connection,
    user: sqlite3.Row,
    order_id: int,
    payload: dict,
) -> dict:
    """发单人对已完成订单评价一次；好评（>=4 星）给骑手加 1 分信用。"""
    data = _payload_dict(payload)
    now = now_str()

    with immediate_tx(db):
        order_row = fetch_order_joined(db, order_id)
        if order_row["creator_id"] != user["id"]:
            raise AppError(403, "FORBIDDEN", "仅本单发单人可评价订单")
        if order_row["status"] != "COMPLETED":
            raise AppError(
                409, "INVALID_STATE_TRANSITION", "仅已完成结算（COMPLETED）的订单可以评价"
            )
        existing = db.execute(
            "SELECT id FROM reviews WHERE order_id = ?", (order_id,)
        ).fetchone()
        if existing is not None:
            raise AppError(409, "DUPLICATE_REVIEW", "您已评价过该订单，请勿重复评价")

        rating = data.get("rating")
        # 注意 bool 是 int 的子类，必须显式排除。
        if isinstance(rating, bool) or not isinstance(rating, int) or not 1 <= rating <= 5:
            raise AppError(400, "INVALID_PARAMS", "评分 rating 必须为 1～5 的整数")
        comment_raw = data.get("comment", "")
        if comment_raw is None:
            comment_raw = ""
        if not isinstance(comment_raw, str):
            raise AppError(400, "INVALID_PARAMS", "评语 comment 必须为字符串")
        comment = comment_raw.strip()

        runner_id = order_row["runner_id"]
        if runner_id is None:
            raise AppError(409, "INVALID_STATE_TRANSITION", "订单缺少中标骑手，无法评价")
        credit_delta = 1 if rating >= 4 else 0
        db.execute(
            """
            INSERT INTO reviews (
                order_id, reviewer_id, target_user_id, rating, comment, credit_delta, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (order_id, user["id"], runner_id, rating, comment, credit_delta, now),
        )
        if rating >= 4:
            change_credit(db, runner_id, 1, "发单人好评奖励", now, order_id)

    return {
        "order": order_detail_by_id(db, order_id, user),
        "review": fetch_review(db, order_id),
    }
