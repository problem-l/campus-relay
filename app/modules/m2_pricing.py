"""M2：校园点位、透明阶梯计价、下单托管与取消退款。

对外函数（HTTP 层按此导入）：
- `get_locations(conn)` / `get_pricing_rules(conn)`：公开只读查询；
- `update_pricing_rules(conn, user, payload)`：管理员部分更新计价规则；
- `quote_price(conn, payload)`：只读计价试算，返回固定结构的 Quote；
- `create_order(conn, user, payload)`：单事务完成重算价格、余额/低信用校验、
  托管冻结、订单与流水落库，返回 OrderDetail；
- `cancel_order(conn, user, order_id)`：发单人取消 PENDING 订单并全额退款；
- `list_my_orders(conn, user)`：当前用户作为发单人的订单列表（OrderSummary）。

所有字段、快照结构、错误码与错误优先级严格对齐 design/01、03、05。
"""

from datetime import datetime, timedelta
from decimal import Decimal
import json
import math
import secrets
import sqlite3

from app.auth import count_active_orders, mask_pickup_code, require_admin
from app.config import (
    PACKAGE_SIZES,
    format_dt,
    now_dt,
    now_str,
    parse_dt,
)
from app.db import immediate_tx
from app.errors import AppError
from app.modules.ledger import escrow_balance, insert_fund_tx, insert_order_log
from app.modules.orders_common import (
    ORDER_SELECT,
    order_detail_by_id,
    order_summary_dict,
)

PACKAGE_SIZE_TEXT = "/".join(PACKAGE_SIZES)
MAX_PICKUP_CODE_LENGTH = 64
DEFAULT_DEADLINE_MINUTES = 60
MIN_DEADLINE_MINUTES = 5
MAX_DEADLINE_MINUTES = 1440

_BREAKDOWN_LABELS = (
    ("base_fee", "起步价"),
    ("cross_zone_fee", "跨区距离费"),
    ("size_fee", "规格阶梯费"),
    ("peak_fee", "高峰/天气溢价"),
    ("urgent_tip", "加急赏金"),
)


# ---------------------------------------------------------------------------
# 通用入参校验
# ---------------------------------------------------------------------------

def _ensure_payload(payload) -> dict:
    """确保请求体为 JSON 对象；None 视为空对象。"""
    if payload is None:
        return {}
    if not isinstance(payload, dict):
        raise AppError(400, "INVALID_PARAMS", "请求体必须为 JSON 对象")
    return payload


def _is_finite_number(value) -> bool:
    """判断是否为非布尔、有限数值。"""
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def _coerce_int(value, field: str) -> int:
    """将整数或可无损转换为整数的值转为 int，否则抛 400。"""
    if isinstance(value, bool) or value is None:
        raise AppError(400, "INVALID_PARAMS", f"{field} 必须为整数")
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if value.is_integer():
            return int(value)
        raise AppError(400, "INVALID_PARAMS", f"{field} 必须为整数")
    if isinstance(value, str):
        text = value.strip()
        if text and (text.isdigit() or (text[0] in "+-" and text[1:].isdigit())):
            return int(text)
    raise AppError(400, "INVALID_PARAMS", f"{field} 必须为整数")


def _require_id(payload: dict, field: str) -> int:
    """读取必填整数点位 ID。"""
    if field not in payload or payload[field] is None or payload[field] == "":
        raise AppError(400, "INVALID_PARAMS", f"缺少必填字段 {field}")
    return _coerce_int(payload[field], field)


def _parse_package_size(value) -> str:
    """校验包裹规格属于 SMALL/MEDIUM/LARGE/HEAVY。"""
    if not isinstance(value, str) or not value.strip():
        raise AppError(
            400,
            "INVALID_PARAMS",
            f"package_size 必填，且必须为 {PACKAGE_SIZE_TEXT} 之一",
        )
    size = value.strip().upper()
    if size not in PACKAGE_SIZES:
        raise AppError(
            400, "INVALID_PARAMS", f"package_size 必须为 {PACKAGE_SIZE_TEXT} 之一"
        )
    return size


