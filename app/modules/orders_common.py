"""订单、纠纷与评价的公共查询及字段级序列化辅助。

所有订单相关模块与 HTTP 层都必须通过这些函数生成对外 JSON，确保
取件码/核验码脱敏规则、`is_timeout` 实时标记与字段命名保持一致。
"""

import json
import sqlite3

from app.config import PICKUP_VISIBLE_STATUSES, TIMEOUT_ELIGIBLE_STATUSES, now_str
from app.errors import AppError

ORDER_SELECT = """
SELECT o.*,
       c.name AS creator_name,
       c.student_no AS creator_student_no,
       r.name AS runner_name,
       r.student_no AS runner_student_no,
       p.name AS pickup_loc_name,
       p.zone AS pickup_zone,
       d.name AS drop_loc_name,
       d.zone AS drop_zone
FROM orders o
JOIN users c ON o.creator_id = c.id
JOIN campus_locations p ON o.pickup_loc_id = p.id
JOIN campus_locations d ON o.drop_loc_id = d.id
LEFT JOIN users r ON o.runner_id = r.id
"""

DISPUTE_SELECT = """
SELECT d.*,
       o.order_no AS order_no,
       o.status AS order_status,
       o.total_fee AS total_fee,
       o.creator_id AS order_creator_id,
       o.runner_id AS runner_id,
       c.name AS claimant_name,
       c.student_no AS claimant_student_no,
       c.credit_score AS claimant_credit_score,
       r.name AS runner_name,
       rv.name AS resolved_by_name
FROM disputes d
JOIN orders o ON d.order_id = o.id
JOIN users c ON d.claimant_id = c.id
LEFT JOIN users r ON o.runner_id = r.id
LEFT JOIN users rv ON d.resolved_by = rv.id
"""


def fetch_order_joined(conn: sqlite3.Connection, order_id: int) -> sqlite3.Row:
    """按 ID 读取带名称/片区联接信息的订单，不存在抛 404。"""
    row = conn.execute(ORDER_SELECT + " WHERE o.id = ?", (order_id,)).fetchone()
    if row is None:
        raise AppError(404, "NOT_FOUND", "订单不存在")
    return row


def is_timeout(order_row, now: str | None = None) -> bool:
    """实时计算独立超时预警标记，不修改订单原始状态。"""
    current = now or now_str()
    return bool(
        str(current) > str(order_row["deadline_at"])
        and order_row["status"] in TIMEOUT_ELIGIBLE_STATUSES
    )


def order_summary_dict(order_row) -> dict:
    """列表项字段（永不包含明文取件码/核验码/快照/备注）。"""
    return {
        "id": order_row["id"],
        "order_no": order_row["order_no"],
        "creator_id": order_row["creator_id"],
        "creator_name": order_row["creator_name"],
        "runner_id": order_row["runner_id"],
        "runner_name": order_row["runner_name"],
        "pickup_loc_id": order_row["pickup_loc_id"],
        "pickup_loc_name": order_row["pickup_loc_name"],
        "pickup_zone": order_row["pickup_zone"],
        "drop_loc_id": order_row["drop_loc_id"],
        "drop_loc_name": order_row["drop_loc_name"],
        "drop_zone": order_row["drop_zone"],
        "package_size": order_row["package_size"],
        "is_peak": bool(order_row["is_peak"]),
        "urgent_tip": round(float(order_row["urgent_tip"]), 2),
        "pickup_code_masked": order_row["pickup_code_masked"],
        "total_fee": round(float(order_row["total_fee"]), 2),
        "platform_fee": round(float(order_row["platform_fee"]), 2),
        "insurance_fee": round(float(order_row["insurance_fee"]), 2),
        "runner_income": round(float(order_row["runner_income"]), 2),
        "status": order_row["status"],
        "version": order_row["version"],
        "delay_count": order_row["delay_count"],
        "pickup_proof": order_row["pickup_proof"],
        "deadline_at": order_row["deadline_at"],
        "created_at": order_row["created_at"],
        "accepted_at": order_row["accepted_at"],
        "picked_up_at": order_row["picked_up_at"],
        "delivered_at": order_row["delivered_at"],
        "completed_at": order_row["completed_at"],
        "is_timeout": is_timeout(order_row),
    }


def fetch_user_brief(conn: sqlite3.Connection, user_id: int | None) -> dict | None:
    """返回订单详情中嵌入的最小用户信息。"""
    if user_id is None:
        return None
    row = conn.execute(
        "SELECT id, student_no, name FROM users WHERE id = ?", (user_id,)
    ).fetchone()
    if row is None:
        return None
    return {"id": row["id"], "student_no": row["student_no"], "name": row["name"]}


