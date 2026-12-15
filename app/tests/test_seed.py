"""seed 确定性演示数据基线测试。

覆盖 design/02 第四节与 design/05 第九节冻结口径：
10 表行数、订单状态分布、信用账链、资金账链与资金池、终态取件码销毁、
顺路评分基线以及 reset 幂等。
"""

from __future__ import annotations

import unittest

from app.seed import reset_demo_database
from app.tests.helpers import (
    ACTIVE_ORDER_STATUSES,
    TABLE_NAMES,
    TERMINAL_ORDER_STATUSES,
    IsolatedDatabaseTestCase,
)

EXPECTED_TABLE_COUNTS = {
    "users": 8,
    "campus_locations": 10,
    "orders": 16,
    "runner_applications": 5,
    "fund_transactions": 39,
    "credit_logs": 21,
    "reviews": 7,
    "disputes": 1,
    "order_logs": 55,
    "pricing_rules": 1,
}

EXPECTED_ORDER_STATUS_COUNTS = {
    "PENDING": 4,
    "ACCEPTED": 1,
    "PICKED_UP": 1,
    "DELIVERED": 1,
    "DISPUTED": 1,
    "COMPLETED": 7,
    "CANCELLED": 1,
}

# student_no: (role, runner_status, credit_score, balance, pickup_id, drop_id)
DEMO_USER_EXPECTATIONS = {
    "admin01": ("admin", "NONE", 100, 0.0, None, None),
    "stu_zhang": ("user", "NONE", 88, 120.0, None, None),
    "stu_li": ("user", "PENDING", 85, 95.0, None, None),
    "stu_low": ("user", "NONE", 55, 60.0, None, None),
    "run_top": ("user", "APPROVED", 95, 150.0, 1, 5),
    "run_norm": ("user", "APPROVED", 85, 110.0, 2, 7),
    "run_watch": ("user", "APPROVED", 72, 80.0, 3, 8),
    "run_frozen": ("user", "APPROVED", 52, 50.0, 4, 9),
}


class SeedCountsAndUsersTests(IsolatedDatabaseTestCase):
    """10 表行数、订单状态分布与预置演示账号基线。"""

    def test_ten_table_row_counts(self):
        actual_tables = {
            row[0]
            for row in self.conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        }
        self.assertEqual(actual_tables, set(TABLE_NAMES))
        self.assertEqual(len(TABLE_NAMES), 10)
        self.assertEqual(self.table_counts(), EXPECTED_TABLE_COUNTS)

    def test_order_status_distribution(self):
        self.assertEqual(self.order_status_counts(), EXPECTED_ORDER_STATUS_COUNTS)
        self.assertEqual(sum(self.order_status_counts().values()), 16)
        # 预置历史不含仲裁终态，由演示时管理员裁决产生
        self.assertNotIn("RESOLVED_REFUND", self.order_status_counts())
        self.assertNotIn("RESOLVED_RELEASE", self.order_status_counts())

    def test_demo_accounts_baseline(self):
        rows = self.conn.execute("SELECT * FROM users ORDER BY id").fetchall()
        self.assertEqual(len(rows), 8)
        self.assertEqual([row["student_no"] for row in rows], list(DEMO_USER_EXPECTATIONS))
        for row in rows:
            role, runner_status, credit, balance, pickup_id, drop_id = DEMO_USER_EXPECTATIONS[
                row["student_no"]
            ]
            with self.subTest(student_no=row["student_no"]):
                self.assertEqual(row["role"], role)
                self.assertEqual(row["runner_status"], runner_status)
                self.assertEqual(row["credit_score"], credit)
                self.assertAlmostEqual(float(row["balance"]), balance, places=2)
                self.assertEqual(row["is_demo"], 1)
                self.assertEqual(row["preferred_pickup_id"], pickup_id)
                self.assertEqual(row["preferred_drop_id"], drop_id)
                self.assertTrue(str(row["password_hash"]).startswith("pbkdf2_sha256$"))