def _parse_is_peak(value) -> bool:
    """解析高峰时段标记，兼容布尔与 0/1。"""
    if value is None:
        return False
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    if isinstance(value, float) and value in (0.0, 1.0):
        return bool(int(value))
    if isinstance(value, str) and value.strip().lower() in ("true", "false", "1", "0"):
        return value.strip().lower() in ("true", "1")
    raise AppError(400, "INVALID_PARAMS", "is_peak 必须为布尔值")


def _parse_urgent_tip(value) -> float:
    """校验加急赏金：>= 0 且最多两位小数。"""
    if value is None:
        return 0.0
    if not _is_finite_number(value):
        raise AppError(
            400, "INVALID_PARAMS", "urgent_tip 必须为不小于 0 的数字，且最多两位小数"
        )
    try:
        decimals_ok = Decimal(str(value)).as_tuple().exponent >= -2
    except (ArithmeticError, ValueError):
        decimals_ok = False
    if not decimals_ok:
        raise AppError(400, "INVALID_PARAMS", "urgent_tip 最多保留两位小数")
    tip = round(float(value), 2)
    if tip < 0:
        raise AppError(400, "INVALID_PARAMS", "urgent_tip 不能为负数")
    return 0.0 if tip == 0 else tip


def _parse_pickup_code(value) -> str:
    """校验取件码：去空白后 1～64 个字符。"""
    if not isinstance(value, str):
        raise AppError(400, "INVALID_PARAMS", "pickup_code 必须为字符串")
    code = value.strip()
    if not code or len(code) > MAX_PICKUP_CODE_LENGTH:
        raise AppError(
            400,
            "INVALID_PARAMS",
            f"pickup_code 不能为空，且长度不能超过 {MAX_PICKUP_CODE_LENGTH} 个字符",
        )
    return code


def _parse_note(value) -> str:
    """备注可选，缺省为空字符串。"""
    if value is None:
        return ""
    if not isinstance(value, str):
        raise AppError(400, "INVALID_PARAMS", "note 必须为字符串")
    return value.strip()


def _parse_deadline_at(payload: dict) -> datetime | None:
    """解析可选的 deadline_at（格式 YYYY-MM-DD HH:MM:SS）。"""
    raw = payload.get("deadline_at")
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return None
    if not isinstance(raw, str):
        raise AppError(
            400, "INVALID_PARAMS", "deadline_at 必须为 YYYY-MM-DD HH:MM:SS 格式的时间字符串"
        )
    try:
        return parse_dt(raw.strip())
    except ValueError:
        raise AppError(
            400, "INVALID_PARAMS", "deadline_at 格式必须为 YYYY-MM-DD HH:MM:SS"
        )


def _parse_deadline_minutes(payload: dict) -> int:
    """解析 deadline_minutes，范围 5～1440，缺省 60。"""
    raw = payload.get("deadline_minutes")
    if raw is None:
        return DEFAULT_DEADLINE_MINUTES
    minutes = _coerce_int(raw, "deadline_minutes")
    if minutes < MIN_DEADLINE_MINUTES or minutes > MAX_DEADLINE_MINUTES:
        raise AppError(
            400,
            "INVALID_PARAMS",
            f"deadline_minutes 必须为 {MIN_DEADLINE_MINUTES}～{MAX_DEADLINE_MINUTES} 之间的整数",
        )
    return minutes


# ---------------------------------------------------------------------------
# 计价规则读取与序列化
# ---------------------------------------------------------------------------

