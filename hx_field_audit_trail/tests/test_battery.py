"""Edge cases: inherited and custom fields, secrets, translations, limits,
robustness and performance."""

from unittest.mock import patch

from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged
from odoo.tools import mute_logger

from ..models.base import MAX_TEXT, Base
from .common import AuditCase


@tagged("post_install", "-at_install")
class TestBattery(AuditCase):
    # ------------------------------------------------------------------
    # Fields that are not plain stored columns
    # ------------------------------------------------------------------
    def test_inherited_fields_are_audited_on_users(self):
        self._make_rule("res.users")
        tracked = self.Rule._fat_model_config("res.users")[1]
        self.assertIn("email", tracked, "partner fields inherited by res.users are watched")
        self.assertIn("login", tracked)
        self.assertNotIn("password", tracked)
        self.assertNotIn("new_password", tracked)
        self.user_internal.write({"email": "new@example.com"})
        log = self._logs(self.user_internal, "write")
        self.assertEqual(len(log), 1)
        self.assertEqual(self._line(log, "email").new_value, "new@example.com")

    def test_inherited_field_can_be_selected_explicitly(self):
        domain = self.Rule._fields["field_ids"].domain
        model = self.env["ir.model"]._get("res.users")
        field_domain = eval(domain, {"model_id": model.id})
        selectable = self.env["ir.model.fields"].search(field_domain)
        self.assertIn("email", selectable.mapped("name"))
        self.assertIn("login", selectable.mapped("name"))
        self.assertNotIn("log_ids", selectable.mapped("name"), "one2many never selectable")
        rule = self._make_rule("res.users", fields=["email"])
        self.user_internal.write({"email": "other@example.com", "login": "fat_internal_2"})
        log = self._logs(self.user_internal, "write")
        self.assertEqual(log.line_ids.mapped("field_name"), ["email"])
        self.assertEqual(log.rule_id, rule)

    def test_both_models_audited_logs_twice(self):
        self._make_rule("res.users", fields=["name"])
        self._make_rule("res.partner", fields=["name"])
        self.user_internal.write({"name": "Renamed Internal"})
        self.assertEqual(self._line(self._logs(self.user_internal, "write"), "name").new_value, "Renamed Internal")
        self.assertEqual(self._line(self._logs(self.user_internal.partner_id, "write"), "name").new_value, "Renamed Internal")

    def test_secrets_are_never_logged(self):
        with self.assertRaises(ValidationError):
            self.Rule.create(
                {
                    "name": "secret",
                    "model_id": self.env["ir.model"]._get("res.users").id,
                    "field_ids": [(6, 0, self._fields("res.users", "password").ids)],
                }
            )
        self._make_rule("res.users")
        self.user_internal.write({"password": "SuperSecret!42"})
        logs = self._logs(self.user_internal, "write")
        self.assertNotIn("SuperSecret", "".join(logs.line_ids.mapped("new_value") + logs.line_ids.mapped("old_value")))
        self.assertFalse(logs.line_ids.filtered(lambda l: l.field_name in ("password", "new_password")))

    def test_custom_field_is_audited_and_survives_removal(self):
        custom = self.env["ir.model.fields"].create(
            {"name": "x_fat_note", "field_description": "Audit Note", "model_id": self.partner_model.id, "ttype": "char", "state": "manual"}
        )
        self._make_rule()
        partner = self.env["res.partner"].create({"name": "Custom", "x_fat_note": "first"})
        self.assertEqual(self._line(self._logs(partner, "create"), "x_fat_note").new_value, "first")
        partner.write({"x_fat_note": "second"})
        line = self._line(self._logs(partner, "write"), "x_fat_note")
        self.assertEqual((line.old_value, line.new_value, line.field_label), ("first", "second", "Audit Note"))
        self.assertEqual(line.field_id, custom)
        custom.unlink()
        partner.write({"name": "Custom 2"})
        self.assertEqual(self._logs(partner, "write")[-1].line_ids.mapped("field_name"), ["name"])
        self.assertFalse(line.exists() and line.field_id, "the line keeps its text, the field link is cleared")
        self.assertEqual(line.exists().field_name, "x_fat_note")

    def test_translated_field_logged_in_user_language(self):
        self.env["res.lang"]._activate_lang("pt_BR")
        self._make_rule("res.partner.category", fields=["name"])
        category = self.env["res.partner.category"].create({"name": "Doctor"})
        category.with_context(lang="pt_BR").write({"name": "Doutor"})
        log = self._logs(category, "write")
        line = self._line(log, "name")
        self.assertEqual((line.old_value, line.new_value), ("Doctor", "Doutor"))
        # the English value is untouched, so from an English session nothing changed
        self.assertEqual(category.with_context(lang="en_US").name, "Doctor")
        self.assertEqual(category.with_context(lang="pt_BR").name, "Doutor")

    # ------------------------------------------------------------------
    # Limits and formatting
    # ------------------------------------------------------------------
    def test_many2many_truncation_and_clear(self):
        self._make_rule(fields=["category_id"])
        categories = self.env["res.partner.category"].create([{"name": f"Cat {i:02d}"} for i in range(60)])
        partner = self.env["res.partner"].create({"name": "Tagged"})
        partner.write({"category_id": [(6, 0, categories.ids)]})
        line = self._line(self._logs(partner, "write"), "category_id")
        self.assertIn("... and 10 more", line.new_value)
        self.assertEqual(line.new_value.count("["), 50)
        partner.write({"category_id": [(5, 0, 0)]})
        line = self._line(self._logs(partner, "write")[-1], "category_id")
        self.assertIn("... and 10 more", line.old_value)
        self.assertFalse(line.new_value)

    def test_long_text_is_truncated(self):
        self._make_rule(fields=["comment"])
        partner = self.env["res.partner"].create({"name": "Long", "comment": "<p>%s</p>" % ("x" * (MAX_TEXT + 5000))})
        line = self._line(self._logs(partner, "create"), "comment")
        self.assertEqual(len(line.new_value), MAX_TEXT)

    def test_html_script_is_not_stored(self):
        self._make_rule(fields=["comment"])
        partner = self.env["res.partner"].create({"name": "Html"})
        partner.write({"comment": "<p>Hi</p><script>alert(1)</script>"})
        line = self._line(self._logs(partner, "write"), "comment")
        self.assertNotIn("alert", line.new_value)
        self.assertIn("Hi", line.new_value)

    def test_archive_and_archived_relations(self):
        self._make_rule(fields=["active", "parent_id"])
        company = self.env["res.partner"].create({"name": "Sleepy Co", "is_company": True})
        partner = self.env["res.partner"].create({"name": "Sleepy"})
        company.action_archive()
        line = self._line(self._logs(company, "write"), "active")
        self.assertEqual((line.old_value, line.new_value), ("Yes", "No"))
        partner.parent_id = company
        line = self._line(self._logs(partner, "write"), "parent_id")
        self.assertEqual(line.new_value, f"Sleepy Co [{company.id}]", "archived related records are still named")
        company.action_unarchive()
        line = self._line(self._logs(company, "write")[-1], "active")
        self.assertEqual((line.old_value, line.new_value), ("No", "Yes"))

    def test_format_edge_values(self):
        Partner = self.env["res.partner"]
        selection = Partner._fields["type"]
        self.assertEqual(Partner._fat_format(selection, "no-such-key"), "no-such-key")
        json_field = self.env["res.users"]._fields["view_group_hierarchy"]
        self.assertEqual(Partner._fat_format(json_field, {"a": [1, 2], "b": "ç"}), '{"a": [1, 2], "b": "ç"}')
        monetary_like = self.env["res.currency.rate"]._fields["rate"]
        self.assertEqual(Partner._fat_format(monetary_like, 1.5), "1.5")
        self.assertEqual(Partner._fat_format(Partner._fields["color"], 0), "0", "zero is a value, not an empty one")
        self.assertFalse(Partner._fat_format(Partner._fields["name"], None))
        self.assertEqual(Partner._fat_format(Partner._fields["is_company"], False), "No")
        self.assertEqual(Partner._fat_names("res.partner", [999999999]), False, "a dangling id gives nothing")
        self.assertEqual(Partner._fat_names("no.such.model", [1, 2]), "1, 2")
        self.assertFalse(Partner._fat_names("res.partner", [False]), "an empty many2one is not an id")
        self.assertEqual(
            Partner._fat_resolve_names(["parent_id"], {1: {"parent_id": False}}, {1: {"parent_id": self.env.user.partner_id.id}}),
            {"res.partner": {self.env.user.partner_id.id: self.env.user.partner_id.display_name}},
        )

    def test_create_then_delete_in_one_transaction(self):
        self._make_rule(fields=["name", "email"])
        partner = self.env["res.partner"].create({"name": "Ephemeral", "email": "e@example.com"})
        partner_id = partner.id
        partner.unlink()
        logs = self.Log.search([("model_name", "=", "res.partner"), ("res_id", "=", partner_id)], order="id")
        self.assertEqual(logs.mapped("action"), ["create", "unlink"])
        self.assertEqual(self._line(logs[1], "email").old_value, "e@example.com")

    def test_unlink_in_other_company(self):
        self._make_rule(fields=["name"])
        company = self.env["res.company"].create({"name": "Deleted Co"})
        partner = self.env["res.partner"].create({"name": "Gone", "company_id": company.id})
        partner_id = partner.id
        partner.unlink()
        log = self.Log.search([("res_id", "=", partner_id), ("action", "=", "unlink")])
        self.assertEqual(log.company_id, company)

    # ------------------------------------------------------------------
    # Robustness
    # ------------------------------------------------------------------
    def test_engine_error_never_blocks_the_operation(self):
        self._make_rule(fields=["name"])
        partner = self.env["res.partner"].create({"name": "Fragile"})

        def boom(self):
            raise RuntimeError("display name exploded")

        with patch.object(Base, "_fat_record_names", boom), mute_logger("odoo.addons.hx_field_audit_trail.models.base"):
            partner.write({"name": "Still saved"})
            created = self.env["res.partner"].create({"name": "Also saved"})
            created.unlink()
        self.assertEqual(partner.name, "Still saved")
        self.assertFalse(self._logs(partner, "write"), "nothing recorded, but the write went through")
        partner.write({"name": "Back to normal"})
        self.assertEqual(len(self._logs(partner, "write")), 1)

    def test_user_name_survives_user_deletion(self):
        self._make_rule(fields=["name"])
        partner = self.env["res.partner"].create({"name": "Owned"})
        partner.with_user(self.user_viewer).write({"name": "Owned by viewer"})
        log = self._logs(partner, "write")
        self.assertEqual(log.user_name, "Audit Viewer")
        self.user_viewer.unlink()
        self.assertFalse(log.user_id)
        self.assertEqual(log.user_name, "Audit Viewer")
        self.assertIn("Audit Viewer", log.with_context(fat_history=1).display_name)

    def test_rule_cannot_be_duplicated(self):
        rule = self._make_rule(fields=["name"])
        with self.assertRaises(UserError):
            rule.copy()

    def test_history_title_does_not_leak_unreadable_records(self):
        param = self.env["ir.config_parameter"].sudo().create({"key": "fat.secret.key", "value": "hidden"})
        action = self.Log.with_user(self.user_viewer)._history_action("ir.config_parameter", [param.id])
        self.assertNotIn("fat.secret", action["name"])
        self.assertEqual(action["domain"][1], ("res_id", "in", [param.id]))
        # a readable record gets its name
        partner = self.env["res.partner"].create({"name": "Readable"})
        action = self.Log.with_user(self.user_viewer)._history_action("res.partner", [partner.id])
        self.assertIn("Readable", action["name"])

    def test_rule_model_change_resets_fields(self):
        rule = self._make_rule(fields=["name"])
        users_model = self.env["ir.model"]._get("res.users")
        with self.assertRaises(ValidationError):
            rule.write({"model_id": users_model.id})
        rule.write({"model_id": users_model.id, "field_ids": [(6, 0, self._fields("res.users", "login").ids)]})
        self.assertEqual(rule.model_name, "res.users")
        self.assertIsNone(self.Rule._fat_model_config("res.partner"))
        self.assertEqual(self.Rule._fat_model_config("res.users")[1], frozenset({"login"}))

    def test_display_name_and_search(self):
        rule = self._make_rule(fields=["name"])
        partner = self.env["res.partner"].create({"name": "Findable"})
        log = self._logs(partner)
        self.assertEqual(log.display_name, "Contact: Findable (Created)")
        self.assertEqual(self.Rule.search([("model_name", "=", "res.partner")]), rule)
        self.assertEqual(self.Log.search([("res_name", "ilike", "findable")]), log)
        self.assertEqual(self.Line.search([("new_value", "=", "Findable")]).log_id, log)

    # ------------------------------------------------------------------
    # Performance
    # ------------------------------------------------------------------
    def test_query_counts_for_bulk_create_and_unlink(self):
        Partner = self.env["res.partner"]

        def count(func):
            self.env.flush_all()
            before = self.env.cr.sql_log_count
            func()
            self.env.flush_all()
            return self.env.cr.sql_log_count - before

        def vals(prefix):
            return [{"name": f"{prefix} {i}", "email": f"{prefix}{i}@example.com", "phone": f"+1 555 {i:04d}"} for i in range(50)]

        # baseline without any rule
        plain = Partner.create(vals("Plain"))
        plain_create = count(lambda: Partner.create(vals("Plain2")))
        plain_unlink = count(plain.unlink)
        self._make_rule()
        audited = Partner.create(vals("Audited"))
        audited_create = count(lambda: Partner.create(vals("Audited2")))
        self.assertEqual(len(self.Log.search([("res_name", "like", "Audited2")])), 50)
        audited_unlink = count(audited.unlink)
        logs = self.Log.search([("model_name", "=", "res.partner"), ("action", "=", "unlink"), ("res_name", "like", "Audited")])
        self.assertEqual(len(logs), 50)
        self.assertTrue(all(len(log.line_ids) >= 3 for log in logs))
        # the audit adds a bounded number of queries per batch, not per record
        self.assertLessEqual(audited_create - plain_create, 30, f"create: {plain_create} -> {audited_create} queries")
        self.assertLessEqual(audited_unlink - plain_unlink, 30, f"unlink: {plain_unlink} -> {audited_unlink} queries")
