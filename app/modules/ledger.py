"""资金分账、资金池余额、订单日志与信用联动公共辅助。"""

import json
import sqlite3

from app.modules.m1_auth_credit import apply_credit_change

ACTIVE_ORDER_STATUSES = ("PENDING", "ACCEPTED", "PICKED_UP", "DELIVERED", "DISPUTED")


def round_money(value: float) -> float:
    """统一保留两位小数的金额舍入。"""
    return round(float(value), 2)


def pool_balance(conn: sqlite3.Connection, account_scope: str) -> float:
    """按流水累计计算平台/保障金账户池余额。"""
    row = conn.execute(
        "SELECT COALESCE(SUM(amount), 0.0) AS total FROM fund_transactions WHERE account_scope = ?",
        (account_scope,),
    ).fetchone()
    return round_money(row["total"])


def escrow_balance(conn: sqlite3.Connection) -> float:
    """当前未完结订单占用中的托管总额。"""
    placeholders = ",".join("?" for _ in ACTIVE_ORDER_STATUSES)
    row = conn.execute(
        f"SELECT COALESCE(SUM(total_fee), 0.0) AS total FROM orders WHERE status IN ({placeholders})",
        ACTIVE_ORDER_STATUSES,
    ).fetchone()
    return round_money(row["total"])


def applied_platform_rate(conn: sqlite3.Connection, order_row, snapshot: dict) -> float:
    """按结算时（信用变更前）骑手信用档位选择快照中的抽成费率。"""
    runner_id = order_row["runner_id"]
    runner = (
        conn.execute("SELECT credit_score FROM users WHERE id = ?", (runner_id,)).fetchone()
        if runner_id is not None
        else None
    )
    credit_score = int(runner["credit_score"]) if runner is not None else 0
    if credit_score >= 90:
        return float(snapshot.get("high_credit_platform_rate", 0.02))
    return float(snapshot.get("platform_rate", 0.05))


def compute_settlement(
    conn: sqlite3.Connection,
    order_row,
    total_override: float | None = None,
) -> dict:
    """根据订单计价快照计算平台抽成、保障金与骑手净收益。

    `total_override` 用于部分赔付场景：只对剩余放款部分进行分账。
    """
    snapshot = json.loads(order_row["pricing_snapshot_json"] or "{}")
    total_fee = round_money(
        total_override if total_override is not None else snapshot.get("total_fee", order_row["total_fee"])
    )
    rate = applied_platform_rate(conn, order_row, snapshot)
    insurance_rate = float(snapshot.get("insurance_rate", 0.02))
    platform_fee = round_money(total_fee * rate)
    insurance_fee = round_money(total_fee * insurance_rate)
    runner_income = round_money(total_fee - platform_fee - insurance_fee)
    return {
        "total_fee": total_fee,
        "applied_platform_rate": rate,
        "platform_fee": platform_fee,
        "insurance_fee": insurance_fee,
        "runner_income": runner_income,
    }


def insert_fund_tx(
    conn: sqlite3.Connection,
    order_id: int | None,
    user_id: int | None,
    account_scope: str,
    tx_type: str,
    amount: float,
    balance_after: float,
    remark: str,
    created_at: str,
) -> None:
    """写入一条资金/保障金流水。"""
    conn.execute(
        """
        INSERT INTO fund_transactions (
            order_id, user_id, account_scope, tx_type, amount, balance_after, remark, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            order_id, user_id, account_scope, tx_type,
            round_money(amount), round_money(balance_after), remark, created_at,
        ),
    )


def insert_order_log(
    conn: sqlite3.Connection,
    order_id: int,
    operator_id: int,
    action: str,
    from_status: str,
    to_status: str,
    remark: str,
    created_at: str,
) -> None:
    """写入一条订单状态流转审计日志。"""
    conn.execute(
        """
        INSERT INTO order_logs (order_id, operator_id, action, from_status, to_status, remark, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (order_id, operator_id, action, from_status, to_status, remark, created_at),
    )


def change_credit(
    conn: sqlite3.Connection,
    user_id: int,
    delta: int,
    reason: str,
    created_at: str,
    order_id: int | None = None,
) -> int:
    """在当前写事务内变更信用分并写 credit_logs，返回变更后分数。"""
    return apply_credit_change(conn, user_id, delta, reason, created_at, order_id)