def _load_size_fees(raw_json) -> dict:
    """解析 size_fees_json，并固定按 SMALL/MEDIUM/LARGE/HEAVY 返回完整 dict。"""
    try:
        data = json.loads(raw_json or "{}")
    except (TypeError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    fees: dict[str, float] = {}
    for size in PACKAGE_SIZES:
        raw_value = data.get(size, 0.0)
        try:
            fees[size] = round(float(raw_value), 2)
        except (TypeError, ValueError):
            fees[size] = 0.0
    return fees


def _fetch_rules_row(conn: sqlite3.Connection) -> sqlite3.Row:
    """读取单例计价规则行，不存在抛 404。"""
    row = conn.execute("SELECT * FROM pricing_rules WHERE id = 1").fetchone()
    if row is None:
        raise AppError(404, "NOT_FOUND", "计价规则尚未初始化")
    return row


def _serialize_rules(row: sqlite3.Row) -> dict:
    """按 05 2.3 的 PricingRules 结构序列化。"""
    return {
        "id": row["id"],
        "base_fee": round(float(row["base_fee"]), 2),
        "cross_zone_fee": round(float(row["cross_zone_fee"]), 2),
        "size_fees": _load_size_fees(row["size_fees_json"]),
        "peak_fee": round(float(row["peak_fee"]), 2),
        "platform_rate": float(row["platform_rate"]),
        "high_credit_platform_rate": float(row["high_credit_platform_rate"]),
        "insurance_rate": float(row["insurance_rate"]),
        "updated_at": row["updated_at"],
    }


def _parse_rule_amount(value, field: str) -> float:
    """校验计价规则金额字段：数字且 >= 0，落库保留两位小数。"""
    if not _is_finite_number(value):
        raise AppError(400, "INVALID_PARAMS", f"{field} 必须为数字")
    amount = round(float(value), 2)
    if float(value) < 0:
        raise AppError(400, "INVALID_PARAMS", f"{field} 不能为负数")
    return 0.0 if amount == 0 else amount


def _parse_rule_rate(value, field: str) -> float:
    """校验抽成/保障金费率：数字且位于 [0, 1]。"""
    if not _is_finite_number(value):
        raise AppError(400, "INVALID_PARAMS", f"{field} 必须为数字")
    rate = float(value)
    if rate < 0 or rate > 1:
        raise AppError(400, "INVALID_PARAMS", f"{field} 必须在 0～1 之间")
    return rate


# ---------------------------------------------------------------------------
# 公开查询与计价试算
# ---------------------------------------------------------------------------

def get_locations(conn: sqlite3.Connection) -> list[dict]:
    """返回全部校园点位（按 id ASC）。"""
    rows = conn.execute(
        """
        SELECT id, name, category, zone, x_coord, y_coord
        FROM campus_locations
        ORDER BY id ASC
        """
    ).fetchall()
    return [
        {
            "id": row["id"],
            "name": row["name"],
            "category": row["category"],
            "zone": row["zone"],
            "x_coord": float(row["x_coord"]),
            "y_coord": float(row["y_coord"]),
        }
        for row in rows
    ]


def get_pricing_rules(conn: sqlite3.Connection) -> dict:
    """返回当前计价与抽成规则（size_fees 解析为 dict）。"""
    return _serialize_rules(_fetch_rules_row(conn))


def update_pricing_rules(conn: sqlite3.Connection, user, payload) -> dict:
    """管理员部分更新计价规则；size_fees 支持部分键合并，仅影响之后的新订单。"""
    require_admin(user)
    payload = _ensure_payload(payload)

    updates: dict[str, object] = {}
    for field in ("base_fee", "cross_zone_fee", "peak_fee"):
        if field in payload:
            updates[field] = _parse_rule_amount(payload[field], field)
    for field in ("platform_rate", "high_credit_platform_rate", "insurance_rate"):
        if field in payload:
            updates[field] = _parse_rule_rate(payload[field], field)

    size_updates: dict[str, float] | None = None
    if "size_fees" in payload:
        raw_sizes = payload["size_fees"]
        if not isinstance(raw_sizes, dict):
            raise AppError(400, "INVALID_PARAMS", "size_fees 必须为对象")
        size_updates = {}
        for raw_key, raw_value in raw_sizes.items():
            key = raw_key.strip().upper() if isinstance(raw_key, str) else ""
            if key not in PACKAGE_SIZES:
                raise AppError(
                    400,
                    "INVALID_PARAMS",
                    f"size_fees 仅支持 {PACKAGE_SIZE_TEXT} 这些规格键",
                )
            size_updates[key] = _parse_rule_amount(raw_value, f"size_fees.{key}")

    with immediate_tx(conn):
        row = conn.execute(
            "SELECT size_fees_json FROM pricing_rules WHERE id = 1"
        ).fetchone()
        if row is None:
            raise AppError(404, "NOT_FOUND", "计价规则尚未初始化")
        if size_updates is not None:
            merged_fees = _load_size_fees(row["size_fees_json"])
            merged_fees.update(size_updates)
            updates["size_fees_json"] = json.dumps(merged_fees, ensure_ascii=False)

        columns: list[str] = []
        params: list[object] = []
        for column, value in updates.items():
            columns.append(f"{column} = ?")
            params.append(value)
        columns.append("updated_at = ?")
        params.append(now_str())
        conn.execute(
            f"UPDATE pricing_rules SET {', '.join(columns)} WHERE id = 1",
            params,
        )
    return get_pricing_rules(conn)


def _build_quote(
    conn: sqlite3.Connection,
    pickup_loc_id: int,
    drop_loc_id: int,
    package_size: str,
    is_peak: bool,
    urgent_tip: float,
) -> dict:
    """读取点位与规则并计算 Quote（只读，不写库）。"""
    pickup_loc = conn.execute(
        "SELECT * FROM campus_locations WHERE id = ?", (pickup_loc_id,)
    ).fetchone()
    if pickup_loc is None:
        raise AppError(404, "NOT_FOUND", f"取件点位不存在（ID={pickup_loc_id}）")
    drop_loc = conn.execute(
        "SELECT * FROM campus_locations WHERE id = ?", (drop_loc_id,)
    ).fetchone()
    if drop_loc is None:
        raise AppError(404, "NOT_FOUND", f"送达点位不存在（ID={drop_loc_id}）")
    if int(pickup_loc_id) == int(drop_loc_id):
        raise AppError(400, "INVALID_PARAMS", "取件点位与送达点位不能相同")

    rules = _serialize_rules(_fetch_rules_row(conn))
    base_fee = rules["base_fee"]
    cross_zone_fee = (
        rules["cross_zone_fee"] if pickup_loc["zone"] != drop_loc["zone"] else 0.0
    )
    size_fee = rules["size_fees"].get(package_size, 0.0)
    peak_fee = rules["peak_fee"] if is_peak else 0.0
    tip = round(float(urgent_tip), 2)
    total_fee = round(base_fee + cross_zone_fee + size_fee + peak_fee + tip, 2)

    pricing_snapshot = {
        "base_fee": base_fee,
        "cross_zone_fee": cross_zone_fee,
        "size_fee": size_fee,
        "peak_fee": peak_fee,
        "urgent_tip": tip,
        "total_fee": total_fee,
        "platform_rate": rules["platform_rate"],
        "high_credit_platform_rate": rules["high_credit_platform_rate"],
        "insurance_rate": rules["insurance_rate"],
    }
    amounts = {
        "base_fee": base_fee,
        "cross_zone_fee": cross_zone_fee,
        "size_fee": size_fee,
        "peak_fee": peak_fee,
        "urgent_tip": tip,
    }
    return {
        "pickup_loc_id": pickup_loc_id,
        "drop_loc_id": drop_loc_id,
        "package_size": package_size,
        "is_peak": bool(is_peak),
        "urgent_tip": tip,
        "pickup_zone": pickup_loc["zone"],
        "drop_zone": drop_loc["zone"],
        "base_fee": base_fee,
        "cross_zone_fee": cross_zone_fee,
        "size_fee": size_fee,
        "peak_fee": peak_fee,
        "total_fee": total_fee,
        "breakdown": [
            {"key": key, "label": label, "amount": amounts[key]}
            for key, label in _BREAKDOWN_LABELS
        ],
        "pricing_snapshot": pricing_snapshot,
    }


def quote_price(conn: sqlite3.Connection, payload) -> dict:
    """计价试算：校验点位/规格/赏金后按当前规则返回 Quote，不写库。"""
    payload = _ensure_payload(payload)
    pickup_loc_id = _require_id(payload, "pickup_loc_id")
    drop_loc_id = _require_id(payload, "drop_loc_id")
    package_size = _parse_package_size(payload.get("package_size"))
    is_peak = _parse_is_peak(payload.get("is_peak"))
    urgent_tip = _parse_urgent_tip(payload.get("urgent_tip"))
    return _build_quote(
        conn, pickup_loc_id, drop_loc_id, package_size, is_peak, urgent_tip
    )


# ---------------------------------------------------------------------------
# 下单与取消
# ---------------------------------------------------------------------------

def _next_order_no(conn: sqlite3.Connection, current: datetime) -> str:
    """生成 CR + YYYYMMDD + 4 位当日递增序号（须在 BEGIN IMMEDIATE 内调用）。"""
    prefix = f"CR{current.strftime('%Y%m%d')}"
    rows = conn.execute(
        "SELECT order_no FROM orders WHERE order_no LIKE ?", (f"{prefix}%",)
    ).fetchall()
    max_seq = 0
    for row in rows:
        suffix = str(row["order_no"])[len(prefix):]
        if suffix.isdigit():
            max_seq = max(max_seq, int(suffix))
    return f"{prefix}{max_seq + 1:04d}"


def _generate_verify_code() -> str:
    """用 secrets 生成 1000～9999 四位数字核验码。"""
    return str(secrets.randbelow(9000) + 1000)


def create_order(conn: sqlite3.Connection, user, payload) -> dict:
    """创建订单并在同一写事务内冻结托管、生成单号/核验码与流水。"""
    if user["role"] == "admin":
        raise AppError(403, "FORBIDDEN", "平台管理员账号不可发布跑腿订单")
    payload = _ensure_payload(payload)

    pickup_loc_id = _require_id(payload, "pickup_loc_id")
    drop_loc_id = _require_id(payload, "drop_loc_id")
    package_size = _parse_package_size(payload.get("package_size"))
    pickup_code = _parse_pickup_code(payload.get("pickup_code"))
    note = _parse_note(payload.get("note"))
    is_peak = _parse_is_peak(payload.get("is_peak"))
    urgent_tip = _parse_urgent_tip(payload.get("urgent_tip"))

    deadline_at_dt = _parse_deadline_at(payload)
    deadline_minutes = (
        None if deadline_at_dt is not None else _parse_deadline_minutes(payload)
    )

    with immediate_tx(conn):
        current_dt = now_dt()
        now_s = format_dt(current_dt)
        if deadline_at_dt is not None:
            if deadline_at_dt <= current_dt:
                raise AppError(400, "INVALID_PARAMS", "deadline_at 必须晚于当前时间")
            deadline_at = format_dt(deadline_at_dt)
        else:
            deadline_at = format_dt(
                current_dt + timedelta(minutes=int(deadline_minutes or DEFAULT_DEADLINE_MINUTES))
            )

        # 1. 以数据库当前规则重算价格，不信任客户端金额。
        quote = _build_quote(
            conn, pickup_loc_id, drop_loc_id, package_size, is_peak, urgent_tip
        )
        total_fee = quote["total_fee"]
        snapshot = quote["pricing_snapshot"]

        # 2. 读取事务内最新的发单人余额与信用分。
        creator = conn.execute(
            "SELECT * FROM users WHERE id = ?", (user["id"],)
        ).fetchone()
        if creator is None:
            raise AppError(401, "UNAUTHORIZED", "用户不存在或会话已失效")

        balance = round(float(creator["balance"]), 2)
        if balance + 1e-9 < total_fee:
            raise AppError(
                400,
                "INSUFFICIENT_BALANCE",
                f"账户余额不足：需冻结 ¥{total_fee:.2f}，当前可用余额 ¥{balance:.2f}",
            )

        if int(creator["credit_score"]) < 60:
            _, active_creator_orders = count_active_orders(conn, creator["id"])
            if active_creator_orders >= 1:
                raise AppError(
                    409,
                    "RUNNER_ORDER_LIMIT",
                    "信用分低于 60 的发单用户同时仅可保留 1 笔未完结订单，请先完成或取消现有订单后再发单",
                )

        # 3. 生成业务单号与核验码，扣减发单人余额。
        order_no = _next_order_no(conn, current_dt)
        verify_code = _generate_verify_code()
        pickup_code_masked = mask_pickup_code(pickup_code)
        new_balance = round(balance - total_fee, 2)
        conn.execute(
            "UPDATE users SET balance = ? WHERE id = ?",
            (new_balance, creator["id"]),
        )

        # 4. 订单、流转日志与托管冻结流水同一事务落库。
        cur = conn.execute(
            """
            INSERT INTO orders (
                order_no, creator_id, runner_id, pickup_loc_id, drop_loc_id,
                package_size, is_peak, urgent_tip, pickup_code, pickup_code_masked,
                verify_code, note, total_fee, platform_fee, insurance_fee, runner_income,
                pricing_snapshot_json, status, version, delay_count, pickup_proof,
                deadline_at, created_at
            ) VALUES (
                ?, ?, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                0.0, 0.0, 0.0, ?, 'PENDING', 1, 0, '', ?, ?
            )
            """,
            (
                order_no,
                creator["id"],
                pickup_loc_id,
                drop_loc_id,
                package_size,
                1 if is_peak else 0,
                urgent_tip,
                pickup_code,
                pickup_code_masked,
                verify_code,
                note,
                total_fee,
                json.dumps(snapshot, ensure_ascii=False),
                deadline_at,
                now_s,
            ),
        )
        order_id = cur.lastrowid
        insert_order_log(
            conn,
            order_id,
            creator["id"],
            "create",
            "",
            "PENDING",
            "发单并冻结托管费用",
            now_s,
        )
        insert_fund_tx(
            conn,
            order_id,
            creator["id"],
            "escrow",
            "ESCROW_FREEZE",
            total_fee,
            escrow_balance(conn),
            f"订单托管冻结 ¥{total_fee:.2f}",
            now_s,
        )

    return order_detail_by_id(conn, order_id, creator)


def _coerce_order_id(order_id) -> int:
    """路径参数订单 ID 解析；非法值按订单不存在处理。"""
    if isinstance(order_id, bool) or order_id is None:
        raise AppError(404, "NOT_FOUND", "订单不存在")
    try:
        return int(order_id)
    except (TypeError, ValueError):
        raise AppError(404, "NOT_FOUND", "订单不存在")


def cancel_order(conn: sqlite3.Connection, user, order_id) -> dict:
    """发单人取消 PENDING 订单：退全额托管、销毁明文取件码并写流水/日志。"""
    if user["role"] == "admin":
        raise AppError(403, "FORBIDDEN", "平台管理员账号不可取消跑腿订单")
    oid = _coerce_order_id(order_id)

    with immediate_tx(conn):
        order_row = conn.execute(
            "SELECT * FROM orders WHERE id = ?", (oid,)
        ).fetchone()
        if order_row is None:
            raise AppError(404, "NOT_FOUND", "订单不存在")
        if int(order_row["creator_id"]) != int(user["id"]):
            raise AppError(403, "FORBIDDEN", "仅订单发单人可取消该订单")
        if order_row["status"] != "PENDING":
            raise AppError(
                409, "INVALID_STATE_TRANSITION", "仅待接单（PENDING）状态的订单可取消"
            )

        now_s = now_str()
        total_fee = round(float(order_row["total_fee"]), 2)
        cur = conn.execute(
            """
            UPDATE orders
            SET status = 'CANCELLED', completed_at = ?, pickup_code = '',
                version = version + 1
            WHERE id = ? AND status = 'PENDING'
            """,
            (now_s, oid),
        )
        if cur.rowcount != 1:
            raise AppError(
                409, "INVALID_STATE_TRANSITION", "仅待接单（PENDING）状态的订单可取消"
            )

        creator = conn.execute(
            "SELECT balance FROM users WHERE id = ?", (order_row["creator_id"],)
        ).fetchone()
        if creator is None:
            raise AppError(404, "NOT_FOUND", "订单发单人不存在")
        balance_after = round(float(creator["balance"]) + total_fee, 2)
        conn.execute(
            "UPDATE users SET balance = ? WHERE id = ?",
            (balance_after, order_row["creator_id"]),
        )
        insert_fund_tx(
            conn,
            oid,
            order_row["creator_id"],
            "user",
            "ESCROW_REFUND",
            total_fee,
            balance_after,
            "取消订单退还托管金额",
            now_s,
        )
        insert_order_log(
            conn,
            oid,
            user["id"],
            "cancel",
            "PENDING",
            "CANCELLED",
            "发单人取消未接单订单并全额退款",
            now_s,
        )

    return order_detail_by_id(conn, oid, user)


def list_my_orders(conn: sqlite3.Connection, user) -> list[dict]:
    """当前用户作为发单人的订单列表（OrderSummary，按创建时间/id 倒序）。"""
    rows = conn.execute(
        ORDER_SELECT
        + " WHERE o.creator_id = ? ORDER BY o.created_at DESC, o.id DESC",
        (user["id"],),
    ).fetchall()
    return [order_summary_dict(row) for row in rows]
