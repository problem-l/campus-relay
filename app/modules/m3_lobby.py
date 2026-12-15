"""M3：顺路大厅评分推荐、订单详情与抢单/弃单状态机。

本模块是顺路评分（design/01 第四节、design/05 第 6.1 节）的唯一服务端实现，
并通过 ``BEGIN IMMEDIATE`` 写事务 + 条件 UPDATE 保证抢单并发安全。
"""

import sqlite3
from datetime import timedelta

from app.auth import count_active_orders, require_approved_runner
from app.config import (
    ACTIVE_RUNNER_STATUSES,
    get_credit_tier,
    now_dt,
    now_str,
    parse_dt,
)
from app.db import immediate_tx
from app.errors import AppError
from app.modules.ledger import change_credit, insert_order_log
from app.modules.orders_common import (
    ORDER_SELECT,
    fetch_order_joined,
    order_detail_by_id,
    order_summary_dict,
)

# 顺路评分维度与固定标签（顺序：取件、楼栋、片区、时窗）。
PICKUP_MATCH_POINTS = 40
DROP_MATCH_POINTS = 30
ZONE_MATCH_POINTS = 20
TIME_MATCH_POINTS = 10
PICKUP_MATCH_REASON = "同驿站顺路(+40)"
DROP_MATCH_REASON = "同楼栋直达(+30)"
ZONE_MATCH_REASON = "同片区顺带(+20)"
TIME_MATCH_REASON = "时窗充裕适配(+10)"

MIN_TIME_WINDOW_MINUTES = 25
MAX_DEADLINE_GAP_MINUTES = 20

ABANDON_CREDIT_DELTA = -5
ABANDON_CREDIT_REASON = "已接单未取件前无故弃单"


def _parse_expected_version(payload) -> int | None:
    """解析抢单请求中的可选 version；缺省返回 None，非法返回 400。"""
    if payload is None:
        return None
    if not isinstance(payload, dict):
        raise AppError(400, "INVALID_PARAMS", "请求参数格式非法")
    if "version" not in payload or payload["version"] is None:
        return None
    raw_version = payload["version"]
    if isinstance(raw_version, bool):
        raise AppError(400, "INVALID_PARAMS", "version 必须为整数")
    try:
        return int(raw_version)
    except (TypeError, ValueError):
        raise AppError(400, "INVALID_PARAMS", "version 必须为整数")


def _fetch_runner_context(
    db: sqlite3.Connection,
    user: sqlite3.Row,
) -> tuple[sqlite3.Row, set[int], set[int], set[str], str | None, object | None]:
    """读取骑手最新档案、在途单信息与偏好目的点位所属片区。

    返回 ``(最新骑手行, 在途取件点位集合, 在途目的点位集合, 在途目的片区集合,
    偏好目的片区, 在途单最晚截止时间)``。
    """
    rider = db.execute(
        "SELECT * FROM users WHERE id = ?", (user["id"],)
    ).fetchone()
    if rider is None:
        raise AppError(404, "NOT_FOUND", "骑手账号不存在")

    placeholders = ",".join("?" for _ in ACTIVE_RUNNER_STATUSES)
    in_transit_rows = db.execute(
        ORDER_SELECT
        + f" WHERE o.runner_id = ? AND o.status IN ({placeholders})",
        (user["id"], *ACTIVE_RUNNER_STATUSES),
    ).fetchall()

    transit_pickup_ids = {int(row["pickup_loc_id"]) for row in in_transit_rows}
    transit_drop_ids = {int(row["drop_loc_id"]) for row in in_transit_rows}
    transit_drop_zones = {str(row["drop_zone"]) for row in in_transit_rows}
    latest_deadline = max(
        (parse_dt(row["deadline_at"]) for row in in_transit_rows),
        default=None,
    )

    preferred_drop_zone = None
    preferred_drop_id = rider["preferred_drop_id"]
    if preferred_drop_id is not None:
        loc_row = db.execute(
            "SELECT zone FROM campus_locations WHERE id = ?",
            (int(preferred_drop_id),),
        ).fetchone()
        if loc_row is not None:
            preferred_drop_zone = str(loc_row["zone"])

    return (
        rider,
        transit_pickup_ids,
        transit_drop_ids,
        transit_drop_zones,
        preferred_drop_zone,
        latest_deadline,
    )