class SeedCreditLogTests(IsolatedDatabaseTestCase):
    """信用分账链：最新一条 score_after 回落到 users.credit_score。"""

    def _credit_logs(self, user_id: int):
        return self.conn.execute(
            "SELECT id, user_id, order_id, delta, score_after, reason "
            "FROM credit_logs WHERE user_id = ? ORDER BY id ASC",
            (user_id,),
        ).fetchall()

    def test_latest_credit_log_matches_user_credit_score(self):
        users = self.conn.execute(
            "SELECT id, student_no, credit_score FROM users ORDER BY id"
        ).fetchall()
        for user in users:
            with self.subTest(student_no=user["student_no"]):
                latest = self.conn.execute(
                    "SELECT delta, score_after FROM credit_logs "
                    "WHERE user_id = ? ORDER BY id DESC LIMIT 1",
                    (user["id"],),
                ).fetchone()
                self.assertIsNotNone(latest, "每个演示账号都应有至少一条信用基线日志")
                self.assertEqual(latest["score_after"], user["credit_score"])

    def test_credit_logs_are_continuous(self):
        users = self.conn.execute(
            "SELECT id, student_no, credit_score FROM users ORDER BY id"
        ).fetchall()
        for user in users:
            logs = self._credit_logs(user["id"])
            with self.subTest(student_no=user["student_no"]):
                self.assertTrue(logs)
                previous = None
                for log in logs:
                    self.assertGreaterEqual(log["score_after"], 0)
                    self.assertLessEqual(log["score_after"], 100)
                    if previous is not None:
                        self.assertEqual(
                            log["score_after"],
                            previous + log["delta"],
                            f"信用日志 #{log['id']} 的 score_after 与上一条 + delta 不一致",
                        )
                    previous = log["score_after"]
                self.assertEqual(previous, user["credit_score"])

    def test_run_top_credit_chain_87_to_95(self):
        run_top = self.fetch_user("run_top")
        self.assertEqual(run_top["credit_score"], 95)
        logs = self._credit_logs(run_top["id"])
        self.assertEqual(len(logs), 9)
        self.assertEqual([log["score_after"] for log in logs], list(range(87, 96)))
        self.assertEqual([log["delta"] for log in logs], [2] + [1] * 8)
        # 基线日志无关联订单；其后 8 次 +1 = 4 个历史订单 × (按期 +1 + 好评 +1)
        self.assertIsNone(logs[0]["order_id"])
        event_logs = logs[1:]
        self.assertEqual(len(event_logs), 8)
        self.assertTrue(all(log["order_id"] is not None for log in event_logs))
        self.assertEqual(len({log["order_id"] for log in event_logs}), 4)
        for order_id in {log["order_id"] for log in event_logs}:
            pair = [log for log in event_logs if log["order_id"] == order_id]
            self.assertEqual([log["delta"] for log in pair], [1, 1])
        reasons = [log["reason"] for log in event_logs]
        self.assertEqual(reasons.count("按时送达核验结算"), 4)
        self.assertEqual(reasons.count("发单人好评奖励"), 4)

    def test_other_runner_and_low_credit_chain_endpoints(self):
        expectations = {
            # run_norm：基线 -4 到 81，再 2 次按期 +1 与 2 次好评 +1 到 85
            "run_norm": ([81, 82, 83, 84, 85], [-4, 1, 1, 1, 1]),
            # run_watch：基线 -5 到 80，再 1 次超时 -8 到 72
            "run_watch": ([80, 72], [-5, -8]),
        }
        for student_no, (scores, deltas) in expectations.items():
            with self.subTest(student_no=student_no):
                user = self.fetch_user(student_no)
                logs = self._credit_logs(user["id"])
                self.assertEqual([log["score_after"] for log in logs], scores)
                self.assertEqual([log["delta"] for log in logs], deltas)
                self.assertEqual(user["credit_score"], scores[-1])
                self.assertEqual(logs[-1]["score_after"], scores[-1])

        for student_no, score in (("run_frozen", 52), ("stu_low", 55)):
            with self.subTest(student_no=student_no):
                user = self.fetch_user(student_no)
                logs = self._credit_logs(user["id"])
                self.assertEqual(user["credit_score"], score)
                self.assertEqual(len(logs), 1)
                self.assertEqual(logs[0]["score_after"], score)
                self.assertIsNone(logs[0]["order_id"])

    def test_completed_orders_on_time_rate_and_reviews(self):
        completed = self.conn.execute(
            "SELECT * FROM orders WHERE status = 'COMPLETED' ORDER BY id"
        ).fetchall()
        self.assertEqual(len(completed), 7)
        on_time = [
            order
            for order in completed
            if order["delivered_at"] is not None
            and order["delivered_at"] <= order["deadline_at"]
        ]
        late = [
            order
            for order in completed
            if order["delivered_at"] is not None
            and order["delivered_at"] > order["deadline_at"]
        ]
        self.assertEqual(len(on_time), 6)
        self.assertEqual(len(late), 1)

        reviews = self.conn.execute(
            """
            SELECT r.*, o.status AS order_status, o.creator_id AS order_creator_id,
                   o.runner_id AS order_runner_id
            FROM reviews r JOIN orders o ON o.id = r.order_id
            ORDER BY r.id
            """
        ).fetchall()
        self.assertEqual(len(reviews), 7)
        self.assertEqual(sum(1 for review in reviews if review["credit_delta"] == 1), 6)
        self.assertEqual(sum(1 for review in reviews if review["credit_delta"] == 0), 1)
        self.assertEqual(sorted(review["rating"] for review in reviews), [3, 5, 5, 5, 5, 5, 5])
        self.assertEqual({review["order_id"] for review in reviews}, {order["id"] for order in completed})
        for review in reviews:
            with self.subTest(review_id=review["id"]):
                self.assertEqual(review["order_status"], "COMPLETED")
                self.assertEqual(review["reviewer_id"], review["order_creator_id"])
                self.assertEqual(review["target_user_id"], review["order_runner_id"])
                self.assertEqual(
                    review["credit_delta"], 1 if review["rating"] >= 4 else 0
                )

        # 唯一超时订单对应 3 星、credit_delta=0 的评价
        late_ids = {order["id"] for order in late}
        late_reviews = [review for review in reviews if review["order_id"] in late_ids]
        self.assertEqual(len(late_reviews), 1)
        self.assertEqual(late_reviews[0]["rating"], 3)
        self.assertEqual(late_reviews[0]["credit_delta"], 0)

        # 6 次好评 +1 均已写入 credit_logs
        review_credit_rows = self.conn.execute(
            "SELECT COUNT(*) FROM credit_logs WHERE reason = '发单人好评奖励' AND delta = 1"
        ).fetchone()[0]
        self.assertEqual(review_credit_rows, 6)


