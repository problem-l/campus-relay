"""M4：异常超时监控、单次延时、纠纷工单与管理员三账联动仲裁。

所有资金变更、信用变更、订单/纠纷状态更新与审计日志均在同一
``BEGIN IMMEDIATE`` 事务内完成；分账口径统一复用 ``app.modules.ledger``。
"""

import json
import math
import sqlite3

from app.auth import require_admin, require_approved_runner
from app.config import (
    DISPUTE_DECISIONS,
    REASON_TYPES,
    TIMEOUT_ELIGIBLE_STATUSES,
    add_minutes_str,
    now_str,
)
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
    DISPUTE_SELECT,
    fetch_dispute_by_order,
    fetch_dispute_joined,
    fetch_order_joined,
    order_detail_by_id,
    serialize_dispute,
)

_DISPUTABLE_STATUSES = ("ACCEPTED", "PICKED_UP", "DELIVERED")
_DELAYABLE_STATUSES = ("ACCEPTED", "PICKED_UP")

CREDIT_REASON_RUNNER_MAJOR = "仲裁裁定骑手主要责任"
CREDIT_REASON_BOTH_PARTIAL = "仲裁裁定双方部分责任"
CREDIT_REASON_CLAIMANT_MALICIOUS = "仲裁裁定发单人恶意客诉"


def _payload_dict(payload) -> dict:
    """统一请求体为空/非对象的容错，非法类型按参数错误处理。"""
    if payload is None:
        return {}
    if not isinstance(payload, dict):
        raise AppError(400, "INVALID_PARAMS", "请求体必须为 JSON 对象")
    return payload


def _parse_optional_money(value, field: str = "payout_amount") -> float | None:
    """解析可选金额：拒绝 bool、非数值与 NaN/Inf，统一保留两位小数。"""
    if value is None:
        return None
    if isinstance(value, bool):
        raise AppError(400, "INVALID_PARAMS", f"{field} 必须为数值，不能为布尔值")
    if isinstance(value, (int, float)):
        amount = float(value)
    elif isinstance(value, str):
        text = value.strip()
        if not text:
            raise AppError(400, "INVALID_PARAMS", f"{field} 必须为数值")
        try:
            amount = float(text)
        except ValueError:
            raise AppError(400, "INVALID_PARAMS", f"{field} 必须为数值")
    else:
        raise AppError(400, "INVALID_PARAMS", f"{field} 必须为数值")
    if not math.isfinite(amount):
        raise AppError(400, "INVALID_PARAMS", f"{field} 必须为有限数值")
    return round_money(amount)


def _parse_decision(value) -> str:
    """校验仲裁裁决枚举。"""
    if not isinstance(value, str) or value.strip().upper() not in DISPUTE_DECISIONS:
        raise AppError(
            400, "INVALID_PARAMS", "decision 必须为 FULL_REFUND、PARTIAL_PAYOUT 或 REJECT_CLAIM"
        )
    return value.strip().upper()


def _parse_penalize_claimant(value) -> bool:
    """校验恶意客诉标记，仅接受布尔值，缺省为 False。"""
    if value is None:
        return False
    if not isinstance(value, bool):
        raise AppError(400, "INVALID_PARAMS", "penalize_claimant 必须为布尔值")
    return value


def apply_delay(
    db: sqlite3.Connection,
    user: sqlite3.Row,
    order_id: int,
) -> dict:
    """中标骑手在 ACCEPTED/PICKED_UP 阶段申请一次 20 分钟延时。"""
    require_approved_runner(user)
    now = now_str()

    with immediate_tx(db):
        order_row = fetch_order_joined(db, order_id)
        if order_row["runner_id"] != user["id"]:
            raise AppError(403, "FORBIDDEN", "仅本单中标骑手可申请延时")
        status = order_row["status"]
        if status not in _DELAYABLE_STATUSES:
            raise AppError(
                409, "INVALID_STATE_TRANSITION", "仅已接单待取件或配送中（ACCEPTED/PICKED_UP）的订单可以申请延时"
            )
        if int(order_row["delay_count"]) != 0:
            raise AppError(409, "DELAY_LIMIT_REACHED", "同一订单仅可申请一次延时，已使用延时机会")

        new_deadline = add_minutes_str(order_row["deadline_at"], 20)
        cur = db.execute(
            """
            UPDATE orders
            SET deadline_at = ?, delay_count = 1, version = version + 1
            WHERE id = ? AND status = ? AND delay_count = 0
            """,
            (new_deadline, order_id, status),
        )
        if cur.rowcount != 1:
            raise AppError(409, "DELAY_LIMIT_REACHED", "同一订单仅可申请一次延时，已使用延时机会")
        insert_order_log(
            db,
            order_id,
            user["id"],
            "delay",
            status,
            status,
            f"骑手申请延时 20 分钟，承诺送达时间顺延至 {new_deadline}",
            now,
        )

    return order_detail_by_id(db, order_id, user)


