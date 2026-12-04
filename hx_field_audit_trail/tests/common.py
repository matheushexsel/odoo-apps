from odoo.tests import TransactionCase


class AuditCase(TransactionCase):
    """Shared fixtures: an audit rule on res.partner plus a few users."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True, no_reset_password=True))
        cls.Rule = cls.env["field.audit.rule"]
        # start from a clean configuration whatever the database holds
        cls.Rule.with_context(active_test=False).search([]).unlink()
        cls.env["field.audit.log"].with_context(fat_internal=True).search([]).unlink()
        cls.Log = cls.env["field.audit.log"]
        cls.Line = cls.env["field.audit.log.line"]
        cls.partner_model = cls.env["ir.model"]._get("res.partner")
        cls.group_viewer = cls.env.ref("hx_field_audit_trail.group_audit_viewer")
        cls.group_manager = cls.env.ref("hx_field_audit_trail.group_audit_manager")
        cls.user_internal = cls.env["res.users"].create(
            {
                "name": "Plain Internal",
                "login": "fat_internal",
                "email": "fat_internal@example.com",
                "group_ids": [(6, 0, [cls.env.ref("base.group_user").id, cls.env.ref("base.group_partner_manager").id])],
            }
        )
        cls.user_viewer = cls.env["res.users"].create(
            {
                "name": "Audit Viewer",
                "login": "fat_viewer",
                "email": "fat_viewer@example.com",
                "group_ids": [(6, 0, [cls.env.ref("base.group_user").id, cls.env.ref("base.group_partner_manager").id, cls.group_viewer.id])],
            }
        )
        cls.user_manager = cls.env["res.users"].create(
            {
                "name": "Audit Manager",
                "login": "fat_manager",
                "email": "fat_manager@example.com",
                "group_ids": [(6, 0, [cls.env.ref("base.group_user").id, cls.env.ref("base.group_partner_manager").id, cls.group_manager.id])],
            }
        )

    def _fields(self, model_name, *names):
        return self.env["ir.model.fields"].search([("model", "=", model_name), ("name", "in", list(names))])

    def _make_rule(self, model_name="res.partner", fields=None, **vals):
        model = self.env["ir.model"]._get(model_name)
        values = {"name": f"Rule {model_name}", "model_id": model.id}
        if fields:
            values["field_ids"] = [(6, 0, self._fields(model_name, *fields).ids)]
        else:
            values["all_fields"] = True
        values.update(vals)
        return self.Rule.create(values)

    def _logs(self, record, action=None):
        domain = [("model_name", "=", record._name), ("res_id", "=", record.id)]
        if action:
            domain.append(("action", "=", action))
        return self.Log.search(domain, order="id")

    def _line(self, log, field_name):
        line = log.line_ids.filtered(lambda l: l.field_name == field_name)
        self.assertEqual(len(line), 1, "expected exactly one line for {}, got {}".format(field_name, log.line_ids.mapped("field_name")))
        return line