class SeedFundLedgerTests(IsolatedDatabaseTestCase):
    """资金托管、骑手结算与平台/保障金池平账基线。"""

    def _user_balance_events(self, user_id: int):
        return self.conn.execute(
            """
            SELECT id, tx_type, amount, balance_after, created_at
            FROM fund_transactions
            WHERE user_id = ?
              AND tx_type IN ('ESCROW_FREEZE', 'ESCROW_REFUND', 'RUNNER_SETTLE')
            ORDER BY created_at ASC, id ASC
            """,
            (user_id,),
        ).fetchall()

    def test_user_balance_ledger_chains_and_equals_user_balance(self):
        users = self.conn.execute(
            "SELECT id, student_no, balance FROM users ORDER BY id"
        ).fetchall()
        explicit_last_settle = {}
        for user in users:
            with self.subTest(student_no=user["student_no"]):
                events = self._user_balance_events(user["id"])
                settle_or_refund = [
                    event
                    for event in events
                    if event["tx_type"] in ("RUNNER_SETTLE", "ESCROW_REFUND")
                ]

                # 1) 骑手结算/退款行按 (created_at, id) 顺序连续滚动
                previous_balance = None
                for event in settle_or_refund:
                    if previous_balance is not None:
                        self.assertAlmostEqual(
                            float(event["balance_after"]),
                            round(previous_balance + float(event["amount"]), 2),
                            places=2,
                            msg=f"{user['student_no']} 流水 #{event['id']} balance_after 不连续",
                        )
                    previous_balance = float(event["balance_after"])

                # 2) 叠加托管冻结事件完整回放可用余额，逐笔核对 settle/refund 的 balance_after
                net_flow = 0.0
                for event in events:
                    amount = float(event["amount"])
                    net_flow += -amount if event["tx_type"] == "ESCROW_FREEZE" else amount
                opening = round(float(user["balance"]) - round(net_flow, 2), 2)
                self.assertGreaterEqual(opening, 0.0, "隐含期初余额不能为负")
                running = opening
                for event in events:
                    amount = float(event["amount"])
                    delta = -amount if event["tx_type"] == "ESCROW_FREEZE" else amount
                    running = round(running + delta, 2)
                    if event["tx_type"] in ("RUNNER_SETTLE", "ESCROW_REFUND"):
                        self.assertAlmostEqual(
                            float(event["balance_after"]),
                            running,
                            places=2,
                            msg=(
                                f"{user['student_no']} 流水 #{event['id']} 的 balance_after "
                                "不等于该事件后的可用余额"
                            ),
                        )
                self.assertAlmostEqual(
                    running,
                    float(user["balance"]),
                    places=2,
                    msg=f"{user['student_no']} 流水回放期末余额不等于 users.balance",
                )
                if settle_or_refund:
                    explicit_last_settle[user["student_no"]] = float(
                        settle_or_refund[-1]["balance_after"]
                    )

        # 预置骑手收款账号最后一条结算流水（同时等于 users.balance）
        self.assertEqual(
            set(explicit_last_settle),
            {"run_top", "run_norm", "run_watch", "stu_low"},
        )
        self.assertAlmostEqual(explicit_last_settle["run_top"], 150.0, places=2)
        self.assertAlmostEqual(explicit_last_settle["run_norm"], 110.0, places=2)
        self.assertAlmostEqual(explicit_last_settle["run_watch"], 80.0, places=2)
        for student_no, expected in (("run_top", 150.0), ("run_norm", 110.0), ("run_watch", 80.0)):
            self.assertAlmostEqual(float(self.fetch_user(student_no)["balance"]), expected, places=2)

    def test_pool_balances_and_escrow_totals(self):
        def scalar(sql: str, params=()) -> float:
            return float(self.conn.execute(sql, params).fetchone()[0] or 0.0)

        insurance_total = scalar(
            "SELECT COALESCE(SUM(amount), 0.0) FROM fund_transactions WHERE account_scope = 'insurance'"
        )
        platform_total = scalar(
            "SELECT COALESCE(SUM(amount), 0.0) FROM fund_transactions WHERE account_scope = 'platform'"
        )
        freeze_total = scalar(
            "SELECT COALESCE(SUM(amount), 0.0) FROM fund_transactions WHERE tx_type = 'ESCROW_FREEZE'"
        )
        active_placeholders = ",".join("?" for _ in ACTIVE_ORDER_STATUSES)
        active_fee_total = scalar(
            f"SELECT COALESCE(SUM(total_fee), 0.0) FROM orders WHERE status IN ({active_placeholders})",
            ACTIVE_ORDER_STATUSES,
        )
        terminal_placeholders = ",".join("?" for _ in TERMINAL_ORDER_STATUSES)
        terminal_fee_total = scalar(
            f"SELECT COALESCE(SUM(total_fee), 0.0) FROM orders WHERE status IN ({terminal_placeholders})",
            TERMINAL_ORDER_STATUSES,
        )

        self.assertAlmostEqual(insurance_total, 20.58, places=2)
        self.assertAlmostEqual(platform_total, 1.09, places=2)
        self.assertAlmostEqual(freeze_total, 58.50, places=2)
        self.assertAlmostEqual(active_fee_total, 27.50, places=2)
        # 托管冻结净额（冻结总额 - 终态订单总额）等于未完结订单总额
        self.assertAlmostEqual(
            round(freeze_total - terminal_fee_total, 2), active_fee_total, places=2
        )

        # 平台池与保障金池逐笔 balance_after 连续，期末等于流水合计
        for scope, expected in (("platform", 1.09), ("insurance", 20.58)):
            with self.subTest(scope=scope):
                rows = self.conn.execute(
                    "SELECT id, amount, balance_after FROM fund_transactions "
                    "WHERE account_scope = ? ORDER BY created_at ASC, id ASC",
                    (scope,),
                ).fetchall()
                self.assertTrue(rows)
                running = 0.0
                for row in rows:
                    running = round(running + float(row["amount"]), 2)
                    self.assertAlmostEqual(
                        float(row["balance_after"]),
                        running,
                        places=2,
                        msg=f"{scope} 流水 #{row['id']} balance_after 不连续",
                    )
                self.assertAlmostEqual(running, expected, places=2)
                self.assertAlmostEqual(float(rows[-1]["balance_after"]), expected, places=2)

        # 初始保障金 20.00 元注入为该账户最早一笔流水
        initial = self.conn.execute(
            "SELECT * FROM fund_transactions WHERE account_scope = 'insurance' "
            "ORDER BY created_at ASC, id ASC LIMIT 1"
        ).fetchone()
        self.assertEqual(initial["tx_type"], "INSURANCE_IN")
        self.assertAlmostEqual(float(initial["amount"]), 20.0, places=2)
        self.assertAlmostEqual(float(initial["balance_after"]), 20.0, places=2)

        # 16 笔订单各有一笔金额等于订单总额的 ESCROW_FREEZE；当前 8 笔未完结订单
        self.assertEqual(
            self.conn.execute(
                "SELECT COUNT(*) FROM fund_transactions WHERE tx_type = 'ESCROW_FREEZE'"
            ).fetchone()[0],
            16,
        )
        matched = self.conn.execute(
            """
            SELECT COUNT(*)
            FROM orders o
            JOIN fund_transactions ft
              ON ft.order_id = o.id
             AND ft.tx_type = 'ESCROW_FREEZE'
             AND ABS(ft.amount - o.total_fee) < 0.005
            """
        ).fetchone()[0]
        self.assertEqual(matched, 16)
        active_count = self.conn.execute(
            f"SELECT COUNT(*) FROM orders WHERE status IN ({active_placeholders})",
            ACTIVE_ORDER_STATUSES,
        ).fetchone()[0]
        self.assertEqual(active_count, 8)

        # 平台抽成/保障金流水合计与历史 COMPLETED 订单落库费用一致
        fee_sums = self.conn.execute(
            "SELECT COALESCE(SUM(platform_fee), 0.0) AS pf, "
            "COALESCE(SUM(insurance_fee), 0.0) AS inf "
            "FROM orders WHERE status = 'COMPLETED'"
        ).fetchone()
        self.assertAlmostEqual(float(fee_sums["pf"]), 1.09, places=2)
        self.assertAlmostEqual(float(fee_sums["inf"]), 0.58, places=2)
        self.assertAlmostEqual(platform_total, float(fee_sums["pf"]), places=2)
        self.assertAlmostEqual(
            insurance_total, round(20.0 + float(fee_sums["inf"]), 2), places=2
        )

    def test_terminal_orders_have_pickup_code_destroyed(self):
        terminal_placeholders = ",".join("?" for _ in TERMINAL_ORDER_STATUSES)
        active_placeholders = ",".join("?" for _ in ACTIVE_ORDER_STATUSES)
        terminal_orders = self.conn.execute(
            f"SELECT * FROM orders WHERE status IN ({terminal_placeholders}) ORDER BY id",
            TERMINAL_ORDER_STATUSES,
        ).fetchall()
        active_orders = self.conn.execute(
            f"SELECT * FROM orders WHERE status IN ({active_placeholders}) ORDER BY id",
            ACTIVE_ORDER_STATUSES,
        ).fetchall()
        self.assertEqual(len(terminal_orders), 8)
        self.assertEqual(len(active_orders), 8)

        for order in terminal_orders:
            with self.subTest(order_id=order["id"], status=order["status"]):
                self.assertEqual(order["pickup_code"], "")
                self.assertTrue(order["pickup_code_masked"])
                self.assertIn("****", order["pickup_code_masked"])
                self.assertIsNotNone(order["completed_at"])

        for order in active_orders:
            with self.subTest(order_id=order["id"], status=order["status"]):
                self.assertNotEqual(order["pickup_code"], "")
                self.assertNotEqual(order["pickup_code"], order["pickup_code_masked"])
                self.assertIn("****", order["pickup_code_masked"])
                self.assertIsNone(order["completed_at"])

        # 所有订单的 4 位核验码保持完整（取件码才会在终态销毁）
        verify_codes = [
            row[0] for row in self.conn.execute("SELECT verify_code FROM orders").fetchall()
        ]
        self.assertEqual(len(verify_codes), 16)
        for code in verify_codes:
            self.assertTrue(isinstance(code, str) and len(code) == 4 and code.isdigit())

    def test_pending_lobby_scores_for_run_top(self):
        # 必须在 seed 重置后尽快执行：评分含 25 分钟配送时窗判断（seed 中订单相对当前时间生成）。
        from app.modules.m3_lobby import list_lobby

        run_top = self.fetch_user("run_top")
        lobby = list_lobby(self.conn, run_top)
        self.assertEqual(len(lobby), 4)
        self.assertEqual([item["status"] for item in lobby], ["PENDING"] * 4)
        self.assertEqual([item["match_score"] for item in lobby], [100, 60, 30, 10])
        # 与 seed 中 4 笔 PENDING 的 created_at ASC 顺序一致（id 1..4）
        self.assertEqual([item["id"] for item in lobby], [1, 2, 3, 4])
        scores = [item["match_score"] for item in lobby]
        self.assertEqual(scores, sorted(scores, reverse=True))
        for item in lobby:
            self.assertIsInstance(item["match_score"], int)
            self.assertIsInstance(item["match_reasons"], list)


