"""M1 认证、骑手申请审核、信用审计与偏好配置基线测试。

直接调用 app.modules.m1_auth_credit 的业务函数，使用独立临时 SQLite 库，
不依赖 HTTP 服务层、当前时间或共享的默认数据库。
"""

from __future__ import annotations

import json
import unittest

from app.auth import serialize_user
from app.config import DEMO_PASSWORD, get_credit_tier
from app.modules.m1_auth_credit import (
    get_my_credit_logs,
    get_my_runner_applications,
    list_demo_accounts,
    list_runner_applications_admin,
    login_user,
    register_user,
    review_runner_application,
    submit_runner_application,
    switch_demo_account,
    update_preferences,
)
from app.tests.helpers import IsolatedDatabaseTestCase

# design/05 第 2.1 节 User 字段全集（且不得包含 password_hash）。
EXPECTED_USER_KEYS = {
    "id",
    "student_no",
    "name",
    "role",
    "runner_status",
    "credit_score",
    "credit_tier",
    "max_active_orders",
    "is_high_credit",
    "balance",
    "preferred_pickup_id",
    "preferred_drop_id",
    "is_demo",
    "active_runner_orders",
    "active_creator_orders",
    "created_at",
}

# design/05 第 2.9 节 RunnerApplication 字段全集。
EXPECTED_APPLICATION_KEYS = {
    "id",
    "user_id",
    "student_no",
    "user_name",
    "real_name",
    "id_card_masked",
    "apply_note",
    "status",
    "reject_reason",
    "reviewed_by",
    "reviewed_by_name",
    "created_at",
    "reviewed_at",
    "credit_score",
    "runner_status",
}

# design/05 第 2.10 节 CreditLog 字段（order_no 为关联查询字段）。
EXPECTED_CREDIT_LOG_KEYS = {
    "id",
    "user_id",
    "order_id",
    "order_no",
    "delta",
    "score_after",
    "reason",
    "created_at",
}

DEMO_STUDENT_NOS = [
    "admin01",
    "stu_zhang",
    "stu_li",
    "stu_low",
    "run_top",
    "run_norm",
    "run_watch",
    "run_frozen",
]


