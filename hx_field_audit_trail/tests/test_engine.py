import base64
import time
from datetime import datetime, timedelta

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import AuditCase


@tagged("post_install", "-at_install")
class TestEngine(AuditCase):
    # ------------------------------------------------------------------
    # Basic field types
    # ------------------------------------------------------------------
    def test_char_change(self):
        rule = self._make_rule(fields=["name"])
        partner = self.env["res.partner"].create({"name": "Alice"})
        partner.write({"name": "Alicia"})
        logs = self._logs(partner)
        self.assertEqual(logs.mapped("action"), ["create", "write"])
        line = self._line(logs[1], "name")
        self.assertEqual((line.old_value, line.new_value), ("Alice", "Alicia"))
        self.assertEqual(line.field_label, "Name")
        self.assertEqual(line.field_type, "char")
        self.assertEqual(line.field_id, self._fields("res.partner", "name"))
        self.assertEqual(logs[1].rule_id, rule)
        self.assertEqual(logs[1].user_id, self.env.user)
        self.assertEqual(logs[1].res_name, "Alicia")
        self.assertEqual(logs[1].model_description, "Contact")
        self.assertEqual(logs[1].origin, "server")
        self.assertEqual(logs[1].line_count, 1)
        self.assertIn("Alicia", logs[1].display_name)

    def test_create_logs_only_filled_fields(self):
        self._make_rule(fields=["name", "email", "phone"])
        partner = self.env["res.partner"].create({"name": "Bob", "email": "bob@example.com"})
        log = self._logs(partner, "create")
        self.assertEqual(len(log), 1)
        self.assertEqual(sorted(log.line_ids.mapped("field_name")), ["email", "name"])
        self.assertFalse(log.line_ids[0].old_value)

    def test_many2one(self):
        self._make_rule(fields=["parent_id"])
        company = self.env["res.partner"].create({"name": "ACME", "is_company": True})
        partner = self.env["res.partner"].create({"name": "Carol"})
        partner.parent_id = company
        line = self._line(self._logs(partner, "write"), "parent_id")
        self.assertFalse(line.old_value)
        self.assertEqual(line.new_value, f"ACME [{company.id}]")
        partner.parent_id = False
        line = self._line(self._logs(partner, "write")[-1], "parent_id")
        self.assertEqual(line.old_value, f"ACME [{company.id}]")
        self.assertFalse(line.new_value)

    def test_many2many(self):
        self._make_rule(fields=["category_id"])
        cat_a, cat_b = self.env["res.partner.category"].create([{"name": "A"}, {"name": "B"}])
        partner = self.env["res.partner"].create({"name": "Dan", "category_id": [(6, 0, [cat_a.id])]})
        partner.write({"category_id": [(4, cat_b.id)]})
        line = self._line(self._logs(partner, "write"), "category_id")
        self.assertEqual(line.old_value, f"A [{cat_a.id}]")
        self.assertEqual(sorted(line.new_value.split(", ")), sorted([f"A [{cat_a.id}]", f"B [{cat_b.id}]"]))
        # same set, different order: not a change
        count = len(self._logs(partner))
        partner.write({"category_id": [(6, 0, [cat_b.id, cat_a.id])]})
        self.assertEqual(len(self._logs(partner)), count)

    def test_selection_and_boolean(self):
        self._make_rule(fields=["type", "is_company"])
        partner = self.env["res.partner"].create({"name": "Eve", "type": "contact"})
        partner.write({"type": "invoice", "is_company": True})
        log = self._logs(partner, "write")
        labels = dict(self.env["res.partner"]._fields["type"]._description_selection(self.env))
        self.assertEqual((self._line(log, "type").old_value, self._line(log, "type").new_value), (labels["contact"], labels["invoice"]))
        self.assertEqual((self._line(log, "is_company").old_value, self._line(log, "is_company").new_value), ("No", "Yes"))

    def test_html_is_stored_as_plain_text(self):
        self._make_rule(fields=["comment"])
        partner = self.env["res.partner"].create({"name": "Frank", "comment": "<p>Hello <span>world</span></p>"})
        line = self._line(self._logs(partner, "create"), "comment")
        self.assertEqual(line.new_value, "Hello world")

    def test_float_and_date(self):
        self._make_rule("res.currency", fields=["rounding"])
        self._make_rule("res.currency.rate", fields=["name", "rate"])
        currency = self.env["res.currency"].create({"name": "FAT", "symbol": "F", "rounding": 0.01})
        currency.rounding = 0.001
        line = self._line(self._logs(currency, "write"), "rounding")
        self.assertEqual((line.old_value, line.new_value), ("0.010000", "0.001000"))
        rate = self.env["res.currency.rate"].create({"currency_id": currency.id, "name": "2024-01-31", "rate": 2.0})
        rate.name = "2024-02-29"
        line = self._line(self._logs(rate, "write"), "name")
        self.assertEqual((line.old_value, line.new_value), ("2024-01-31", "2024-02-29"))

    def test_datetime_in_user_timezone(self):
        field = self.env["res.partner"]._fields["write_date"]
        naive_utc = datetime(2024, 6, 1, 12, 0, 0)  # noqa: DTZ001 - naive UTC, like the ORM
        text = self.env["res.partner"].with_context(tz="America/Sao_Paulo")._fat_format(field, naive_utc)
        self.assertEqual(text, "2024-06-01 09:00:00")

    def test_binary_logs_size_not_content(self):
        self._make_rule(fields=["image_1920"])
        partner = self.env["res.partner"].create({"name": "Grace"})
        png = base64.b64encode(
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8\xff\xff?\x00\x05\xfe\x02\xfe\xa7V\xbd\xfa\x00\x00\x00\x00IEND\xaeB`\x82"
        )
        partner.image_1920 = png
        line = self._line(self._logs(partner, "write"), "image_1920")
        self.assertTrue(line.new_value.startswith("File ("))
        self.assertNotIn("PNG", line.new_value)
        self.assertNotIn(png.decode()[:20], line.new_value)

    # ------------------------------------------------------------------
    # What is NOT logged
    # ------------------------------------------------------------------
    def test_no_change_no_log(self):
        self._make_rule(fields=["name", "email"])
        partner = self.env["res.partner"].create({"name": "Heidi"})
        partner.write({"name": "Heidi", "email": False})
        self.assertFalse(self._logs(partner, "write"))

    def test_untracked_field_not_logged(self):
        self._make_rule(fields=["name"])
        partner = self.env["res.partner"].create({"name": "Ivan"})
        partner.write({"phone": "+1 555 0100", "email": "ivan@example.com"})
        self.assertFalse(self._logs(partner, "write"))

    def test_all_fields_skips_technical_fields(self):
        rule = self._make_rule()
        config = self.Rule._fat_model_config("res.partner")
        tracked = config[1]
        self.assertEqual(config[0], rule.id)
        self.assertIn("name", tracked)
        self.assertIn("parent_id", tracked)
        for name in ("write_date", "create_date", "write_uid", "create_uid", "id", "child_ids"):
            self.assertNotIn(name, tracked)
        self.assertFalse([n for n in tracked if n.startswith(("message_", "activity_"))])
        partner = self.env["res.partner"].create({"name": "Judy"})
        partner.write({"name": "Judith"})
        self.assertEqual(self._logs(partner, "write").line_ids.mapped("field_name"), ["name"])

    def test_events_can_be_switched_off(self):
        self._make_rule(fields=["name"], log_create=False, log_unlink=False)
        partner = self.env["res.partner"].create({"name": "Karl"})
        self.assertFalse(self._logs(partner))
        partner.name = "Karla"
        self.assertEqual(self._logs(partner).mapped("action"), ["write"])
        partner_id = partner.id
        partner.unlink()
        self.assertFalse(self.Log.search([("res_id", "=", partner_id), ("action", "=", "unlink")]))

    def test_archived_rule_stops_logging_and_cache_is_refreshed(self):
        rule = self._make_rule(fields=["name"])
        partner = self.env["res.partner"].create({"name": "Liam"})
        self.assertTrue(self._logs(partner))
        rule.active = False
        self.assertIsNone(self.Rule._fat_model_config("res.partner"))
        partner.name = "Liam 2"
        self.assertEqual(len(self._logs(partner)), 1)
        rule.active = True
        partner.name = "Liam 3"
        self.assertEqual(len(self._logs(partner)), 2)
        rule.unlink()
        partner.name = "Liam 4"
        self.assertEqual(len(self._logs(partner)), 2)

    def test_audit_disable_context(self):
        self._make_rule(fields=["name"])
        partner = self.env["res.partner"].with_context(audit_disable=True).create({"name": "Mia"})
        self.assertFalse(self._logs(partner))

    def test_protected_models_are_never_logged(self):
        # even if something sneaks a rule in, the engine refuses
        self.assertIsNone(self.Rule._fat_get_config("field.audit.log"))
        self.assertIsNone(self.Rule._fat_get_config("ir.attachment"))

    # ------------------------------------------------------------------
    # Multi record, nested creation, copy, deletion
    # ------------------------------------------------------------------
    def test_multi_record_write(self):
        self._make_rule(fields=["comment"])
        partners = self.env["res.partner"].create([{"name": f"P{i}"} for i in range(3)])
        partners.write({"comment": "bulk"})
        logs = self.Log.search([("res_id", "in", partners.ids), ("action", "=", "write")])
        self.assertEqual(len(logs), 3)
        self.assertEqual(set(logs.mapped("res_name")), {"P0", "P1", "P2"})
        self.assertEqual(set(logs.line_ids.mapped("new_value")), {"bulk"})

    def test_nested_one2many_create(self):
        self._make_rule(fields=["name", "parent_id"])
        parent = self.env["res.partner"].create({"name": "Parent Co", "is_company": True, "child_ids": [(0, 0, {"name": "Child One"})]})
        child = parent.child_ids
        self.assertEqual(len(self._logs(parent, "create")), 1)
        child_log = self._logs(child, "create")
        self.assertEqual(len(child_log), 1)
        self.assertEqual(self._line(child_log, "parent_id").new_value, f"Parent Co [{parent.id}]")

    def test_copy_is_logged_as_create(self):
        self._make_rule(fields=["name"])
        partner = self.env["res.partner"].create({"name": "Original"})
        clone = partner.copy()
        log = self._logs(clone, "create")
        self.assertEqual(len(log), 1)
        self.assertEqual(self._line(log, "name").new_value, clone.name)

    def test_unlink_keeps_snapshot(self):
        self._make_rule(fields=["name", "email", "parent_id"])
        company = self.env["res.partner"].create({"name": "Holding", "is_company": True})
        partner = self.env["res.partner"].create({"name": "Nina", "email": "nina@example.com", "parent_id": company.id})
        partner_id = partner.id
        partner.unlink()
        log = self.Log.search([("model_name", "=", "res.partner"), ("res_id", "=", partner_id), ("action", "=", "unlink")])
        self.assertEqual(len(log), 1)
        self.assertEqual(log.res_name, "Holding, Nina")
        self.assertEqual(self._line(log, "name").old_value, "Nina")
        self.assertEqual(self._line(log, "email").old_value, "nina@example.com")
        self.assertEqual(self._line(log, "parent_id").old_value, f"Holding [{company.id}]")
        self.assertFalse(log.line_ids.mapped("new_value")[0])
        # the record is gone: opening it tells so
        with self.assertRaises(UserError):
            log.action_open_record()

    # ------------------------------------------------------------------
    # Who is audited
    # ------------------------------------------------------------------
    def test_group_filter(self):
        audited_group = self.env["res.groups"].create({"name": "Audited People"})
        self.user_viewer.group_ids = [(4, audited_group.id)]
        self._make_rule(fields=["name"], group_ids=[(6, 0, [audited_group.id])])
        partner = self.env["res.partner"].create({"name": "Olga"})
        self.assertFalse(self._logs(partner), "admin is not in the audited group")
        partner.with_user(self.user_internal).write({"name": "Olga 1"})
        self.assertFalse(self._logs(partner))
        partner.with_user(self.user_viewer).write({"name": "Olga 2"})
        logs = self._logs(partner)
        self.assertEqual(len(logs), 1)
        self.assertEqual(logs.user_id, self.user_viewer)
        # removing the group from the user is picked up (cache keyed by user)
        self.user_viewer.group_ids = [(3, audited_group.id)]
        partner.with_user(self.user_viewer).write({"name": "Olga 3"})
        self.assertEqual(len(self._logs(partner)), 1)

    def test_origin_detection(self):
        self._make_rule(fields=["name"])
        partner = self.env["res.partner"].create({"name": "Paul"})
        partner.with_context(import_file=True).write({"name": "Paul import"})
        partner.with_context(cron_id=1).write({"name": "Paul cron"})
        partner.write({"name": "Paul server"})
        self.assertEqual(self._logs(partner, "write").mapped("origin"), ["import", "cron", "server"])

    def test_company_is_captured(self):
        self._make_rule(fields=["name", "company_id"])
        company = self.env["res.company"].create({"name": "Second Co"})
        partner = self.env["res.partner"].create({"name": "Quinn", "company_id": company.id})
        self.assertEqual(self._logs(partner).company_id, company)

    # ------------------------------------------------------------------
    # Rule constraints
    # ------------------------------------------------------------------
    def test_rule_constraints(self):
        from odoo.exceptions import ValidationError
        from odoo.tools import mute_logger
        from psycopg2.errors import CheckViolation, UniqueViolation

        log_model = self.env["ir.model"]._get("field.audit.log")
        with self.assertRaises(ValidationError):
            self.Rule.create({"name": "nope", "model_id": log_model.id, "all_fields": True})
        wizard_model = self.env["ir.model"]._get("base.language.install")
        with self.assertRaises(ValidationError):
            self.Rule.create({"name": "nope", "model_id": wizard_model.id, "all_fields": True})
        with self.assertRaises(ValidationError):
            self.Rule.create({"name": "nope", "model_id": self.partner_model.id})
        with self.assertRaises(ValidationError):
            self.Rule.create(
                {"name": "nope", "model_id": self.partner_model.id, "all_fields": True, "log_create": False, "log_write": False, "log_unlink": False}
            )
        with self.assertRaises(ValidationError):
            self.Rule.create({"name": "nope", "model_id": self.partner_model.id, "field_ids": [(6, 0, self._fields("res.users", "login").ids)]})
        self._make_rule(fields=["name"])
        with self.assertRaises(UniqueViolation), mute_logger("odoo.sql_db"):
            self._make_rule(fields=["email"])
            self.env.flush_all()
        with self.assertRaises(CheckViolation), mute_logger("odoo.sql_db"):
            self._make_rule("res.users", fields=["login"], retention_days=-1)
            self.env.flush_all()

    def test_onchange_model_resets_fields(self):
        rule = self.Rule.new({"model_id": self.partner_model.id, "field_ids": [(6, 0, self._fields("res.partner", "name").ids)]})
        self.assertTrue(rule.field_ids)
        rule.model_id = self.env["ir.model"]._get("res.users")
        rule._onchange_model_id()
        self.assertFalse(rule.field_ids)
        self.assertEqual(rule.name, "User")

    # ------------------------------------------------------------------
    # Retention cron
    # ------------------------------------------------------------------
    def test_retention_purge(self):
        rule = self._make_rule(fields=["name"], retention_days=30)
        other = self._make_rule("res.partner.category", fields=["name"])
        partner = self.env["res.partner"].create({"name": "Rita"})
        partner.name = "Rita 2"
        category = self.env["res.partner.category"].create({"name": "Keep"})
        old_date = fields.Datetime.now() - timedelta(days=45)
        logs = self._logs(partner)
        self.assertEqual(len(logs), 2)
        logs[0].with_context(fat_internal=True).write({"date": old_date})
        self._logs(category).with_context(fat_internal=True).write({"date": old_date})
        self.Rule._cron_purge_logs(batch_size=1)
        self.assertEqual(len(self._logs(partner)), 1, "only the entry older than 30 days is gone")
        self.assertEqual(len(self._logs(category)), 1, "rules without retention keep everything")
        rule.retention_days = 0
        other.retention_days = 1
        self.Rule._cron_purge_logs()
        self.assertEqual(len(self._logs(partner)), 1)
        self.assertFalse(self._logs(category))

    def test_cron_record_exists(self):
        cron = self.env.ref("hx_field_audit_trail.ir_cron_field_audit_purge")
        self.assertTrue(cron.active)
        self.assertEqual(cron.model_id.model, "field.audit.rule")

    # ------------------------------------------------------------------
    # Performance smoke test
    # ------------------------------------------------------------------
    def test_bulk_create_and_write_performance(self):
        self._make_rule()
        Partner = self.env["res.partner"]
        start = time.monotonic()
        partners = Partner.create([{"name": f"Bulk {i}", "email": f"bulk{i}@example.com"} for i in range(200)])
        partners.write({"comment": "updated"})
        elapsed = time.monotonic() - start
        logs = self.Log.search([("res_id", "in", partners.ids)])
        self.assertEqual(len(logs), 400)
        self.assertLess(elapsed, 20, f"200 creations + 200 updates took {elapsed:.1f}s")
        with self.assertQueryCount(__system__=25):
            partners[:50].write({"phone": "+55 11 5555 0000"})