def _score_order(
    rider: sqlite3.Row,
    order_row: sqlite3.Row,
    now,
    transit_pickup_ids: set[int],
    transit_drop_ids: set[int],
    transit_drop_zones: set[str],
    preferred_drop_zone: str | None,
    latest_deadline,
) -> tuple[int, list[str]]:
    """按 design/01 第四节对单笔 PENDING 订单计算可解释顺路评分。"""
    score = 0
    reasons: list[str] = []

    pickup_loc_id = int(order_row["pickup_loc_id"])
    drop_loc_id = int(order_row["drop_loc_id"])
    drop_zone = str(order_row["drop_zone"])

    # 1) 取件驿站匹配 +40：偏好取件驿站 或 与在途单任一取件点位相同。
    preferred_pickup_id = rider["preferred_pickup_id"]
    if (
        preferred_pickup_id is not None
        and pickup_loc_id == int(preferred_pickup_id)
    ) or pickup_loc_id in transit_pickup_ids:
        score += PICKUP_MATCH_POINTS
        reasons.append(PICKUP_MATCH_REASON)

    # 2) 目的楼栋匹配 +30：偏好目的楼栋 或 与在途单任一目的点位相同。
    preferred_drop_id = rider["preferred_drop_id"]
    if (
        preferred_drop_id is not None
        and drop_loc_id == int(preferred_drop_id)
    ) or drop_loc_id in transit_drop_ids:
        score += DROP_MATCH_POINTS
        reasons.append(DROP_MATCH_REASON)

    # 3) 目的区域匹配 +20：偏好目的点位所属片区 或 与在途单目的片区一致。
    if (
        preferred_drop_zone is not None and drop_zone == preferred_drop_zone
    ) or drop_zone in transit_drop_zones:
        score += ZONE_MATCH_POINTS
        reasons.append(ZONE_MATCH_REASON)

    # 4) 配送时窗适配 +10：剩余 >= 25 分钟，且无在途单或与最晚在途截止时间差 <= 20 分钟。
    deadline = parse_dt(order_row["deadline_at"])
    remaining_enough = deadline - now >= timedelta(minutes=MIN_TIME_WINDOW_MINUTES)
    window_aligned = (
        latest_deadline is None
        or abs(deadline - latest_deadline)
        <= timedelta(minutes=MAX_DEADLINE_GAP_MINUTES)
    )
    if remaining_enough and window_aligned:
        score += TIME_MATCH_POINTS
        reasons.append(TIME_MATCH_REASON)

    return score, reasons


def list_lobby(db: sqlite3.Connection, user: sqlite3.Row) -> list[dict]:
    """顺路大厅：仅认证骑手可见，返回带可解释评分的 PENDING 订单列表。"""
    require_approved_runner(user)
    rider, transit_pickup_ids, transit_drop_ids, transit_drop_zones, preferred_drop_zone, latest_deadline = (
        _fetch_runner_context(db, user)
    )
    now = now_dt()

    pending_rows = db.execute(
        ORDER_SELECT + " WHERE o.status = 'PENDING'"
    ).fetchall()

    items: list[dict] = []
    for order_row in pending_rows:
        score, reasons = _score_order(
            rider,
            order_row,
            now,
            transit_pickup_ids,
            transit_drop_ids,
            transit_drop_zones,
            preferred_drop_zone,
            latest_deadline,
        )
        item = order_summary_dict(order_row)
        item["match_score"] = int(score)
        item["match_reasons"] = reasons
        items.append(item)

    # 大厅默认排序：match_score DESC, total_fee DESC, created_at ASC, id ASC。
    items.sort(
        key=lambda item: (
            -int(item["match_score"]),
            -float(item["total_fee"]),
            str(item["created_at"]),
            int(item["id"]),
        )
    )
    return items


def list_runner_orders(db: sqlite3.Connection, user: sqlite3.Row) -> list[dict]:
    """查询“我接的订单”：仅认证骑手可见，按创建时间/id 倒序返回摘要。"""
    require_approved_runner(user)
    rows = db.execute(
        ORDER_SELECT
        + " WHERE o.runner_id = ? ORDER BY o.created_at DESC, o.id DESC",
        (user["id"],),
    ).fetchall()
    return [order_summary_dict(row) for row in rows]


def get_order_detail(
    db: sqlite3.Connection,
    user: sqlite3.Row,
    order_id: int,
) -> dict:
    """订单详情：任意已登录用户可读，敏感字段由 orders_common 统一脱敏。"""
    return order_detail_by_id(db, order_id, user)


