"""M1：双轨身份认证、骑手资质审核、双向信用分与偏好配置。"""

import sqlite3

from app.auth import (
    SessionStore,
    hash_password,
    require_admin,
    serialize_user,
    verify_password,
)
from app.config import (
    DEFAULT_CREDIT_SCORE,
    DEFAULT_INITIAL_BALANCE,
    clamp_credit,
    get_credit_tier,
    now_str,
)
from app.db import immediate_tx
from app.errors import AppError

_APPLICATION_SELECT = """
SELECT ra.*, u.student_no, u.name AS user_name, u.credit_score, u.runner_status,
       rv.name AS reviewed_by_name
FROM runner_applications ra
JOIN users u ON ra.user_id = u.id
LEFT JOIN users rv ON ra.reviewed_by = rv.id
"""


def register_user(
    conn: sqlite3.Connection,
    session_store: SessionStore,
    payload: dict,
) -> dict:
    """普通用户注册，初始信用 85 分、模拟余额 100.00。"""
    raw_student_no = payload.get("student_no")
    raw_name = payload.get("name")
    raw_password = payload.get("password")
    if not all(isinstance(v, str) for v in (raw_student_no, raw_name, raw_password)):
        raise AppError(400, "INVALID_PARAMS", "学号、姓名与密码必须为字符串")
    student_no = raw_student_no.strip()
    name = raw_name.strip()
    password = raw_password
    if not student_no or not name or len(password) < 4:
        raise AppError(400, "INVALID_PARAMS", "学号、姓名不能为空，且密码长度至少 4 位")

    created_at = now_str()
    pw_hash = hash_password(password)
    with immediate_tx(conn):
        existing = conn.execute(
            "SELECT id FROM users WHERE student_no = ?", (student_no,)
        ).fetchone()
        if existing is not None:
            raise AppError(409, "DUPLICATE_STUDENT_NO", "该学号已注册，请直接登录")
        cur = conn.execute(
            """
            INSERT INTO users (
                student_no, name, password_hash, role, runner_status,
                credit_score, balance, is_demo, created_at
            ) VALUES (?, ?, ?, 'user', 'NONE', ?, ?, 0, ?)
            """,
            (student_no, name, pw_hash, DEFAULT_CREDIT_SCORE, DEFAULT_INITIAL_BALANCE, created_at),
        )
        user_id = cur.lastrowid
        conn.execute(
            """
            INSERT INTO credit_logs (user_id, order_id, delta, score_after, reason, created_at)
            VALUES (?, NULL, 0, ?, '新用户注册初始化信用分', ?)
            """,
            (user_id, DEFAULT_CREDIT_SCORE, created_at),
        )
    user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    token = session_store.issue(user_id)
    return {"token": token, "user": serialize_user(conn, user)}


def login_user(
    conn: sqlite3.Connection,
    session_store: SessionStore,
    payload: dict,
) -> dict:
    """正常账号密码登录校验。"""
    raw_student_no = payload.get("student_no")
    raw_password = payload.get("password")
    if not isinstance(raw_student_no, str) or not isinstance(raw_password, str):
        raise AppError(400, "INVALID_PARAMS", "学号与密码必须为字符串")
    student_no = raw_student_no.strip()
    password = raw_password
    if not student_no or not password:
        raise AppError(400, "INVALID_PARAMS", "请输入学号与密码")

    user = conn.execute(
        "SELECT * FROM users WHERE student_no = ?", (student_no,)
    ).fetchone()
    if user is None or not verify_password(password, user["password_hash"]):
        raise AppError(401, "UNAUTHORIZED", "学号或密码错误")

    token = session_store.issue(user["id"])
    return {"token": token, "user": serialize_user(conn, user)}


def list_demo_accounts(conn: sqlite3.Connection) -> list[dict]:
    """返回所有预置演示账号列表（不含密码哈希）。"""
    rows = conn.execute(
        "SELECT * FROM users WHERE is_demo = 1 ORDER BY id ASC"
    ).fetchall()
    return [serialize_user(conn, row) for row in rows]


def switch_demo_account(
    conn: sqlite3.Connection,
    session_store: SessionStore,
    payload: dict,
) -> dict:
    """演示身份一键切换，仅允许切换 is_demo=1 的虚拟演示账号。"""
    raw_student_no = payload.get("student_no")
    if not isinstance(raw_student_no, str):
        raise AppError(400, "INVALID_PARAMS", "请提供合法的演示账号 student_no")
    student_no = raw_student_no.strip()
    if not student_no:
        raise AppError(400, "INVALID_PARAMS", "请提供目标演示账号 student_no")

    user = conn.execute(
        "SELECT * FROM users WHERE student_no = ?", (student_no,)
    ).fetchone()
    if user is None:
        raise AppError(404, "NOT_FOUND", "目标账号不存在")
    if int(user["is_demo"]) != 1:
        raise AppError(403, "DEMO_ONLY_SWITCH", "非演示账号禁止免密切换，请走正常登录")

    token = session_store.issue(user["id"])
    return {"token": token, "user": serialize_user(conn, user)}


