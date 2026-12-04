import logging
from datetime import timedelta

from odoo import SUPERUSER_ID, api, fields, models, tools
from odoo.addons.base.models.ir_model import MODULE_UNINSTALL_FLAG
from odoo.exceptions import UserError, ValidationError

_logger = logging.getLogger(__name__)

# Models that must never be audited: the module itself, and technical tables
# that change constantly or would recurse.
PROTECTED_MODELS = frozenset(
    {
        "field.audit.rule",
        "field.audit.log",
        "field.audit.log.line",
        "ir.logging",
        "ir.cron.progress",
        "ir.cron.trigger",
        "ir.attachment",
        "ir.sessions",
        "bus.bus",
        "bus.presence",
        "mail.message",
        "mail.mail",
        "mail.notification",
        "mail.followers",
        "mail.tracking.value",
        "res.users.log",
        "res.users.apikeys",
        "res.users.apikeys.description",
        "res.users.identitycheck",
        "res.device",
        "res.device.log",
    }
)

# Fields that are noise in an audit trail: ORM bookkeeping, chatter, activities.
TECHNICAL_FIELDS = frozenset(
    {
        "id",
        "create_uid",
        "create_date",
        "write_uid",
        "write_date",
        "__last_update",
        "display_name",
        "has_message",
        "website_message_ids",
        "access_token",
        "access_url",
        "access_warning",
    }
)
TECHNICAL_PREFIXES = ("message_", "activity_", "my_activity_", "rating_")

# Secrets: never stored in a log, whatever the rule says.
SENSITIVE_FIELDS = frozenset(
    {
        "password",
        "new_password",
        "password_crypt",
        "totp_secret",
        "api_key",
        "oauth_access_token",
        "oauth_refresh_token",
        "secret",
        "token",
        "signature_key",
        "private_key",
    }
)