def grab_order(
    db: sqlite3.Connection,
    user: sqlite3.Row,
    order_id: int,
    payload: dict | None,
) -> dict:
    """认证骑手原子抢单：BEGIN IMMEDIATE + 条件 UPDATE 乐观锁。

    校验顺序严格遵循 design/05 第 6.2 节：订单不存在 404 → 骑手资格 403 →
    抢自单 403 → 信用 < 60 403 → 在途上限 409 → 状态/版本冲突 409。
    """
    expected_version = _parse_expected_version(payload)

    with immediate_tx(db):
        order_row = fetch_order_joined(db, order_id)
        require_approved_runner(user)

        if int(order_row["creator_id"]) == int(user["id"]):
            raise AppError(403, "FORBIDDEN", "不能抢自己发布的订单")

        # 信用分与在途单以数据库最新数据为准，不信任请求传入的旧用户快照。
        rider = db.execute(
            "SELECT * FROM users WHERE id = ?", (user["id"],)
        ).fetchone()
        if rider is None:
            raise AppError(404, "NOT_FOUND", "骑手账号不存在")

        credit_score = int(rider["credit_score"])
        if credit_score < 60:
            raise AppError(
                403,
                "LOW_CREDIT_FORBIDDEN",
                "当前信用分低于 60 分，骑手接单权限已冻结",
            )

        tier = get_credit_tier(credit_score)
        active_count, _ = count_active_orders(db, user["id"])
        max_active = int(tier["max_active_orders"])
        if active_count >= max_active:
            raise AppError(
                409,
                "RUNNER_ORDER_LIMIT",
                f"当前信用档位「{tier['tier']}」最多可同时在途 {max_active} 单，请先完成已有订单",
            )

        current_version = int(order_row["version"])
        if order_row["status"] != "PENDING":
            raise AppError(
                409,
                "ORDER_ALREADY_TAKEN",
                "手慢了，该订单已被其他骑手抢走或状态已变更",
            )
        if expected_version is not None and expected_version != current_version:
            raise AppError(
                409,
                "ORDER_ALREADY_TAKEN",
                "订单版本已变化，请刷新顺路大厅后重试",
            )

        version_to_match = (
            expected_version if expected_version is not None else current_version
        )
        accepted_at = now_str()
        cursor = db.execute(
            """
            UPDATE orders
            SET runner_id = ?, status = 'ACCEPTED', accepted_at = ?, version = version + 1
            WHERE id = ? AND status = 'PENDING' AND version = ?
            """,
            (user["id"], accepted_at, order_id, version_to_match),
        )
        if cursor.rowcount != 1:
            raise AppError(409, "ORDER_ALREADY_TAKEN", "手慢了，该订单已被其他骑手抢走")

        insert_order_log(
            db,
            int(order_row["id"]),
            int(user["id"]),
            "grab",
            "PENDING",
            "ACCEPTED",
            "骑手顺路抢单成功",
            accepted_at,
        )

    return order_detail_by_id(db, order_id, user)


def abandon_order(
    db: sqlite3.Connection,
    user: sqlite3.Row,
    order_id: int,
) -> dict:
    """中标骑手在 ACCEPTED 阶段弃单：释放回 PENDING 并扣减信用 5 分。"""
    require_approved_runner(user)

    with immediate_tx(db):
        order_row = fetch_order_joined(db, order_id)
        if order_row["status"] != "ACCEPTED":
            raise AppError(
                409,
                "INVALID_STATE_TRANSITION",
                "仅已接单待取件（ACCEPTED）状态的订单允许弃单",
            )
        if order_row["runner_id"] is None or int(order_row["runner_id"]) != int(user["id"]):
            raise AppError(403, "FORBIDDEN", "仅本单中标骑手可执行弃单操作")

        abandoned_at = now_str()
        cursor = db.execute(
            """
            UPDATE orders
            SET status = 'PENDING', runner_id = NULL, accepted_at = NULL, version = version + 1
            WHERE id = ? AND status = 'ACCEPTED' AND runner_id = ?
            """,
            (order_id, user["id"]),
        )
        if cursor.rowcount != 1:
            raise AppError(
                409,
                "INVALID_STATE_TRANSITION",
                "订单状态已发生变化，弃单失败，请刷新后重试",
            )

        change_credit(
            db,
            int(user["id"]),
            ABANDON_CREDIT_DELTA,
            ABANDON_CREDIT_REASON,
            abandoned_at,
            order_id=order_id,
        )
        insert_order_log(
            db,
            int(order_row["id"]),
            int(user["id"]),
            "abandon",
            "ACCEPTED",
            "PENDING",
            "骑手未取件前无故弃单，释放回顺路大厅",
            abandoned_at,
        )

    return order_detail_by_id(db, order_id, user)