def submit_runner_application(
    conn: sqlite3.Connection,
    user: sqlite3.Row,
    payload: dict,
) -> dict:
    """普通用户提交或被驳回后重新提交骑手实名申请。"""
    if user["role"] == "admin":
        raise AppError(403, "FORBIDDEN", "管理员账号无需申请骑手资质")
    if user["runner_status"] == "APPROVED":
        raise AppError(409, "INVALID_STATE_TRANSITION", "您已通过校园骑手认证")
    if user["runner_status"] == "PENDING":
        raise AppError(409, "INVALID_STATE_TRANSITION", "您的骑手申请正在审核中，请勿重复提交")

    raw_real_name = payload.get("real_name")
    raw_id_card = payload.get("id_card_masked")
    raw_apply_note = payload.get("apply_note", "")
    if not isinstance(raw_real_name, str) or not isinstance(raw_id_card, str):
        raise AppError(400, "INVALID_PARAMS", "实名姓名与脱敏证件号必须为字符串")
    if raw_apply_note is None:
        raw_apply_note = ""
    if not isinstance(raw_apply_note, str):
        raise AppError(400, "INVALID_PARAMS", "申请说明必须为字符串")
    real_name = raw_real_name.strip()
    id_card_masked = raw_id_card.strip()
    apply_note = raw_apply_note.strip()
    if not real_name or not id_card_masked:
        raise AppError(400, "INVALID_PARAMS", "请填写实名姓名与脱敏证件/校园卡号")

    created_at = now_str()
    with immediate_tx(conn):
        cur_user = conn.execute("SELECT runner_status FROM users WHERE id = ?", (user["id"],)).fetchone()
        if cur_user["runner_status"] == "PENDING":
            raise AppError(409, "INVALID_STATE_TRANSITION", "您的骑手申请正在审核中")
        cur = conn.execute(
            """
            INSERT INTO runner_applications (
                user_id, real_name, id_card_masked, apply_note, status, created_at
            ) VALUES (?, ?, ?, ?, 'PENDING', ?)
            """,
            (user["id"], real_name, id_card_masked, apply_note, created_at),
        )
        app_id = cur.lastrowid
        conn.execute(
            "UPDATE users SET runner_status = 'PENDING' WHERE id = ?",
            (user["id"],),
        )
    row = conn.execute(
        _APPLICATION_SELECT + " WHERE ra.id = ?",
        (app_id,),
    ).fetchone()
    return dict(row)


def get_my_runner_applications(conn: sqlite3.Connection, user: sqlite3.Row) -> list[dict]:
    """查询本人历史骑手申请记录。"""
    rows = conn.execute(
        _APPLICATION_SELECT + " WHERE ra.user_id = ? ORDER BY ra.id DESC",
        (user["id"],),
    ).fetchall()
    return [dict(r) for r in rows]


def list_runner_applications_admin(
    conn: sqlite3.Connection,
    user: sqlite3.Row,
    status_filter: str | None = None,
) -> list[dict]:
    """管理员查询骑手资质申请列表。"""
    require_admin(user)
    if status_filter and status_filter in ("PENDING", "APPROVED", "REJECTED"):
        rows = conn.execute(
            _APPLICATION_SELECT + " WHERE ra.status = ? ORDER BY ra.id DESC",
            (status_filter,),
        ).fetchall()
    else:
        rows = conn.execute(
            _APPLICATION_SELECT
            + " ORDER BY CASE ra.status WHEN 'PENDING' THEN 0 ELSE 1 END, ra.id DESC"
        ).fetchall()
    return [dict(r) for r in rows]


