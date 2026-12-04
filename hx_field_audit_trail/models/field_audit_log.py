import threading
from urllib.parse import urlparse

from odoo import api, fields, models
from odoo.exceptions import AccessError, MissingError, UserError
from odoo.http import request
from odoo.tools import format_datetime

ACTIONS = [("create", "Created"), ("write", "Updated"), ("unlink", "Deleted")]
ORIGINS = [
    ("ui", "Web interface"),
    ("api", "API / RPC"),
    ("import", "Import"),
    ("cron", "Scheduled action"),
    ("server", "Server code"),
]


class FieldAuditLog(models.Model):
    _name = "field.audit.log"
    _description = "Audit Log"
    _order = "date desc, id desc"

    model_id = fields.Many2one("ir.model", string="Model", ondelete="cascade", index=True)
    model_name = fields.Char(string="Model Name", required=True, index=True)
    model_description = fields.Char(string="Model Description")
    res_id = fields.Integer(string="Record ID", required=True, index=True)
    res_name = fields.Char(string="Record")
    action = fields.Selection(ACTIONS, required=True, index=True)
    user_id = fields.Many2one("res.users", string="User", ondelete="set null", index=True)
    user_name = fields.Char(string="User Name", help="Kept even if the user is deleted later.")
    date = fields.Datetime(required=True, index=True, default=fields.Datetime.now)
    origin = fields.Selection(ORIGINS, required=True, default="server")
    ip_address = fields.Char(string="IP Address")
    company_id = fields.Many2one("res.company", string="Company", ondelete="set null", index=True)
    rule_id = fields.Many2one("field.audit.rule", string="Rule", ondelete="set null")
    line_ids = fields.One2many("field.audit.log.line", "log_id", string="Changes")
    line_count = fields.Integer(string="Number of Changes", compute="_compute_line_count", store=True)

    @api.depends("line_ids")
    def _compute_line_count(self):
        for log in self:
            log.line_count = len(log.line_ids)

    @api.depends("model_description", "model_name", "res_name", "res_id", "action", "date", "user_id")
    @api.depends_context("fat_history", "tz", "lang")
    def _compute_display_name(self):
        labels = dict(self._fields["action"]._description_selection(self.env))
        history = self.env.context.get("fat_history")
        for log in self:
            label = labels.get(log.action, log.action)
            if history:
                # inside the history of one record the record name is noise:
                # show when, who and what instead
                when = format_datetime(self.env, log.date, dt_format="short") if log.date else ""
                log.display_name = f"{when} - {log.user_name or log.user_id.name or ''} - {label}"
            else:
                record = log.res_name or f"#{log.res_id}"
                log.display_name = f"{log.model_description or log.model_name}: {record} ({label})"

    # ------------------------------------------------------------------
    # Immutability
    # ------------------------------------------------------------------
    def write(self, vals):
        if not self.env.context.get("fat_internal"):
            raise UserError(self.env._("Audit logs cannot be modified."))
        return super().write(vals)

    def unlink(self):
        if not self.env.context.get("fat_internal") and not self.env.user.has_group("hx_field_audit_trail.group_audit_manager"):
            raise UserError(self.env._("Only audit managers can delete audit logs."))
        return super().unlink()

    # ------------------------------------------------------------------
    # Helpers used by the engine
    # ------------------------------------------------------------------
    @api.model
    def _current_origin(self):
        """Return ``(origin, ip_address)`` of the running operation.

        ``request`` is unexposed by Odoo while an XML-RPC/JSON-RPC call is
        dispatched, so the URL stored on the worker thread is the fallback.
        """
        context = self.env.context
        ip = None
        path = ""
        if request:
            try:
                ip = request.httprequest.remote_addr
                path = request.httprequest.path or ""
            except Exception:  # noqa: BLE001 - a request object outside an HTTP call
                path = ""
        else:
            url = getattr(threading.current_thread(), "url", None)
            if url:
                path = urlparse(url).path or ""
        if context.get("import_file") or context.get("fat_import"):
            return "import", ip
        if path.startswith(("/xmlrpc", "/jsonrpc", "/json/")):
            return "api", ip
        if request:
            return "ui", ip
        if context.get("cron_id") or context.get("ir_cron_progress_id"):
            return "cron", ip
        if path:
            return "ui", ip
        return "server", ip

    @api.model
    def _history_action(self, model_name, res_ids):
        """Action showing the changes of the given records (used by the
        'History' button and the Action menu entry)."""
        action = self.env["ir.actions.actions"]._for_xml_id("hx_field_audit_trail.action_field_audit_log_line")
        res_ids = list(res_ids or [])
        action["domain"] = [("model_name", "=", model_name), ("res_id", "in", res_ids)]
        action["context"] = {"search_default_group_by_log": 1, "fat_history": 1} if len(res_ids) == 1 else {"search_default_group_by_record": 1}
        if len(res_ids) == 1 and model_name in self.env:
            try:
                record = self.env[model_name].browse(res_ids[0])
                record.check_access("read")
                name = record.display_name if record.exists() else None
            except (AccessError, MissingError):
                name = None
            if name:
                action["display_name"] = action["name"] = self.env._("History: %s", name)
        return action

    def action_open_record(self):
        self.ensure_one()
        if self.model_name not in self.env or not self.env[self.model_name].browse(self.res_id).exists():
            raise UserError(self.env._("This record does not exist anymore."))
        return {
            "type": "ir.actions.act_window",
            "res_model": self.model_name,
            "res_id": self.res_id,
            "view_mode": "form",
            "target": "current",
        }


class FieldAuditLogLine(models.Model):
    _name = "field.audit.log.line"
    _description = "Audit Change"
    _order = "date desc, log_id desc, id"

    log_id = fields.Many2one("field.audit.log", string="Log", required=True, ondelete="cascade", index=True)
    field_id = fields.Many2one("ir.model.fields", string="Field", ondelete="set null")
    field_name = fields.Char(string="Field Name", required=True)
    field_label = fields.Char(string="Field Label", required=True)
    field_type = fields.Char(string="Field Type")
    old_value = fields.Text(string="Old Value")
    new_value = fields.Text(string="New Value")
    # denormalised from the log so the flat "Changes" view is fast to search and group
    model_name = fields.Char(related="log_id.model_name", store=True, index=True)
    model_description = fields.Char(related="log_id.model_description", store=True)
    res_id = fields.Integer(related="log_id.res_id", store=True, index=True)
    res_name = fields.Char(related="log_id.res_name", store=True)
    action = fields.Selection(related="log_id.action", store=True)
    user_id = fields.Many2one(related="log_id.user_id", store=True, index=True)
    date = fields.Datetime(related="log_id.date", store=True, index=True)
    origin = fields.Selection(related="log_id.origin", store=True)
    company_id = fields.Many2one(related="log_id.company_id", store=True, index=True)

    def write(self, vals):
        if not self.env.context.get("fat_internal"):
            raise UserError(self.env._("Audit logs cannot be modified."))
        return super().write(vals)

    def unlink(self):
        if not self.env.context.get("fat_internal") and not self.env.user.has_group("hx_field_audit_trail.group_audit_manager"):
            raise UserError(self.env._("Only audit managers can delete audit logs."))
        return super().unlink()

    def action_open_record(self):
        self.ensure_one()
        return self.log_id.action_open_record()
