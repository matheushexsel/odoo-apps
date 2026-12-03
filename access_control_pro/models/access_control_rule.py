from lxml import etree

from odoo import SUPERUSER_ID, api, fields, models, tools
from odoo.exceptions import ValidationError

# Models of this module are never restricted, so an administrator can always
# fix a misconfigured rule.
PROTECTED_MODELS = ("access.control.rule", "access.control.rule.field", "access.control.rule.button")

FLAG_FIELDS = {
    "hide_create": "create",
    "hide_edit": "edit",
    "hide_delete": "delete",
    "hide_duplicate": "duplicate",
    "hide_export": "export",
    "hide_import": "import",
    "hide_archive": "archive",
    "readonly_all": "readonly_all",
}


def _empty_restrictions():
    return {
        "readonly": set(),
        "invisible": set(),
        "required": set(),
        "buttons": set(),
        "flags": set(),
    }


def _freeze(restrictions):
    return {key: frozenset(value) for key, value in restrictions.items()}


class AccessControlRule(models.Model):
    _name = "access.control.rule"
    _description = "Access Control Rule"
    _order = "sequence, id"

    name = fields.Char(required=True)
    active = fields.Boolean(default=True)
    sequence = fields.Integer(default=10)
    model_id = fields.Many2one(
        "ir.model",
        string="Model",
        ondelete="cascade",
        domain=[("transient", "=", False)],
        help="Model whose views and operations are restricted. "
        "Leave empty for a rule that only hides menus.",
    )
    model_name = fields.Char(related="model_id.model", store=True, string="Model Name")
    group_ids = fields.Many2many(
        "res.groups",
        "access_control_rule_group_rel",
        "rule_id",
        "group_id",
        string="Applies To",
        required=True,
        help="The rule applies to users who belong to at least one of these groups.",
    )
    exempt_group_ids = fields.Many2many(
        "res.groups",
        "access_control_rule_exempt_group_rel",
        "rule_id",
        "group_id",
        string="Except",
        default=lambda self: self.env.ref("base.group_system", raise_if_not_found=False),
        help="Users in any of these groups are never affected by the rule.",
    )
    strict = fields.Boolean(
        string="Enforce on Server",
        help="When enabled, the restrictions are also enforced by the ORM: "
        "writing a read-only field, creating, editing, deleting, duplicating "
        "or archiving a record raises an access error, even through RPC, "
        "imports or custom code running as the restricted user.\n"
        "Leave it disabled if other business flows (e.g. confirming an order) "
        "must still be able to update the restricted fields on behalf of the user.",
    )
    field_line_ids = fields.One2many("access.control.rule.field", "rule_id", string="Fields")
    button_line_ids = fields.One2many("access.control.rule.button", "rule_id", string="Buttons")
    menu_ids = fields.Many2many(
        "ir.ui.menu",
        "access_control_rule_menu_rel",
        "rule_id",
        "menu_id",
        string="Hidden Menus",
        help="These menus, and all their sub-menus, are hidden for the restricted groups.",
    )
    hide_create = fields.Boolean(string="Disable Create")
    hide_edit = fields.Boolean(string="Disable Edit")
    hide_delete = fields.Boolean(string="Disable Delete")
    hide_duplicate = fields.Boolean(string="Disable Duplicate")
    hide_export = fields.Boolean(string="Disable Export", help="Always enforced on the server.")
    hide_import = fields.Boolean(string="Disable Import", help="Always enforced on the server.")
    hide_archive = fields.Boolean(string="Disable Archive / Unarchive")
    readonly_all = fields.Boolean(
        string="Read-only Views",
        help="Every form and list of the model becomes read-only for the group.",
    )
    notes = fields.Text()

    @api.constrains("model_id")
    def _check_protected_model(self):
        for rule in self:
            if rule.model_name in PROTECTED_MODELS:
                raise ValidationError(
                    self.env._("Access Control Pro rules cannot restrict their own configuration models.")
                )

    @api.constrains("group_ids", "exempt_group_ids")
    def _check_groups(self):
        for rule in self:
            if rule.group_ids & rule.exempt_group_ids:
                raise ValidationError(self.env._("A group cannot be both restricted and exempt in the same rule."))

    # ------------------------------------------------------------------
    # Cache management
    # ------------------------------------------------------------------
    @api.model
    def _acp_clear_cache(self):
        self.env.registry.clear_cache()

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        self._acp_clear_cache()
        return records

    def write(self, vals):
        result = super().write(vals)
        self._acp_clear_cache()
        return result

    def unlink(self):
        result = super().unlink()
        self._acp_clear_cache()
        return result

    # ------------------------------------------------------------------
    # Resolution of restrictions for the current user
    # ------------------------------------------------------------------
    @api.model
    def _acp_user_group_ids(self):
        user = self.env.user
        if hasattr(user, "_get_group_ids"):
            return set(user._get_group_ids())
        if "all_group_ids" in user._fields:
            return set(user.sudo().all_group_ids.ids)
        return set(user.sudo().groups_id.ids)

    @api.model
    def _acp_is_enabled(self):
        """Cheap guard used by every override: skip superuser, sudo and
        databases where the module tables are not installed yet."""
        env = self.env
        if env.su or env.uid == SUPERUSER_ID:
            return False
        registry = env.registry
        ready = registry.__dict__.get("_acp_table_ready")
        if ready is None:
            ready = tools.sql.table_exists(env.cr, "access_control_rule")
            if ready:
                registry._acp_table_ready = True
        return bool(ready)

    @api.model
    def _acp_applicable_rules(self):
        """Active rules that apply to the current user (sudo recordset)."""
        group_ids = self._acp_user_group_ids()
        rules = self.sudo().search([("group_ids", "in", list(group_ids))])
        return rules.filtered(lambda rule: not (set(rule.exempt_group_ids.ids) & group_ids))

    @api.model
    @tools.ormcache("self.env.uid")
    def _acp_user_has_rules(self):
        return bool(self._acp_applicable_rules())

    @api.model
    @tools.ormcache("self.env.uid", "model_name")
    def _acp_model_restrictions(self, model_name):
        """Merged restrictions of the current user on ``model_name``.

        Returns ``None`` when nothing applies, otherwise a dict with two
        entries, ``ui`` (every applicable rule) and ``strict`` (only the rules
        enforced on the server). Both hold frozensets so the value is safe
        to cache.
        """
        rules = self._acp_applicable_rules().filtered(lambda rule: rule.model_name == model_name)
        if not rules:
            return None
        ui = _empty_restrictions()
        strict = _empty_restrictions()
        for rule in rules:
            targets = [ui, strict] if rule.strict else [ui]
            for line in rule.field_line_ids:
                for target in targets:
                    if line.readonly:
                        target["readonly"].add(line.field_name)
                    if line.invisible:
                        target["invisible"].add(line.field_name)
                    if line.required:
                        target["required"].add(line.field_name)
            for line in rule.button_line_ids:
                if line.hide and line.name:
                    for target in targets:
                        target["buttons"].add(line.name)
            for field_name, flag in FLAG_FIELDS.items():
                if rule[field_name]:
                    for target in targets:
                        target["flags"].add(flag)
        return {"ui": _freeze(ui), "strict": _freeze(strict)}

    @api.model
    def _get_restrictions(self, model_name):
        """Public entry point used by the ORM overrides."""
        if model_name in PROTECTED_MODELS or not self._acp_is_enabled():
            return None
        if not self._acp_user_has_rules():
            return None
        return self._acp_model_restrictions(model_name)

    @api.model
    @tools.ormcache("self.env.uid")
    def _acp_hidden_menu_ids(self):
        rules = self._acp_applicable_rules()
        menus = rules.menu_ids
        if not menus:
            return frozenset()
        all_menus = self.env["ir.ui.menu"].sudo().with_context(active_test=False).search(
            [("id", "child_of", menus.ids)]
        )
        return frozenset(all_menus.ids)

    @api.model
    def _get_hidden_menu_ids(self):
        if not self._acp_is_enabled() or not self._acp_user_has_rules():
            return frozenset()
        return self._acp_hidden_menu_ids()

    # ------------------------------------------------------------------
    # Helpers for the configuration screen
    # ------------------------------------------------------------------
    def action_scan_buttons(self):
        """Fill the button lines with every named button found in the
        form, list and kanban views of the model."""
        self.ensure_one()
        if not self.model_id:
            raise ValidationError(self.env._("Choose a model first."))
        Model = self.env[self.model_name].sudo()
        existing = set(self.button_line_ids.mapped("name"))
        found = {}
        for view_type in ("form", "list", "kanban"):
            try:
                arch = Model.get_view(view_type=view_type)["arch"]
            except Exception:  # noqa: BLE001 - a model may simply lack this view type
                continue
            root = etree.fromstring(arch)
            for node in root.iter("button"):
                name = node.get("name")
                if not name or name in existing or name in found:
                    continue
                found[name] = {
                    "name": name,
                    "label": node.get("string") or node.get("title") or node.get("help") or "",
                    "button_type": node.get("type") or "object",
                    "view_type": view_type,
                }
        lines = [
            (0, 0, dict(values, hide=False))
            for values in sorted(found.values(), key=lambda value: (value["view_type"], value["name"]))
        ]
        if lines:
            self.write({"button_line_ids": lines})
        return True


