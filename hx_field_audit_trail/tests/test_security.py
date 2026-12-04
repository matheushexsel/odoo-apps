from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import tagged

from .common import AuditCase


@tagged("post_install", "-at_install")
class TestSecurity(AuditCase):
    def test_logs_are_immutable(self):
        self._make_rule(fields=["name"])
        partner = self.env["res.partner"].create({"name": "Sam"})
        log = self._logs(partner)
        with self.assertRaises(UserError):
            log.write({"res_name": "tampered"})
        with self.assertRaises(UserError):
            log.line_ids.write({"new_value": "tampered"})
        with self.assertRaises(UserError):
            log.with_user(self.user_viewer).unlink()
        with self.assertRaises(UserError):
            log.line_ids.with_user(self.user_viewer).unlink()
        # a manager may purge
        log.with_user(self.user_manager).unlink()
        self.assertFalse(self._logs(partner))

    def test_access_rights(self):
        rule = self._make_rule(fields=["name"])
        partner = self.env["res.partner"].create({"name": "Tom"})
        log = self._logs(partner)
        # plain internal user: nothing
        with self.assertRaises(AccessError):
            log.with_user(self.user_internal).read(["res_name"])
        with self.assertRaises(AccessError):
            rule.with_user(self.user_internal).read(["name"])
        with self.assertRaises(AccessError):
            partner.with_user(self.user_internal).action_fat_history()
        # viewer: read only
        self.assertEqual(log.with_user(self.user_viewer).res_name, "Tom")
        self.assertEqual(log.line_ids.with_user(self.user_viewer).mapped("new_value"), ["Tom"])
        self.assertEqual(rule.with_user(self.user_viewer).name, rule.name)
        with self.assertRaises(AccessError):
            rule.with_user(self.user_viewer).write({"name": "x"})
        with self.assertRaises(AccessError):
            self.Rule.with_user(self.user_viewer).create({"name": "x", "model_id": self.partner_model.id, "all_fields": True})
        with self.assertRaises(AccessError):
            self.Log.with_user(self.user_viewer).create({"model_name": "res.partner", "res_id": 1, "action": "write"})
        # manager: configures rules
        rule.with_user(self.user_manager).write({"notes": "ok"})
        new_rule = self.Rule.with_user(self.user_manager).create({"name": "Users", "model_id": self.env["ir.model"]._get("res.users").id, "all_fields": True})
        self.assertTrue(new_rule.sudo().action_id)
        new_rule.with_user(self.user_manager).unlink()

    def test_multi_company_record_rule(self):
        self._make_rule(fields=["name"])
        company_a = self.env.company
        company_b = self.env["res.company"].create({"name": "Company B"})
        self.user_viewer.write({"company_ids": [(6, 0, [company_a.id])], "company_id": company_a.id})
        partner_a = self.env["res.partner"].create({"name": "In A", "company_id": company_a.id})
        partner_b = self.env["res.partner"].create({"name": "In B", "company_id": company_b.id})
        partner_none = self.env["res.partner"].create({"name": "Shared"})
        Log = self.Log.with_user(self.user_viewer)
        visible = Log.search([("res_id", "in", (partner_a | partner_b | partner_none).ids)])
        self.assertEqual(set(visible.mapped("res_name")), {"In A", "Shared"})
        visible_lines = self.Line.with_user(self.user_viewer).search([("res_id", "in", (partner_a | partner_b | partner_none).ids)])
        self.assertEqual(set(visible_lines.mapped("res_name")), {"In A", "Shared"})
        # the superuser / a user of both companies sees everything
        self.user_viewer.write({"company_ids": [(6, 0, [company_a.id, company_b.id])]})
        visible = Log.with_context(allowed_company_ids=[company_a.id, company_b.id]).search([("res_id", "in", (partner_a | partner_b | partner_none).ids)])
        self.assertEqual(len(visible), 3)

    def test_field_level_groups_do_not_block_logging(self):
        """Snapshots are read as superuser, so a user without access to a
        protected field still gets the change logged (when they may write it)."""
        self._make_rule("res.users", fields=["login", "signature"])
        user = self.user_viewer
        user.with_user(self.user_viewer).write({"signature": "<p>Bye</p>"})
        log = self._logs(user, "write")
        self.assertEqual(len(log), 1)
        self.assertEqual(self._line(log, "signature").new_value, "Bye")

    def test_superuser_with_group_filter_is_ignored(self):
        self._make_rule(fields=["name"], group_ids=[(6, 0, [self.env.ref("base.group_system").id])])
        partner = self.env["res.partner"].with_user(self.env.ref("base.user_root")).create({"name": "Root"})
        self.assertFalse(self._logs(partner))
        partner.write({"name": "Superuser edit"})
        self.assertFalse(self._logs(partner), "the superuser is never matched by a group filter")
        partner.with_user(self.env.ref("base.user_admin")).write({"name": "Admin edit"})
        self.assertEqual(len(self._logs(partner)), 1)

    def test_rule_validation_as_manager(self):
        with self.assertRaises(ValidationError):
            self.Rule.with_user(self.user_manager).create({"name": "x", "model_id": self.env["ir.model"]._get("field.audit.rule").id, "all_fields": True})