def simulate_timeout(
    db: sqlite3.Connection,
    order_id: int,
) -> dict:
    """演示控制：将目标在途订单的截止时间拨回至当前时间前 10 分钟。"""
    now = now_str()
    new_deadline = add_minutes_str(now, -10)

    with immediate_tx(db):
        order_row = fetch_order_joined(db, order_id)
        status = order_row["status"]
        if status not in TIMEOUT_ELIGIBLE_STATUSES:
            raise AppError(
                409, "INVALID_STATE_TRANSITION", "仅 ACCEPTED、PICKED_UP 或 DELIVERED 状态的订单可模拟超时"
            )
        cur = db.execute(
            "UPDATE orders SET deadline_at = ?, version = version + 1 WHERE id = ? AND status = ?",
            (new_deadline, order_id, status),
        )
        if cur.rowcount != 1:
            raise AppError(409, "INVALID_STATE_TRANSITION", "订单状态已变化，请刷新后重试")
        admin_row = db.execute(
            "SELECT id FROM users WHERE role = 'admin' ORDER BY id ASC LIMIT 1"
        ).fetchone()
        operator_id = admin_row["id"] if admin_row is not None else order_row["creator_id"]
        insert_order_log(
            db,
            order_id,
            operator_id,
            "simulate_timeout",
            status,
            status,
            "演示模拟超时：截止时间拨回至当前时间前 10 分钟，订单状态保持不变并触发超时预警",
            now,
        )

    return {
        "order_id": order_id,
        "status": status,
        "deadline_at": new_deadline,
        "is_timeout": True,
    }