class M1AuthTests(IsolatedDatabaseTestCase):
    """注册、登录、演示账号列表与演示切换。"""

    def test_register_user_success_creates_user_and_token(self):
        result = register_user(
            self.conn,
            self.session_store,
            {"student_no": "new_stu_001", "name": "新同学", "password": "Passw0rd!"},
        )
        self.assertEqual(set(result.keys()), {"token", "user"})
        self.assertIsInstance(result["token"], str)
        self.assertTrue(result["token"])

        user = result["user"]
        self.assertEqual(set(user.keys()), EXPECTED_USER_KEYS)
        self.assertEqual(user["student_no"], "new_stu_001")
        self.assertEqual(user["name"], "新同学")
        self.assertEqual(user["role"], "user")
        self.assertEqual(user["runner_status"], "NONE")
        self.assertEqual(user["credit_score"], 85)
        self.assertEqual(user["balance"], 100.0)
        self.assertIs(user["is_demo"], False)
        self.assertEqual(user["credit_tier"], "正常骑手")
        self.assertEqual(user["max_active_orders"], 2)
        self.assertIs(user["is_high_credit"], False)
        self.assertEqual(user["active_runner_orders"], 0)
        self.assertEqual(user["active_creator_orders"], 0)
        self.assertIsNone(user["preferred_pickup_id"])
        self.assertIsNone(user["preferred_drop_id"])
        self.assertNotIn("password_hash", user)

        row = self.fetch_user("new_stu_001")
        self.assertEqual(row["is_demo"], 0)
        self.assertEqual(row["credit_score"], 85)
        self.assertAlmostEqual(float(row["balance"]), 100.0, places=2)
        self.assertTrue(str(row["password_hash"]).startswith("pbkdf2_sha256$"))
        self.assertNotIn("Passw0rd!", row["password_hash"])

        # 注册同时写入信用基线日志
        logs = self.conn.execute(
            "SELECT * FROM credit_logs WHERE user_id = ? ORDER BY id", (row["id"],)
        ).fetchall()
        self.assertEqual(len(logs), 1)
        self.assertIsNone(logs[0]["order_id"])
        self.assertEqual(logs[0]["delta"], 0)
        self.assertEqual(logs[0]["score_after"], 85)

        self.assertEqual(self.session_store.get_user_id(result["token"]), row["id"])
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM users").fetchone()[0], 9)
        self.assert_conn_clean()

    def test_register_duplicate_student_no_conflict(self):
        first = register_user(
            self.conn,
            self.session_store,
            {"student_no": "dup_stu_001", "name": "重复同学", "password": "Passw0rd!"},
        )
        self.assertEqual(first["user"]["student_no"], "dup_stu_001")

        self.assert_app_error(
            409,
            "DUPLICATE_STUDENT_NO",
            register_user,
            self.conn,
            self.session_store,
            {"student_no": "dup_stu_001", "name": "另一人", "password": "Other#123"},
        )
        # 首尾空白会被去除后再查重
        self.assert_app_error(
            409,
            "DUPLICATE_STUDENT_NO",
            register_user,
            self.conn,
            self.session_store,
            {"student_no": "  dup_stu_001  ", "name": "另一人", "password": "Other#123"},
        )
        # 演示账号学号同样不可重复注册
        self.assert_app_error(
            409,
            "DUPLICATE_STUDENT_NO",
            register_user,
            self.conn,
            self.session_store,
            {"student_no": "stu_zhang", "name": "张同学", "password": "Demo@1234"},
        )
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM users").fetchone()[0], 9)
        self.assert_conn_clean()

    def test_register_rejects_missing_or_invalid_params(self):
        bad_payloads = [
            {},
            {"student_no": "stu_x", "name": "x"},
            {"student_no": "stu_x", "name": "x", "password": "123"},
            {"student_no": "", "name": "x", "password": "1234"},
            {"student_no": "stu_x", "name": "   ", "password": "1234"},
            {"name": "x", "password": "1234"},
            {"student_no": "stu_x", "password": "1234"},
            {"student_no": "stu_x", "name": "x", "password": ""},
        ]
        for payload in bad_payloads:
            with self.subTest(payload=payload):
                self.assert_app_error(
                    400,
                    "INVALID_PARAMS",
                    register_user,
                    self.conn,
                    self.session_store,
                    payload,
                )
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM users").fetchone()[0], 8)
        self.assert_conn_clean()

    def test_login_user_success_and_failure(self):
        # 演示账号使用统一演示口令正常登录
        result = login_user(
            self.conn,
            self.session_store,
            {"student_no": "stu_zhang", "password": DEMO_PASSWORD},
        )
        self.assertEqual(set(result.keys()), {"token", "user"})
        self.assertEqual(result["user"]["student_no"], "stu_zhang")
        self.assertEqual(result["user"]["credit_score"], 88)
        self.assertEqual(
            self.session_store.get_user_id(result["token"]), result["user"]["id"]
        )

        # 新注册账号用真实密码登录成功
        register_user(
            self.conn,
            self.session_store,
            {"student_no": "login_stu", "name": "登录同学", "password": "Login#123"},
        )
        login = login_user(
            self.conn,
            self.session_store,
            {"student_no": "login_stu", "password": "Login#123"},
        )
        self.assertEqual(login["user"]["student_no"], "login_stu")
        self.assertEqual(
            self.session_store.get_user_id(login["token"]), login["user"]["id"]
        )

        # 密码错误、账号不存在均为 401
        self.assert_app_error(
            401,
            "UNAUTHORIZED",
            login_user,
            self.conn,
            self.session_store,
            {"student_no": "stu_zhang", "password": "Wrong@1234"},
        )
        self.assert_app_error(
            401,
            "UNAUTHORIZED",
            login_user,
            self.conn,
            self.session_store,
            {"student_no": "ghost_stu", "password": DEMO_PASSWORD},
        )
        # 参数缺失 400
        for payload in ({}, {"student_no": "stu_zhang"}, {"password": DEMO_PASSWORD}):
            with self.subTest(payload=payload):
                self.assert_app_error(
                    400, "INVALID_PARAMS", login_user, self.conn, self.session_store, payload
                )
        self.assert_conn_clean()

    def test_demo_switch_allows_only_demo_accounts(self):
        for student_no in DEMO_STUDENT_NOS:
            with self.subTest(student_no=student_no):
                result = switch_demo_account(
                    self.conn, self.session_store, {"student_no": student_no}
                )
                expected = self.fetch_user(student_no)
                self.assertEqual(result["user"]["id"], expected["id"])
                self.assertEqual(result["user"]["student_no"], student_no)
                self.assertIs(result["user"]["is_demo"], True)
                self.assertEqual(
                    self.session_store.get_user_id(result["token"]), expected["id"]
                )

        # 新注册的 is_demo=0 普通账号禁止免密切换
        register_user(
            self.conn,
            self.session_store,
            {"student_no": "normal_stu", "name": "普通同学", "password": "Passw0rd!"},
        )
        self.assertEqual(self.fetch_user("normal_stu")["is_demo"], 0)
        self.assert_app_error(
            403,
            "DEMO_ONLY_SWITCH",
            switch_demo_account,
            self.conn,
            self.session_store,
            {"student_no": "normal_stu"},
        )
        self.assert_app_error(
            404,
            "NOT_FOUND",
            switch_demo_account,
            self.conn,
            self.session_store,
            {"student_no": "ghost_account"},
        )
        for payload in ({}, {"student_no": "   "}):
            with self.subTest(payload=payload):
                self.assert_app_error(
                    400,
                    "INVALID_PARAMS",
                    switch_demo_account,
                    self.conn,
                    self.session_store,
                    payload,
                )
        self.assert_conn_clean()

    def test_list_demo_accounts_returns_eight_sanitized_accounts(self):
        accounts = list_demo_accounts(self.conn)
        self.assertEqual(len(accounts), 8)
        self.assertEqual([account["student_no"] for account in accounts], DEMO_STUDENT_NOS)
        for account in accounts:
            with self.subTest(student_no=account["student_no"]):
                self.assertEqual(set(account.keys()), EXPECTED_USER_KEYS)
                self.assertNotIn("password_hash", account)
                self.assertIs(account["is_demo"], True)
        dumped = json.dumps(accounts, ensure_ascii=False)
        self.assertNotIn("password_hash", dumped)
        self.assertNotIn("pbkdf2", dumped)
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM users WHERE is_demo = 1").fetchone()[0],
            8,
        )