class FieldAuditRule(models.Model):
    _name = "field.audit.rule"
    _description = "Field Audit Rule"
    _order = "sequence, id"

    name = fields.Char(required=True)
    active = fields.Boolean(default=True)
    sequence = fields.Integer(default=10)
    model_id = fields.Many2one(
        "ir.model",
        string="Model",
        required=True,
        ondelete="cascade",
        domain=[("transient", "=", False), ("abstract", "=", False)],
    )
    model_name = fields.Char(related="model_id.model", string="Model Name", store=True, index=True)
    all_fields = fields.Boolean(
        string="All Fields",
        default=False,
        help="Watch every stored field of the model, except technical fields (dates of creation and update, chatter, activities).",
    )
    field_ids = fields.Many2many(
        "ir.model.fields",
        "field_audit_rule_field_rel",
        "rule_id",
        "field_id",
        string="Fields",
        domain="[('model_id', '=', model_id), '|', ('store', '=', True), ('related', '!=', False), ('ttype', '!=', 'one2many')]",
    )
    log_create = fields.Boolean(string="Log Creations", default=True)
    log_write = fields.Boolean(string="Log Updates", default=True)
    log_unlink = fields.Boolean(string="Log Deletions", default=True, help="Stores a snapshot of the watched fields when a record is deleted.")
    group_ids = fields.Many2many(
        "res.groups",
        "field_audit_rule_group_rel",
        "rule_id",
        "group_id",
        string="Only for Users in Groups",
        help="Leave empty to audit every user, including scheduled actions and the API.",
    )
    retention_days = fields.Integer(
        string="Retention (days)",
        default=0,
        help="Entries older than this are deleted by the daily purge. 0 keeps them forever.",
    )
    action_id = fields.Many2one("ir.actions.server", string="History Action", readonly=True, ondelete="set null", copy=False)
    log_count = fields.Integer(compute="_compute_log_count")
    notes = fields.Text()

    _unique_model = models.Constraint("UNIQUE(model_id)", "There is already an audit rule for this model (it may be archived).")
    _check_retention = models.Constraint("CHECK(retention_days >= 0)", "The retention cannot be negative.")

    # ------------------------------------------------------------------
    # Constraints and computes
    # ------------------------------------------------------------------
    @api.constrains("model_id")
    def _check_model(self):
        for rule in self:
            model_name = rule.model_id.model
            if model_name in PROTECTED_MODELS or model_name not in self.env:
                raise ValidationError(self.env._("The model %s cannot be audited.", model_name))
            Model = self.env[model_name]
            if Model._transient or Model._abstract:
                raise ValidationError(self.env._("Transient and abstract models cannot be audited (%s).", model_name))

    @api.constrains("model_id", "all_fields", "field_ids", "log_create", "log_write", "log_unlink")
    def _check_fields(self):
        for rule in self:
            if not rule.all_fields and not rule.field_ids:
                raise ValidationError(self.env._("Choose the fields to watch, or tick 'All Fields'."))
            if not (rule.log_create or rule.log_write or rule.log_unlink):
                raise ValidationError(self.env._("Choose at least one event to log: creation, update or deletion."))
            wrong = rule.field_ids.filtered(lambda f, model=rule.model_id: f.model_id != model)
            if wrong:
                raise ValidationError(self.env._("The fields %s do not belong to %s.", ", ".join(wrong.mapped("name")), rule.model_name))
            secret = rule.field_ids.filtered(lambda f: f.name in SENSITIVE_FIELDS or f.ttype == "one2many")
            if secret:
                raise ValidationError(self.env._("The fields %s cannot be audited (secrets and one2many lists).", ", ".join(secret.mapped("name"))))

    @api.depends("model_name")
    def _compute_log_count(self):
        counts = dict(self.env["field.audit.log"]._read_group([("model_name", "in", self.mapped("model_name"))], ["model_name"], ["__count"]))
        for rule in self:
            rule.log_count = counts.get(rule.model_name, 0)

    @api.onchange("model_id")
    def _onchange_model_id(self):
        self.field_ids = False
        if self.model_id and not self.name:
            self.name = self.model_id.name

    # ------------------------------------------------------------------
    # CRUD: keep caches and the bound "History" action in sync
    # ------------------------------------------------------------------
    @api.model_create_multi
    def create(self, vals_list):
        rules = super().create(vals_list)
        rules._sync_history_action()
        self._fat_clear_cache()
        return rules

    def write(self, vals):
        result = super().write(vals)
        if "active" in vals or "model_id" in vals:
            self._sync_history_action()
        self._fat_clear_cache()
        return result

    def copy_data(self, default=None):
        raise UserError(self.env._("An audit rule cannot be duplicated: there is one rule per model. Create a new rule instead."))

    def unlink(self):
        self.sudo().action_id.unlink()
        result = super().unlink()
        self._fat_clear_cache()
        return result

    @api.model
    def _fat_clear_cache(self):
        self.env.registry.clear_cache()

    def _sync_history_action(self):
        """Keep one 'Audit history' entry in the Action menu of each audited model."""
        Action = self.env["ir.actions.server"].sudo()
        for rule in self:
            if rule.active:
                vals = {
                    "name": self.env._("Audit History"),
                    "model_id": rule.model_id.id,
                    "binding_model_id": rule.model_id.id,
                    "binding_type": "action",
                    "binding_view_types": "list,form",
                    "state": "code",
                    "code": "action = env['field.audit.log']._history_action(model._name, records.ids)",
                    "group_ids": [(6, 0, [self.env.ref("hx_field_audit_trail.group_audit_viewer").id])],
                }
                if rule.action_id:
                    rule.sudo().action_id.write(vals)
                else:
                    rule.sudo().action_id = Action.create(vals)
            elif rule.action_id:
                rule.sudo().action_id.unlink()

    # ------------------------------------------------------------------
    # Resolution, cached per model
    # ------------------------------------------------------------------
    @api.model
    def _fat_is_enabled(self):
        """Cheap guard for the ORM overrides: skip while the module tables
        are not installed yet (first install, uninstall) and when explicitly
        disabled through the context."""
        env = self.env
        if env.context.get(MODULE_UNINSTALL_FLAG):
            # the module is being uninstalled and its tables are half dropped already
            return False
        if env.context.get("audit_disable") and env.su:
            # explicit opt-out for server code; the context comes from the
            # client in RPC calls, so a plain user cannot use it
            return False
        registry = env.registry
        ready = registry.__dict__.get("_fat_table_ready")
        if ready is None:
            ready = self._fat_check_ready()
            if ready is not None:
                registry._fat_table_ready = ready
        return bool(ready)

    @api.model
    def _fat_check_ready(self):
        """``True`` when the module is installed and its tables exist, ``False``
        while it is being removed, ``None`` while the state is transient and
        must be checked again (installing, upgrading)."""
        cr = self.env.cr
        cr.execute("SELECT state FROM ir_module_module WHERE name = 'hx_field_audit_trail'")
        row = cr.fetchone()
        state = row[0] if row else None
        if state == "to remove":
            return False
        if state != "installed":
            return None
        return True if tools.sql.table_exists(cr, "field_audit_rule") else None

    @api.model
    def _fat_tracked_field_names(self, model_name, all_fields, selected_names):
        Model = self.env[model_name]
        if not all_fields:
            return frozenset(name for name in selected_names if name in Model._fields and name not in SENSITIVE_FIELDS)
        names = set()
        for name, field in Model._fields.items():
            # stored fields plus the fields inherited through _inherits
            # (e.g. the partner fields of a user), which are writable here
            if not (field.store or field.inherited) or field.type == "one2many":
                continue
            if name in TECHNICAL_FIELDS or name in SENSITIVE_FIELDS or name.startswith(TECHNICAL_PREFIXES):
                continue
            names.add(name)
        return frozenset(names)

    @api.model
    @tools.ormcache("model_name")
    def _fat_model_config(self, model_name):
        """Configuration of the active rule on ``model_name`` or ``None``.

        Returns a tuple so the value is safe to cache:
        ``(rule_id, tracked_fields, log_create, log_write, log_unlink, group_ids)``
        where ``tracked_fields`` is a frozenset of field names.
        """
        rule = self.sudo().search([("model_name", "=", model_name)], limit=1)
        if not rule:
            return None
        tracked = self._fat_tracked_field_names(model_name, rule.all_fields, rule.field_ids.mapped("name"))
        return (rule.id, tracked, rule.log_create, rule.log_write, rule.log_unlink, frozenset(rule.group_ids.ids))

    @api.model
    @tools.ormcache("self.env.uid", "model_name")
    def _fat_user_applies(self, model_name):
        config = self._fat_model_config(model_name)
        if not config:
            return False
        group_ids = config[5]
        if not group_ids:
            return True
        user = self.env["res.users"].sudo().browse(self.env.uid)
        if user.id == SUPERUSER_ID:
            return False
        return bool(group_ids & set(user._get_group_ids()))

    @api.model
    def _fat_get_config(self, model_name):
        """Entry point for the ORM overrides: config tuple or ``None``."""
        if model_name in PROTECTED_MODELS or not self._fat_is_enabled():
            return None
        config = self._fat_model_config(model_name)
        if not config or not self._fat_user_applies(model_name):
            return None
        return config

    # ------------------------------------------------------------------
    # Actions and cron
    # ------------------------------------------------------------------
    def action_view_logs(self):
        self.ensure_one()
        action = self.env["ir.actions.actions"]._for_xml_id("hx_field_audit_trail.action_field_audit_log")
        action["domain"] = [("model_name", "=", self.model_name)]
        action["context"] = {"search_default_model_name": self.model_name}
        return action

    @api.model
    def _cron_purge_logs(self, batch_size=5000):
        Log = self.env["field.audit.log"].sudo()
        now = fields.Datetime.now()
        for rule in self.sudo().with_context(active_test=False).search([("retention_days", ">", 0)]):
            limit_date = now - timedelta(days=rule.retention_days)
            total = 0
            while True:
                logs = Log.search([("model_name", "=", rule.model_name), ("date", "<", limit_date)], limit=batch_size)
                if not logs:
                    break
                total += len(logs)
                logs.with_context(fat_internal=True).unlink()
                if "ir_cron_progress_id" in self.env.context:
                    self.env["ir.cron"]._commit_progress(len(logs))
            if total:
                _logger.info("Field Audit Trail: purged %s log(s) of %s older than %s days", total, rule.model_name, rule.retention_days)
        return True
