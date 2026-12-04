import json

from lxml import etree
from odoo.tests import HttpCase, tagged

from .common import AuditCase


@tagged("post_install", "-at_install")
class TestViews(AuditCase):
    def _form_arch(self, model_name, user=None):
        Model = self.env[model_name]
        if user:
            Model = Model.with_user(user)
        return etree.fromstring(Model.get_view(view_type="form")["arch"])

    def test_history_button_injected_only_when_relevant(self):
        self.assertFalse(self._form_arch("res.partner").xpath("//button[@name='action_fat_history']"))
        self._make_rule(fields=["name"])
        buttons = self._form_arch("res.partner").xpath("//button[@name='action_fat_history']")
        self.assertEqual(len(buttons), 1)
        self.assertEqual(buttons[0].get("type"), "object")
        self.assertIn("oe_stat_button", buttons[0].get("class"))
        self.assertEqual(buttons[0].getparent().get("name"), "button_box")
        # viewer sees it, a plain user does not
        self.assertTrue(self._form_arch("res.partner", self.user_viewer).xpath("//button[@name='action_fat_history']"))
        self.assertFalse(self._form_arch("res.partner", self.user_internal).xpath("//button[@name='action_fat_history']"))
        # list views are untouched
        self.assertNotIn("action_fat_history", self.env["res.partner"].get_view(view_type="list")["arch"])
        # a model without a button box is left alone
        arch = self._form_arch("res.partner.category")
        self.assertFalse(arch.xpath("//button[@name='action_fat_history']"))

    def test_history_action(self):
        self._make_rule(fields=["name"])
        partners = self.env["res.partner"].create([{"name": "One"}, {"name": "Two"}])
        action = partners[0].action_fat_history()
        self.assertEqual(action["res_model"], "field.audit.log.line")
        self.assertEqual(action["domain"], [("model_name", "=", "res.partner"), ("res_id", "in", [partners[0].id])])
        self.assertEqual(action["context"], {"search_default_group_by_log": 1, "fat_history": 1})
        self.assertIn("One", action["name"])
        lines = self.Line.search(action["domain"])
        self.assertEqual(lines.mapped("new_value"), ["One"])
        log = lines.log_id
        self.assertIn("One", log.display_name)
        history_name = log.with_context(fat_history=1).display_name
        self.assertNotIn("One", history_name)
        self.assertIn(self.env.user.name, history_name)
        self.assertIn("Created", history_name)
        action = partners.action_fat_history()
        self.assertEqual(action["context"], {"search_default_group_by_record": 1})
        self.assertEqual(len(self.Line.search(action["domain"])), 2)

    def test_server_action_binding_lifecycle(self):
        rule = self._make_rule(fields=["name"])
        action = rule.action_id
        self.assertTrue(action)
        self.assertEqual(action.binding_model_id, self.partner_model)
        self.assertEqual(action.binding_type, "action")
        self.assertEqual(action.group_ids, self.group_viewer)
        self.assertEqual(action.name, "Audit History")
        # the bound action runs and returns the history window action
        partner = self.env["res.partner"].create({"name": "Bound"})
        result = action.with_context(active_model="res.partner", active_ids=partner.ids, active_id=partner.id).run()
        self.assertEqual(result["res_model"], "field.audit.log.line")
        self.assertEqual(result["domain"][1], ("res_id", "in", partner.ids))
        # archived rule: binding goes away; reactivation brings it back
        rule.active = False
        self.assertFalse(rule.action_id)
        self.assertFalse(action.exists())
        rule.active = True
        self.assertTrue(rule.action_id)
        self.assertEqual(rule.action_id.binding_model_id, self.partner_model)
        # moving the rule to another model moves the binding
        users_model = self.env["ir.model"]._get("res.users")
        rule.write({"model_id": users_model.id, "all_fields": True, "field_ids": [(5, 0, 0)]})
        self.assertEqual(rule.action_id.binding_model_id, users_model)
        # deleting the rule deletes the binding
        action_id = rule.action_id.id
        rule.unlink()
        self.assertFalse(self.env["ir.actions.server"].browse(action_id).exists())

    def test_rule_actions_and_counters(self):
        rule = self._make_rule(fields=["name"])
        partners = self.env["res.partner"].create([{"name": "A"}, {"name": "B"}])
        rule.invalidate_recordset(["log_count"])
        self.assertEqual(rule.log_count, 2)
        action = rule.action_view_logs()
        self.assertEqual(action["domain"], [("model_name", "=", "res.partner")])
        self.assertEqual(len(self.Log.search(action["domain"])), 2)
        log = self._logs(partners[0])
        open_action = log.action_open_record()
        self.assertEqual((open_action["res_model"], open_action["res_id"]), ("res.partner", partners[0].id))
        self.assertEqual(log.line_ids[0].action_open_record()["res_id"], partners[0].id)

    def test_views_load_and_menus_are_restricted(self):
        for model in ("field.audit.rule", "field.audit.log", "field.audit.log.line"):
            for view_type in ("list", "form", "search"):
                self.env[model].get_view(view_type=view_type)
        self.env["field.audit.log.line"].get_view(view_type="pivot")
        self.env["field.audit.log.line"].get_view(view_type="graph")
        root = self.env.ref("hx_field_audit_trail.menu_field_audit_root")
        self.assertEqual(root.group_ids, self.group_viewer)
        self.assertEqual(self.env.ref("hx_field_audit_trail.menu_field_audit_rule").group_ids, self.group_manager)
        # a plain user does not see the menu at all
        visible = self.env["ir.ui.menu"].with_user(self.user_internal)._visible_menu_ids()
        self.assertNotIn(root.id, visible)
        visible = self.env["ir.ui.menu"].with_user(self.user_viewer)._visible_menu_ids()
        self.assertIn(root.id, visible)
        self.assertNotIn(self.env.ref("hx_field_audit_trail.menu_field_audit_rule").id, visible)

    def test_search_filters_evaluate(self):
        self._make_rule(fields=["name"])
        partner = self.env["res.partner"].create({"name": "Searchable"})
        partner.name = "Searchable 2"
        Log = self.Log
        self.assertTrue(Log.search([("date", ">=", "today")]))
        self.assertEqual(len(Log.search([("res_id", "=", partner.id), ("action", "=", "write")])), 1)
        groups = Log._read_group([("res_id", "=", partner.id)], ["action"], ["__count"])
        self.assertEqual(dict(groups), {"create": 1, "write": 1})
        groups = self.Line._read_group([("res_id", "=", partner.id)], ["field_label"], ["__count"])
        self.assertEqual(dict(groups), {"Name": 2})

    def test_portuguese_translation_loads(self):
        import os

        from odoo.tools.translate import PoFileReader

        path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "i18n", "pt_BR.po")
        if not os.path.exists(path):
            self.skipTest("pt_BR.po not generated yet")
        with open(path, "rb") as handle:
            entries = list(PoFileReader(handle))
        self.assertGreater(len(entries), 50)
        translated = [e for e in entries if e["value"]]
        self.assertGreater(len(translated) / len(entries), 0.9)