class SeedResetIdempotencyTests(IsolatedDatabaseTestCase):
    """重复 reset 的确定性（幂等）与会话清理。"""

    def _reset_snapshot(self) -> dict:
        conn = self.conn
        return {
            "counts": self.table_counts(),
            "status_counts": self.order_status_counts(),
            "max_ids": {
                table: int(conn.execute(f"SELECT COALESCE(MAX(id), 0) FROM {table}").fetchone()[0])
                for table in TABLE_NAMES
            },
            "users": [
                tuple(row)
                for row in conn.execute(
                    "SELECT student_no, role, runner_status, credit_score, ROUND(balance, 2), "
                    "is_demo, preferred_pickup_id, preferred_drop_id FROM users ORDER BY id"
                ).fetchall()
            ],
            "orders": [
                tuple(row)
                for row in conn.execute(
                    "SELECT id, status, ROUND(total_fee, 2), pickup_code, pickup_code_masked, "
                    "verify_code FROM orders ORDER BY id"
                ).fetchall()
            ],
            "credit_logs": [
                tuple(row)
                for row in conn.execute(
                    "SELECT user_id, order_id, delta, score_after FROM credit_logs ORDER BY id"
                ).fetchall()
            ],
            "reviews": [
                tuple(row)
                for row in conn.execute(
                    "SELECT order_id, reviewer_id, target_user_id, rating, credit_delta "
                    "FROM reviews ORDER BY id"
                ).fetchall()
            ],
            "pool_totals": tuple(
                round(
                    float(
                        conn.execute(
                            "SELECT COALESCE(SUM(amount), 0.0) FROM fund_transactions "
                            "WHERE account_scope = ?",
                            (scope,),
                        ).fetchone()[0]
                    ),
                    2,
                )
                for scope in ("escrow", "platform", "insurance")
            ),
        }

    def test_consecutive_resets_are_idempotent(self):
        first = self._reset_snapshot()
        reset_demo_database(self.db_path, self.session_store)
        second = self._reset_snapshot()
        reset_demo_database(self.db_path)
        third = self._reset_snapshot()

        self.assertEqual(first["counts"], EXPECTED_TABLE_COUNTS)
        self.assertEqual(first["status_counts"], EXPECTED_ORDER_STATUS_COUNTS)
        self.assertEqual(first, second)
        self.assertEqual(first, third)

    def test_reset_clears_sessions_when_store_provided(self):
        stu_zhang = self.fetch_user("stu_zhang")
        token = self.session_store.issue(stu_zhang["id"])
        self.assertEqual(self.session_store.get_user_id(token), stu_zhang["id"])

        reset_demo_database(self.db_path, self.session_store)

        self.assertIsNone(self.session_store.get_user_id(token))
        self.assertEqual(self.table_counts(), EXPECTED_TABLE_COUNTS)


if __name__ == "__main__":
    unittest.main()