class M1RunnerApplicationTests(IsolatedDatabaseTestCase):
    """骑手申请提交、管理员审核与重复审核守卫。"""

    def _pending_seed_application(self):
        row = self.conn.execute(
            """
            SELECT ra.*, u.student_no, u.runner_status AS runner_status
            FROM runner_applications ra JOIN users u ON u.id = ra.user_id
            WHERE ra.status = 'PENDING' ORDER BY ra.id LIMIT 1
            """
        ).fetchone()
        self.assertIsNotNone(row)
        return row

    def test_submit_runner_application_guards(self):
        # 初始 stu_li 的申请为 PENDING，重复提交被拒
        stu_li = self.fetch_user("stu_li")
        self.assertEqual(stu_li["runner_status"], "PENDING")
        self.assert_app_error(
            409,
            "INVALID_STATE_TRANSITION",
            submit_runner_application,
            self.conn,
            stu_li,
            {
                "real_name": "李明哲",
                "id_card_masked": "3201********1024",
                "apply_note": "重复提交",
            },
        )
        # 已通过认证的骑手再次提交被拒
        run_top = self.fetch_user("run_top")
        self.assertEqual(run_top["runner_status"], "APPROVED")
        self.assert_app_error(
            409,
            "INVALID_STATE_TRANSITION",
            submit_runner_application,
            self.conn,
            run_top,
            {"real_name": "陈致远", "id_card_masked": "3201********0811"},
        )
        # 管理员不参与骑手申请
        admin = self.fetch_user("admin01")
        self.assert_app_error(
            403,
            "FORBIDDEN",
            submit_runner_application,
            self.conn,
            admin,
            {"real_name": "平台管理员", "id_card_masked": "3201********0000"},
        )
        # 缺少必填实名信息 400
        stu_zhang = self.fetch_user("stu_zhang")
        for payload in (
            {},
            {"real_name": "张同学"},
            {"id_card_masked": "3201********0000"},
            {"real_name": "   ", "id_card_masked": "3201********0000"},
            {"real_name": "张同学", "id_card_masked": "   "},
        ):
            with self.subTest(payload=payload):
                self.assert_app_error(
                    400,
                    "INVALID_PARAMS",
                    submit_runner_application,
                    self.conn,
                    stu_zhang,
                    payload,
                )
        # 失败调用不产生申请、不改变用户状态
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM runner_applications").fetchone()[0], 5
        )
        self.assertEqual(self.fetch_user("stu_li")["runner_status"], "PENDING")
        self.assertEqual(self.fetch_user("stu_zhang")["runner_status"], "NONE")
        self.assert_conn_clean()

    def test_admin_review_approves_seed_application_and_duplicate_review(self):
        admin = self.fetch_user("admin01")
        application = self._pending_seed_application()
        self.assertEqual(application["student_no"], "stu_li")
        self.assertEqual(application["runner_status"], "PENDING")

        reviewed = review_runner_application(
            self.conn, admin, application["id"], {"decision": "APPROVED"}
        )
        self.assertEqual(set(reviewed.keys()), EXPECTED_APPLICATION_KEYS)
        self.assertEqual(reviewed["id"], application["id"])
        self.assertEqual(reviewed["status"], "APPROVED")
        self.assertEqual(reviewed["reject_reason"], "")
        self.assertEqual(reviewed["reviewed_by"], admin["id"])
        self.assertEqual(reviewed["reviewed_by_name"], admin["name"])
        self.assertIsNotNone(reviewed["reviewed_at"])
        self.assertEqual(reviewed["student_no"], "stu_li")
        self.assertEqual(reviewed["runner_status"], "APPROVED")
        # users.runner_status 联动更新
        self.assertEqual(self.fetch_user("stu_li")["runner_status"], "APPROVED")

        # 重复审核 409，且不改变结果
        self.assert_app_error(
            409,
            "INVALID_STATE_TRANSITION",
            review_runner_application,
            self.conn,
            admin,
            application["id"],
            {"decision": "REJECTED", "reject_reason": "重复审核"},
        )
        row = self.conn.execute(
            "SELECT status, reject_reason, reviewed_by FROM runner_applications WHERE id = ?",
            (application["id"],),
        ).fetchone()
        self.assertEqual(row["status"], "APPROVED")
        self.assertEqual(row["reject_reason"], "")
        self.assertEqual(row["reviewed_by"], admin["id"])
        self.assertEqual(self.fetch_user("stu_li")["runner_status"], "APPROVED")

        # 审核通过后再次提交申请被拒
        self.assert_app_error(
            409,
            "INVALID_STATE_TRANSITION",
            submit_runner_application,
            self.conn,
            self.fetch_user("stu_li"),
            {"real_name": "李明哲", "id_card_masked": "3201********1024"},
        )
        self.assert_conn_clean()

    def test_new_user_application_reject_resubmit_approve_flow(self):
        register_user(
            self.conn,
            self.session_store,
            {"student_no": "apply_stu_001", "name": "申请同学", "password": "Passw0rd!"},
        )
        user = self.fetch_user("apply_stu_001")
        self.assertEqual(user["runner_status"], "NONE")

        # 1) 提交申请
        first = submit_runner_application(
            self.conn,
            user,
            {
                "real_name": "申请同学",
                "id_card_masked": "3201********0001",
                "apply_note": "每天中午往返东区驿站",
            },
        )
        self.assertEqual(set(first.keys()), EXPECTED_APPLICATION_KEYS)
        self.assertEqual(first["user_id"], user["id"])
        self.assertEqual(first["student_no"], "apply_stu_001")
        self.assertEqual(first["user_name"], "申请同学")
        self.assertEqual(first["real_name"], "申请同学")
        self.assertEqual(first["id_card_masked"], "3201********0001")
        self.assertEqual(first["apply_note"], "每天中午往返东区驿站")
        self.assertEqual(first["status"], "PENDING")
        self.assertEqual(first["reject_reason"], "")
        self.assertIsNone(first["reviewed_by"])
        self.assertIsNone(first["reviewed_by_name"])
        self.assertIsNone(first["reviewed_at"])
        self.assertEqual(first["credit_score"], 85)
        self.assertEqual(first["runner_status"], "PENDING")
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM runner_applications").fetchone()[0], 6
        )
        self.assertEqual(self.fetch_user("apply_stu_001")["runner_status"], "PENDING")

        # 审核中重复提交被拒
        self.assert_app_error(
            409,
            "INVALID_STATE_TRANSITION",
            submit_runner_application,
            self.conn,
            self.fetch_user("apply_stu_001"),
            {"real_name": "申请同学", "id_card_masked": "3201********0001"},
        )

        admin = self.fetch_user("admin01")
        pending = list_runner_applications_admin(self.conn, admin, "PENDING")
        self.assertTrue(all(item["status"] == "PENDING" for item in pending))
        self.assertIn(first["id"], [item["id"] for item in pending])

        # 2) 管理员驳回
        rejected = review_runner_application(
            self.conn,
            admin,
            first["id"],
            {"decision": "REJECTED", "reject_reason": "证件信息不清晰"},
        )
        self.assertEqual(rejected["status"], "REJECTED")
        self.assertEqual(rejected["reject_reason"], "证件信息不清晰")
        self.assertEqual(rejected["reviewed_by"], admin["id"])
        self.assertIsNotNone(rejected["reviewed_at"])
        self.assertEqual(rejected["runner_status"], "REJECTED")
        self.assertEqual(self.fetch_user("apply_stu_001")["runner_status"], "REJECTED")

        # 3) 被驳回后重新提交
        second = submit_runner_application(
            self.conn,
            self.fetch_user("apply_stu_001"),
            {
                "real_name": "申请同学",
                "id_card_masked": "3201********0001",
                "apply_note": "补充清晰证件照片",
            },
        )
        self.assertGreater(second["id"], first["id"])
        self.assertEqual(second["status"], "PENDING")
        self.assertEqual(second["runner_status"], "PENDING")
        self.assertEqual(self.fetch_user("apply_stu_001")["runner_status"], "PENDING")
        mine = get_my_runner_applications(self.conn, self.fetch_user("apply_stu_001"))
        self.assertEqual([item["id"] for item in mine], [second["id"], first["id"]])
        self.assertEqual([item["status"] for item in mine], ["PENDING", "REJECTED"])

        # 4) 管理员通过
        approved = review_runner_application(
            self.conn, admin, second["id"], {"decision": "APPROVED"}
        )
        self.assertEqual(approved["status"], "APPROVED")
        self.assertEqual(approved["reject_reason"], "")
        self.assertEqual(approved["runner_status"], "APPROVED")
        self.assertEqual(self.fetch_user("apply_stu_001")["runner_status"], "APPROVED")
        mine = get_my_runner_applications(self.conn, self.fetch_user("apply_stu_001"))
        self.assertEqual([item["status"] for item in mine], ["APPROVED", "REJECTED"])

        # 重复审核 409
        self.assert_app_error(
            409,
            "INVALID_STATE_TRANSITION",
            review_runner_application,
            self.conn,
            admin,
            second["id"],
            {"decision": "REJECTED"},
        )
        # 通过后不能再次提交
        self.assert_app_error(
            409,
            "INVALID_STATE_TRANSITION",
            submit_runner_application,
            self.conn,
            self.fetch_user("apply_stu_001"),
            {"real_name": "申请同学", "id_card_masked": "3201********0001"},
        )
        # seed 5 条 + 新用户 2 条
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM runner_applications").fetchone()[0], 7
        )
        self.assert_conn_clean()

    def test_admin_application_list_filters_and_review_guards(self):
        admin = self.fetch_user("admin01")
        stu_zhang = self.fetch_user("stu_zhang")

        all_apps = list_runner_applications_admin(self.conn, admin)
        self.assertEqual(len(all_apps), 5)
        for application in all_apps:
            self.assertTrue(EXPECTED_APPLICATION_KEYS <= set(application.keys()))
        # PENDING 优先，其余按 id DESC
        self.assertEqual(all_apps[0]["status"], "PENDING")
        self.assertEqual(all_apps[0]["student_no"], "stu_li")
        self.assertTrue(all(item["status"] == "APPROVED" for item in all_apps[1:]))

        approved = list_runner_applications_admin(self.conn, admin, "APPROVED")
        self.assertEqual([item["status"] for item in approved], ["APPROVED"] * 4)
        self.assertEqual(list_runner_applications_admin(self.conn, admin, "REJECTED"), [])
        pending = list_runner_applications_admin(self.conn, admin, "PENDING")
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["student_no"], "stu_li")

        # 非管理员不能查看或审核
        self.assert_app_error(
            403, "FORBIDDEN", list_runner_applications_admin, self.conn, stu_zhang
        )
        self.assert_app_error(
            403,
            "FORBIDDEN",
            review_runner_application,
            self.conn,
            stu_zhang,
            pending[0]["id"],
            {"decision": "APPROVED"},
        )
        # 审核参数非法 / 申请不存在
        self.assert_app_error(
            400,
            "INVALID_PARAMS",
            review_runner_application,
            self.conn,
            admin,
            pending[0]["id"],
            {"decision": "MAYBE"},
        )
        self.assert_app_error(
            400,
            "INVALID_PARAMS",
            review_runner_application,
            self.conn,
            admin,
            pending[0]["id"],
            {},
        )
        self.assert_app_error(
            404,
            "NOT_FOUND",
            review_runner_application,
            self.conn,
            admin,
            999999,
            {"decision": "APPROVED"},
        )
        # 失败调用不改变申请状态
        row = self.conn.execute(
            "SELECT status FROM runner_applications WHERE id = ?", (pending[0]["id"],)
        ).fetchone()
        self.assertEqual(row["status"], "PENDING")
        self.assertEqual(self.fetch_user("stu_li")["runner_status"], "PENDING")
        self.assert_conn_clean()


