"""M5：校园热力矩阵、24 小时趋势、骑手收益榜与资金流水看板聚合。

`get_overview(conn, user)` 为只读查询，不开启写事务；所有指标均以 SQL 直接聚合，
口径严格对齐 design/05_api_payloads.md 第八节与 2.11 节 FundTransaction 结构。
"""

import sqlite3
from datetime import timedelta

from app.config import ACTIVE_CREATOR_STATUSES, format_dt, now_dt
from app.modules.ledger import pool_balance

# 与 config.ACTIVE_CREATOR_STATUSES 一致：PENDING/ACCEPTED/PICKED_UP/DELIVERED/DISPUTED
_ACTIVE_ORDER_STATUSES = ACTIVE_CREATOR_STATUSES


def _on_time_rate(on_time_orders: int, completed_orders: int) -> float:
    """准时率百分比（0~100，保留 1 位小数；无完单时为 0.0）。"""
    if completed_orders <= 0:
        return 0.0
    return round(on_time_orders / completed_orders * 100.0, 1)


def _mask_student_no(student_no: str | None) -> str:
    """非管理员视角的学号脱敏：前 4 位 + ****，不足 4 位时为 ****。"""
    text = str(student_no or "")
    if len(text) < 4:
        return "****"
    return f"{text[:4]}****"


def _fetch_fund_transactions(
    conn: sqlite3.Connection,
    viewer_id: int,
    is_admin: bool,
) -> list[dict]:
    """按角色范围读取最近资金流水（管理员全量 50 条，普通用户仅本人 20 条）。"""
    base_sql = """
        SELECT ft.id, ft.order_id, o.order_no AS order_no,
               ft.user_id, u.name AS user_name,
               ft.account_scope, ft.tx_type, ft.amount, ft.balance_after,
               ft.remark, ft.created_at
        FROM fund_transactions ft
        LEFT JOIN orders o ON ft.order_id = o.id
        LEFT JOIN users u ON ft.user_id = u.id
    """
    if is_admin:
        rows = conn.execute(
            base_sql + " ORDER BY ft.created_at DESC, ft.id DESC LIMIT 50"
        ).fetchall()
    else:
        rows = conn.execute(
            base_sql
            + " WHERE ft.user_id = ? ORDER BY ft.created_at DESC, ft.id DESC LIMIT 20",
            (viewer_id,),
        ).fetchall()

    return [
        {
            "id": int(row["id"]),
            "order_id": row["order_id"],
            "order_no": row["order_no"],
            "user_id": row["user_id"],
            "user_name": row["user_name"],
            "account_scope": row["account_scope"],
            "tx_type": row["tx_type"],
            "amount": round(float(row["amount"]), 2),
            "balance_after": round(float(row["balance_after"]), 2),
            "remark": row["remark"],
            "created_at": row["created_at"],
        }
        for row in rows
    ]