def review_runner_application(
    conn: sqlite3.Connection,
    admin_user: sqlite3.Row,
    app_id: int,
    payload: dict,
) -> dict:
    """管理员审核骑手申请并联动更新用户 runner_status。"""
    require_admin(admin_user)
    raw_decision = payload.get("decision")
    if not isinstance(raw_decision, str):
        raise AppError(400, "INVALID_PARAMS", "审核结果必须为 APPROVED 或 REJECTED")
    decision = raw_decision.strip().upper()
    raw_reject_reason = payload.get("reject_reason", "")
    if raw_reject_reason is None:
        raw_reject_reason = ""
    if not isinstance(raw_reject_reason, str):
        raise AppError(400, "INVALID_PARAMS", "驳回理由必须为字符串")
    reject_reason = raw_reject_reason.strip()
    if decision not in ("APPROVED", "REJECTED"):
        raise AppError(400, "INVALID_PARAMS", "审核结果必须为 APPROVED 或 REJECTED")
    if decision == "REJECTED" and not reject_reason:
        reject_reason = "资料信息核验未通过，请补充后重新提交"

    reviewed_at = now_str()
    with immediate_tx(conn):
        app_row = conn.execute(
            "SELECT * FROM runner_applications WHERE id = ?", (app_id,)
        ).fetchone()
        if app_row is None:
            raise AppError(404, "NOT_FOUND", "骑手申请工单不存在")
        if app_row["status"] != "PENDING":
            raise AppError(409, "INVALID_STATE_TRANSITION", "该骑手申请已完成审核，请勿重复操作")

        conn.execute(
            """
            UPDATE runner_applications
            SET status = ?, reject_reason = ?, reviewed_by = ?, reviewed_at = ?
            WHERE id = ?
            """,
            (decision, reject_reason if decision == "REJECTED" else "", admin_user["id"], reviewed_at, app_id),
        )
        conn.execute(
            "UPDATE users SET runner_status = ? WHERE id = ?",
            (decision, app_row["user_id"]),
        )

    updated = conn.execute(
        _APPLICATION_SELECT + " WHERE ra.id = ?",
        (app_id,),
    ).fetchone()
    return dict(updated)


def get_my_credit_logs(conn: sqlite3.Connection, user: sqlite3.Row) -> dict:
    """返回本人信用分等级权益与审计明细。"""
    rows = conn.execute(
        """
        SELECT cl.*, o.order_no
        FROM credit_logs cl
        LEFT JOIN orders o ON cl.order_id = o.id
        WHERE cl.user_id = ?
        ORDER BY cl.id DESC
        """,
        (user["id"],),
    ).fetchall()
    return {
        "credit_score": user["credit_score"],
        "tier_info": get_credit_tier(user["credit_score"]),
        "logs": [dict(r) for r in rows],
    }


def update_preferences(
    conn: sqlite3.Connection,
    user: sqlite3.Row,
    payload: dict,
) -> dict:
    """更新用户顺路偏好取件驿站与目的楼栋。"""
    columns = {
        "preferred_pickup_id": "preferred_pickup_id",
        "preferred_drop_id": "preferred_drop_id",
    }
    updates: dict[str, int | None] = {}
    for field, column in columns.items():
        if field not in payload:
            continue
        raw_value = payload[field]
        if raw_value is None or raw_value == "":
            updates[column] = None
            continue
        if isinstance(raw_value, bool) or not isinstance(raw_value, int):
            raise AppError(400, "INVALID_PARAMS", f"{field} 必须为整数点位 ID 或 null")
        loc_id = raw_value
        loc = conn.execute("SELECT id FROM campus_locations WHERE id = ?", (loc_id,)).fetchone()
        if loc is None:
            raise AppError(404, "NOT_FOUND", f"点位 ID={loc_id} 不存在")
        updates[column] = loc_id

    if updates:
        set_clause = ", ".join(f"{column} = ?" for column in updates)
        params = [*updates.values(), user["id"]]
        with immediate_tx(conn):
            conn.execute(f"UPDATE users SET {set_clause} WHERE id = ?", params)
    fresh = conn.execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone()
    return serialize_user(conn, fresh)


def apply_credit_change(
    conn: sqlite3.Connection,
    user_id: int,
    delta: int,
    reason: str,
    created_at: str,
    order_id: int | None = None,
) -> int:
    """在当前写事务内更新用户信用分并记录 credit_logs。"""
    row = conn.execute("SELECT credit_score FROM users WHERE id = ?", (user_id,)).fetchone()
    if row is None:
        raise AppError(404, "NOT_FOUND", "目标用户不存在")
    new_score = clamp_credit(int(row["credit_score"]) + int(delta))
    actual_delta = new_score - int(row["credit_score"])
    conn.execute("UPDATE users SET credit_score = ? WHERE id = ?", (new_score, user_id))
    conn.execute(
        """
        INSERT INTO credit_logs (user_id, order_id, delta, score_after, reason, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (user_id, order_id, actual_delta, new_score, reason, created_at),
    )
    return new_score
