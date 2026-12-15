"""确定性演示数据剧本与一键重置（Reset）模块。

演示数据按时间顺序重放资金与信用事件，确保：
1. `credit_logs` 的 `score_after` 能连续滚动到演示账号当前信用分，且历史
   已完单的“按时/超时”与“好评 +1”均留痕；
2. `fund_transactions` 的 `balance_after` 与预置账号当前余额、平台/保障金
   池余额可以互相核对（严格平账）；
3. 重置后 `run_top` 在顺路大厅看到的 4 笔待抢单评分严格为
   `100 / 60 / 30 / 10`（冻结规格见 design/02_database_schema.md）。
"""

import json
from pathlib import Path
import sqlite3

from app.auth import SessionStore, hash_password, mask_pickup_code
from app.config import DEMO_PASSWORD, add_minutes_str, format_dt, now_dt
from app.db import immediate_tx, init_schema, open_db

DEMO_LOCATIONS = [
    ("东区菜鸟驿站", "station", "EAST", 78.0, 30.0),
    ("西区快递服务中心", "station", "WEST", 22.0, 32.0),
    ("南苑顺丰站点", "station", "SOUTH", 52.0, 82.0),
    ("北区京东快递亭", "station", "NORTH", 48.0, 16.0),
    ("梅园 3 栋", "dorm", "EAST", 85.0, 48.0),
    ("松园 1 栋", "dorm", "EAST", 74.0, 58.0),
    ("兰园 5 栋", "dorm", "WEST", 18.0, 52.0),
    ("竹园 2 栋", "dorm", "SOUTH", 44.0, 72.0),
    ("第一教学楼", "teaching", "NORTH", 56.0, 28.0),
    ("计算机实验中心", "teaching", "WEST", 32.0, 42.0),
]

DEFAULT_SIZE_FEES = {"SMALL": 0.0, "MEDIUM": 1.0, "LARGE": 2.5, "HEAVY": 4.0}

PLATFORM_INITIAL_FEE = 0.0
INSURANCE_INITIAL_POOL = 20.0
INITIAL_CREDIT = 85


def _build_snapshot(
    pickup_zone: str,
    drop_zone: str,
    package_size: str,
    is_peak: int,
    urgent_tip: float,
) -> dict:
    """按默认规则生成与线上计价一致的快照结构。"""
    base_fee = 2.0
    cross_zone_fee = 1.0 if pickup_zone != drop_zone else 0.0
    size_fee = DEFAULT_SIZE_FEES[package_size]
    peak_fee = 1.0 if is_peak else 0.0
    total_fee = round(base_fee + cross_zone_fee + size_fee + peak_fee + urgent_tip, 2)
    return {
        "base_fee": base_fee,
        "cross_zone_fee": cross_zone_fee,
        "size_fee": size_fee,
        "peak_fee": peak_fee,
        "urgent_tip": round(urgent_tip, 2),
        "total_fee": total_fee,
        "platform_rate": 0.05,
        "high_credit_platform_rate": 0.02,
        "insurance_rate": 0.02,
    }