class M1CreditAndPreferenceTests(IsolatedDatabaseTestCase):
    """信用审计、顺路偏好部分更新与用户序列化脱敏。"""

    def test_get_my_credit_logs_returns_tier_info_and_logs(self):
        run_top = self.fetch_user("run_top")
        data = get_my_credit_logs(self.conn, run_top)
        self.assertEqual(set(data.keys()), {"credit_score", "tier_info", "logs"})
        self.assertEqual(data["credit_score"], 95)
        self.assertEqual(
            data["tier_info"],
            {"tier": "优质骑手", "max_active_orders": 3, "is_high_credit": True},
        )
        logs = data["logs"]
        self.assertEqual(len(logs), 9)
        ids = [log["id"] for log in logs]
        self.assertEqual(ids, sorted(ids, reverse=True))
        self.assertEqual(
            [log["score_after"] for log in logs],
            [95, 94, 93, 92, 91, 90, 89, 88, 87],
        )
        for log in logs:
            with self.subTest(log_id=log["id"]):
                self.assertTrue(EXPECTED_CREDIT_LOG_KEYS <= set(log.keys()))
                self.assertEqual(log["user_id"], run_top["id"])
        order_linked = [log for log in logs if log["order_id"] is not None]
        self.assertEqual(len(order_linked), 8)
        for log in order_linked:
            order_no = self.conn.execute(
                "SELECT order_no FROM orders WHERE id = ?", (log["order_id"],)
            ).fetchone()[0]
            self.assertEqual(log["order_no"], order_no)
        # 基线日志无关联订单
        self.assertIsNone(logs[-1]["order_id"])
        self.assertIsNone(logs[-1]["order_no"])

        # 其余档位权益
        for student_no, expected_tier in (
            ("run_frozen", {"tier": "冻结禁接", "max_active_orders": 0, "is_high_credit": False}),
            ("stu_zhang", {"tier": "正常骑手", "max_active_orders": 2, "is_high_credit": False}),
            ("run_watch", {"tier": "观察骑手", "max_active_orders": 1, "is_high_credit": False}),
        ):
            with self.subTest(student_no=student_no):
                user = self.fetch_user(student_no)
                other = get_my_credit_logs(self.conn, user)
                self.assertEqual(other["tier_info"], expected_tier)
                self.assertEqual(other["credit_score"], user["credit_score"])
                self.assertTrue(other["logs"])
                self.assertEqual(other["logs"][0]["score_after"], user["credit_score"])

    def test_update_preferences_partial_update_and_clear(self):
        run_top = self.fetch_user("run_top")
        self.assertEqual(run_top["preferred_pickup_id"], 1)
        self.assertEqual(run_top["preferred_drop_id"], 5)

        # 只传 preferred_pickup_id：preferred_drop_id 保持原值
        updated = update_preferences(self.conn, run_top, {"preferred_pickup_id": 2})
        self.assertEqual(updated["preferred_pickup_id"], 2)
        self.assertEqual(updated["preferred_drop_id"], 5)
        row = self.fetch_user("run_top")
        self.assertEqual((row["preferred_pickup_id"], row["preferred_drop_id"]), (2, 5))

        # 只传 preferred_drop_id：preferred_pickup_id 保持原值
        updated = update_preferences(
            self.conn, self.fetch_user("run_top"), {"preferred_drop_id": 7}
        )
        self.assertEqual((updated["preferred_pickup_id"], updated["preferred_drop_id"]), (2, 7))

        # 显式传 null 清空单个字段，另一个字段不变
        updated = update_preferences(
            self.conn, self.fetch_user("run_top"), {"preferred_drop_id": None}
        )
        self.assertEqual((updated["preferred_pickup_id"], updated["preferred_drop_id"]), (2, None))
        updated = update_preferences(
            self.conn, self.fetch_user("run_top"), {"preferred_pickup_id": None}
        )
        self.assertEqual((updated["preferred_pickup_id"], updated["preferred_drop_id"]), (None, None))
        row = self.fetch_user("run_top")
        self.assertIsNone(row["preferred_pickup_id"])
        self.assertIsNone(row["preferred_drop_id"])

        # 恢复一个字段后，组合请求里出现不存在点位应 404 且不产生部分更新
        update_preferences(self.conn, self.fetch_user("run_top"), {"preferred_pickup_id": 3})
        self.assert_app_error(
            404,
            "NOT_FOUND",
            update_preferences,
            self.conn,
            self.fetch_user("run_top"),
            {"preferred_pickup_id": 4, "preferred_drop_id": 9999},
        )
        row = self.fetch_user("run_top")
        self.assertEqual((row["preferred_pickup_id"], row["preferred_drop_id"]), (3, None))
        self.assert_app_error(
            404,
            "NOT_FOUND",
            update_preferences,
            self.conn,
            self.fetch_user("run_top"),
            {"preferred_drop_id": 9999},
        )
        # 非整数点位 ID 400
        self.assert_app_error(
            400,
            "INVALID_PARAMS",
            update_preferences,
            self.conn,
            self.fetch_user("run_top"),
            {"preferred_pickup_id": "not-a-number"},
        )
        row = self.fetch_user("run_top")
        self.assertEqual((row["preferred_pickup_id"], row["preferred_drop_id"]), (3, None))

        # 空 payload 保持原值
        updated = update_preferences(self.conn, self.fetch_user("run_top"), {})
        self.assertEqual((updated["preferred_pickup_id"], updated["preferred_drop_id"]), (3, None))
        self.assert_conn_clean()

    def test_serialize_user_fields_complete_without_password_hash(self):
        for student_no in DEMO_STUDENT_NOS:
            with self.subTest(student_no=student_no):
                row = self.fetch_user(student_no)
                data = serialize_user(self.conn, row)
                self.assertEqual(set(data.keys()), EXPECTED_USER_KEYS)
                self.assertNotIn("password_hash", data)
                self.assertEqual(data["id"], row["id"])
                self.assertEqual(data["student_no"], student_no)
                self.assertEqual(data["name"], row["name"])
                self.assertEqual(data["role"], row["role"])
                self.assertEqual(data["runner_status"], row["runner_status"])
                self.assertEqual(data["credit_score"], row["credit_score"])
                tier = get_credit_tier(row["credit_score"])
                self.assertEqual(data["credit_tier"], tier["tier"])
                self.assertEqual(data["max_active_orders"], tier["max_active_orders"])
                self.assertEqual(data["is_high_credit"], tier["is_high_credit"])
                self.assertEqual(data["balance"], round(float(row["balance"]), 2))
                self.assertEqual(data["preferred_pickup_id"], row["preferred_pickup_id"])
                self.assertEqual(data["preferred_drop_id"], row["preferred_drop_id"])
                self.assertIs(data["is_demo"], bool(row["is_demo"]))
                self.assertEqual(data["created_at"], row["created_at"])
                active_runner = self.conn.execute(
                    "SELECT COUNT(*) FROM orders WHERE runner_id = ? "
                    "AND status IN ('ACCEPTED', 'PICKED_UP', 'DELIVERED')",
                    (row["id"],),
                ).fetchone()[0]
                active_creator = self.conn.execute(
                    "SELECT COUNT(*) FROM orders WHERE creator_id = ? "
                    "AND status IN ('PENDING', 'ACCEPTED', 'PICKED_UP', 'DELIVERED', 'DISPUTED')",
                    (row["id"],),
                ).fetchone()[0]
                self.assertEqual(data["active_runner_orders"], active_runner)
                self.assertEqual(data["active_creator_orders"], active_creator)

        # 代表性在途单计数
        run_top_data = serialize_user(self.conn, self.fetch_user("run_top"))
        self.assertEqual(run_top_data["active_runner_orders"], 1)
        self.assertEqual(run_top_data["active_creator_orders"], 0)
        stu_zhang_data = serialize_user(self.conn, self.fetch_user("stu_zhang"))
        self.assertEqual(stu_zhang_data["active_runner_orders"], 0)
        self.assertEqual(stu_zhang_data["active_creator_orders"], 4)
        # 新注册用户 is_demo=False
        register_user(
            self.conn,
            self.session_store,
            {"student_no": "serialize_stu", "name": "序列化同学", "password": "Passw0rd!"},
        )
        new_user_data = serialize_user(self.conn, self.fetch_user("serialize_stu"))
        self.assertEqual(set(new_user_data.keys()), EXPECTED_USER_KEYS)
        self.assertIs(new_user_data["is_demo"], False)
        self.assertNotIn("password_hash", new_user_data)


if __name__ == "__main__":
    unittest.main()