def open_dispute(
    db: sqlite3.Connection,
    user: sqlite3.Row,
    payload: dict,
) -> dict:
    """发单人在核验前发起纠纷，冻结订单进入 DISPUTED 并创建 OPEN 工单。"""
    data = _payload_dict(payload)

    raw_order_id = data.get("order_id")
    if isinstance(raw_order_id, bool):
        raise AppError(400, "INVALID_PARAMS", "order_id 必须为整数订单 ID")
    if isinstance(raw_order_id, int):
        order_id = raw_order_id
    elif isinstance(raw_order_id, str) and raw_order_id.strip():
        try:
            order_id = int(raw_order_id.strip())
        except ValueError:
            raise AppError(400, "INVALID_PARAMS", "order_id 必须为整数订单 ID")
    else:
        raise AppError(400, "INVALID_PARAMS", "order_id 必须为整数订单 ID")

    raw_reason = data.get("reason_type")
    if not isinstance(raw_reason, str) or raw_reason.strip().upper() not in REASON_TYPES:
        raise AppError(
            400, "INVALID_PARAMS", "reason_type 必须为 LOST、DAMAGED、WRONG_ITEM 或 SEVERE_TIMEOUT"
        )
    reason_type = raw_reason.strip().upper()

    raw_evidence = data.get("evidence_text")
    if not isinstance(raw_evidence, str) or not raw_evidence.strip():
        raise AppError(400, "INVALID_PARAMS", "请填写纠纷举证说明 evidence_text")
    evidence_text = raw_evidence.strip()

    now = now_str()
    with immediate_tx(db):
        order_row = fetch_order_joined(db, order_id)
        if order_row["creator_id"] != user["id"]:
            raise AppError(403, "FORBIDDEN", "仅本单发单人可发起纠纷")
        existing = fetch_dispute_by_order(db, order_id)
        if existing is not None:
            raise AppError(409, "DISPUTE_EXISTS", "该订单已存在纠纷工单，请勿重复发起")
        status = order_row["status"]
        if status not in _DISPUTABLE_STATUSES:
            raise AppError(
                409, "INVALID_STATE_TRANSITION", "仅已接单、配送中或已送达待核验的订单可发起纠纷"
            )
        claimant = db.execute(
            "SELECT credit_score FROM users WHERE id = ?", (user["id"],)
        ).fetchone()
        claimant_credit = (
            int(claimant["credit_score"]) if claimant is not None else int(user["credit_score"])
        )
        if claimant_credit < 60 and len(evidence_text) < 20:
            raise AppError(
                400, "EVIDENCE_TOO_SHORT", "低信用发单人发起纠纷须填写不少于 20 个字符的详细举证说明"
            )

        cur = db.execute(
            """
            INSERT INTO disputes (
                order_id, claimant_id, reason_type, evidence_text, runner_reply,
                decision, payout_amount, status, resolved_by, created_at, resolved_at
            ) VALUES (?, ?, ?, ?, '', '', 0.0, 'OPEN', NULL, ?, NULL)
            """,
            (order_id, user["id"], reason_type, evidence_text, now),
        )
        dispute_id = cur.lastrowid
        res = db.execute(
            "UPDATE orders SET status = 'DISPUTED', version = version + 1 WHERE id = ? AND status = ?",
            (order_id, status),
        )
        if res.rowcount != 1:
            raise AppError(409, "INVALID_STATE_TRANSITION", "订单状态已变化，请刷新后重试")
        insert_order_log(
            db,
            order_id,
            user["id"],
            "open_dispute",
            status,
            "DISPUTED",
            f"发单人发起纠纷（{reason_type}），订单冻结进入仲裁",
            now,
        )

    return serialize_dispute(fetch_dispute_joined(db, dispute_id))


def list_disputes(
    db: sqlite3.Connection,
    user: sqlite3.Row,
) -> list[dict]:
    """管理员查看全量纠纷；其他用户仅查看本人发起或本人为中标骑手的纠纷。"""
    if user["role"] == "admin":
        rows = db.execute(
            DISPUTE_SELECT + " ORDER BY d.created_at DESC, d.id DESC"
        ).fetchall()
    else:
        rows = db.execute(
            DISPUTE_SELECT
            + " WHERE d.claimant_id = ? OR o.runner_id = ? ORDER BY d.created_at DESC, d.id DESC",
            (user["id"], user["id"]),
        ).fetchall()
    return [serialize_dispute(row) for row in rows]


def reply_dispute(
    db: sqlite3.Connection,
    user: sqlite3.Row,
    dispute_id: int,
    payload: dict,
) -> dict:
    """本单中标骑手对仍处于 OPEN 的纠纷提交抗辩与举证回复。"""
    require_approved_runner(user)
    data = _payload_dict(payload)
    now = now_str()

    with immediate_tx(db):
        dispute_row = fetch_dispute_joined(db, dispute_id)
        if dispute_row["status"] != "OPEN":
            raise AppError(409, "INVALID_STATE_TRANSITION", "该纠纷工单已结案，无法继续回复")
        if dispute_row["runner_id"] != user["id"]:
            raise AppError(403, "FORBIDDEN", "仅该订单中标骑手可提交纠纷抗辩回复")
        reply_raw = data.get("runner_reply")
        if not isinstance(reply_raw, str) or not reply_raw.strip():
            raise AppError(400, "INVALID_PARAMS", "请填写骑手抗辩与举证说明 runner_reply")
        runner_reply = reply_raw.strip()

        cur = db.execute(
            "UPDATE disputes SET runner_reply = ? WHERE id = ? AND status = 'OPEN'",
            (runner_reply, dispute_id),
        )
        if cur.rowcount != 1:
            raise AppError(409, "INVALID_STATE_TRANSITION", "该纠纷工单已结案，无法继续回复")

    return serialize_dispute(fetch_dispute_joined(db, dispute_id))