def get_overview(conn: sqlite3.Connection, user) -> dict:
    """返回 M5 看板总览（KPI、24h 趋势、路线矩阵、骑手榜、资金流水与访问者信息）。

    `user` 可为 sqlite3.Row 或 dict，仅需包含 `id` 与 `role` 字段。
    """
    viewer_id = int(user["id"])
    is_admin = user["role"] == "admin"

    # ---- 核心 KPI ----
    total_orders = int(
        conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
    )
    completed_row = conn.execute(
        """
        SELECT COUNT(*) AS completed_orders,
               COALESCE(SUM(
                   CASE WHEN delivered_at IS NOT NULL AND delivered_at <= deadline_at
                        THEN 1 ELSE 0 END
               ), 0) AS on_time_orders
        FROM orders
        WHERE status = 'COMPLETED'
        """
    ).fetchone()
    completed_orders = int(completed_row["completed_orders"])
    active_disputes = int(
        conn.execute(
            "SELECT COUNT(*) FROM disputes WHERE status = 'OPEN'"
        ).fetchone()[0]
    )
    status_placeholders = ",".join("?" for _ in _ACTIVE_ORDER_STATUSES)
    active_orders = int(
        conn.execute(
            f"SELECT COUNT(*) FROM orders WHERE status IN ({status_placeholders})",
            _ACTIVE_ORDER_STATUSES,
        ).fetchone()[0]
    )
    kpis = {
        "total_orders": total_orders,
        "completed_orders": completed_orders,
        "on_time_rate": _on_time_rate(
            int(completed_row["on_time_orders"]), completed_orders
        ),
        "active_disputes": active_disputes,
        "insurance_pool_balance": pool_balance(conn, "insurance"),
        "platform_fee_total": pool_balance(conn, "platform"),
        "active_orders": active_orders,
    }

    # ---- 24 小时发单/完单趋势：now-23h 所在整点 ~ 当前整点，共 24 个桶 ----
    current_hour = now_dt().replace(minute=0, second=0, microsecond=0)
    start_hour = current_hour - timedelta(hours=23)
    range_start = format_dt(start_hour)
    range_end = format_dt(current_hour + timedelta(hours=1))

    created_counts = {
        row["hour_key"]: int(row["cnt"])
        for row in conn.execute(
            """
            SELECT substr(created_at, 1, 13) AS hour_key, COUNT(*) AS cnt
            FROM orders
            WHERE created_at >= ? AND created_at < ?
            GROUP BY substr(created_at, 1, 13)
            """,
            (range_start, range_end),
        ).fetchall()
    }
    completed_counts = {
        row["hour_key"]: int(row["cnt"])
        for row in conn.execute(
            """
            SELECT substr(completed_at, 1, 13) AS hour_key, COUNT(*) AS cnt
            FROM orders
            WHERE status = 'COMPLETED'
              AND completed_at IS NOT NULL
              AND completed_at >= ? AND completed_at < ?
            GROUP BY substr(completed_at, 1, 13)
            """,
            (range_start, range_end),
        ).fetchall()
    }
    trends_24h = []
    for offset in range(24):
        hour = start_hour + timedelta(hours=offset)
        hour_key = hour.strftime("%Y-%m-%d %H")
        trends_24h.append(
            {
                "hour": hour.strftime("%H:00"),
                "created_count": created_counts.get(hour_key, 0),
                "completed_count": completed_counts.get(hour_key, 0),
            }
        )

    # ---- 驿站 → 宿舍/教学楼 路线矩阵与热门路线 ----
    pickup_rows = conn.execute(
        """
        SELECT id, name, zone FROM campus_locations
        WHERE category = 'station' ORDER BY id ASC
        """
    ).fetchall()
    drop_rows = conn.execute(
        """
        SELECT id, name, zone FROM campus_locations
        WHERE category IN ('dorm', 'teaching') ORDER BY id ASC
        """
    ).fetchall()
    pickups = [
        {"location_id": int(row["id"]), "name": row["name"], "zone": row["zone"]}
        for row in pickup_rows
    ]
    drops = [
        {"location_id": int(row["id"]), "name": row["name"], "zone": row["zone"]}
        for row in drop_rows
    ]
    pickup_names = {item["location_id"]: item["name"] for item in pickups}
    drop_names = {item["location_id"]: item["name"] for item in drops}

    route_rows = conn.execute(
        """
        SELECT pickup_loc_id, drop_loc_id,
               COUNT(*) AS order_count,
               COALESCE(SUM(total_fee), 0.0) AS total_fee
        FROM orders
        GROUP BY pickup_loc_id, drop_loc_id
        """
    ).fetchall()
    route_counts: dict[tuple[int, int], int] = {}
    route_fees: dict[tuple[int, int], float] = {}
    for row in route_rows:
        key = (int(row["pickup_loc_id"]), int(row["drop_loc_id"]))
        route_counts[key] = int(row["order_count"])
        route_fees[key] = round(float(row["total_fee"]), 2)

    matrix = [
        [route_counts.get((pickup["location_id"], drop["location_id"]), 0) for drop in drops]
        for pickup in pickups
    ]
    top_routes = []
    for (pickup_id, drop_id), order_count in route_counts.items():
        if order_count <= 0:
            continue
        # 仅统计矩阵覆盖的 驿站 → 宿舍/教学楼 路线，与热力矩阵保持同一口径。
        if pickup_id not in pickup_names or drop_id not in drop_names:
            continue
        top_routes.append(
            {
                "pickup_loc_id": pickup_id,
                "pickup_name": pickup_names[pickup_id],
                "drop_loc_id": drop_id,
                "drop_name": drop_names[drop_id],
                "order_count": order_count,
                "total_fee": route_fees[(pickup_id, drop_id)],
            }
        )
    top_routes.sort(
        key=lambda item: (
            -item["order_count"],
            -item["total_fee"],
            item["pickup_loc_id"],
            item["drop_loc_id"],
        )
    )
    top_routes = top_routes[:10]

    route_matrix = {
        "pickups": pickups,
        "drops": drops,
        "matrix": matrix,
        "top_routes": top_routes,
    }

    # ---- 骑手收益与信用榜（认证骑手 LEFT JOIN 订单，含暂无订单的骑手） ----
    rider_rows = conn.execute(
        """
        SELECT u.id AS user_id,
               u.name AS name,
               u.student_no AS student_no,
               u.credit_score AS credit_score,
               COALESCE(SUM(CASE WHEN o.status = 'COMPLETED' THEN 1 ELSE 0 END), 0) AS completed_orders,
               COALESCE(SUM(
                   CASE WHEN o.status IN ('COMPLETED', 'RESOLVED_RELEASE')
                        THEN o.runner_income ELSE 0.0 END
               ), 0.0) AS total_income,
               COALESCE(SUM(
                   CASE WHEN o.status = 'COMPLETED'
                         AND o.delivered_at IS NOT NULL
                         AND o.delivered_at <= o.deadline_at
                        THEN 1 ELSE 0 END
               ), 0) AS on_time_orders
        FROM users u
        LEFT JOIN orders o ON o.runner_id = u.id
        WHERE u.runner_status = 'APPROVED'
        GROUP BY u.id, u.name, u.student_no, u.credit_score
        """
    ).fetchall()
    rider_top = []
    for row in rider_rows:
        rider_completed = int(row["completed_orders"])
        rider_top.append(
            {
                "user_id": int(row["user_id"]),
                "name": row["name"],
                "student_no": (
                    row["student_no"]
                    if is_admin
                    else _mask_student_no(row["student_no"])
                ),
                "credit_score": int(row["credit_score"]),
                "completed_orders": rider_completed,
                "total_income": round(float(row["total_income"]), 2),
                "on_time_rate": _on_time_rate(
                    int(row["on_time_orders"]), rider_completed
                ),
            }
        )
    rider_top.sort(
        key=lambda item: (
            -item["total_income"],
            -item["credit_score"],
            item["user_id"],
        )
    )
    rider_top = rider_top[:10]

    # ---- 资金流水：管理员全量最近 50 条，非管理员仅本人最近 20 条 ----
    fund_transactions = _fetch_fund_transactions(conn, viewer_id, is_admin)

    return {
        "kpis": kpis,
        "trends_24h": trends_24h,
        "route_matrix": route_matrix,
        "rider_top": rider_top,
        "fund_transactions": fund_transactions,
        "viewer": {"is_admin": is_admin, "user_id": viewer_id},
    }