def reset_demo_database(
    db_path: Path | str | None = None,
    session_store: SessionStore | None = None,
) -> None:
    """清空 10 张表并重建确定性演示剧本数据集。"""
    if session_store is not None:
        session_store.clear()

    init_schema(db_path)
    conn = open_db(db_path)
    try:
        base_dt = now_dt()
        now_s = format_dt(base_dt)

        with immediate_tx(conn):
            for table in (
                "credit_logs",
                "reviews",
                "disputes",
                "fund_transactions",
                "order_logs",
                "orders",
                "runner_applications",
                "pricing_rules",
                "users",
                "campus_locations",
            ):
                conn.execute(f"DELETE FROM {table};")
            conn.execute("DELETE FROM sqlite_sequence;")

            # 1. 10 个校园点位
            loc_ids: dict[str, int] = {}
            loc_zones: dict[int, str] = {}
            for name, category, zone, x, y in DEMO_LOCATIONS:
                cur = conn.execute(
                    """
                    INSERT INTO campus_locations (name, category, zone, x_coord, y_coord)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (name, category, zone, x, y),
                )
                loc_ids[name] = cur.lastrowid
                loc_zones[cur.lastrowid] = zone

            # 2. 默认计价与风控规则
            conn.execute(
                """
                INSERT INTO pricing_rules (
                    id, base_fee, cross_zone_fee, size_fees_json, peak_fee,
                    platform_rate, high_credit_platform_rate, insurance_rate, updated_at
                ) VALUES (1, 2.0, 1.0, ?, 1.0, 0.05, 0.02, 0.02, ?)
                """,
                (json.dumps(DEFAULT_SIZE_FEES), now_s),
            )

            # 3. 8 个预置演示虚拟账号（当前余额与当前信用分为冻结文档口径）
            demo_users_spec = [
                ("admin01", "平台管理员", "admin", "NONE", 100, 0.0, None, None),
                ("stu_zhang", "张同学", "user", "NONE", 88, 120.0, None, None),
                ("stu_li", "李同学", "user", "PENDING", 85, 95.0, None, None),
                ("stu_low", "周同学", "user", "NONE", 55, 60.0, None, None),
                ("run_top", "陈学长", "user", "APPROVED", 95, 150.0, loc_ids["东区菜鸟驿站"], loc_ids["梅园 3 栋"]),
                ("run_norm", "王同学", "user", "APPROVED", 85, 110.0, loc_ids["西区快递服务中心"], loc_ids["兰园 5 栋"]),
                ("run_watch", "赵同学", "user", "APPROVED", 72, 80.0, loc_ids["南苑顺丰站点"], loc_ids["竹园 2 栋"]),
                ("run_frozen", "孙同学", "user", "APPROVED", 52, 50.0, loc_ids["北区京东快递亭"], loc_ids["第一教学楼"]),
            ]
            uid: dict[str, int] = {}
            final_credits: dict[str, int] = {}
            final_balances: dict[str, float] = {}
            for stu_no, name, role, r_status, credit, balance, pref_p, pref_d in demo_users_spec:
                # 每个演示账号使用独立随机盐，避免共用同一口令哈希。
                pw_hash = hash_password(DEMO_PASSWORD)
                cur = conn.execute(
                    """
                    INSERT INTO users (
                        student_no, name, password_hash, role, runner_status,
                        credit_score, balance, preferred_pickup_id, preferred_drop_id,
                        is_demo, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
                    """,
                    (
                        stu_no, name, pw_hash, role, r_status, credit, balance,
                        pref_p, pref_d, add_minutes_str(now_s, -1440),
                    ),
                )
                uid[stu_no] = cur.lastrowid
                final_credits[stu_no] = credit
                final_balances[stu_no] = balance

            # 4. 骑手资质审核工单（含 stu_li 待审 + 4 名骑手已通过档案）
            for stu_no, real_name, id_masked, note in [
                ("run_top", "陈致远", "3201********0811", "每日固定往返东区菜鸟驿站与梅园宿舍区"),
                ("run_norm", "王晓峰", "3201********0923", "常驻西区快递服务中心与兰园片区"),
                ("run_watch", "赵志强", "3201********0755", "南苑与竹园片区课余代取"),
                ("run_frozen", "孙子轩", "3201********0632", "北区教学楼顺路配送"),
            ]:
                conn.execute(
                    """
                    INSERT INTO runner_applications (
                        user_id, real_name, id_card_masked, apply_note, status,
                        reject_reason, reviewed_by, created_at, reviewed_at
                    ) VALUES (?, ?, ?, ?, 'APPROVED', '', ?, ?, ?)
                    """,
                    (
                        uid[stu_no], real_name, id_masked, note,
                        uid["admin01"], add_minutes_str(now_s, -1400), add_minutes_str(now_s, -1380),
                    ),
                )

            conn.execute(
                """
                INSERT INTO runner_applications (
                    user_id, real_name, id_card_masked, apply_note, status,
                    reject_reason, reviewed_by, created_at, reviewed_at
                ) VALUES (?, '李明哲', '3201********1024', '每日中午12点往返南苑驿站与竹园宿舍区，顺路可代取中小件', 'PENDING', '', NULL, ?, NULL)
                """,
                (uid["stu_li"], add_minutes_str(now_s, -120)),
            )

            date_tag = base_dt.strftime("%Y%m%d")
            order_specs: list[dict] = []

            def add_order_spec(
                creator_key: str,
                runner_key: str | None,
                pickup_name: str,
                drop_name: str,
                size: str,
                is_peak: int,
                urgent_tip: float,
                pickup_code: str,
                verify_code: str,
                note: str,
                status: str,
                created_offset: int,
                deadline_offset: int,
                accepted_offset: int | None = None,
                picked_offset: int | None = None,
                delivered_offset: int | None = None,
                closed_offset: int | None = None,
                pickup_proof: str = "",
                high_credit: bool = False,
                dispute: dict | None = None,
            ) -> None:
                order_specs.append(
                    {
                        "creator": creator_key,
                        "runner": runner_key,
                        "pickup": pickup_name,
                        "drop": drop_name,
                        "size": size,
                        "is_peak": is_peak,
                        "urgent_tip": urgent_tip,
                        "pickup_code": pickup_code,
                        "verify_code": verify_code,
                        "note": note,
                        "status": status,
                        "created_offset": created_offset,
                        "deadline_offset": deadline_offset,
                        "accepted_offset": accepted_offset,
                        "picked_offset": picked_offset,
                        "delivered_offset": delivered_offset,
                        "closed_offset": closed_offset,
                        "pickup_proof": pickup_proof,
                        "high_credit": high_credit,
                        "dispute": dispute,
                    }
                )

            # --- 4 条 PENDING 待抢单（对 run_top 呈 100 / 60 / 30 / 10 分顺路梯度）---
            add_order_spec(
                "stu_zhang", None, "东区菜鸟驿站", "梅园 3 栋", "MEDIUM", 0, 1.0,
                "3-102-89", "2468", "纸箱中等大小，放宿管阿姨旁架子即可", "PENDING",
                -18, 50,
            )
            add_order_spec(
                "stu_li", None, "东区菜鸟驿站", "松园 1 栋", "SMALL", 1, 0.5,
                "1-405-12", "3579", "急用教材，请顺路优先带回", "PENDING",
                -15, 15,
            )
            add_order_spec(
                "stu_zhang", None, "西区快递服务中心", "松园 1 栋", "LARGE", 0, 1.0,
                "7-208-64", "1357", "大件日用品包裹", "PENDING",
                -12, 45,
            )
            add_order_spec(
                "stu_low", None, "南苑顺丰站点", "竹园 2 栋", "SMALL", 0, 0.0,
                "4-119-53", "8642", "普通小件文件袋", "PENDING",
                -8, 40,
            )

            # --- 1 条 ACCEPTED 进行中订单（run_norm 接单，演示水印弹窗）---
            add_order_spec(
                "stu_zhang", "run_norm", "西区快递服务中心", "兰园 5 栋", "MEDIUM", 0, 0.5,
                "5-204-77", "4829", "请确认包裹条码后取件", "ACCEPTED",
                -22, 40, accepted_offset=-10,
            )

            # --- 1 条 PICKED_UP 超时预警订单（deadline = now - 12min，保留 PICKED_UP 原状态）---
            add_order_spec(
                "stu_li", "run_watch", "南苑顺丰站点", "竹园 2 栋", "SMALL", 0, 0.0,
                "8-103-19", "7315", "实验器材配件，已出库配送中", "PICKED_UP",
                -55, -12, accepted_offset=-45, picked_offset=-30,
                pickup_proof="已拍照核对驿站出库码8-103-19",
            )

            # --- 1 条 DELIVERED 待核验订单（供立即输入 6194 完成正常签收演示）---
            # deadline_offset = +35：配合 run_top 已有的在途单，使大厅评分精确呈现
            # 100 / 60 / 30 / 10，同时 delivered_at(-5) <= deadline_at(+35) 保持准时。
            add_order_spec(
                "stu_zhang", "run_top", "东区菜鸟驿站", "梅园 3 栋", "SMALL", 0, 1.0,
                "2-308-41", "6194", "已放置梅园3栋1楼快递柜旁货架", "DELIVERED",
                -40, 35, accepted_offset=-32, picked_offset=-20, delivered_offset=-5,
                pickup_proof="凭证号PK-20261215-07",
            )

            # --- 1 条 DISPUTED 待仲裁订单（已有发单人举证与骑手回复）---
            add_order_spec(
                "stu_li", "run_watch", "北区京东快递亭", "第一教学楼", "MEDIUM", 0, 0.0,
                "6-501-33", "9042", "纸箱笔记本包裹", "DISPUTED",
                -90, -20, accepted_offset=-80, picked_offset=-65, delivered_offset=-25,
                pickup_proof="北区亭扫描出库单号JD9918",
                dispute={
                    "created_offset": -18,
                    "reason_type": "DAMAGED",
                    "evidence_text": "外包装明显浸水破损，内件笔记本边角受潮变形，要求赔付核查。",
                    "runner_reply": "取件时站点地面有积水，已尽量擦干并拍照留存，愿意配合平台核查与部分赔付。",
                },
            )

            # --- 8 条历史完结/取消订单（7 COMPLETED 中 6 准时、1 超时；1 CANCELLED）---
            # 参数顺序：creator, runner, pickup, drop, size, peak, tip, pickup_code,
            #           verify_code, status, created, deadline, accepted, picked,
            #           delivered, closed, high_credit
            historical_specs = [
                ("stu_zhang", "run_top", "东区菜鸟驿站", "梅园 3 栋", "SMALL", 0, 0.0, "1-101-11", "1111", "COMPLETED", -1260, -1200, -1250, -1240, -1215, -1210, True),
                ("stu_li", "run_top", "东区菜鸟驿站", "松园 1 栋", "MEDIUM", 1, 1.0, "1-202-22", "2222", "COMPLETED", -1080, -1010, -1070, -1055, -1025, -1020, True),
                ("stu_zhang", "run_norm", "西区快递服务中心", "兰园 5 栋", "SMALL", 0, 0.5, "2-303-33", "3333", "COMPLETED", -840, -780, -830, -815, -795, -790, False),
                ("stu_li", "run_norm", "西区快递服务中心", "计算机实验中心", "LARGE", 0, 1.0, "2-404-44", "4444", "COMPLETED", -660, -600, -650, -630, -610, -605, False),
                ("stu_zhang", "run_top", "东区菜鸟驿站", "梅园 3 栋", "MEDIUM", 0, 0.0, "3-505-55", "5555", "COMPLETED", -480, -420, -470, -455, -430, -425, True),
                ("stu_li", "run_watch", "南苑顺丰站点", "竹园 2 栋", "HEAVY", 1, 2.0, "4-606-66", "6666", "COMPLETED", -320, -270, -310, -295, -260, -255, False),
                ("stu_zhang", "run_top", "北区京东快递亭", "第一教学楼", "SMALL", 0, 0.0, "5-707-77", "7777", "COMPLETED", -180, -120, -170, -155, -135, -130, True),
                ("stu_low", None, "南苑顺丰站点", "竹园 2 栋", "SMALL", 0, 0.0, "6-808-88", "8888", "CANCELLED", -240, -180, None, None, None, -220, False),
            ]
            for (
                c_key, r_key, p_name, d_name, sz, pk, tip, p_code, v_code, st,
                c_off, dl_off, a_off, pk_off, dv_off, cmp_off, hi_cr
            ) in historical_specs:
                add_order_spec(
                    c_key, r_key, p_name, d_name, sz, pk, tip, p_code, v_code,
                    "历史演示订单记录", st, c_off, dl_off,
                    accepted_offset=a_off, picked_offset=pk_off,
                    delivered_offset=dv_off, closed_offset=cmp_off,
                    pickup_proof="历史取件凭证已归档" if r_key else "",
                    high_credit=hi_cr,
                )

            # 自检：恰好 16 条订单，含 4 PENDING，且历史段为 7 COMPLETED + 1 CANCELLED
            assert len(order_specs) == 16

            seq = 1
            cash_events: list[dict] = []
            credit_events: list[dict] = []
            reviews_to_insert: list[dict] = []
            first_event_seq = 0

            def next_event_seq() -> int:
                nonlocal first_event_seq
                first_event_seq += 1
                return first_event_seq

            for spec in order_specs:
                p_id = loc_ids[spec["pickup"]]
                d_id = loc_ids[spec["drop"]]
                snap = _build_snapshot(
                    loc_zones[p_id], loc_zones[d_id],
                    spec["size"], spec["is_peak"], spec["urgent_tip"],
                )
                total_fee = snap["total_fee"]

                platform_fee = 0.0
                insurance_fee = 0.0
                runner_income = 0.0
                if spec["status"] == "COMPLETED":
                    rate = snap["high_credit_platform_rate"] if spec["high_credit"] else snap["platform_rate"]
                    insurance_fee = round(total_fee * snap["insurance_rate"], 2)
                    platform_fee = round(total_fee * rate, 2)
                    runner_income = round(total_fee - platform_fee - insurance_fee, 2)

                created_at = add_minutes_str(now_s, spec["created_offset"])
                deadline_at = add_minutes_str(now_s, spec["deadline_offset"])
                accepted_at = add_minutes_str(now_s, spec["accepted_offset"]) if spec["accepted_offset"] is not None else None
                picked_up_at = add_minutes_str(now_s, spec["picked_offset"]) if spec["picked_offset"] is not None else None
                delivered_at = add_minutes_str(now_s, spec["delivered_offset"]) if spec["delivered_offset"] is not None else None
                terminal = spec["status"] in ("COMPLETED", "CANCELLED", "RESOLVED_REFUND", "RESOLVED_RELEASE")
                completed_at = None
                if terminal and spec["closed_offset"] is not None:
                    completed_at = add_minutes_str(now_s, spec["closed_offset"])

                stored_pickup = "" if terminal else spec["pickup_code"]
                masked_pickup = mask_pickup_code(spec["pickup_code"])

                # 版本号按实际合法流转次数累计：create=1，grab/pickup/deliver 各 +1，
                # 终态或进入 DISPUTED 再 +1。
                transition_count = 1
                if accepted_at:
                    transition_count += 1
                if picked_up_at:
                    transition_count += 1
                if delivered_at:
                    transition_count += 1
                if spec["status"] in ("COMPLETED", "CANCELLED", "DISPUTED", "RESOLVED_REFUND", "RESOLVED_RELEASE"):
                    transition_count += 1

                cur = conn.execute(
                    """
                    INSERT INTO orders (
                        order_no, creator_id, runner_id, pickup_loc_id, drop_loc_id,
                        package_size, is_peak, urgent_tip, pickup_code, pickup_code_masked,
                        verify_code, note, total_fee, platform_fee, insurance_fee, runner_income,
                        pricing_snapshot_json, status, version, delay_count, pickup_proof,
                        deadline_at, created_at, accepted_at, picked_up_at, delivered_at, completed_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        f"CR{date_tag}{seq:04d}",
                        uid[spec["creator"]],
                        uid[spec["runner"]] if spec["runner"] else None,
                        p_id,
                        d_id,
                        spec["size"],
                        spec["is_peak"],
                        spec["urgent_tip"],
                        stored_pickup,
                        masked_pickup,
                        spec["verify_code"],
                        spec["note"],
                        total_fee,
                        platform_fee,
                        insurance_fee,
                        runner_income,
                        json.dumps(snap, ensure_ascii=False),
                        spec["status"],
                        transition_count,
                        spec["pickup_proof"],
                        deadline_at,
                        created_at,
                        accepted_at,
                        picked_up_at,
                        delivered_at,
                        completed_at,
                    ),
                )
                oid = cur.lastrowid
                seq += 1

                # 订单状态流转日志
                conn.execute(
                    """
                    INSERT INTO order_logs (order_id, operator_id, action, from_status, to_status, remark, created_at)
                    VALUES (?, ?, 'create', '', 'PENDING', '发单并冻结托管费用', ?)
                    """,
                    (oid, uid[spec["creator"]], created_at),
                )
                if spec["runner"] and accepted_at:
                    conn.execute(
                        """
                        INSERT INTO order_logs (order_id, operator_id, action, from_status, to_status, remark, created_at)
                        VALUES (?, ?, 'grab', 'PENDING', 'ACCEPTED', '骑手顺路抢单成功', ?)
                        """,
                        (oid, uid[spec["runner"]], accepted_at),
                    )
                if spec["runner"] and picked_up_at:
                    conn.execute(
                        """
                        INSERT INTO order_logs (order_id, operator_id, action, from_status, to_status, remark, created_at)
                        VALUES (?, ?, 'pickup', 'ACCEPTED', 'PICKED_UP', ?, ?)
                        """,
                        (oid, uid[spec["runner"]], f"已取件：{spec['pickup_proof']}", picked_up_at),
                    )
                if spec["runner"] and delivered_at:
                    conn.execute(
                        """
                        INSERT INTO order_logs (order_id, operator_id, action, from_status, to_status, remark, created_at)
                        VALUES (?, ?, 'deliver', 'PICKED_UP', 'DELIVERED', '已送达指定楼栋待核验', ?)
                        """,
                        (oid, uid[spec["runner"]], delivered_at),
                    )
                if spec["status"] == "COMPLETED" and spec["runner"] and completed_at:
                    conn.execute(
                        """
                        INSERT INTO order_logs (order_id, operator_id, action, from_status, to_status, remark, created_at)
                        VALUES (?, ?, 'verify', 'DELIVERED', 'COMPLETED', '核验码通过，原子分账结算并销毁取件码', ?)
                        """,
                        (oid, uid[spec["creator"]], completed_at),
                    )
                elif spec["status"] == "CANCELLED" and completed_at:
                    conn.execute(
                        """
                        INSERT INTO order_logs (order_id, operator_id, action, from_status, to_status, remark, created_at)
                        VALUES (?, ?, 'cancel', 'PENDING', 'CANCELLED', '发单人取消未接单订单并全额退款', ?)
                        """,
                        (oid, uid[spec["creator"]], completed_at),
                    )
                elif spec["status"] == "DISPUTED" and spec["dispute"]:
                    dispute_at = add_minutes_str(now_s, spec["dispute"]["created_offset"])
                    conn.execute(
                        """
                        INSERT INTO order_logs (order_id, operator_id, action, from_status, to_status, remark, created_at)
                        VALUES (?, ?, 'open_dispute', 'DELIVERED', 'DISPUTED', '发单人发起破损纠纷冻结仲裁', ?)
                        """,
                        (oid, uid[spec["creator"]], dispute_at),
                    )
                    conn.execute(
                        """
                        INSERT INTO disputes (
                            order_id, claimant_id, reason_type, evidence_text, runner_reply,
                            decision, payout_amount, status, resolved_by, created_at, resolved_at
                        ) VALUES (?, ?, ?, ?, ?, '', 0.0, 'OPEN', NULL, ?, NULL)
                        """,
                        (
                            oid,
                            uid[spec["creator"]],
                            spec["dispute"]["reason_type"],
                            spec["dispute"]["evidence_text"],
                            spec["dispute"]["runner_reply"],
                            dispute_at,
                        ),
                    )

                # 资金事件（余额快照在全部事件按时间排序后统一回放生成）
                cash_events.append(
                    {
                        "kind": "freeze",
                        "created_at": created_at,
                        "priority": 1,
                        "order_id": oid,
                        "creator": spec["creator"],
                        "amount": total_fee,
                        "seq": next_event_seq(),
                    }
                )
                if spec["status"] == "COMPLETED" and completed_at and spec["runner"]:
                    cash_events.append(
                        {
                            "kind": "settle",
                            "created_at": completed_at,
                            "priority": 2,
                            "order_id": oid,
                            "runner": spec["runner"],
                            "total_fee": total_fee,
                            "platform_fee": platform_fee,
                            "insurance_fee": insurance_fee,
                            "runner_income": runner_income,
                            "seq": next_event_seq(),
                        }
                    )
                elif spec["status"] == "CANCELLED" and completed_at:
                    cash_events.append(
                        {
                            "kind": "refund",
                            "created_at": completed_at,
                            "priority": 2,
                            "order_id": oid,
                            "creator": spec["creator"],
                            "amount": total_fee,
                            "seq": next_event_seq(),
                        }
                    )

                # 历史已完单的信用事件 + 评价（包含“按时 +1 / 超时 -8”和“好评 +1”）
                if spec["status"] == "COMPLETED" and completed_at and spec["runner"]:
                    on_time = delivered_at is not None and delivered_at <= deadline_at
                    verify_delta = 1 if on_time else -8
                    credit_events.append(
                        {
                            "user": spec["runner"],
                            "order_id": oid,
                            "delta": verify_delta,
                            "reason": "按时送达核验结算" if on_time else "配送超时送达扣分",
                            "created_at": completed_at,
                            "priority": 0,
                        }
                    )
                    rating = 5 if on_time else 3
                    review_delta = 1 if rating >= 4 else 0
                    reviews_to_insert.append(
                        {
                            "order_id": oid,
                            "reviewer_id": uid[spec["creator"]],
                            "target_user_id": uid[spec["runner"]],
                            "rating": rating,
                            "comment": "取件很及时，包装完好！" if on_time else "送达略微超时，整体可接受。",
                            "credit_delta": review_delta,
                            "created_at": completed_at,
                        }
                    )
                    if review_delta:
                        credit_events.append(
                            {
                                "user": spec["runner"],
                                "order_id": oid,
                                "delta": review_delta,
                                "reason": "发单人好评奖励",
                                "created_at": completed_at,
                                "priority": 1,
                            }
                        )

            # 初始风险保障金池 20.00 元（最早事件）
            cash_events.append(
                {
                    "kind": "insurance_init",
                    "created_at": add_minutes_str(now_s, -1440),
                    "priority": 0,
                    "amount": INSURANCE_INITIAL_POOL,
                    "seq": next_event_seq(),
                }
            )

            # ---- 回放资金事件：计算每个预置账号/资金池的逐笔余额 ----
            net_flow: dict[str, float] = {key: 0.0 for key in final_balances}
            for ev in cash_events:
                if ev["kind"] == "freeze":
                    net_flow[ev["creator"]] -= ev["amount"]
                elif ev["kind"] == "settle":
                    net_flow[ev["runner"]] += ev["runner_income"]
                elif ev["kind"] == "refund":
                    net_flow[ev["creator"]] += ev["amount"]
                # insurance_init 不影响用户余额

            opening_balances = {
                key: round(final_balances[key] - net_flow[key], 2)
                for key in final_balances
            }
            for key, amount in opening_balances.items():
                if amount < 0:
                    raise RuntimeError(f"演示账号 {key} 的隐含期初余额为负数：{amount}")

            cash_events.sort(key=lambda e: (e["created_at"], e["priority"], e["seq"]))
            running_balances = dict(opening_balances)
            escrow_pool = 0.0
            platform_pool = PLATFORM_INITIAL_FEE
            insurance_pool = 0.0
            fund_rows: list[tuple] = []

            for ev in cash_events:
                kind = ev["kind"]
                if kind == "insurance_init":
                    insurance_pool = round(insurance_pool + ev["amount"], 2)
                    fund_rows.append(
                        (
                            None, None, "insurance", "INSURANCE_IN", ev["amount"],
                            insurance_pool, "平台初始风险保障金储备金注入", ev["created_at"],
                        )
                    )
                elif kind == "freeze":
                    running_balances[ev["creator"]] = round(running_balances[ev["creator"]] - ev["amount"], 2)
                    escrow_pool = round(escrow_pool + ev["amount"], 2)
                    fund_rows.append(
                        (
                            ev["order_id"], uid[ev["creator"]], "escrow", "ESCROW_FREEZE",
                            ev["amount"], escrow_pool, f"订单托管冻结 ¥{ev['amount']:.2f}", ev["created_at"],
                        )
                    )
                elif kind == "settle":
                    escrow_pool = round(escrow_pool - ev["total_fee"], 2)
                    running_balances[ev["runner"]] = round(running_balances[ev["runner"]] + ev["runner_income"], 2)
                    platform_pool = round(platform_pool + ev["platform_fee"], 2)
                    insurance_pool = round(insurance_pool + ev["insurance_fee"], 2)
                    fund_rows.append(
                        (
                            ev["order_id"], uid[ev["runner"]], "runner", "RUNNER_SETTLE",
                            ev["runner_income"], running_balances[ev["runner"]],
                            "订单核验结算骑手净收益", ev["created_at"],
                        )
                    )
                    fund_rows.append(
                        (
                            ev["order_id"], None, "platform", "PLATFORM_FEE",
                            ev["platform_fee"], platform_pool, "平台技术服务抽成", ev["created_at"],
                        )
                    )
                    fund_rows.append(
                        (
                            ev["order_id"], None, "insurance", "INSURANCE_IN",
                            ev["insurance_fee"], insurance_pool, "计提风险保障金", ev["created_at"],
                        )
                    )
                elif kind == "refund":
                    escrow_pool = round(escrow_pool - ev["amount"], 2)
                    running_balances[ev["creator"]] = round(running_balances[ev["creator"]] + ev["amount"], 2)
                    fund_rows.append(
                        (
                            ev["order_id"], uid[ev["creator"]], "user", "ESCROW_REFUND",
                            ev["amount"], running_balances[ev["creator"]],
                            "取消订单退还托管金额", ev["created_at"],
                        )
                    )

            # 自检：资金事件回放后的期末余额必须等于冻结文档中的预置余额
            for key, expected in final_balances.items():
                actual = round(running_balances[key], 2)
                if abs(actual - expected) > 0.005:
                    raise RuntimeError(f"演示账号 {key} 资金回放期末余额 {actual} != {expected}")
            expected_escrow = round(
                conn.execute(
                    """
                    SELECT COALESCE(SUM(total_fee), 0.0) FROM orders
                    WHERE status IN ('PENDING', 'ACCEPTED', 'PICKED_UP', 'DELIVERED', 'DISPUTED')
                    """
                ).fetchone()[0],
                2,
            )
            if abs(escrow_pool - expected_escrow) > 0.005:
                raise RuntimeError(f"托管池余额 {escrow_pool} != 未完结订单托管总额 {expected_escrow}")

            for row in fund_rows:
                conn.execute(
                    """
                    INSERT INTO fund_transactions (
                        order_id, user_id, account_scope, tx_type, amount, balance_after, remark, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    row,
                )

            # ---- 回放信用事件：基线 + 历史订单核验/好评，保证 score_after 连续 ----
            credit_rows: list[tuple] = []
            for key in final_credits:
                user_events = sorted(
                    (ev for ev in credit_events if ev["user"] == key),
                    key=lambda e: (e["created_at"], e["priority"]),
                )
                total_delta = sum(int(ev["delta"]) for ev in user_events)
                opening_credit = final_credits[key] - total_delta
                if not 0 <= opening_credit <= 100:
                    raise RuntimeError(f"演示账号 {key} 的隐含期初信用分非法：{opening_credit}")
                baseline_delta = opening_credit - INITIAL_CREDIT
                running_credit = opening_credit
                credit_rows.append(
                    (
                        uid[key], None, baseline_delta, running_credit,
                        "系统初始化历史演示信用基线（预置账号）",
                        add_minutes_str(now_s, -1440),
                    )
                )
                for ev in user_events:
                    new_score = max(0, min(100, running_credit + int(ev["delta"])))
                    actual_delta = new_score - running_credit
                    credit_rows.append(
                        (
                            uid[key], ev["order_id"], actual_delta, new_score,
                            ev["reason"], ev["created_at"],
                        )
                    )
                    running_credit = new_score
                if running_credit != final_credits[key]:
                    raise RuntimeError(f"演示账号 {key} 信用回放期末 {running_credit} != {final_credits[key]}")

            for row in credit_rows:
                conn.execute(
                    """
                    INSERT INTO credit_logs (user_id, order_id, delta, score_after, reason, created_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    row,
                )

            for review in reviews_to_insert:
                conn.execute(
                    """
                    INSERT INTO reviews (order_id, reviewer_id, target_user_id, rating, comment, credit_delta, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        review["order_id"], review["reviewer_id"], review["target_user_id"],
                        review["rating"], review["comment"], review["credit_delta"], review["created_at"],
                    ),
                )
    finally:
        conn.close()
