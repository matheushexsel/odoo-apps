"""Second battery: client-controlled context, x2many commands, computed
fields with inverse, real imports and cron runs, viewer-side reporting and
documented limitations."""

import base64
import io
import json
from datetime import datetime, timedelta

from odoo import fields
from odoo.exceptions import AccessError
from odoo.tests import HttpCase, tagged

from .common import AuditCase


@tagged("post_install", "-at_install")
class TestBattery2(AuditCase):
    # ------------------------------------------------------------------
    # Flags coming from the client must not weaken the audit
    # ------------------------------------------------------------------
    def test_audit_disable_requires_superuser(self):
        self._make_rule(fields=["name"])
        partner = self.env["res.partner"].create({"name": "Flagged"})
        partner.with_user(self.user_manager).with_context(audit_disable=True).write({"name": "Flagged 2"})
        self.assertEqual(len(self._logs(partner, "write")), 1, "a regular user cannot opt out through the context")
        partner.sudo().with_context(audit_disable=True).write({"name": "Flagged 3"})
        self.assertEqual(len(self._logs(partner, "write")), 1, "server code running as superuser can")

    def test_internal_flag_does_not_bypass_access_rights(self):
        self._make_rule(fields=["name"])
        partner = self.env["res.partner"].create({"name": "Sealed"})
        log = self._logs(partner)
        with self.assertRaises(AccessError):
            log.with_user(self.user_viewer).with_context(fat_internal=True).write({"res_name": "x"})
        with self.assertRaises(AccessError):
            log.with_user(self.user_viewer).with_context(fat_internal=True).unlink()
        with self.assertRaises(AccessError):
            log.with_user(self.user_manager).with_context(fat_internal=True).write({"res_name": "x"})
        with self.assertRaises(AccessError):
            log.line_ids.with_user(self.user_manager).with_context(fat_internal=True).write({"new_value": "x"})
        with self.assertRaises(AccessError):
            self.Log.with_user(self.user_manager).with_context(fat_internal=True).create({"model_name": "res.partner", "res_id": 1, "action": "write"})
        self.assertTrue(log.exists())

    # ------------------------------------------------------------------
    # Ways a value can change
    # ------------------------------------------------------------------
    def test_inverse_of_computed_field_logs_the_stored_field(self):
        self._make_rule(fields=["is_company"])
        partner = self.env["res.partner"].create({"name": "Computed"})
        partner.write({"company_type": "company"})
        log = self._logs(partner, "write")
        self.assertEqual(len(log), 1)
        self.assertEqual((self._line(log, "is_company").old_value, self._line(log, "is_company").new_value), ("No", "Yes"))

    def test_one2many_commands_log_the_children(self):
        self._make_rule(fields=["email", "name"])
        parent = self.env["res.partner"].create({"name": "Parent", "is_company": True, "child_ids": [(0, 0, {"name": "Kid"})]})
        kid = parent.child_ids
        parent.write({"child_ids": [(1, kid.id, {"email": "kid@example.com"})]})
        log = self._logs(kid, "write")
        self.assertEqual(self._line(log, "email").new_value, "kid@example.com")
        parent.write({"child_ids": [(2, kid.id, 0)]})
        self.assertFalse(kid.exists())
        unlink_log = self.Log.search([("model_name", "=", "res.partner"), ("res_id", "=", kid.id), ("action", "=", "unlink")])
        self.assertEqual(self._line(unlink_log, "email").old_value, "kid@example.com")

    def test_load_is_an_import(self):
        self._make_rule(fields=["name", "email"])
        result = self.env["res.partner"].load(["name", "email"], [["Imported One", "one@example.com"], ["Imported Two", "two@example.com"]])
        self.assertFalse(result["messages"], result)
        logs = self.Log.search([("res_id", "in", result["ids"])])
        self.assertEqual(len(logs), 2)
        self.assertEqual(set(logs.mapped("origin")), {"import"})
        self.assertEqual(set(logs.mapped("action")), {"create"})
        # an import that updates existing records logs updates as imports too
        xmlid_result = self.env["res.partner"].load(["id", "name"], [["__import__.fat_imp", "Imported Three"]])
        partner = self.env["res.partner"].browse(xmlid_result["ids"])
        self.env["res.partner"].load(["id", "name"], [["__import__.fat_imp", "Imported Three Renamed"]])
        update = self._logs(partner, "write")
        self.assertEqual(update.origin, "import")
        self.assertEqual(self._line(update, "name").new_value, "Imported Three Renamed")

    def test_group_membership_change_is_logged(self):
        self._make_rule("res.users", fields=["group_ids"])
        group = self.env.ref("base.group_system")
        self.user_internal.write({"group_ids": [(4, group.id)]})
        line = self._line(self._logs(self.user_internal, "write"), "group_ids")
        self.assertIn(f"{group.display_name} [{group.id}]", line.new_value)
        self.assertNotIn(f"[{group.id}]", line.old_value or "")

    def test_image_write_logs_sizes_only(self):
        self._make_rule()
        partner = self.env["res.partner"].create({"name": "Pic"})
        from PIL import Image

        buffer = io.BytesIO()
        Image.new("RGB", (64, 64), "blue").save(buffer, "PNG")
        png = base64.b64encode(buffer.getvalue()).decode()
        partner.write({"image_1920": png})
        log = self._logs(partner, "write")
        image_lines = log.line_ids.filtered(lambda l: l.field_name.startswith("image_"))
        self.assertTrue(image_lines)
        for line in image_lines:
            self.assertTrue(line.new_value.startswith("File ("), line.new_value)
            self.assertNotIn(png[:16], line.new_value)
        self.assertNotIn("avatar_", log.line_ids.mapped("field_name"), "non stored avatars are not watched")

    def test_empty_and_identical_writes(self):
        self._make_rule(fields=["name", "category_id", "parent_id"])
        partner = self.env["res.partner"].create({"name": "Idle"})
        count = len(self._logs(partner))
        partner.write({})
        partner.write({"name": "Idle", "category_id": [(6, 0, [])], "parent_id": False})
        partner.write({"category_id": [(5, 0, 0)]})
        self.assertEqual(len(self._logs(partner)), count)

    def test_datetime_without_timezone_falls_back_to_utc(self):
        field = self.env["res.partner"]._fields["write_date"]
        naive_utc = datetime(2024, 6, 1, 12, 0, 0)  # noqa: DTZ001 - naive UTC, like the ORM
        text = self.env["res.partner"].with_context(tz=False)._fat_format(field, naive_utc)
        self.assertEqual(text, "2024-06-01 12:00:00")

    # ------------------------------------------------------------------
    # Documented limitation
    # ------------------------------------------------------------------
    def test_database_cascade_is_not_logged(self):
        self._make_rule("res.partner.bank", fields=["acc_number"])
        partner = self.env["res.partner"].create({"name": "Banked"})
        bank = self.env["res.partner.bank"].create({"acc_number": "0001-1", "partner_id": partner.id})
        self.assertTrue(self._logs(bank, "create"))
        bank_id = bank.id
        partner.unlink()
        self.assertFalse(bank.exists(), "deleted by the database cascade")
        self.assertFalse(self.Log.search([("model_name", "=", "res.partner.bank"), ("res_id", "=", bank_id), ("action", "=", "unlink")]))
        self.assertTrue(self.Log.search([("model_name", "=", "res.partner.bank"), ("res_id", "=", bank_id), ("action", "=", "create")]), "earlier entries stay")

    # ------------------------------------------------------------------
    # Scheduled action and reporting as a viewer
    # ------------------------------------------------------------------
    def test_cron_server_action_purges(self):
        """The scheduled action's code, as stored in the data file, runs the purge."""
        self._make_rule(fields=["name"], retention_days=10)
        partner = self.env["res.partner"].create({"name": "Old news"})
        partner.name = "Fresh news"
        old, recent = self._logs(partner)
        old.with_context(fat_internal=True).write({"date": fields.Datetime.now() - timedelta(days=11)})
        cron = self.env.ref("hx_field_audit_trail.ir_cron_field_audit_purge")
        self.assertEqual(cron.user_id, self.env.ref("base.user_root"))
        cron.ir_actions_server_id.with_user(cron.user_id).with_context(cron_id=cron.id).run()
        self.assertFalse(old.exists())
        self.assertTrue(recent.exists())

    def test_viewer_can_export_and_group(self):
        self._make_rule(fields=["name", "email"])
        partner = self.env["res.partner"].create({"name": "Exported", "email": "exp@example.com"})
        partner.write({"email": "exp2@example.com"})
        self.user_viewer.write({"group_ids": [(4, self.env.ref("base.group_allow_export").id)]})
        Log = self.Log.with_user(self.user_viewer)
        export = Log.search([("res_id", "=", partner.id)]).export_data(["res_name", "action", "line_ids/field_label", "line_ids/new_value"])
        rows = export["datas"]
        self.assertEqual(len(rows), 3, "one row per line")
        self.assertIn(["Exported", "Updated", "Email", "exp2@example.com"], rows)
        by_day = Log._read_group([("res_id", "=", partner.id)], ["date:day"], ["__count"])
        self.assertEqual(sum(count for _day, count in by_day), 2)
        by_action = dict(Log._read_group([("res_id", "=", partner.id)], ["action"], ["__count"]))
        self.assertEqual(by_action, {"create": 1, "write": 1})
        lines = self.Line.with_user(self.user_viewer)._read_group([("res_id", "=", partner.id)], ["field_label"], ["__count"])
        self.assertEqual(dict(lines), {"Email": 2, "Name": 1})

    def test_rule_archive_actions(self):
        rule = self._make_rule(fields=["name"])
        rule.action_archive()
        self.assertFalse(rule.active)
        self.assertFalse(rule.action_id)
        partner = self.env["res.partner"].create({"name": "Unwatched"})
        self.assertFalse(self._logs(partner))
        rule.action_unarchive()
        self.assertTrue(rule.action_id)
        partner.name = "Watched again"
        self.assertEqual(len(self._logs(partner)), 1)

    def test_history_action_tolerates_unknown_model(self):
        action = self.Log._history_action("no.such.model", [1])
        self.assertEqual(action["domain"][0], ("model_name", "=", "no.such.model"))
        self.assertEqual(action["res_model"], "field.audit.log.line")
        empty = self.Log._history_action("res.partner", [])
        self.assertEqual(empty["domain"][1], ("res_id", "in", []))
        with self.assertRaises(ValueError):
            self.Log.browse().action_open_record()