class AccessControlRuleField(models.Model):
    _name = "access.control.rule.field"
    _description = "Access Control Rule: Field"
    _order = "rule_id, id"

    rule_id = fields.Many2one("access.control.rule", required=True, ondelete="cascade")
    model_id = fields.Many2one(related="rule_id.model_id")
    field_id = fields.Many2one(
        "ir.model.fields",
        required=True,
        ondelete="cascade",
        domain="[('model_id', '=', model_id)]",
    )
    field_name = fields.Char(related="field_id.name", store=True)
    readonly = fields.Boolean(string="Read-only")
    invisible = fields.Boolean(string="Invisible")
    required = fields.Boolean(string="Required")

    _field_uniq = models.Constraint(
        "UNIQUE(rule_id, field_id)",
        "A field can only appear once per rule.",
    )

    @api.constrains("field_id", "readonly", "invisible", "required")
    def _check_flags(self):
        for line in self:
            if not (line.readonly or line.invisible or line.required):
                raise ValidationError(self.env._("Choose at least one restriction for field %s.", line.field_name))

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        self.env["access.control.rule"]._acp_clear_cache()
        return records

    def write(self, vals):
        result = super().write(vals)
        self.env["access.control.rule"]._acp_clear_cache()
        return result

    def unlink(self):
        result = super().unlink()
        self.env["access.control.rule"]._acp_clear_cache()
        return result


class AccessControlRuleButton(models.Model):
    _name = "access.control.rule.button"
    _description = "Access Control Rule: Button"
    _order = "rule_id, view_type, name"

    rule_id = fields.Many2one("access.control.rule", required=True, ondelete="cascade")
    name = fields.Char(
        string="Button Name",
        required=True,
        help="Value of the 'name' attribute of the button in the view "
        "(the method or action it triggers).",
    )
    label = fields.Char(string="Label")
    button_type = fields.Char(string="Type")
    view_type = fields.Char(string="Found In")
    hide = fields.Boolean(string="Hide", default=True)

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        self.env["access.control.rule"]._acp_clear_cache()
        return records

    def write(self, vals):
        result = super().write(vals)
        self.env["access.control.rule"]._acp_clear_cache()
        return result

    def unlink(self):
        result = super().unlink()
        self.env["access.control.rule"]._acp_clear_cache()
        return result