def resolve_dispute(
    db: sqlite3.Connection,
    admin: sqlite3.Row,
    dispute_id: int,
    payload: dict,
) -> dict:
    """管理员单事务仲裁：资金分账/保障金赔付、信用变更、终态归档一并完成。"""
    require_admin(admin)
    data = _payload_dict(payload)
    decision = _parse_decision(data.get("decision"))
    payout_raw = _parse_optional_money(data.get("payout_amount"))
    penalize_claimant = _parse_penalize_claimant(data.get("penalize_claimant"))
    if decision != "REJECT_CLAIM" and penalize_claimant:
        raise AppError(
            400, "INVALID_PARAMS", "仅驳回客诉（REJECT_CLAIM）时可认定发单人恶意客诉"
        )

    now = now_str()
    credit_changes: list[dict] = []
    settlement: dict = {}

    def apply_credit(user_id: int, delta: int, reason: str) -> None:
        """在事务内变更信用并记录实际变动（截断后可能与请求值不同）。"""
        before_row = db.execute(
            "SELECT credit_score, name FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        before_score = int(before_row["credit_score"])
        after_score = change_credit(db, user_id, delta, reason, now, order_id)
        credit_changes.append(
            {
                "user_id": user_id,
                "user_name": before_row["name"],
                "delta": after_score - before_score,
                "score_after": after_score,
                "reason": reason,
            }
        )

    with immediate_tx(db):
        dispute_row = fetch_dispute_joined(db, dispute_id)
        if dispute_row["status"] != "OPEN":
            raise AppError(409, "DISPUTE_ALREADY_RESOLVED", "该纠纷工单已裁决结案，请勿重复仲裁")
        order_id = dispute_row["order_id"]
        order_row = fetch_order_joined(db, order_id)
        if order_row["status"] != "DISPUTED":
            raise AppError(409, "INVALID_STATE_TRANSITION", "仅纠纷冻结（DISPUTED）状态的订单可以仲裁")

        snapshot = json.loads(order_row["pricing_snapshot_json"] or "{}")
        total_fee = round_money(snapshot.get("total_fee", order_row["total_fee"]))
        creator_id = order_row["creator_id"]
        runner_id = order_row["runner_id"]
        if runner_id is None:
            raise AppError(409, "INVALID_STATE_TRANSITION", "订单缺少中标骑手，无法仲裁")
        creator = db.execute(
            "SELECT id, balance FROM users WHERE id = ?", (creator_id,)
        ).fetchone()
        if creator is None:
            raise AppError(404, "NOT_FOUND", "订单发单人不存在")
        runner = db.execute(
            "SELECT id, balance FROM users WHERE id = ?", (runner_id,)
        ).fetchone()
        if runner is None:
            raise AppError(404, "NOT_FOUND", "订单中标骑手不存在")

        if decision == "FULL_REFUND":
            payout = total_fee if payout_raw is None else payout_raw
            if payout + 0.005 < total_fee:
                raise AppError(
                    400, "INVALID_PARAMS", "全额退款裁决的赔付金额 payout_amount 不得低于订单总额"
                )
            extra = round_money(max(0.0, payout - total_fee))
            payout = round_money(total_fee + extra)
            insurance_pool = pool_balance(db, "insurance")
            if extra > insurance_pool + 0.005:
                raise AppError(409, "INSUFFICIENT_INSURANCE_POOL", "保障金池余额不足，无法支付追加赔付")

            creator_balance_after = round_money(float(creator["balance"]) + payout)
            db.execute(
                "UPDATE users SET balance = ? WHERE id = ?",
                (creator_balance_after, creator_id),
            )
            # 托管返还先入账（余额 = 原余额 + T），保障金追加赔付单独记保险池流水。
            insert_fund_tx(
                db, order_id, creator_id, "user", "ESCROW_REFUND", total_fee,
                round_money(float(creator["balance"]) + total_fee),
                "仲裁裁定全额退款，退还订单托管金额", now,
            )
            if extra > 0:
                insert_fund_tx(
                    db, order_id, creator_id, "insurance", "INSURANCE_PAYOUT", -extra,
                    round_money(insurance_pool - extra),
                    "仲裁裁定全额退款，保障金池追加赔付", now,
                )

            cur = db.execute(
                """
                UPDATE orders
                SET status = 'RESOLVED_REFUND', platform_fee = 0.0, insurance_fee = 0.0,
                    runner_income = 0.0, completed_at = ?, pickup_code = '', version = version + 1
                WHERE id = ? AND status = 'DISPUTED'
                """,
                (now, order_id),
            )
            if cur.rowcount != 1:
                raise AppError(409, "INVALID_STATE_TRANSITION", "订单状态已变化，请刷新后重试")
            apply_credit(runner_id, -20, CREDIT_REASON_RUNNER_MAJOR)
            insert_order_log(
                db, order_id, admin["id"], "resolve_refund", "DISPUTED", "RESOLVED_REFUND",
                f"仲裁裁定全额退款：发单人获赔 ¥{payout:.2f}（托管返还 ¥{total_fee:.2f}，保障金追加 ¥{extra:.2f}），"
                f"骑手承担主要责任扣 20 分",
                now,
            )
            settlement = {
                "decision": "FULL_REFUND",
                "payout_amount": payout,
                "extra_from_insurance": extra,
                "platform_fee": 0.0,
                "insurance_fee": 0.0,
                "runner_income": 0.0,
            }

        elif decision == "PARTIAL_PAYOUT":
            if payout_raw is None:
                raise AppError(400, "INVALID_PARAMS", "部分赔付裁决必须提供 payout_amount")
            payout = payout_raw
            if payout <= 0.005 or payout >= total_fee - 0.005:
                raise AppError(
                    400, "INVALID_PARAMS", "部分赔付金额 payout_amount 必须大于 0 且小于订单总额"
                )
            remaining = round_money(total_fee - payout)
            calc = compute_settlement(db, order_row, total_override=remaining)
            platform_fee = calc["platform_fee"]
            insurance_fee = calc["insurance_fee"]
            runner_income = calc["runner_income"]

            creator_balance_after = round_money(float(creator["balance"]) + payout)
            db.execute(
                "UPDATE users SET balance = ? WHERE id = ?",
                (creator_balance_after, creator_id),
            )
            insert_fund_tx(
                db, order_id, creator_id, "user", "ESCROW_REFUND", payout,
                creator_balance_after, "仲裁裁定部分赔付，退还发单人托管金额", now,
            )
            runner_balance_after = round_money(float(runner["balance"]) + runner_income)
            db.execute(
                "UPDATE users SET balance = ? WHERE id = ?",
                (runner_balance_after, runner_id),
            )
            insert_fund_tx(
                db, order_id, runner_id, "runner", "RUNNER_SETTLE", runner_income,
                runner_balance_after, "仲裁部分赔付后剩余托管款结算骑手净收益", now,
            )
            platform_after = round_money(pool_balance(db, "platform") + platform_fee)
            insert_fund_tx(
                db, order_id, None, "platform", "PLATFORM_FEE", platform_fee,
                platform_after, "仲裁部分赔付后平台技术服务抽成", now,
            )
            insurance_after = round_money(pool_balance(db, "insurance") + insurance_fee)
            insert_fund_tx(
                db, order_id, None, "insurance", "INSURANCE_IN", insurance_fee,
                insurance_after, "仲裁部分赔付后计提风险保障金", now,
            )

            cur = db.execute(
                """
                UPDATE orders
                SET status = 'RESOLVED_REFUND', platform_fee = ?, insurance_fee = ?,
                    runner_income = ?, completed_at = ?, pickup_code = '', version = version + 1
                WHERE id = ? AND status = 'DISPUTED'
                """,
                (platform_fee, insurance_fee, runner_income, now, order_id),
            )
            if cur.rowcount != 1:
                raise AppError(409, "INVALID_STATE_TRANSITION", "订单状态已变化，请刷新后重试")
            apply_credit(runner_id, -10, CREDIT_REASON_BOTH_PARTIAL)
            insert_order_log(
                db, order_id, admin["id"], "resolve_refund", "DISPUTED", "RESOLVED_REFUND",
                f"仲裁裁定部分赔付：发单人获赔 ¥{payout:.2f}，剩余 ¥{remaining:.2f} 按核验口径分账"
                f"（骑手净收益 ¥{runner_income:.2f}），骑手承担部分责任扣 10 分",
                now,
            )
            settlement = {
                "decision": "PARTIAL_PAYOUT",
                "payout_amount": payout,
                "extra_from_insurance": 0.0,
                "platform_fee": platform_fee,
                "insurance_fee": insurance_fee,
                "runner_income": runner_income,
            }

        else:  # REJECT_CLAIM
            if payout_raw is not None and abs(payout_raw) > 0.005:
                raise AppError(
                    400, "INVALID_PARAMS", "驳回客诉裁决的 payout_amount 必须为 0 或缺省"
                )
            calc = compute_settlement(db, order_row)
            platform_fee = calc["platform_fee"]
            insurance_fee = calc["insurance_fee"]
            runner_income = calc["runner_income"]

            runner_balance_after = round_money(float(runner["balance"]) + runner_income)
            db.execute(
                "UPDATE users SET balance = ? WHERE id = ?",
                (runner_balance_after, runner_id),
            )
            insert_fund_tx(
                db, order_id, runner_id, "runner", "RUNNER_SETTLE", runner_income,
                runner_balance_after, "仲裁驳回客诉，按核验口径结算骑手净收益", now,
            )
            platform_after = round_money(pool_balance(db, "platform") + platform_fee)
            insert_fund_tx(
                db, order_id, None, "platform", "PLATFORM_FEE", platform_fee,
                platform_after, "仲裁驳回客诉，平台技术服务抽成", now,
            )
            insurance_after = round_money(pool_balance(db, "insurance") + insurance_fee)
            insert_fund_tx(
                db, order_id, None, "insurance", "INSURANCE_IN", insurance_fee,
                insurance_after, "仲裁驳回客诉，计提风险保障金", now,
            )

            cur = db.execute(
                """
                UPDATE orders
                SET status = 'RESOLVED_RELEASE', platform_fee = ?, insurance_fee = ?,
                    runner_income = ?, completed_at = ?, pickup_code = '', version = version + 1
                WHERE id = ? AND status = 'DISPUTED'
                """,
                (platform_fee, insurance_fee, runner_income, now, order_id),
            )
            if cur.rowcount != 1:
                raise AppError(409, "INVALID_STATE_TRANSITION", "订单状态已变化，请刷新后重试")
            remark = "仲裁裁定驳回客诉，按核验口径放款给骑手并计提平台抽成与保障金"
            if penalize_claimant:
                apply_credit(creator_id, -10, CREDIT_REASON_CLAIMANT_MALICIOUS)
                remark += "；认定发单人恶意客诉扣 10 分"
            insert_order_log(
                db, order_id, admin["id"], "resolve_release", "DISPUTED", "RESOLVED_RELEASE",
                remark, now,
            )
            settlement = {
                "decision": "REJECT_CLAIM",
                "payout_amount": 0.0,
                "extra_from_insurance": 0.0,
                "platform_fee": platform_fee,
                "insurance_fee": insurance_fee,
                "runner_income": runner_income,
            }

        cur = db.execute(
            """
            UPDATE disputes
            SET decision = ?, payout_amount = ?, status = 'RESOLVED', resolved_by = ?, resolved_at = ?
            WHERE id = ? AND status = 'OPEN'
            """,
            (decision, settlement["payout_amount"], admin["id"], now, dispute_id),
        )
        if cur.rowcount != 1:
            raise AppError(409, "DISPUTE_ALREADY_RESOLVED", "该纠纷工单已裁决结案，请勿重复仲裁")

    return {
        "dispute": serialize_dispute(fetch_dispute_joined(db, dispute_id)),
        "order": order_detail_by_id(db, order_id, admin),
        "settlement": settlement,
        "credit_changes": credit_changes,
    }
