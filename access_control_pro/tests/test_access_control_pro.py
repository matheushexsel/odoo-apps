from lxml import etree

from odoo.exceptions import AccessError, ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install")
class TestAccessControlPro(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # rules already present in the database must not interfere with the assertions
        cls.env["access.control.rule"].search([]).write({"active": False})
        cls.group_user = cls.env.ref("base.group_user")
        cls.group_partner_manager = cls.env.ref("base.group_partner_manager")
        cls.group_export = cls.env.ref("base.group_allow_export")
        cls.group_system = cls.env.ref("base.group_system")
        cls.user = cls.env["res.users"].create({
            "name": "ACP Restricted",
            "login": "acp_restricted",
            "group_ids": [(6, 0, [cls.group_user.id, cls.group_partner_manager.id, cls.group_export.id])],
        })
        cls.admin = cls.env.ref("base.user_admin")
        cls.partner_model = cls.env["ir.model"]._get("res.partner")
        cls.phone_field = cls.env["ir.model.fields"]._get("res.partner", "phone")
        cls.website_field = cls.env["ir.model.fields"]._get("res.partner", "website")
        cls.ref_field = cls.env["ir.model.fields"]._get("res.partner", "ref")
        cls.partner_action = cls.env["ir.actions.act_window"].create({
            "name": "ACP Partners",
            "res_model": "res.partner",
            "view_mode": "list,form",
        })
        cls.parent_menu = cls.env["ir.ui.menu"].create({"name": "ACP Test Root"})
        cls.child_menu = cls.env["ir.ui.menu"].create({
            "name": "ACP Test Child",
            "parent_id": cls.parent_menu.id,
            "action": "ir.actions.act_window,%d" % cls.partner_action.id,
        })
        cls.rule = cls.env["access.control.rule"].create({
            "name": "Restrict partners",
            "model_id": cls.partner_model.id,
            "group_ids": [(6, 0, [cls.group_user.id])],
            "exempt_group_ids": [(6, 0, [cls.group_system.id])],
            "hide_create": True,
            "hide_export": True,
            "hide_duplicate": True,
            "hide_archive": True,
            "field_line_ids": [
                (0, 0, {"field_id": cls.phone_field.id, "readonly": True}),
                (0, 0, {"field_id": cls.website_field.id, "invisible": True}),
                (0, 0, {"field_id": cls.ref_field.id, "required": True}),
            ],
            "button_line_ids": [(0, 0, {"name": "create_company", "hide": True})],
            "menu_ids": [(6, 0, [cls.parent_menu.id])],
        })
        cls.partner = cls.env["res.partner"].create({"name": "ACP Partner", "phone": "123"})

    def _arch(self, user, view_type="form"):
        return etree.fromstring(self.env["res.partner"].with_user(user).get_view(view_type=view_type)["arch"])

    def test_form_arch_is_restricted(self):
        root = self._arch(self.user)
        self.assertEqual(root.get("create"), "0")
        self.assertEqual(root.get("duplicate"), "0")
        phones = root.xpath("//field[@name='phone']")
        self.assertTrue(phones)
        for node in phones:
            self.assertEqual(node.get("readonly"), "True", "phone must be read-only in every (sub)view")
        for node in root.xpath("//field[@name='website']"):
            self.assertEqual(node.get("invisible"), "True")
        for node in root.xpath("//field[@name='ref']"):
            self.assertEqual(node.get("required"), "True")
        buttons = root.xpath("//button[@name='create_company']")
        self.assertTrue(buttons)
        for node in buttons:
            self.assertEqual(node.get("invisible"), "True")

    def test_list_arch_is_restricted(self):
        root = self._arch(self.user, "list")
        self.assertEqual(root.get("create"), "0")
        self.assertEqual(root.get("export_xlsx"), "0")
        self.assertIsNone(root.get("delete"))

    def test_admin_is_exempt(self):
        root = self._arch(self.admin)
        self.assertIsNone(root.get("create"))
        for node in root.xpath("//field[@name='phone']"):
            self.assertNotEqual(node.get("readonly"), "True")

    def test_fields_get_marks_readonly(self):
        fields = self.env["res.partner"].with_user(self.user).fields_get(["phone", "active", "name"])
        self.assertTrue(fields["phone"]["readonly"])
        self.assertTrue(fields["active"]["readonly"], "archive disabled => active is read-only")
        self.assertFalse(fields["name"]["readonly"])
        admin_fields = self.env["res.partner"].with_user(self.admin).fields_get(["phone"])
        self.assertFalse(admin_fields["phone"]["readonly"])

    def test_export_and_import_are_always_blocked(self):
        Partner = self.env["res.partner"].with_user(self.user)
        with self.assertRaises(AccessError):
            Partner.browse(self.partner.id).export_data(["name"])
        with self.assertRaises(AccessError):
            self.rule.write({"hide_import": True})
            Partner.load(["name"], [["Imported"]])
        # admin keeps exporting
        self.assertTrue(self.env["res.partner"].with_user(self.admin).browse(self.partner.id).export_data(["name"])["datas"])

    def test_non_strict_rule_does_not_block_orm(self):
        Partner = self.env["res.partner"].with_user(self.user)
        Partner.browse(self.partner.id).write({"phone": "456"})
        self.assertEqual(self.partner.phone, "456")
        Partner.create({"name": "Created anyway"})
        Partner.browse(self.partner.id).copy()

    def test_strict_rule_blocks_orm(self):
        self.rule.strict = True
        Partner = self.env["res.partner"].with_user(self.user)
        record = Partner.browse(self.partner.id)
        with self.assertRaises(AccessError):
            record.write({"phone": "789"})
        record.write({"comment": "allowed field"})
        with self.assertRaises(AccessError):
            Partner.create({"name": "Blocked"})
        with self.assertRaises(AccessError):
            record.copy()
        with self.assertRaises(AccessError):
            record.action_archive()
        with self.assertRaises(AccessError):
            record.write({"active": False})
        # sudo flows keep working
        record.sudo().write({"phone": "sudo ok"})
        self.assertEqual(self.partner.phone, "sudo ok")

    def test_strict_edit_and_delete(self):
        self.rule.write({"strict": True, "hide_edit": True, "hide_delete": True})
        record = self.env["res.partner"].with_user(self.user).browse(self.partner.id)
        with self.assertRaises(AccessError):
            record.write({"comment": "x"})
        with self.assertRaises(AccessError):
            record.unlink()
        root = self._arch(self.user)
        self.assertEqual(root.get("edit"), "0")
        self.assertEqual(root.get("delete"), "0")

    def test_menus_are_hidden_with_children(self):
        Menu = self.env["ir.ui.menu"]
        visible_user = Menu.with_user(self.user)._visible_menu_ids()
        self.assertNotIn(self.parent_menu.id, visible_user)
        self.assertNotIn(self.child_menu.id, visible_user)
        visible_admin = Menu.with_user(self.admin)._visible_menu_ids()
        self.assertIn(self.parent_menu.id, visible_admin)
        self.assertIn(self.child_menu.id, visible_admin)

    def test_rule_changes_invalidate_cache(self):
        self.rule.active = False
        root = self._arch(self.user)
        self.assertIsNone(root.get("create"))
        self.assertIn(self.parent_menu.id, self.env["ir.ui.menu"].with_user(self.user)._visible_menu_ids())
        self.rule.active = True
        self.assertEqual(self._arch(self.user).get("create"), "0")

    def test_exempt_group_wins(self):
        self.user.write({"group_ids": [(4, self.group_system.id)]})
        self.assertIsNone(self._arch(self.user).get("create"))

    def test_menu_only_rule(self):
        other_menu = self.env["ir.ui.menu"].create({
            "name": "ACP Menu Only",
            "action": "ir.actions.act_window,%d" % self.partner_action.id,
        })
        self.assertIn(other_menu.id, self.env["ir.ui.menu"].with_user(self.user)._visible_menu_ids())
        self.env["access.control.rule"].create({
            "name": "Menu only",
            "group_ids": [(6, 0, [self.group_user.id])],
            "menu_ids": [(6, 0, [other_menu.id])],
        })
        self.assertNotIn(other_menu.id, self.env["ir.ui.menu"].with_user(self.user)._visible_menu_ids())

    def test_scan_buttons(self):
        rule = self.env["access.control.rule"].create({
            "name": "Scan",
            "model_id": self.partner_model.id,
            "group_ids": [(6, 0, [self.group_user.id])],
        })
        rule.action_scan_buttons()
        names = rule.button_line_ids.mapped("name")
        self.assertIn("create_company", names)
        self.assertFalse(any(rule.button_line_ids.mapped("hide")))

    def test_constraints(self):
        rule_model = self.env["ir.model"]._get("access.control.rule")
        with self.assertRaises(ValidationError):
            self.env["access.control.rule"].create({
                "name": "Self lock",
                "model_id": rule_model.id,
                "group_ids": [(6, 0, [self.group_user.id])],
            })
        with self.assertRaises(ValidationError):
            self.env["access.control.rule"].create({
                "name": "Conflict",
                "group_ids": [(6, 0, [self.group_user.id])],
                "exempt_group_ids": [(6, 0, [self.group_user.id])],
            })
        with self.assertRaises(ValidationError):
            self.env["access.control.rule.field"].create({
                "rule_id": self.rule.id,
                "field_id": self.env["ir.model.fields"]._get("res.partner", "name").id,
            })

    def test_hide_import_attribute(self):
        self.rule.hide_import = True
        self.assertEqual(self._arch(self.user, "list").get("import"), "0")
        self.assertEqual(self._arch(self.user, "kanban").get("import"), "0")

    def test_search_view_only_hides(self):
        view = self.env["ir.ui.view"].create({
            "name": "acp partner search",
            "model": "res.partner",
            "type": "search",
            "arch": "<search><field name='phone'/><field name='website'/></search>",
        })
        root = etree.fromstring(self.env["res.partner"].with_user(self.user).get_view(view.id, "search")["arch"])
        self.assertEqual(root.xpath("//field[@name='website']")[0].get("invisible"), "True")
        self.assertIsNone(root.xpath("//field[@name='phone']")[0].get("readonly"))

    def test_kanban_view(self):
        view = self.env["ir.ui.view"].create({
            "name": "acp partner kanban",
            "model": "res.partner",
            "type": "kanban",
            "arch": """<kanban><templates><t t-name="card">
                <field name="name"/><field name="phone"/><field name="website"/>
                <button name="create_company" type="object" string="X"/>
            </t></templates></kanban>""",
        })
        root = etree.fromstring(self.env["res.partner"].with_user(self.user).get_view(view.id, "kanban")["arch"])
        self.assertEqual(root.get("create"), "0")
        self.assertEqual(root.xpath("//field[@name='phone']")[0].get("readonly"), "True")
        self.assertEqual(root.xpath("//field[@name='website']")[0].get("invisible"), "True")
        self.assertEqual(root.xpath("//button[@name='create_company']")[0].get("invisible"), "True")

    def test_nested_view_of_another_model(self):
        users_model = self.env["ir.model"]._get("res.users")
        login_field = self.env["ir.model.fields"]._get("res.users", "login")
        self.env["access.control.rule"].create({
            "name": "Users nested",
            "model_id": users_model.id,
            "group_ids": [(6, 0, [self.group_user.id])],
            "hide_create": True,
            "hide_delete": True,
            "field_line_ids": [(0, 0, {"field_id": login_field.id, "readonly": True})],
        })
        view = self.env["ir.ui.view"].create({
            "name": "acp company form",
            "model": "res.company",
            "type": "form",
            "arch": """<form><sheet>
                <field name="name"/>
                <field name="user_ids"><list><field name="login"/><field name="phone"/></list></field>
            </sheet></form>""",
        })
        root = etree.fromstring(self.env["res.company"].with_user(self.user).get_view(view.id, "form")["arch"])
        # res.company has no rule: the form root is untouched by the module
        # (Odoo itself may set create="False" from the ACLs)
        self.assertNotEqual(root.get("create"), "0")
        nested = root.xpath("//field[@name='user_ids']/list")[0]
        self.assertEqual(nested.get("create"), "0")
        self.assertEqual(nested.get("delete"), "0")
        self.assertEqual(nested.xpath("field[@name='login']")[0].get("readonly"), "True")
        # res.partner's "phone" rule must not leak into the res.users sub-view
        self.assertIsNone(nested.xpath("field[@name='phone']")[0].get("readonly"))

    def test_get_views_marks_nested_fields_readonly(self):
        result = self.env["res.partner"].with_user(self.user).get_views([(False, "form"), (False, "list")])
        self.assertTrue(result["models"]["res.partner"]["fields"]["phone"]["readonly"])

    def test_user_without_rules_gets_untouched_views(self):
        other = self.env["res.users"].create({
            "name": "ACP Portal-ish", "login": "acp_other",
            "group_ids": [(6, 0, [self.group_user.id])],
        })
        self.rule.write({"group_ids": [(6, 0, [self.group_partner_manager.id])]})
        root = self._arch(other)
        self.assertNotEqual(root.get("create"), "0")
        self.assertEqual(self._arch(self.user).get("create"), "0")

    def test_groupby_children_belong_to_comodel(self):
        users_model = self.env["ir.model"]._get("res.users")
        self.env["access.control.rule"].create({
            "name": "Users groupby",
            "model_id": users_model.id,
            "group_ids": [(6, 0, [self.group_user.id])],
            "button_line_ids": [(0, 0, {"name": "toggle_active", "hide": True})],
        })
        self.rule.write({"button_line_ids": [(0, 0, {"name": "action_archive", "hide": True})]})
        # the arch is processed directly: Odoo 19 cannot serve a runtime list
        # view with <groupby> through get_view (it recurses in its own
        # postprocessing), but the same structure ships in standard views
        root = etree.fromstring("""<list>
            <header><button name="action_archive" type="object" string="A"/></header>
            <field name="name"/>
            <groupby name="user_id">
                <button name="toggle_active" type="object" string="U"/>
                <button name="action_archive" type="object" string="P"/>
            </groupby>
        </list>""")
        self.assertTrue(self.env["res.partner"].with_user(self.user)._acp_apply_to_arch(root))
        # partner rule applies to the partner header button
        self.assertEqual(root.xpath("//header/button[@name='action_archive']")[0].get("invisible"), "True")
        # inside <groupby>, buttons belong to res.users: only the users rule applies
        self.assertEqual(root.xpath("//groupby/button[@name='toggle_active']")[0].get("invisible"), "True")
        self.assertIsNone(root.xpath("//groupby/button[@name='action_archive']")[0].get("invisible"))
