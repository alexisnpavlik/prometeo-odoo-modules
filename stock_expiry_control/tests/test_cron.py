from odoo.tests import tagged

from .common import ExpiryCommon


@tagged("post_install", "-at_install")
class TestCron(ExpiryCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        group = "stock_expiry_control.group_expiry_user"
        cls.resp_1 = cls._user_cls("exp_resp_1", group, cls.company)
        cls.resp_2 = cls._user_cls("exp_resp_2", group, cls.company)
        cls.activity_type = cls.env.ref("stock_expiry_control.mail_activity_type_expiry_review")

    @classmethod
    def _user_cls(cls, login, groups, companies):
        """Versión de clase de _user para usar en setUpClass."""
        return cls._user(cls, login, groups, companies)

    def _run_cron(self):
        self.env["stock.expiry.entry"]._cron_schedule_expiry_activities()

    def _review_activities(self, entry):
        return entry.activity_ids.filtered(lambda a: a.activity_type_id == self.activity_type)

    def test_cron_creates_one_per_responsible(self):
        self.company.expiry_responsible_ids = self.resp_1 | self.resp_2
        pending = self._entry(5)
        later = self._entry(40)
        self._run_cron()
        self.assertEqual(self._review_activities(pending).user_id, self.resp_1 | self.resp_2)
        self.assertEqual(self._review_activities(pending)[0].date_deadline, self.today)
        self.assertFalse(later.activity_ids)

    def test_cron_no_duplicates(self):
        self.company.expiry_responsible_ids = self.resp_1 | self.resp_2
        pending = self._entry(5)
        self._run_cron()
        self._run_cron()
        self.assertEqual(len(pending.activity_ids), 2)

    def test_cron_only_listed_responsibles(self):
        multi = self._user(
            "exp_multi", "stock_expiry_control.group_expiry_user", self.other_company | self.company
        )
        self.other_company.expiry_responsible_ids = multi
        self.company.expiry_responsible_ids = self.resp_1
        entry_a = self._entry(5)
        entry_b = self._entry(5, line=False, company=self.other_company)
        self._run_cron()
        self.assertEqual(entry_a.activity_ids.user_id, self.resp_1)
        self.assertEqual(entry_b.activity_ids.user_id, multi)

    def test_cron_skips_responsible_without_group(self):
        outsider = self._user("exp_outsider", "base.group_user", self.company)
        self.company.expiry_responsible_ids = self.resp_1 | outsider
        entry = self._entry(5)
        self._run_cron()
        self.assertEqual(entry.activity_ids.user_id, self.resp_1)

    def test_cron_no_responsibles_no_activities(self):
        self.company.expiry_responsible_ids = False
        entry = self._entry(5)
        self._run_cron()
        self.assertFalse(entry.activity_ids)
