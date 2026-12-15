"""HTTP 级验收测试 TC-10～TC-12（design/04 第二节 + design/05 第七、八节）。

覆盖：
- TC-10 超时预警保留原状态与单次延时；
- TC-11 纠纷仲裁原子事务、防重、保障金追偿与低信用举证；
- TC-12 看板聚合一致性、脱敏、重置幂等与会话失效。
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from app.tests.http_helpers import (
    BASELINE_ORDER_STATUS_COUNTS,
    BASELINE_TABLE_COUNTS,
    HttpTestCase,
)

DTO_FORMAT = "%Y-%m-%d %H:%M:%S"
# design/05 第九节冻结重置基线行数（按表顺序：8/10/16/5/39/21/7/1/55/1）。
BASELINE_COUNT_SEQUENCE = [8, 10, 16, 5, 39, 21, 7, 1, 55, 1]
VALID_EVIDENCE = "外包装破损严重，内件物品出现明显损坏，申请平台核查并赔付。"


def parse_dt(value: str) -> datetime:
    return datetime.strptime(value, DTO_FORMAT)


def format_dt(value: datetime) -> str:
    return value.strftime(DTO_FORMAT)


def order_payload(**overrides: Any) -> dict:
    """构造合法的 create_order 请求体；默认同区 MEDIUM 订单总价 3.0。"""
    body: dict[str, Any] = {
        "pickup_loc_id": 1,
        "drop_loc_id": 5,
        "package_size": "MEDIUM",
        "is_peak": False,
        "urgent_tip": 0.0,
        "pickup_code": "D-001-01",
        "note": "仲裁测试订单",
        "deadline_minutes": 60,
    }
    body.update(overrides)
    return body


def dispute_payload(order_id: Any, reason: str = "DAMAGED", evidence: str = VALID_EVIDENCE) -> dict:
    return {
        "order_id": order_id,
        "reason_type": reason,
        "evidence_text": evidence,
    }


class Tc10TimeoutDelayTest(HttpTestCase):
    """TC-10 超时保留状态与单次延时。"""

    def test_tc10_timeout_preserves_status_and_single_delay(self) -> None:
        creator_token = self.demo_switch("stu_li")     # seed 订单 6 发单人
        runner_token = self.demo_switch("run_watch")   # seed 订单 6 中标骑手
        other_runner_token = self.demo_switch("run_top")

        # seed 订单 6：PICKED_UP 且 deadline 已过，is_timeout=true 但 status 不变。
        row = self.db_order(6)
        self.assertEqual(row["status"], "PICKED_UP")
        self.assertEqual(int(row["delay_count"]), 0)
        detail = self.get_order(creator_token, 6)
        self.assertEqual(detail["status"], "PICKED_UP")
        self.assertIs(detail["is_timeout"], True)
        self.assertEqual(detail["deadline_at"], row["deadline_at"])
        self.assertEqual(self.db_order(6)["status"], "PICKED_UP")

        # “我接的订单”与“我发布的订单”列表同样只标 is_timeout、不改状态。
        runner_orders = self.request(
            "GET", "/api/orders/runner", token=runner_token, expect_status=200
        ).data
        order_in_runner_list = next(item for item in runner_orders if item["id"] == 6)
        self.assertIs(order_in_runner_list["is_timeout"], True)
        self.assertEqual(order_in_runner_list["status"], "PICKED_UP")
        my_orders = self.request(
            "GET", "/api/orders/mine", token=creator_token, expect_status=200
        ).data
        order_in_my_list = next(item for item in my_orders if item["id"] == 6)
        self.assertIs(order_in_my_list["is_timeout"], True)
        self.assertEqual(order_in_my_list["status"], "PICKED_UP")

        # 模拟超时：公开接口，只拨回 deadline 并保留 PICKED_UP 原状态。
        version_before = int(row["version"])
        sim_resp = self.request(
            "POST", "/api/demo/orders/6/simulate-timeout", expect_status=200
        )
        sim_data = sim_resp.data
        self.assertEqual(sim_data["order_id"], 6)
        self.assertEqual(sim_data["status"], "PICKED_UP")
        self.assertIs(sim_data["is_timeout"], True)
        simulated_deadline = sim_data["deadline_at"]
        self.assertIsInstance(simulated_deadline, str)
        sim_dt = parse_dt(simulated_deadline)
        now_after = datetime.now()
        self.assertLessEqual(sim_dt, now_after)
        self.assertGreaterEqual(sim_dt, now_after - timedelta(minutes=15))
        row_after_sim = self.db_order(6)
        self.assertEqual(row_after_sim["status"], "PICKED_UP")
        self.assertEqual(row_after_sim["deadline_at"], simulated_deadline)
        self.assertEqual(int(row_after_sim["version"]), version_before + 1)
        self.assertIs(self.get_order(creator_token, 6)["is_timeout"], True)

        # 非在途状态（PENDING / DISPUTED）不可模拟超时；订单不存在 404。
        self.request(
            "POST",
            "/api/demo/orders/1/simulate-timeout",
            expect_status=409,
            expect_error="INVALID_STATE_TRANSITION",
        )
        self.request(
            "POST",
            "/api/demo/orders/8/simulate-timeout",
            expect_status=409,
            expect_error="INVALID_STATE_TRANSITION",
        )
        self.request(
            "POST",
            "/api/demo/orders/999999/simulate-timeout",
            expect_status=404,
            expect_error="NOT_FOUND",
        )
        self.assertEqual(self.db_order(1)["status"], "PENDING")

        # 非中标骑手申请延时 403 FORBIDDEN。
        self.request(
            "POST",
            "/api/orders/6/delay",
            token=other_runner_token,
            expect_status=403,
            expect_error="FORBIDDEN",
        )
        self.assertEqual(int(self.db_order(6)["delay_count"]), 0)

        # 中标骑手第一次延时成功：deadline +20min、delay_count=1、version +1。
        delayed_resp = self.request(
            "POST", "/api/orders/6/delay", token=runner_token, expect_status=200
        )
        delayed = delayed_resp.data
        expected_deadline = format_dt(parse_dt(simulated_deadline) + timedelta(minutes=20))
        self.assertEqual(delayed["status"], "PICKED_UP")
        self.assertEqual(delayed["delay_count"], 1)
        self.assertEqual(delayed["deadline_at"], expected_deadline)
        self.assertEqual(int(delayed["version"]), version_before + 2)
        row_after_delay = self.db_order(6)
        self.assertEqual(row_after_delay["status"], "PICKED_UP")
        self.assertEqual(row_after_delay["deadline_at"], expected_deadline)
        self.assertEqual(int(row_after_delay["delay_count"]), 1)
        self.assertEqual(int(row_after_delay["version"]), version_before + 2)
        self.assertIs(delayed["is_timeout"], False)
        self.assertEqual(
            int(self.scalar("SELECT COUNT(*) FROM order_logs WHERE order_id = 6 AND action = 'delay'")),
            1,
        )
        delay_log = self.fetch_one(
            "SELECT * FROM order_logs WHERE order_id = 6 AND action = 'delay'"
        )
        self.assertEqual(delay_log["from_status"], "PICKED_UP")
        self.assertEqual(delay_log["to_status"], "PICKED_UP")
        self.assertEqual(
            int(self.scalar("SELECT COUNT(*) FROM order_logs WHERE order_id = 6 AND action = 'simulate_timeout'")),
            1,
        )

        # 第二次延时 409 DELAY_LIMIT_REACHED，deadline 不再顺延。
        self.request(
            "POST",
            "/api/orders/6/delay",
            token=runner_token,
            expect_status=409,
            expect_error="DELAY_LIMIT_REACHED",
        )
        row_after_second = self.db_order(6)
        self.assertEqual(row_after_second["deadline_at"], expected_deadline)
        self.assertEqual(int(row_after_second["delay_count"]), 1)
        self.assertEqual(int(row_after_second["version"]), version_before + 2)

        # 非 ACCEPTED/PICKED_UP 状态（DISPUTED）延时 409 INVALID_STATE_TRANSITION。
        self.request(
            "POST",
            "/api/orders/8/delay",
            token=runner_token,
            expect_status=409,
            expect_error="INVALID_STATE_TRANSITION",
        )


class Tc11DisputeTest(HttpTestCase):
    """TC-11 纠纷仲裁三账联动、防重、保障金追偿与权限。"""

    # ------------------------------------------------------------------ 辅助
    def _open_fresh_dispute(
        self,
        creator: str = "stu_zhang",
        runner: str = "run_norm",
        **order_overrides: Any,
    ) -> dict:
        """创建一笔总价 3.0 的订单 → 抢单 → 发单人发起纠纷，返回上下文。"""
        creator_token = self.demo_switch(creator)
        runner_token = self.demo_switch(runner)
        body = order_payload(**order_overrides)
        order = self.request(
            "POST", "/api/orders", token=creator_token, body=body, expect_status=201
        ).data
        self.assertAlmostEqual(order["total_fee"], 3.0, places=2)
        order_id = order["id"]
        grabbed = self.request(
            "POST", f"/api/orders/{order_id}/grab", token=runner_token, body={}, expect_status=200
        ).data
        self.assertEqual(grabbed["status"], "ACCEPTED")
        dispute = self.request(
            "POST",
            "/api/disputes",
            token=creator_token,
            body=dispute_payload(order_id),
            expect_status=201,
        ).data
        self.assertEqual(dispute["status"], "OPEN")
        self.assertEqual(dispute["order_status"], "DISPUTED")
        self.assertEqual(dispute["order_id"], order_id)
        self.assertAlmostEqual(dispute["total_fee"], 3.0, places=2)
        return {
            "creator": creator,
            "runner": runner,
            "creator_token": creator_token,
            "runner_token": runner_token,
            "creator_id": int(self.db_user(creator)["id"]),
            "runner_id": int(self.db_user(runner)["id"]),
            "order": order,
            "order_id": order_id,
            "dispute": dispute,
            "dispute_id": dispute["id"],
        }

    # ------------------------------------------------------------------ 用例
    def test_tc11_seed_dispute_full_refund_and_duplicate(self) -> None:
        admin_token = self.demo_switch("admin01")
        admin_id = int(self.db_user("admin01")["id"])
        claimant_id = int(self.db_user("stu_li")["id"])
        runner_id = int(self.db_user("run_watch")["id"])

        # seed 订单 8（DISPUTED）+ 纠纷 1，总价 3.0。
        order8 = self.db_order(8)
        self.assertEqual(order8["status"], "DISPUTED")
        self.assertAlmostEqual(float(order8["total_fee"]), 3.0, places=2)
        dispute1 = self.fetch_one("SELECT * FROM disputes WHERE id = 1")
        self.assertIsNotNone(dispute1)
        self.assertEqual(int(dispute1["order_id"]), 8)
        self.assertEqual(dispute1["status"], "OPEN")
        self.assertEqual(dispute1["decision"], "")
        order8_version_before = int(order8["version"])
        self.assertEqual(order8["pickup_code"], "6-501-33")

        # 裁决前账实快照。
        self.assertAlmostEqual(float(self.db_user("stu_li")["balance"]), 95.0, places=2)
        self.assertAlmostEqual(float(self.db_user("run_watch")["balance"]), 80.0, places=2)
        self.assertEqual(int(self.db_user("run_watch")["credit_score"]), 72)
        insurance_before = self.db_pool_balance("insurance")
        platform_before = self.db_pool_balance("platform")
        self.assertAlmostEqual(insurance_before, 20.58, places=2)
        self.assertAlmostEqual(platform_before, 1.09, places=2)
        fund_count_before = int(self.scalar("SELECT COUNT(*) FROM fund_transactions"))
        self.assertEqual(fund_count_before, 39)
        self.assertEqual(int(self.scalar("SELECT COUNT(*) FROM credit_logs")), 21)

        # 管理员 FULL_REFUND（P=3，等于订单总额 T，无需保障金追加）。
        resolved = self.request(
            "POST",
            "/api/admin/disputes/1/resolve",
            token=admin_token,
            body={"decision": "FULL_REFUND", "payout_amount": 3.0},
            expect_status=200,
        ).data

        settlement = resolved["settlement"]
        self.assertEqual(settlement["decision"], "FULL_REFUND")
        self.assertAlmostEqual(settlement["payout_amount"], 3.0, places=2)
        self.assertAlmostEqual(settlement["extra_from_insurance"], 0.0, places=2)
        self.assertAlmostEqual(settlement["platform_fee"], 0.0, places=2)
        self.assertAlmostEqual(settlement["insurance_fee"], 0.0, places=2)
        self.assertAlmostEqual(settlement["runner_income"], 0.0, places=2)

        dispute_data = resolved["dispute"]
        self.assertEqual(dispute_data["id"], 1)
        self.assertEqual(dispute_data["status"], "RESOLVED")
        self.assertEqual(dispute_data["decision"], "FULL_REFUND")
        self.assertAlmostEqual(dispute_data["payout_amount"], 3.0, places=2)
        self.assertEqual(dispute_data["resolved_by"], admin_id)
        self.assertEqual(dispute_data["resolved_by_name"], "平台管理员")
        self.assertEqual(dispute_data["order_status"], "RESOLVED_REFUND")
        self.assertIsNotNone(dispute_data["resolved_at"])

        order_data = resolved["order"]
        self.assertEqual(order_data["status"], "RESOLVED_REFUND")
        self.assertAlmostEqual(order_data["total_fee"], 3.0, places=2)
        self.assertAlmostEqual(order_data["platform_fee"], 0.0, places=2)
        self.assertAlmostEqual(order_data["insurance_fee"], 0.0, places=2)
        self.assertAlmostEqual(order_data["runner_income"], 0.0, places=2)
        self.assertIsNone(order_data["pickup_code"])
        self.assertIsNone(order_data["verify_code"])
        self.assertIsNotNone(order_data["completed_at"])
        self.assertEqual(order_data["dispute"]["status"], "RESOLVED")

        credit_changes = resolved["credit_changes"]
        self.assertEqual(len(credit_changes), 1)
        change = credit_changes[0]
        self.assertEqual(change["user_id"], runner_id)
        self.assertEqual(change["user_name"], "赵同学")
        self.assertEqual(change["delta"], -20)
        self.assertEqual(change["score_after"], 52)
        self.assertEqual(change["reason"], "仲裁裁定骑手主要责任")

        # 数据库：订单终态、取件码销毁、纠纷结案。
        order8_after = self.db_order(8)
        self.assertEqual(order8_after["status"], "RESOLVED_REFUND")
        self.assertEqual(order8_after["pickup_code"], "")
        self.assertIsNotNone(order8_after["completed_at"])
        self.assertEqual(int(order8_after["version"]), order8_version_before + 1)
        self.assertAlmostEqual(float(order8_after["platform_fee"]), 0.0, places=2)
        self.assertAlmostEqual(float(order8_after["insurance_fee"]), 0.0, places=2)
        self.assertAlmostEqual(float(order8_after["runner_income"]), 0.0, places=2)
        dispute_after = self.fetch_one("SELECT * FROM disputes WHERE id = 1")
        self.assertEqual(dispute_after["status"], "RESOLVED")
        self.assertEqual(dispute_after["decision"], "FULL_REFUND")
        self.assertAlmostEqual(float(dispute_after["payout_amount"]), 3.0, places=2)
        self.assertEqual(int(dispute_after["resolved_by"]), admin_id)
        self.assertIsNotNone(dispute_after["resolved_at"])

        # 三账：发单人 +3；骑手余额不变、信用 -20；保障金池/平台池不变。
        self.assertAlmostEqual(float(self.db_user("stu_li")["balance"]), 98.0, places=2)
        self.assertAlmostEqual(float(self.db_user("run_watch")["balance"]), 80.0, places=2)
        self.assertEqual(int(self.db_user("run_watch")["credit_score"]), 52)
        self.assertAlmostEqual(self.db_pool_balance("insurance"), insurance_before, places=2)
        self.assertAlmostEqual(self.db_pool_balance("platform"), platform_before, places=2)

        # 流水：仅 1 条 ESCROW_REFUND；无保障金赔付/骑手结算/平台/保障金入账。
        order8_tx = self.fetch_all(
            "SELECT * FROM fund_transactions WHERE order_id = 8 ORDER BY id ASC"
        )
        refunds = [tx for tx in order8_tx if tx["tx_type"] == "ESCROW_REFUND"]
        self.assertEqual(len(refunds), 1)
        self.assertEqual(refunds[0]["account_scope"], "user")
        self.assertEqual(int(refunds[0]["user_id"]), claimant_id)
        self.assertAlmostEqual(float(refunds[0]["amount"]), 3.0, places=2)
        self.assertAlmostEqual(float(refunds[0]["balance_after"]), 98.0, places=2)
        self.assertEqual(
            int(self.scalar("SELECT COUNT(*) FROM fund_transactions WHERE order_id = 8 AND tx_type = 'INSURANCE_PAYOUT'")),
            0,
        )
        for tx_type in ("RUNNER_SETTLE", "PLATFORM_FEE", "INSURANCE_IN"):
            self.assertEqual(
                int(self.scalar("SELECT COUNT(*) FROM fund_transactions WHERE order_id = 8 AND tx_type = ?", (tx_type,))),
                0,
            )
        self.assertEqual(int(self.scalar("SELECT COUNT(*) FROM fund_transactions")), fund_count_before + 1)

        # 信用审计新增 1 条 -20；订单日志新增 resolve_refund。
        self.assertEqual(int(self.scalar("SELECT COUNT(*) FROM credit_logs")), 22)
        credit_log = self.fetch_one(
            "SELECT * FROM credit_logs WHERE user_id = ? ORDER BY id DESC LIMIT 1", (runner_id,)
        )
        self.assertEqual(int(credit_log["delta"]), -20)
        self.assertEqual(int(credit_log["score_after"]), 52)
        self.assertEqual(credit_log["reason"], "仲裁裁定骑手主要责任")
        self.assertEqual(int(credit_log["order_id"]), 8)
        self.assertEqual(
            int(self.scalar("SELECT COUNT(*) FROM order_logs WHERE order_id = 8 AND action = 'resolve_refund'")),
            1,
        )

        # 重复裁决 409 DISPUTE_ALREADY_RESOLVED，账目不变。
        self.request(
            "POST",
            "/api/admin/disputes/1/resolve",
            token=admin_token,
            body={"decision": "FULL_REFUND", "payout_amount": 3.0},
            expect_status=409,
            expect_error="DISPUTE_ALREADY_RESOLVED",
        )
        self.assertAlmostEqual(float(self.db_user("stu_li")["balance"]), 98.0, places=2)
        self.assertEqual(int(self.db_user("run_watch")["credit_score"]), 52)
        self.assertAlmostEqual(self.db_pool_balance("insurance"), insurance_before, places=2)
        self.assertEqual(int(self.scalar("SELECT COUNT(*) FROM fund_transactions")), fund_count_before + 1)
        self.assertEqual(int(self.db_order(8)["version"]), order8_version_before + 1)
        self.assertEqual(int(self.scalar("SELECT COUNT(*) FROM credit_logs")), 22)

    def test_tc11_full_refund_with_insurance_extra(self) -> None:
        admin_token = self.demo_switch("admin01")
        ctx = self._open_fresh_dispute(creator="stu_zhang", runner="run_norm")
        order_id = ctx["order_id"]
        dispute_id = ctx["dispute_id"]
        creator_id = ctx["creator_id"]
        runner_id = ctx["runner_id"]

        # 创建订单后：stu_zhang 120 - 3 = 117；run_norm 110；保障金池 20.58。
        self.assertAlmostEqual(float(self.db_user("stu_zhang")["balance"]), 117.0, places=2)
        self.assertAlmostEqual(float(self.db_user("run_norm")["balance"]), 110.0, places=2)
        self.assertEqual(int(self.db_user("run_norm")["credit_score"]), 85)
        insurance_before = self.db_pool_balance("insurance")
        platform_before = self.db_pool_balance("platform")
        self.assertAlmostEqual(insurance_before, 20.58, places=2)
        self.assertAlmostEqual(platform_before, 1.09, places=2)
        fund_count_before = int(self.scalar("SELECT COUNT(*) FROM fund_transactions"))

        # FULL_REFUND P=5：T=3 从托管返还，extra=2 从保障金池扣（INSURANCE_PAYOUT）。
        resolved = self.request(
            "POST",
            f"/api/admin/disputes/{dispute_id}/resolve",
            token=admin_token,
            body={"decision": "FULL_REFUND", "payout_amount": 5.0},
            expect_status=200,
        ).data
        settlement = resolved["settlement"]
        self.assertEqual(settlement["decision"], "FULL_REFUND")
        self.assertAlmostEqual(settlement["payout_amount"], 5.0, places=2)
        self.assertAlmostEqual(settlement["extra_from_insurance"], 2.0, places=2)
        self.assertAlmostEqual(settlement["platform_fee"], 0.0, places=2)
        self.assertAlmostEqual(settlement["insurance_fee"], 0.0, places=2)
        self.assertAlmostEqual(settlement["runner_income"], 0.0, places=2)

        self.assertEqual(resolved["dispute"]["status"], "RESOLVED")
        self.assertEqual(resolved["dispute"]["decision"], "FULL_REFUND")
        self.assertAlmostEqual(resolved["dispute"]["payout_amount"], 5.0, places=2)
        self.assertEqual(resolved["order"]["status"], "RESOLVED_REFUND")
        self.assertEqual(len(resolved["credit_changes"]), 1)
        self.assertEqual(resolved["credit_changes"][0]["user_id"], runner_id)
        self.assertEqual(resolved["credit_changes"][0]["delta"], -20)
        self.assertEqual(resolved["credit_changes"][0]["score_after"], 65)
        self.assertEqual(resolved["credit_changes"][0]["reason"], "仲裁裁定骑手主要责任")

        # 账实：发单人 117 + 5 = 122；保障金池 20.58 - 2 = 18.58；平台池不变；骑手余额不变。
        self.assertAlmostEqual(float(self.db_user("stu_zhang")["balance"]), 122.0, places=2)
        self.assertAlmostEqual(float(self.db_user("run_norm")["balance"]), 110.0, places=2)
        self.assertEqual(int(self.db_user("run_norm")["credit_score"]), 65)
        self.assertAlmostEqual(self.db_pool_balance("insurance"), 18.58, places=2)
        self.assertAlmostEqual(self.db_pool_balance("platform"), platform_before, places=2)

        order_row = self.db_order(order_id)
        self.assertEqual(order_row["status"], "RESOLVED_REFUND")
        self.assertEqual(order_row["pickup_code"], "")
        self.assertAlmostEqual(float(order_row["platform_fee"]), 0.0, places=2)
        self.assertAlmostEqual(float(order_row["insurance_fee"]), 0.0, places=2)
        self.assertAlmostEqual(float(order_row["runner_income"]), 0.0, places=2)

        # 流水：ESCROW_REFUND(+3, user) + INSURANCE_PAYOUT(-2, insurance)；不含其他结算流水。
        refunds = self.fetch_all(
            "SELECT * FROM fund_transactions WHERE order_id = ? AND tx_type = 'ESCROW_REFUND'",
            (order_id,),
        )
        self.assertEqual(len(refunds), 1)
        self.assertEqual(refunds[0]["account_scope"], "user")
        self.assertEqual(int(refunds[0]["user_id"]), creator_id)
        self.assertAlmostEqual(float(refunds[0]["amount"]), 3.0, places=2)
        self.assertAlmostEqual(float(refunds[0]["balance_after"]), 120.0, places=2)

        payouts = self.fetch_all(
            "SELECT * FROM fund_transactions WHERE order_id = ? AND tx_type = 'INSURANCE_PAYOUT'",
            (order_id,),
        )
        self.assertEqual(len(payouts), 1)
        self.assertEqual(payouts[0]["account_scope"], "insurance")
        self.assertEqual(int(payouts[0]["user_id"]), creator_id)
        self.assertAlmostEqual(float(payouts[0]["amount"]), -2.0, places=2)
        self.assertAlmostEqual(float(payouts[0]["balance_after"]), 18.58, places=2)

        for tx_type in ("RUNNER_SETTLE", "PLATFORM_FEE", "INSURANCE_IN"):
            self.assertEqual(
                int(self.scalar("SELECT COUNT(*) FROM fund_transactions WHERE order_id = ? AND tx_type = ?", (order_id, tx_type))),
                0,
                f"FULL_REFUND 不应出现 {tx_type} 流水",
            )
        # 39 seed + 1 冻结 + 退款 + 保障金追加赔付 = 42。
        self.assertEqual(int(self.scalar("SELECT COUNT(*) FROM fund_transactions")), fund_count_before + 2)
        self.assertEqual(int(self.scalar("SELECT COUNT(*) FROM order_logs WHERE order_id = ? AND action = 'resolve_refund'", (order_id,))), 1)

        # 重复裁决 409。
        self.request(
            "POST",
            f"/api/admin/disputes/{dispute_id}/resolve",
            token=admin_token,
            body={"decision": "FULL_REFUND", "payout_amount": 5.0},
            expect_status=409,
            expect_error="DISPUTE_ALREADY_RESOLVED",
        )

    def test_tc11_full_refund_exceeds_pool_rolls_back(self) -> None:
        admin_token = self.demo_switch("admin01")
        ctx = self._open_fresh_dispute(creator="stu_zhang", runner="run_norm")
        order_id = ctx["order_id"]
        dispute_id = ctx["dispute_id"]

        # 裁决前快照（含 rollback 对照基线）。
        order_before = self.db_order(order_id)
        self.assertEqual(order_before["status"], "DISPUTED")
        self.assertEqual(order_before["pickup_code"], "D-001-01")
        version_before = int(order_before["version"])
        self.assertIsNone(order_before["completed_at"])
        dispute_before = self.fetch_one("SELECT * FROM disputes WHERE id = ?", (dispute_id,))
        self.assertEqual(dispute_before["status"], "OPEN")
        self.assertEqual(dispute_before["decision"], "")
        self.assertAlmostEqual(float(self.db_user("stu_zhang")["balance"]), 117.0, places=2)
        self.assertAlmostEqual(float(self.db_user("run_norm")["balance"]), 110.0, places=2)
        self.assertEqual(int(self.db_user("run_norm")["credit_score"]), 85)
        self.assertAlmostEqual(self.db_pool_balance("insurance"), 20.58, places=2)
        self.assertAlmostEqual(self.db_pool_balance("platform"), 1.09, places=2)
        fund_count_before = int(self.scalar("SELECT COUNT(*) FROM fund_transactions"))
        credit_count_before = int(self.scalar("SELECT COUNT(*) FROM credit_logs"))
        log_count_before = int(self.scalar("SELECT COUNT(*) FROM order_logs"))

        # P=100 → extra=97 > 保障金池 20.58 → 409 INSUFFICIENT_INSURANCE_POOL 且事务回滚。
        self.request(
            "POST",
            f"/api/admin/disputes/{dispute_id}/resolve",
            token=admin_token,
            body={"decision": "FULL_REFUND", "payout_amount": 100.0},
            expect_status=409,
            expect_error="INSUFFICIENT_INSURANCE_POOL",
        )
        order_after = self.db_order(order_id)
        self.assertEqual(order_after["status"], "DISPUTED")
        self.assertEqual(order_after["pickup_code"], "D-001-01")
        self.assertEqual(int(order_after["version"]), version_before)
        self.assertIsNone(order_after["completed_at"])
        self.assertAlmostEqual(float(order_after["platform_fee"]), 0.0, places=2)
        self.assertAlmostEqual(float(order_after["insurance_fee"]), 0.0, places=2)
        self.assertAlmostEqual(float(order_after["runner_income"]), 0.0, places=2)
        dispute_after = self.fetch_one("SELECT * FROM disputes WHERE id = ?", (dispute_id,))
        self.assertEqual(dispute_after["status"], "OPEN")
        self.assertEqual(dispute_after["decision"], "")
        self.assertAlmostEqual(float(dispute_after["payout_amount"]), 0.0, places=2)
        self.assertIsNone(dispute_after["resolved_by"])
        self.assertIsNone(dispute_after["resolved_at"])
        self.assertAlmostEqual(float(self.db_user("stu_zhang")["balance"]), 117.0, places=2)
        self.assertAlmostEqual(float(self.db_user("run_norm")["balance"]), 110.0, places=2)
        self.assertEqual(int(self.db_user("run_norm")["credit_score"]), 85)
        self.assertAlmostEqual(self.db_pool_balance("insurance"), 20.58, places=2)
        self.assertAlmostEqual(self.db_pool_balance("platform"), 1.09, places=2)
        self.assertEqual(int(self.scalar("SELECT COUNT(*) FROM fund_transactions")), fund_count_before)
        self.assertEqual(int(self.scalar("SELECT COUNT(*) FROM credit_logs")), credit_count_before)
        self.assertEqual(int(self.scalar("SELECT COUNT(*) FROM order_logs")), log_count_before)

        # 回滚后同一纠纷仍可正常裁决（证明事务未留下脏状态）。
        resolved = self.request(
            "POST",
            f"/api/admin/disputes/{dispute_id}/resolve",
            token=admin_token,
            body={"decision": "FULL_REFUND", "payout_amount": 5.0},
            expect_status=200,
        ).data
        self.assertEqual(resolved["dispute"]["status"], "RESOLVED")
        self.assertEqual(resolved["order"]["status"], "RESOLVED_REFUND")
        self.assertEqual(resolved["order"]["pickup_code"], None)
        self.assertAlmostEqual(float(self.db_user("stu_zhang")["balance"]), 122.0, places=2)
        self.assertAlmostEqual(self.db_pool_balance("insurance"), 18.58, places=2)
        self.assertEqual(int(self.db_user("run_norm")["credit_score"]), 65)
        self.assertEqual(self.db_order(order_id)["pickup_code"], "")

    def test_tc11_partial_payout(self) -> None:
        admin_token = self.demo_switch("admin01")
        ctx = self._open_fresh_dispute(creator="stu_zhang", runner="run_norm")
        order_id = ctx["order_id"]
        dispute_id = ctx["dispute_id"]
        creator_id = ctx["creator_id"]
        runner_id = ctx["runner_id"]

        self.assertAlmostEqual(float(self.db_user("stu_zhang")["balance"]), 117.0, places=2)
        self.assertAlmostEqual(float(self.db_user("run_norm")["balance"]), 110.0, places=2)
        self.assertEqual(int(self.db_user("run_norm")["credit_score"]), 85)
        self.assertAlmostEqual(self.db_pool_balance("platform"), 1.09, places=2)
        self.assertAlmostEqual(self.db_pool_balance("insurance"), 20.58, places=2)

        # PARTIAL_PAYOUT P=1，T=3 → R=2，按 run_norm(85 分 → 5%) 分账：
        # platform=round(2*0.05,2)=0.10, insurance=round(2*0.02,2)=0.04, runner_income=1.86。
        resolved = self.request(
            "POST",
            f"/api/admin/disputes/{dispute_id}/resolve",
            token=admin_token,
            body={"decision": "PARTIAL_PAYOUT", "payout_amount": 1.0},
            expect_status=200,
        ).data
        settlement = resolved["settlement"]
        self.assertEqual(settlement["decision"], "PARTIAL_PAYOUT")
        self.assertAlmostEqual(settlement["payout_amount"], 1.0, places=2)
        self.assertAlmostEqual(settlement["extra_from_insurance"], 0.0, places=2)
        self.assertAlmostEqual(settlement["platform_fee"], 0.10, places=2)
        self.assertAlmostEqual(settlement["insurance_fee"], 0.04, places=2)
        self.assertAlmostEqual(settlement["runner_income"], 1.86, places=2)

        self.assertEqual(resolved["dispute"]["status"], "RESOLVED")
        self.assertEqual(resolved["dispute"]["decision"], "PARTIAL_PAYOUT")
        self.assertAlmostEqual(resolved["dispute"]["payout_amount"], 1.0, places=2)
        self.assertEqual(resolved["order"]["status"], "RESOLVED_REFUND")
        self.assertAlmostEqual(resolved["order"]["platform_fee"], 0.10, places=2)
        self.assertAlmostEqual(resolved["order"]["insurance_fee"], 0.04, places=2)
        self.assertAlmostEqual(resolved["order"]["runner_income"], 1.86, places=2)
        self.assertEqual(len(resolved["credit_changes"]), 1)
        change = resolved["credit_changes"][0]
        self.assertEqual(change["user_id"], runner_id)
        self.assertEqual(change["delta"], -10)
        self.assertEqual(change["score_after"], 75)
        self.assertEqual(change["reason"], "仲裁裁定双方部分责任")

        # 账实：发单人 117+1=118；骑手 110+1.86=111.86；平台 1.09+0.10=1.19；保障金 20.58+0.04=20.62。
        self.assertAlmostEqual(float(self.db_user("stu_zhang")["balance"]), 118.0, places=2)
        self.assertAlmostEqual(float(self.db_user("run_norm")["balance"]), 111.86, places=2)
        self.assertEqual(int(self.db_user("run_norm")["credit_score"]), 75)
        self.assertAlmostEqual(self.db_pool_balance("platform"), 1.19, places=2)
        self.assertAlmostEqual(self.db_pool_balance("insurance"), 20.62, places=2)

        order_row = self.db_order(order_id)
        self.assertEqual(order_row["status"], "RESOLVED_REFUND")
        self.assertEqual(order_row["pickup_code"], "")
        self.assertIsNotNone(order_row["completed_at"])
        self.assertAlmostEqual(float(order_row["platform_fee"]), 0.10, places=2)
        self.assertAlmostEqual(float(order_row["insurance_fee"]), 0.04, places=2)
        self.assertAlmostEqual(float(order_row["runner_income"]), 1.86, places=2)

        # 四类流水各 1 条。
        refunds = self.fetch_all(
            "SELECT * FROM fund_transactions WHERE order_id = ? AND tx_type = 'ESCROW_REFUND'", (order_id,)
        )
        self.assertEqual(len(refunds), 1)
        self.assertEqual(refunds[0]["account_scope"], "user")
        self.assertEqual(int(refunds[0]["user_id"]), creator_id)
        self.assertAlmostEqual(float(refunds[0]["amount"]), 1.0, places=2)
        self.assertAlmostEqual(float(refunds[0]["balance_after"]), 118.0, places=2)

        settles = self.fetch_all(
            "SELECT * FROM fund_transactions WHERE order_id = ? AND tx_type = 'RUNNER_SETTLE'", (order_id,)
        )
        self.assertEqual(len(settles), 1)
        self.assertEqual(settles[0]["account_scope"], "runner")
        self.assertEqual(int(settles[0]["user_id"]), runner_id)
        self.assertAlmostEqual(float(settles[0]["amount"]), 1.86, places=2)
        self.assertAlmostEqual(float(settles[0]["balance_after"]), 111.86, places=2)

        platform_fees = self.fetch_all(
            "SELECT * FROM fund_transactions WHERE order_id = ? AND tx_type = 'PLATFORM_FEE'", (order_id,)
        )
        self.assertEqual(len(platform_fees), 1)
        self.assertEqual(platform_fees[0]["account_scope"], "platform")
        self.assertAlmostEqual(float(platform_fees[0]["amount"]), 0.10, places=2)
        self.assertAlmostEqual(float(platform_fees[0]["balance_after"]), 1.19, places=2)

        insurance_ins = self.fetch_all(
            "SELECT * FROM fund_transactions WHERE order_id = ? AND tx_type = 'INSURANCE_IN'", (order_id,)
        )
        self.assertEqual(len(insurance_ins), 1)
        self.assertEqual(insurance_ins[0]["account_scope"], "insurance")
        self.assertAlmostEqual(float(insurance_ins[0]["amount"]), 0.04, places=2)
        self.assertAlmostEqual(float(insurance_ins[0]["balance_after"]), 20.62, places=2)
        self.assertEqual(int(self.scalar("SELECT COUNT(*) FROM fund_transactions")), 39 + 1 + 4)
        self.assertEqual(
            int(self.scalar("SELECT COUNT(*) FROM order_logs WHERE order_id = ? AND action = 'resolve_refund'", (order_id,))),
            1,
        )

    def test_tc11_reject_claim_penalize_claimant(self) -> None:
        admin_token = self.demo_switch("admin01")
        ctx = self._open_fresh_dispute(creator="stu_zhang", runner="run_norm")
        order_id = ctx["order_id"]
        dispute_id = ctx["dispute_id"]
        creator_id = ctx["creator_id"]
        runner_id = ctx["runner_id"]

        # 裁决前：发单人 stu_zhang 信用 88、余额 117；骑手 run_norm 信用 85、余额 110。
        self.assertEqual(int(self.db_user("stu_zhang")["credit_score"]), 88)
        self.assertAlmostEqual(float(self.db_user("stu_zhang")["balance"]), 117.0, places=2)
        self.assertAlmostEqual(float(self.db_user("run_norm")["balance"]), 110.0, places=2)
        self.assertAlmostEqual(self.db_pool_balance("platform"), 1.09, places=2)
        self.assertAlmostEqual(self.db_pool_balance("insurance"), 20.58, places=2)

        # REJECT_CLAIM，按 T=3 正常分账（run_norm 5%）：platform=0.15, insurance=0.06, income=2.79；
        # penalize_claimant=true → 发单人信用 -10。
        resolved = self.request(
            "POST",
            f"/api/admin/disputes/{dispute_id}/resolve",
            token=admin_token,
            body={"decision": "REJECT_CLAIM", "payout_amount": 0, "penalize_claimant": True},
            expect_status=200,
        ).data
        settlement = resolved["settlement"]
        self.assertEqual(settlement["decision"], "REJECT_CLAIM")
        self.assertAlmostEqual(settlement["payout_amount"], 0.0, places=2)
        self.assertAlmostEqual(settlement["extra_from_insurance"], 0.0, places=2)
        self.assertAlmostEqual(settlement["platform_fee"], 0.15, places=2)
        self.assertAlmostEqual(settlement["insurance_fee"], 0.06, places=2)
        self.assertAlmostEqual(settlement["runner_income"], 2.79, places=2)

        self.assertEqual(resolved["dispute"]["status"], "RESOLVED")
        self.assertEqual(resolved["dispute"]["decision"], "REJECT_CLAIM")
        self.assertAlmostEqual(resolved["dispute"]["payout_amount"], 0.0, places=2)
        self.assertEqual(resolved["order"]["status"], "RESOLVED_RELEASE")
        self.assertAlmostEqual(resolved["order"]["platform_fee"], 0.15, places=2)
        self.assertAlmostEqual(resolved["order"]["insurance_fee"], 0.06, places=2)
        self.assertAlmostEqual(resolved["order"]["runner_income"], 2.79, places=2)

        credit_changes = resolved["credit_changes"]
        self.assertEqual(len(credit_changes), 1)
        change = credit_changes[0]
        self.assertEqual(change["user_id"], creator_id)
        self.assertEqual(change["user_name"], "张同学")
        self.assertEqual(change["delta"], -10)
        self.assertEqual(change["score_after"], 78)
        self.assertEqual(change["reason"], "仲裁裁定发单人恶意客诉")

        # 账实：发单人余额不变（无退款）、信用 -10；骑手 110+2.79=112.79；
        # 平台 1.09+0.15=1.24；保障金 20.58+0.06=20.64。
        self.assertAlmostEqual(float(self.db_user("stu_zhang")["balance"]), 117.0, places=2)
        self.assertEqual(int(self.db_user("stu_zhang")["credit_score"]), 78)
        self.assertAlmostEqual(float(self.db_user("run_norm")["balance"]), 112.79, places=2)
        self.assertEqual(int(self.db_user("run_norm")["credit_score"]), 85)
        self.assertAlmostEqual(self.db_pool_balance("platform"), 1.24, places=2)
        self.assertAlmostEqual(self.db_pool_balance("insurance"), 20.64, places=2)

        order_row = self.db_order(order_id)
        self.assertEqual(order_row["status"], "RESOLVED_RELEASE")
        self.assertEqual(order_row["pickup_code"], "")
        self.assertIsNotNone(order_row["completed_at"])
        self.assertAlmostEqual(float(order_row["platform_fee"]), 0.15, places=2)
        self.assertAlmostEqual(float(order_row["insurance_fee"]), 0.06, places=2)
        self.assertAlmostEqual(float(order_row["runner_income"]), 2.79, places=2)

        # 流水：无 ESCROW_REFUND；RUNNER_SETTLE/PLATFORM_FEE/INSURANCE_IN 各 1 条。
        self.assertEqual(
            int(self.scalar("SELECT COUNT(*) FROM fund_transactions WHERE order_id = ? AND tx_type = 'ESCROW_REFUND'", (order_id,))),
            0,
        )
        settles = self.fetch_all(
            "SELECT * FROM fund_transactions WHERE order_id = ? AND tx_type = 'RUNNER_SETTLE'", (order_id,)
        )
        self.assertEqual(len(settles), 1)
        self.assertEqual(int(settles[0]["user_id"]), runner_id)
        self.assertAlmostEqual(float(settles[0]["amount"]), 2.79, places=2)
        self.assertAlmostEqual(float(settles[0]["balance_after"]), 112.79, places=2)
        platform_fees = self.fetch_all(
            "SELECT * FROM fund_transactions WHERE order_id = ? AND tx_type = 'PLATFORM_FEE'", (order_id,)
        )
        self.assertEqual(len(platform_fees), 1)
        self.assertAlmostEqual(float(platform_fees[0]["amount"]), 0.15, places=2)
        self.assertAlmostEqual(float(platform_fees[0]["balance_after"]), 1.24, places=2)
        insurance_ins = self.fetch_all(
            "SELECT * FROM fund_transactions WHERE order_id = ? AND tx_type = 'INSURANCE_IN'", (order_id,)
        )
        self.assertEqual(len(insurance_ins), 1)
        self.assertAlmostEqual(float(insurance_ins[0]["amount"]), 0.06, places=2)
        self.assertAlmostEqual(float(insurance_ins[0]["balance_after"]), 20.64, places=2)
        self.assertEqual(int(self.scalar("SELECT COUNT(*) FROM fund_transactions")), 39 + 1 + 3)
        self.assertEqual(
            int(self.scalar("SELECT COUNT(*) FROM order_logs WHERE order_id = ? AND action = 'resolve_release'", (order_id,))),
            1,
        )
        credit_log = self.fetch_one(
            "SELECT * FROM credit_logs WHERE user_id = ? ORDER BY id DESC LIMIT 1", (creator_id,)
        )
        self.assertEqual(credit_log["reason"], "仲裁裁定发单人恶意客诉")
        self.assertEqual(int(credit_log["delta"]), -10)
        self.assertEqual(int(credit_log["score_after"]), 78)

    def test_tc11_resolve_decision_validation(self) -> None:
        admin_token = self.demo_switch("admin01")
        order8 = self.db_order(8)
        dispute1 = self.fetch_one("SELECT * FROM disputes WHERE id = 1")
        version_before = int(order8["version"])
        fund_count_before = int(self.scalar("SELECT COUNT(*) FROM fund_transactions"))
        credit_count_before = int(self.scalar("SELECT COUNT(*) FROM credit_logs"))
        balance_li = float(self.db_user("stu_li")["balance"])
        credit_watch = int(self.db_user("run_watch")["credit_score"])

        invalid_bodies = [
            {"decision": "UNKNOWN_DECISION"},
            {"decision": None},
            {},
            {"decision": "FULL_REFUND", "payout_amount": 2.0},          # P < T
            {"decision": "PARTIAL_PAYOUT"},                              # 缺 payout_amount
            {"decision": "PARTIAL_PAYOUT", "payout_amount": 0},          # P <= 0
            {"decision": "PARTIAL_PAYOUT", "payout_amount": 3.0},        # P >= T
            {"decision": "PARTIAL_PAYOUT", "payout_amount": -1.0},
            {"decision": "REJECT_CLAIM", "payout_amount": 1.0},          # 驳回不应赔付
            {"decision": "FULL_REFUND", "penalize_claimant": True},      # 非驳回不可罚发单人
            {"decision": "PARTIAL_PAYOUT", "payout_amount": 1.0, "penalize_claimant": True},
            {"decision": "REJECT_CLAIM", "penalize_claimant": "yes"},    # 非布尔
            {"decision": "FULL_REFUND", "payout_amount": "abc"},         # 非数值
        ]
        for body in invalid_bodies:
            self.request(
                "POST",
                "/api/admin/disputes/1/resolve",
                token=admin_token,
                body=body,
                expect_status=400,
                expect_error="INVALID_PARAMS",
            )

        # 全部非法请求都应回滚：纠纷仍 OPEN、订单仍 DISPUTED、账目与信用不变。
        dispute_after = self.fetch_one("SELECT * FROM disputes WHERE id = 1")
        self.assertEqual(dispute_after["status"], "OPEN")
        self.assertEqual(dispute_after["decision"], "")
        self.assertEqual(dispute_after["payout_amount"], 0.0)
        self.assertIsNone(dispute_after["resolved_by"])
        order8_after = self.db_order(8)
        self.assertEqual(order8_after["status"], "DISPUTED")
        self.assertEqual(int(order8_after["version"]), version_before)
        self.assertEqual(order8_after["pickup_code"], "6-501-33")
        self.assertAlmostEqual(float(self.db_user("stu_li")["balance"]), balance_li, places=2)
        self.assertEqual(int(self.db_user("run_watch")["credit_score"]), credit_watch)
        self.assertEqual(int(self.scalar("SELECT COUNT(*) FROM fund_transactions")), fund_count_before)
        self.assertEqual(int(self.scalar("SELECT COUNT(*) FROM credit_logs")), credit_count_before)
        self.assertAlmostEqual(self.db_pool_balance("insurance"), 20.58, places=2)
        self.assertAlmostEqual(self.db_pool_balance("platform"), 1.09, places=2)

    def test_tc11_open_dispute_reply_permissions(self) -> None:
        admin_token = self.demo_switch("admin01")
        claimant_token = self.demo_switch("stu_li")       # seed 纠纷 1 发单人
        runner_token = self.demo_switch("run_watch")      # seed 纠纷 1 中标骑手
        creator_token = self.demo_switch("stu_zhang")     # seed 订单 5 发单人
        unrelated_runner_token = self.demo_switch("run_top")
        run_norm_token = self.demo_switch("run_norm")     # seed 订单 5 中标骑手

        # 纠纷列表：管理员全量；普通用户/骑手仅本人相关。
        admin_disputes = self.request(
            "GET", "/api/disputes", token=admin_token, expect_status=200
        ).data
        self.assertEqual(len(admin_disputes), 1)
        dispute = admin_disputes[0]
        self.assertEqual(dispute["id"], 1)
        self.assertEqual(dispute["order_id"], 8)
        self.assertEqual(dispute["order_status"], "DISPUTED")
        self.assertEqual(dispute["claimant_id"], int(self.db_user("stu_li")["id"]))
        self.assertEqual(dispute["claimant_name"], "李同学")
        self.assertEqual(dispute["claimant_credit_score"], 85)
        self.assertIs(dispute["low_credit_claimant"], False)
        self.assertEqual(dispute["runner_id"], int(self.db_user("run_watch")["id"]))
        self.assertEqual(dispute["runner_name"], "赵同学")
        self.assertEqual(dispute["reason_type"], "DAMAGED")
        self.assertTrue(dispute["evidence_text"])
        self.assertTrue(dispute["runner_reply"])
        self.assertEqual(dispute["decision"], "")
        self.assertEqual(dispute["payout_amount"], 0.0)
        self.assertEqual(dispute["status"], "OPEN")
        self.assertIsNone(dispute["resolved_by"])
        self.assertIsNone(dispute["resolved_by_name"])
        self.assertIsNone(dispute["resolved_at"])
        self.assertAlmostEqual(dispute["total_fee"], 3.0, places=2)
        list_resp = self.request("GET", "/api/disputes", token=admin_token, expect_status=200)
        self.assertNotIn("password_hash", list_resp.text)

        for token, expected_ids in (
            (claimant_token, {1}),
            (runner_token, {1}),
            (creator_token, set()),
            (unrelated_runner_token, set()),
        ):
            items = self.request("GET", "/api/disputes", token=token, expect_status=200).data
            self.assertEqual({item["id"] for item in items}, expected_ids)

        # reply：仅本单中标骑手、仅 OPEN、runner_reply 非空。
        reply_url = "/api/disputes/1/reply"
        self.request(
            "POST",
            reply_url,
            token=unrelated_runner_token,
            body={"runner_reply": "该订单并非我配送"},
            expect_status=403,
            expect_error="FORBIDDEN",
        )
        self.request(
            "POST",
            reply_url,
            token=claimant_token,
            body={"runner_reply": "发单人无权提交骑手抗辩"},
            expect_status=403,
        )
        self.request(
            "POST",
            reply_url,
            token=admin_token,
            body={"runner_reply": "管理员不参与抗辩"},
            expect_status=403,
        )
        self.request(
            "POST",
            reply_url,
            token=runner_token,
            body={"runner_reply": "   "},
            expect_status=400,
            expect_error="INVALID_PARAMS",
        )
        self.request(
            "POST",
            reply_url,
            body={"runner_reply": "未登录回复"},
            expect_status=401,
            expect_error="UNAUTHORIZED",
        )
        replied = self.request(
            "POST",
            reply_url,
            token=runner_token,
            body={"runner_reply": "补充说明：取件时已拍照留存证据。"},
            expect_status=200,
        ).data
        self.assertEqual(replied["runner_reply"], "补充说明：取件时已拍照留存证据。")
        self.assertEqual(replied["status"], "OPEN")
        self.assertEqual(self.fetch_one("SELECT runner_reply FROM disputes WHERE id = 1")["runner_reply"], "补充说明：取件时已拍照留存证据。")

        # 重复发起纠纷（seed 订单 8 已有纠纷）409 DISPUTE_EXISTS。
        self.request(
            "POST",
            "/api/disputes",
            token=claimant_token,
            body=dispute_payload(8),
            expect_status=409,
            expect_error="DISPUTE_EXISTS",
        )
        # 已 COMPLETED 订单拒绝发起纠纷 409 INVALID_STATE_TRANSITION。
        self.request(
            "POST",
            "/api/disputes",
            token=creator_token,
            body=dispute_payload(9),
            expect_status=409,
            expect_error="INVALID_STATE_TRANSITION",
        )
        self.assertEqual(self.db_order(9)["status"], "COMPLETED")

        # 非发单人（中标骑手 / 管理员）发起纠纷 403 FORBIDDEN；未登录 401。
        self.request(
            "POST",
            "/api/disputes",
            token=run_norm_token,
            body=dispute_payload(5),
            expect_status=403,
            expect_error="FORBIDDEN",
        )
        self.request(
            "POST",
            "/api/disputes",
            token=admin_token,
            body=dispute_payload(5),
            expect_status=403,
            expect_error="FORBIDDEN",
        )
        self.request(
            "POST",
            "/api/disputes",
            token=creator_token,
            body=dispute_payload(999999),
            expect_status=404,
            expect_error="NOT_FOUND",
        )
        self.request(
            "POST",
            "/api/disputes",
            body=dispute_payload(5),
            expect_status=401,
            expect_error="UNAUTHORIZED",
        )

        # 发起参数校验。
        self.request(
            "POST",
            "/api/disputes",
            token=creator_token,
            body={"order_id": 5, "reason_type": "BAD_REASON", "evidence_text": "有效举证说明"},
            expect_status=400,
            expect_error="INVALID_PARAMS",
        )
        self.request(
            "POST",
            "/api/disputes",
            token=creator_token,
            body={"order_id": 5, "reason_type": "DAMAGED", "evidence_text": "   "},
            expect_status=400,
            expect_error="INVALID_PARAMS",
        )
        self.request(
            "POST",
            "/api/disputes",
            token=creator_token,
            body={"order_id": True, "reason_type": "DAMAGED", "evidence_text": "有效举证说明"},
            expect_status=400,
            expect_error="INVALID_PARAMS",
        )
        self.assertEqual(self.db_order(5)["status"], "ACCEPTED")

        # 正常信用发单人（88 分）短举证允许，order 5 冻结为 DISPUTED。
        opened = self.request(
            "POST",
            "/api/disputes",
            token=creator_token,
            body={"order_id": 5, "reason_type": "WRONG_ITEM", "evidence_text": "拿错件"},
            expect_status=201,
        ).data
        new_dispute_id = opened["id"]
        self.assertEqual(opened["status"], "OPEN")
        self.assertEqual(opened["order_id"], 5)
        self.assertEqual(opened["order_status"], "DISPUTED")
        self.assertEqual(opened["claimant_id"], int(self.db_user("stu_zhang")["id"]))
        self.assertEqual(opened["claimant_credit_score"], 88)
        self.assertIs(opened["low_credit_claimant"], False)
        self.assertEqual(opened["evidence_text"], "拿错件")
        self.assertEqual(self.db_order(5)["status"], "DISPUTED")
        self.assertEqual(int(self.scalar("SELECT COUNT(*) FROM disputes")), 2)

        # 同一订单重复发起 409 DISPUTE_EXISTS。
        self.request(
            "POST",
            "/api/disputes",
            token=creator_token,
            body={"order_id": 5, "reason_type": "DAMAGED", "evidence_text": "重复发起纠纷的举证说明文字"},
            expect_status=409,
            expect_error="DISPUTE_EXISTS",
        )

        # 中标骑手回复新纠纷；裁决结案后再次回复 409 INVALID_STATE_TRANSITION。
        self.request(
            "POST",
            f"/api/disputes/{new_dispute_id}/reply",
            token=run_norm_token,
            body={"runner_reply": "已按楼栋放置并通知发单人"},
            expect_status=200,
        )
        resolved = self.request(
            "POST",
            f"/api/admin/disputes/{new_dispute_id}/resolve",
            token=admin_token,
            body={"decision": "REJECT_CLAIM"},
            expect_status=200,
        ).data
        self.assertEqual(resolved["dispute"]["status"], "RESOLVED")
        self.assertEqual(resolved["dispute"]["decision"], "REJECT_CLAIM")
        self.assertEqual(resolved["order"]["status"], "RESOLVED_RELEASE")
        self.assertEqual(self.db_order(5)["status"], "RESOLVED_RELEASE")
        self.request(
            "POST",
            f"/api/disputes/{new_dispute_id}/reply",
            token=run_norm_token,
            body={"runner_reply": "结案后无法再回复"},
            expect_status=409,
            expect_error="INVALID_STATE_TRANSITION",
        )

        # 新纠纷也可被管理员列表看到，且低信用标记正确。
        all_disputes = self.request(
            "GET", "/api/disputes", token=admin_token, expect_status=200
        ).data
        self.assertEqual({item["id"] for item in all_disputes}, {1, new_dispute_id})
        self.assertTrue(all(item["low_credit_claimant"] is False for item in all_disputes))


class Tc12DashboardTest(HttpTestCase):
    """TC-12 看板聚合一致性、脱敏与重置幂等。"""

    def test_tc12_dashboard_consistency_and_masking(self) -> None:
        admin_token = self.demo_switch("admin01")
        admin_id = int(self.db_user("admin01")["id"])
        admin_resp = self.request(
            "GET", "/api/dashboard/overview", token=admin_token, expect_status=200
        )
        self.assertNotIn("password_hash", admin_resp.text)
        overview = admin_resp.data
        self.assertEqual(overview["viewer"], {"is_admin": True, "user_id": admin_id})

        # KPI 与 SQL 底层聚合逐项一致。
        sql_total = int(self.scalar("SELECT COUNT(*) FROM orders"))
        sql_completed = int(self.scalar("SELECT COUNT(*) FROM orders WHERE status = 'COMPLETED'"))
        sql_on_time = int(
            self.scalar(
                "SELECT COUNT(*) FROM orders WHERE status = 'COMPLETED' AND delivered_at IS NOT NULL AND delivered_at <= deadline_at"
            )
        )
        sql_on_time_rate = 0.0 if sql_completed == 0 else round(sql_on_time / sql_completed * 100.0, 1)
        sql_active_disputes = int(self.scalar("SELECT COUNT(*) FROM disputes WHERE status = 'OPEN'"))
        sql_active_orders = int(
            self.scalar(
                "SELECT COUNT(*) FROM orders WHERE status IN ('PENDING','ACCEPTED','PICKED_UP','DELIVERED','DISPUTED')"
            )
        )
        sql_insurance = round(
            float(self.scalar("SELECT COALESCE(SUM(amount), 0.0) FROM fund_transactions WHERE account_scope = 'insurance'")), 2
        )
        sql_platform = round(
            float(self.scalar("SELECT COALESCE(SUM(amount), 0.0) FROM fund_transactions WHERE account_scope = 'platform'")), 2
        )
        kpis = overview["kpis"]
        self.assertEqual(kpis["total_orders"], sql_total)
        self.assertEqual(kpis["completed_orders"], sql_completed)
        self.assertEqual(kpis["on_time_rate"], sql_on_time_rate)
        self.assertEqual(kpis["active_disputes"], sql_active_disputes)
        self.assertEqual(kpis["insurance_pool_balance"], sql_insurance)
        self.assertEqual(kpis["platform_fee_total"], sql_platform)
        self.assertEqual(kpis["active_orders"], sql_active_orders)
        # design/05 重置基线冻结值。
        self.assertEqual(
            kpis,
            {
                "total_orders": 16,
                "completed_orders": 7,
                "on_time_rate": 85.7,
                "active_disputes": 1,
                "insurance_pool_balance": 20.58,
                "platform_fee_total": 1.09,
                "active_orders": 8,
            },
        )

        # 24h 趋势：固定 24 项、小时升序；重置后 created 合计 16、completed 合计 7。
        trends = overview["trends_24h"]
        self.assertEqual(len(trends), 24)
        for item in trends:
            self.assertRegex(item["hour"], r"^\d{2}:00$")
            self.assertIsInstance(item["created_count"], int)
            self.assertIsInstance(item["completed_count"], int)
            self.assertGreaterEqual(item["created_count"], 0)
            self.assertGreaterEqual(item["completed_count"], 0)
        hours = [item["hour"] for item in trends]
        self.assertEqual(len(set(hours)), 24)
        for index in range(23):
            previous = int(hours[index][:2])
            following = int(hours[index + 1][:2])
            self.assertEqual((following - previous) % 24, 1, f"趋势小时不连续：{hours[index]} -> {hours[index + 1]}")
        self.assertEqual(sum(item["created_count"] for item in trends), 16)
        self.assertEqual(sum(item["created_count"] for item in trends), sql_total)
        self.assertEqual(sum(item["completed_count"] for item in trends), sql_completed)

        # 路线矩阵 4×6、总数 16，且与 SQL 分组一致。
        route_matrix = overview["route_matrix"]
        pickups = route_matrix["pickups"]
        drops = route_matrix["drops"]
        matrix = route_matrix["matrix"]
        self.assertEqual([item["location_id"] for item in pickups], [1, 2, 3, 4])
        self.assertEqual([item["location_id"] for item in drops], [5, 6, 7, 8, 9, 10])
        self.assertEqual(len(pickups), 4)
        self.assertEqual(len(drops), 6)
        self.assertEqual(len(matrix), 4)
        for row in matrix:
            self.assertEqual(len(row), 6)
        self.assertEqual(sum(sum(row) for row in matrix), 16)
        sql_route_counts = {
            (int(row["pickup_loc_id"]), int(row["drop_loc_id"])): int(row["cnt"])
            for row in self.fetch_all(
                "SELECT pickup_loc_id, drop_loc_id, COUNT(*) AS cnt FROM orders GROUP BY pickup_loc_id, drop_loc_id"
            )
        }
        for i, pickup in enumerate(pickups):
            for j, drop in enumerate(drops):
                self.assertEqual(
                    matrix[i][j],
                    sql_route_counts.get((pickup["location_id"], drop["location_id"]), 0),
                    f"矩阵单元格 ({pickup['location_id']},{drop['location_id']}) 与 SQL 不一致",
                )
        top_routes = route_matrix["top_routes"]
        self.assertTrue(top_routes)
        self.assertLessEqual(len(top_routes), 10)
        counts = [route["order_count"] for route in top_routes]
        self.assertEqual(counts, sorted(counts, reverse=True))
        self.assertEqual(sum(counts), 16)
        for route in top_routes:
            self.assertIn("pickup_name", route)
            self.assertIn("drop_name", route)
            self.assertIn("total_fee", route)

        # 骑手榜：run_top 4 单、总收益 11.52；逐项与 SQL 聚合一致。
        rider_top = overview["rider_top"]
        self.assertTrue(rider_top)
        top_entry = next(item for item in rider_top if item["student_no"] == "run_top")
        self.assertEqual(top_entry["user_id"], int(self.db_user("run_top")["id"]))
        self.assertEqual(top_entry["name"], "陈学长")
        self.assertEqual(top_entry["credit_score"], 95)
        self.assertEqual(top_entry["completed_orders"], 4)
        self.assertAlmostEqual(top_entry["total_income"], 11.52, places=2)
        self.assertEqual(top_entry["on_time_rate"], 100.0)
        self.assertEqual(rider_top[0]["user_id"], top_entry["user_id"])
        for entry in rider_top:
            user_id = entry["user_id"]
            sql_rider_completed = int(
                self.scalar(
                    "SELECT COUNT(*) FROM orders WHERE runner_id = ? AND status = 'COMPLETED'", (user_id,)
                )
            )
            sql_rider_income = round(
                float(
                    self.scalar(
                        "SELECT COALESCE(SUM(runner_income), 0.0) FROM orders WHERE runner_id = ? AND status IN ('COMPLETED','RESOLVED_RELEASE')",
                        (user_id,),
                    )
                ),
                2,
            )
            sql_rider_on_time = int(
                self.scalar(
                    "SELECT COUNT(*) FROM orders WHERE runner_id = ? AND status = 'COMPLETED' AND delivered_at IS NOT NULL AND delivered_at <= deadline_at",
                    (user_id,),
                )
            )
            expected_rate = 0.0 if sql_rider_completed == 0 else round(sql_rider_on_time / sql_rider_completed * 100.0, 1)
            self.assertEqual(entry["completed_orders"], sql_rider_completed)
            self.assertAlmostEqual(entry["total_income"], sql_rider_income, places=2)
            self.assertEqual(entry["on_time_rate"], expected_rate)

        # 管理员流水：全量 39 条，字段集合与 design/05 2.11 一致。
        fund_transactions = overview["fund_transactions"]
        self.assertEqual(len(fund_transactions), 39)
        self.assertEqual(len(fund_transactions), int(self.scalar("SELECT COUNT(*) FROM fund_transactions")))
        expected_tx_keys = {
            "id",
            "order_id",
            "order_no",
            "user_id",
            "user_name",
            "account_scope",
            "tx_type",
            "amount",
            "balance_after",
            "remark",
            "created_at",
        }
        for tx in fund_transactions:
            self.assertEqual(set(tx.keys()), expected_tx_keys)
            self.assertIn(tx["account_scope"], ("user", "runner", "escrow", "platform", "insurance"))
            self.assertIsInstance(tx["amount"], (int, float))
            self.assertIsInstance(tx["balance_after"], (int, float))
        ordering = [(tx["created_at"], tx["id"]) for tx in fund_transactions]
        self.assertEqual(ordering, sorted(ordering, reverse=True))

        # 普通用户视角：仅本人流水、学号脱敏、KPI 与管理员一致。
        stu_token = self.demo_switch("stu_zhang")
        stu_id = int(self.db_user("stu_zhang")["id"])
        stu_resp = self.request(
            "GET", "/api/dashboard/overview", token=stu_token, expect_status=200
        )
        stu_overview = stu_resp.data
        self.assertNotIn("password_hash", stu_resp.text)
        self.assertEqual(stu_overview["viewer"], {"is_admin": False, "user_id": stu_id})
        self.assertEqual(stu_overview["kpis"], overview["kpis"])
        stu_tx = stu_overview["fund_transactions"]
        self.assertTrue(stu_tx)
        self.assertLessEqual(len(stu_tx), 20)
        for tx in stu_tx:
            self.assertEqual(tx["user_id"], stu_id, "普通用户流水仅应包含本人记录")
        sql_own_count = int(
            self.scalar("SELECT COUNT(*) FROM fund_transactions WHERE user_id = ?", (stu_id,))
        )
        self.assertEqual(len(stu_tx), min(sql_own_count, 20))
        approved_student_nos = {
            str(row["student_no"])
            for row in self.fetch_all("SELECT student_no FROM users WHERE runner_status = 'APPROVED'")
        }
        self.assertTrue(stu_overview["rider_top"])
        for entry in stu_overview["rider_top"]:
            self.assertEqual(entry["student_no"], f"{entry['student_no'][:4]}****")
            self.assertTrue(entry["student_no"].endswith("****"))
            self.assertNotIn(entry["student_no"], approved_student_nos)
        # 非管理员响应不得泄露骑手明文演示学号。
        for secret in ("run_top", "run_norm", "run_watch", "run_frozen", "stu_zhang"):
            self.assertNotIn(secret, stu_resp.text)
        self.assertIn("run_top", admin_resp.text)

    def test_tc12_double_reset_idempotency_and_token_invalidation(self) -> None:
        admin_token = self.demo_switch("admin01")
        stu_token = self.demo_switch("stu_zhang")
        self.request("GET", "/api/auth/me", token=admin_token, expect_status=200)

        # 先制造数据变更：新建 1 笔订单 → orders=17 / fund_transactions=40 / order_logs=56。
        created = self.request(
            "POST",
            "/api/orders",
            token=stu_token,
            body=order_payload(
                pickup_loc_id=1, drop_loc_id=5, package_size="SMALL", urgent_tip=0.0, pickup_code="R-001-01"
            ),
            expect_status=201,
        ).data
        mutated_order_id = created["id"]
        self.assertEqual(int(self.scalar("SELECT COUNT(*) FROM orders")), 17)
        self.assertEqual(int(self.scalar("SELECT COUNT(*) FROM fund_transactions")), 40)
        self.assertEqual(int(self.scalar("SELECT COUNT(*) FROM order_logs")), 56)

        # 第一次重置：响应 counts 与数据库 10 表基线一致，旧 Token 全部失效。
        first_counts = self.reset_demo(check_counts=True)["counts"]
        self.assertEqual(first_counts, BASELINE_TABLE_COUNTS)
        counts_after_first = self.table_counts()
        self.assertEqual(counts_after_first, BASELINE_TABLE_COUNTS)
        self.assertEqual(list(counts_after_first.values()), BASELINE_COUNT_SEQUENCE)
        self.assertEqual(self.order_status_counts(), BASELINE_ORDER_STATUS_COUNTS)
        for token in (admin_token, stu_token):
            self.request(
                "GET", "/api/auth/me", token=token, expect_status=401, expect_error="UNAUTHORIZED"
            )
            self.request(
                "GET", "/api/dashboard/overview", token=token, expect_status=401, expect_error="UNAUTHORIZED"
            )

        # 重置后重新登录可用；变更前创建的订单已被清除。
        fresh_admin_token = self.demo_switch("admin01")
        self.assertEqual(self.me(fresh_admin_token)["student_no"], "admin01")
        fresh_stu_token = self.demo_switch("stu_zhang")
        self.request(
            "GET",
            f"/api/orders/{mutated_order_id}",
            token=fresh_stu_token,
            expect_status=404,
            expect_error="NOT_FOUND",
        )

        # 第二次重置：行数/状态分布仍严格等于基线，第一次重置后签发的 Token 同样失效。
        second_resp = self.request("POST", "/api/demo/reset", expect_status=200)
        self.assertNotIn("password_hash", second_resp.text)
        second_data = second_resp.data
        self.assertIs(second_data["reset"], True)
        self.assertEqual(second_data["message"], "演示数据已重置")
        self.assertEqual(second_data["counts"], BASELINE_TABLE_COUNTS)
        counts_after_second = self.table_counts()
        self.assertEqual(counts_after_second, BASELINE_TABLE_COUNTS)
        self.assertEqual(list(counts_after_second.values()), [8, 10, 16, 5, 39, 21, 7, 1, 55, 1])
        self.assertEqual(self.order_status_counts(), BASELINE_ORDER_STATUS_COUNTS)
        for token in (fresh_admin_token, fresh_stu_token):
            self.request(
                "GET", "/api/auth/me", token=token, expect_status=401, expect_error="UNAUTHORIZED"
            )

        # 两次重置后的关键演示数据恢复初始值，且不存在未销毁的终态取件码。
        self.assertAlmostEqual(float(self.db_user("run_top")["balance"]), 150.0, places=2)
        self.assertEqual(int(self.db_user("run_top")["credit_score"]), 95)
        self.assertAlmostEqual(float(self.db_user("stu_zhang")["balance"]), 120.0, places=2)
        self.assertEqual(int(self.db_user("stu_zhang")["credit_score"]), 88)
        self.assertEqual(
            int(
                self.scalar(
                    "SELECT COUNT(*) FROM orders WHERE pickup_code != '' AND status IN ('COMPLETED','CANCELLED','RESOLVED_REFUND','RESOLVED_RELEASE')"
                )
            ),
            0,
        )
        self.assertEqual(
            int(self.scalar("SELECT COUNT(*) FROM disputes WHERE status = 'OPEN'")), 1
        )

        # 再次登录并确认看板恢复到重置基线 KPI。
        final_admin_token = self.demo_switch("admin01")
        final_overview = self.request(
            "GET", "/api/dashboard/overview", token=final_admin_token, expect_status=200
        ).data
        self.assertEqual(final_overview["kpis"]["total_orders"], 16)
        self.assertEqual(final_overview["kpis"]["completed_orders"], 7)
        self.assertEqual(final_overview["kpis"]["on_time_rate"], 85.7)
        self.assertEqual(final_overview["kpis"]["active_disputes"], 1)
        self.assertEqual(final_overview["kpis"]["insurance_pool_balance"], 20.58)
        self.assertEqual(final_overview["kpis"]["platform_fee_total"], 1.09)
        self.assertEqual(final_overview["kpis"]["active_orders"], 8)


__all__ = [
    "Tc10TimeoutDelayTest",
    "Tc11DisputeTest",
    "Tc12DashboardTest",
]