@tagged("post_install", "-at_install")
class TestOrigins(HttpCase):
    def setUp(self):
        super().setUp()
        self.env = self.env(context=dict(self.env.context, tracking_disable=True))
        self.env["field.audit.rule"].with_context(active_test=False).search([]).unlink()
        model = self.env["ir.model"]._get("res.partner")
        fields = self.env["ir.model.fields"].search([("model", "=", "res.partner"), ("name", "=", "name")])
        self.env["field.audit.rule"].create({"name": "Partners", "model_id": model.id, "field_ids": [(6, 0, fields.ids)]})
        self.partner = self.env["res.partner"].create({"name": "Web"})
        self.Log = self.env["field.audit.log"]

    def _write_log(self):
        return self.Log.search([("res_id", "=", self.partner.id), ("action", "=", "write")], order="id desc", limit=1)

    def test_ui_origin_and_ip(self):
        self.authenticate("admin", "admin")
        payload = {
            "jsonrpc": "2.0",
            "method": "call",
            "id": 1,
            "params": {"model": "res.partner", "method": "write", "args": [[self.partner.id], {"name": "Web UI"}], "kwargs": {}},
        }
        response = self.url_open("/web/dataset/call_kw/res.partner/write", data=json.dumps(payload), headers={"Content-Type": "application/json"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertNotIn("error", response.json(), response.text)
        log = self._write_log()
        self.assertEqual(log.origin, "ui")
        self.assertEqual(log.ip_address, "127.0.0.1")
        self.assertEqual(log.user_id, self.env.ref("base.user_admin"))
        self.assertEqual(log.line_ids.new_value, "Web UI")

    def test_api_origin(self):
        payload = {
            "jsonrpc": "2.0",
            "method": "call",
            "id": 2,
            "params": {
                "service": "object",
                "method": "execute_kw",
                "args": [self.env.cr.dbname, self.env.ref("base.user_admin").id, "admin", "res.partner", "write", [[self.partner.id], {"name": "Web API"}]],
            },
        }
        response = self.url_open("/jsonrpc", data=json.dumps(payload), headers={"Content-Type": "application/json"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertNotIn("error", response.json(), response.text)
        log = self._write_log()
        self.assertEqual(log.origin, "api")
        self.assertEqual(log.line_ids.new_value, "Web API")

    def test_xmlrpc_origin(self):
        import xmlrpc.client

        admin = self.env.ref("base.user_admin")
        body = xmlrpc.client.dumps((self.env.cr.dbname, admin.id, "admin", "res.partner", "write", [[self.partner.id], {"name": "XML-RPC"}]), "execute_kw")
        response = self.url_open("/xmlrpc/2/object", data=body, headers={"Content-Type": "text/xml"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(xmlrpc.client.loads(response.content)[0][0], True)
        log = self._write_log()
        self.assertEqual(log.origin, "api")
        self.assertEqual(log.user_id, admin)
        self.assertEqual(log.line_ids.new_value, "XML-RPC")

    def test_json2_api_key_origin(self):
        admin = self.env.ref("base.user_admin")
        key = self.env["res.users.apikeys"].with_user(admin).sudo()._generate(None, "audit test", False)
        response = self.url_open(
            "/json/2/res.partner/write",
            data=json.dumps({"ids": [self.partner.id], "vals": {"name": "JSON-2"}}),
            headers={"Content-Type": "application/json", "Authorization": "Bearer " + key},
        )
        self.assertEqual(response.status_code, 200, response.text)
        log = self._write_log()
        self.assertEqual(log.origin, "api")
        self.assertEqual(log.user_id, admin)
        self.assertEqual(log.ip_address, "127.0.0.1")
        self.assertEqual(log.line_ids.new_value, "JSON-2")

    def test_import_origin_through_http(self):
        self.authenticate("admin", "admin")
        payload = {
            "jsonrpc": "2.0",
            "method": "call",
            "id": 3,
            "params": {
                "model": "res.partner",
                "method": "write",
                "args": [[self.partner.id], {"name": "Web Import"}],
                "kwargs": {"context": {"import_file": True}},
            },
        }
        response = self.url_open("/web/dataset/call_kw/res.partner/write", data=json.dumps(payload), headers={"Content-Type": "application/json"})
        self.assertNotIn("error", response.json(), response.text)
        self.assertEqual(self._write_log().origin, "import")