@tagged("post_install", "-at_install")
class TestRpcFlags(HttpCase):
    def setUp(self):
        super().setUp()
        self.env["field.audit.rule"].with_context(active_test=False).search([]).unlink()
        model = self.env["ir.model"]._get("res.partner")
        fields_ = self.env["ir.model.fields"].search([("model", "=", "res.partner"), ("name", "=", "name")])
        self.env["field.audit.rule"].create({"name": "Partners", "model_id": model.id, "field_ids": [(6, 0, fields_.ids)]})
        self.partner = self.env["res.partner"].create({"name": "Rpc"})

    def _call(self, model, method, args, context):
        payload = {"jsonrpc": "2.0", "method": "call", "id": 1, "params": {"model": model, "method": method, "args": args, "kwargs": {"context": context}}}
        response = self.url_open(f"/web/dataset/call_kw/{model}/{method}", data=json.dumps(payload), headers={"Content-Type": "application/json"})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_client_context_cannot_disable_audit(self):
        self.authenticate("admin", "admin")
        result = self._call("res.partner", "write", [[self.partner.id], {"name": "Rpc disabled?"}], {"audit_disable": True, "fat_internal": True})
        self.assertNotIn("error", result, result)
        log = self.env["field.audit.log"].search([("res_id", "=", self.partner.id), ("action", "=", "write")])
        self.assertEqual(len(log), 1, "the admin is not the superuser, so the flag is ignored")
        self.assertEqual(log.origin, "ui")

    def test_client_cannot_edit_logs(self):
        self.authenticate("admin", "admin")
        log = self.env["field.audit.log"].search([("res_id", "=", self.partner.id)], limit=1)
        result = self._call("field.audit.log", "write", [[log.id], {"res_name": "tampered"}], {"fat_internal": True})
        self.assertIn("error", result)
        self.assertNotEqual(log.res_name, "tampered")