def fetch_order_logs(conn: sqlite3.Connection, order_id: int) -> list[dict]:
    """按时间/id 升序返回订单状态流转日志及操作人姓名。"""
    rows = conn.execute(
        """
        SELECT ol.*, u.name AS operator_name
        FROM order_logs ol
        JOIN users u ON ol.operator_id = u.id
        WHERE ol.order_id = ?
        ORDER BY ol.id ASC
        """,
        (order_id,),
    ).fetchall()
    return [
        {
            "id": r["id"],
            "order_id": r["order_id"],
            "operator_id": r["operator_id"],
            "operator_name": r["operator_name"],
            "action": r["action"],
            "from_status": r["from_status"],
            "to_status": r["to_status"],
            "remark": r["remark"],
            "created_at": r["created_at"],
        }
        for r in rows
    ]


def fetch_dispute_joined(conn: sqlite3.Connection, dispute_id: int) -> sqlite3.Row:
    """按 ID 读取带订单/申诉人/骑手信息联接的纠纷，不存在抛 404。"""
    row = conn.execute(DISPUTE_SELECT + " WHERE d.id = ?", (dispute_id,)).fetchone()
    if row is None:
        raise AppError(404, "NOT_FOUND", "纠纷工单不存在")
    return row


def fetch_dispute_by_order(conn: sqlite3.Connection, order_id: int) -> sqlite3.Row | None:
    """读取某订单关联的唯一纠纷工单（可空）。"""
    return conn.execute(DISPUTE_SELECT + " WHERE d.order_id = ?", (order_id,)).fetchone()


def serialize_dispute(row) -> dict:
    """纠纷工单对外字段（含低信用发起方预警）。"""
    claimant_credit = int(row["claimant_credit_score"] or 0)
    return {
        "id": row["id"],
        "order_id": row["order_id"],
        "order_no": row["order_no"],
        "order_status": row["order_status"],
        "claimant_id": row["claimant_id"],
        "claimant_name": row["claimant_name"],
        "claimant_student_no": row["claimant_student_no"],
        "claimant_credit_score": claimant_credit,
        "low_credit_claimant": claimant_credit < 60,
        "runner_id": row["runner_id"],
        "runner_name": row["runner_name"],
        "reason_type": row["reason_type"],
        "evidence_text": row["evidence_text"],
        "runner_reply": row["runner_reply"],
        "decision": row["decision"],
        "payout_amount": round(float(row["payout_amount"]), 2),
        "status": row["status"],
        "resolved_by": row["resolved_by"],
        "resolved_by_name": row["resolved_by_name"],
        "total_fee": round(float(row["total_fee"]), 2),
        "created_at": row["created_at"],
        "resolved_at": row["resolved_at"],
    }


def fetch_review(conn: sqlite3.Connection, order_id: int) -> dict | None:
    """读取订单评价（每单至多一条）。"""
    row = conn.execute("SELECT * FROM reviews WHERE order_id = ?", (order_id,)).fetchone()
    if row is None:
        return None
    return {
        "id": row["id"],
        "order_id": row["order_id"],
        "reviewer_id": row["reviewer_id"],
        "target_user_id": row["target_user_id"],
        "rating": row["rating"],
        "comment": row["comment"],
        "credit_delta": row["credit_delta"],
        "created_at": row["created_at"],
    }


def order_detail_dict(conn: sqlite3.Connection, order_row, viewer) -> dict:
    """订单详情字段，并按当前登录用户执行取件码/核验码可见性脱敏。"""
    data = order_summary_dict(order_row)
    data.update(
        {
            "note": order_row["note"],
            "pricing_snapshot": json.loads(order_row["pricing_snapshot_json"] or "{}"),
            "creator": fetch_user_brief(conn, order_row["creator_id"]),
            "runner": fetch_user_brief(conn, order_row["runner_id"]),
            "order_logs": fetch_order_logs(conn, order_row["id"]),
            "review": fetch_review(conn, order_row["id"]),
        }
    )

    viewer_id = viewer["id"] if viewer is not None else None
    viewer_role = viewer["role"] if viewer is not None else None
    is_related = viewer_id is not None and viewer_id in (
        order_row["creator_id"],
        order_row["runner_id"],
    )
    pickup_visible = (
        order_row["status"] in PICKUP_VISIBLE_STATUSES
        and (is_related or viewer_role == "admin")
    )
    data["pickup_code"] = (
        (order_row["pickup_code"] or None) if pickup_visible else None
    )
    data["verify_code"] = (
        order_row["verify_code"]
        if viewer_id is not None and viewer_id == order_row["creator_id"]
        else None
    )

    dispute_row = fetch_dispute_by_order(conn, order_row["id"])
    data["dispute"] = serialize_dispute(dispute_row) if dispute_row is not None else None
    return data


def order_detail_by_id(conn: sqlite3.Connection, order_id: int, viewer) -> dict:
    """读取并序列化订单详情（便捷封装）。"""
    return order_detail_dict(conn, fetch_order_joined(conn, order_id), viewer)
