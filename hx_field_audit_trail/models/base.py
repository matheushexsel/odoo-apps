"""ORM hooks: snapshot the watched fields before and after a change and log the differences."""

import json
import logging
from collections import defaultdict
from contextlib import contextmanager

import psycopg2
from lxml import etree
from odoo import api, fields, models
from odoo.exceptions import AccessError
from odoo.tools import html2plaintext

_logger = logging.getLogger(__name__)

MAX_ITEMS = 50  # relational lists longer than this are truncated in the stored text
MAX_TEXT = 20000


def _is_id(value):
    """``read(load=None)`` gives ``False`` for an empty many2one; bool is an int in Python."""
    return isinstance(value, int) and not isinstance(value, bool)


class Base(models.AbstractModel):
    _inherit = "base"

    # ------------------------------------------------------------------
    # ORM overrides
    # ------------------------------------------------------------------
    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        config = self._fat_config()
        if config and config[2] and records:
            with records._fat_guard("create"):
                records._fat_log_create(config)
        return records

    def write(self, vals):
        config = self._fat_config() if self else None
        if not config or not config[3]:
            return super().write(vals)
        names = [name for name in vals if name in config[1]]
        if not names:
            return super().write(vals)
        before = {}
        with self._fat_guard("write"):
            before = self._fat_snapshot(names)
        result = super().write(vals)
        with self._fat_guard("write"):
            after = self._fat_snapshot(names)
            self._fat_log_changes("write", config, names, before, after)
        return result

    def unlink(self):
        config = self._fat_config() if self else None
        if config and config[4]:
            with self._fat_guard("unlink"):
                names = sorted(config[1])
                before = self._fat_snapshot(names)
                self._fat_log_changes("unlink", config, names, before, {})
        return super().unlink()

    @api.model
    def load(self, fields, data):
        # the import wizard and the ``load`` RPC both end up here: mark the
        # operation so the logs show "Import" as origin. A private key is
        # used because ``import_file`` changes how Odoo validates external ids.
        return super(Base, self.with_context(fat_import=True)).load(fields, data)

    @contextmanager
    def _fat_guard(self, action):
        """The audit must never block the business operation: a Python error
        while snapshotting or formatting is logged and the operation goes on.
        Database errors leave the transaction unusable, so they propagate."""
        try:
            yield
        except psycopg2.Error:
            raise
        except Exception:  # deliberately broad, see docstring
            _logger.exception("Field Audit Trail could not record the %s of %s %s", action, self._name, self.ids)

    # ------------------------------------------------------------------
    # Engine
    # ------------------------------------------------------------------
    @api.model
    def _fat_config(self):
        return self.env["field.audit.rule"]._fat_get_config(self._name)

    def _fat_snapshot(self, names):
        """``{record id: {field name: raw value}}`` for the given stored fields.

        Read as superuser so field-level groups do not get in the way, with
        ``bin_size`` so binary fields come back as a size instead of the data.
        """
        if not names or not self:
            return {}
        extra = ["company_id"] if "company_id" in self._fields and self._fields["company_id"].comodel_name == "res.company" else []
        fields_to_read = list(dict.fromkeys(list(names) + extra))
        binary_names = [name for name in names if self._fields[name].type == "binary"]
        if binary_names:
            # attachment-backed binaries only expose their size once flushed,
            # and the ``bin_size`` cache entry must be refreshed afterwards
            self.flush_recordset(binary_names)
            self.invalidate_recordset(binary_names)
        records = self.sudo().with_context(bin_size=True, active_test=False, prefetch_fields=False)
        result = {}
        for values in records.read(fields_to_read, load=None):
            result[values["id"]] = values
        return result

    def _fat_record_names(self):
        names = {}
        for record in self.sudo().with_context(active_test=False):
            try:
                names[record.id] = record.display_name or ""
            except Exception:  # noqa: BLE001 - a broken display name must never block the change
                names[record.id] = ""
        return names

    def _fat_log_create(self, config):
        names = sorted(config[1])
        after = self._fat_snapshot(names)
        self._fat_log_changes("create", config, names, {}, after)

    def _fat_log_changes(self, action, config, names, before, after):
        """Create one ``field.audit.log`` per record with a line per changed field."""
        Log = self.env["field.audit.log"].sudo().with_context(fat_internal=True)
        origin, ip = Log._current_origin()
        record_names = self._fat_record_names()
        model = self.env["ir.model"].sudo()._get(self._name)
        now = fields.Datetime.now()
        binary_names = {name for name in names if self._fields[name].type in ("binary", "image")}
        field_ids = self.env["ir.model.fields"].sudo()._get_ids(self._name)
        names_cache = self._fat_resolve_names(names, before, after)
        vals_list = []
        for record in self:
            old = before.get(record.id, {})
            new = after.get(record.id, {})
            lines = []
            for name in names:
                old_raw = old.get(name)
                new_raw = new.get(name)
                if action == "write" and name not in binary_names and self._fat_same(old_raw, new_raw):
                    continue
                if action == "create" and self._fat_empty(new_raw):
                    continue
                if action == "unlink" and self._fat_empty(old_raw):
                    continue
                field = self._fields[name]
                lines.append(
                    (
                        0,
                        0,
                        {
                            "field_id": field_ids.get(name),
                            "field_name": name,
                            "field_label": field._description_string(self.env) or name,
                            "field_type": field.type,
                            "old_value": self._fat_format(field, old_raw, names_cache) if action != "create" else False,
                            "new_value": self._fat_format(field, new_raw, names_cache) if action != "unlink" else False,
                        },
                    )
                )
            if not lines:
                continue
            company_raw = (old or new).get("company_id")
            vals_list.append(
                {
                    "model_id": model.id,
                    "model_name": self._name,
                    "model_description": model.name,
                    "res_id": record.id,
                    "res_name": record_names.get(record.id, ""),
                    "action": action,
                    "user_id": self.env.uid,
                    "user_name": self.env.user.name,
                    "date": now,
                    "origin": origin,
                    "ip_address": ip,
                    "company_id": company_raw if _is_id(company_raw) else False,
                    "rule_id": config[0],
                    "line_ids": lines,
                }
            )
        if vals_list:
            Log.create(vals_list)

    # ------------------------------------------------------------------
    # Value helpers
    # ------------------------------------------------------------------
    def _fat_resolve_names(self, names, before, after):
        """Display names of every related record referenced by the snapshots,
        resolved once per comodel: ``{comodel: {id: display_name}}``."""
        wanted = defaultdict(set)
        for name in names:
            field = self._fields[name]
            if field.type not in ("many2one", "many2many", "one2many"):
                continue
            for snapshot in (before, after):
                for values in snapshot.values():
                    raw = values.get(name)
                    ids = [raw] if _is_id(raw) else list(raw or [])[:MAX_ITEMS]
                    wanted[field.comodel_name].update(i for i in ids if _is_id(i))
        cache = {}
        for comodel_name, ids in wanted.items():
            if comodel_name not in self.env:
                continue
            records = self.env[comodel_name].sudo().with_context(active_test=False).browse(sorted(ids)).exists()
            resolved = cache.setdefault(comodel_name, {})
            try:
                for record in records:
                    resolved[record.id] = record.display_name
            except Exception:  # noqa: BLE001 - a broken display name is not an audit failure
                for record in records:
                    resolved.setdefault(record.id, "")
        return cache

    @staticmethod
    def _fat_same(old, new):
        if isinstance(old, list) and isinstance(new, list):
            return sorted(old) == sorted(new)
        old = False if old in (None, "") else old
        new = False if new in (None, "") else new
        return old == new

    @staticmethod
    def _fat_empty(value):
        return value is None or value is False or value == "" or value == []

    def _fat_format(self, field, raw, names_cache=None):
        """Human readable text for a raw value as returned by ``read(load=None)``."""
        ftype = field.type
        if ftype == "boolean":
            return self.env._("Yes") if raw else self.env._("No")
        if raw is None or raw is False:
            return False
        try:
            if ftype == "many2one":
                return self._fat_names(field.comodel_name, [raw], names_cache)
            if ftype in ("many2many", "one2many"):
                return self._fat_names(field.comodel_name, raw, names_cache)
            if ftype == "selection":
                labels = dict(field._description_selection(self.env))
                return str(labels.get(raw, raw))
            if ftype == "datetime":
                return fields.Datetime.to_string(fields.Datetime.context_timestamp(self, raw))
            if ftype == "date":
                return fields.Date.to_string(raw)
            if ftype in ("binary", "image"):
                if isinstance(raw, bytes):
                    raw = raw.decode("utf-8", "replace")
                return self.env._("File (%s)", raw) if isinstance(raw, str) and len(raw) < 64 else self.env._("File")
            if ftype == "html":
                return (html2plaintext(raw) or "")[:MAX_TEXT]
            if ftype in ("float", "monetary"):
                digits = field.get_digits(self.env) if hasattr(field, "get_digits") else None
                return f"{raw:.{digits[1]}f}" if digits else str(raw)
            if ftype in ("json", "properties", "properties_definition"):
                return json.dumps(raw, default=str, ensure_ascii=False)[:MAX_TEXT]
            if ftype == "reference":
                return str(raw)
            return str(raw)[:MAX_TEXT]
        except Exception:  # noqa: BLE001 - formatting must never block the change
            return str(raw)[:MAX_TEXT]

    def _fat_names(self, comodel_name, ids, names_cache=None):
        ids = [i for i in (ids or []) if _is_id(i)]
        if not ids:
            return False
        if comodel_name not in self.env:
            return ", ".join(str(i) for i in ids)
        shown = ids[:MAX_ITEMS]
        if names_cache is not None and comodel_name in names_cache:
            resolved = names_cache[comodel_name]
            names = [f"{resolved[i]} [{i}]" for i in shown if i in resolved]
        else:
            records = self.env[comodel_name].sudo().with_context(active_test=False).browse(shown).exists()
            names = []
            for record in records:
                try:
                    names.append(f"{record.display_name} [{record.id}]")
                except Exception:  # noqa: BLE001 - a broken display name is not an audit failure
                    names.append(f"[{record.id}]")
        if not names:
            return False
        if len(ids) > MAX_ITEMS:
            names.append(self.env._("... and %s more", len(ids) - MAX_ITEMS))
        return ", ".join(names)

    # ------------------------------------------------------------------
    # History button
    # ------------------------------------------------------------------
    def action_fat_history(self):
        if not self.env.user.has_group("hx_field_audit_trail.group_audit_viewer"):
            raise AccessError(self.env._("Only audit viewers can see the history of a record."))
        return self.env["field.audit.log"]._history_action(self._name, self.ids)

    @api.model
    def get_view(self, view_id=None, view_type="form", **options):
        result = super().get_view(view_id, view_type, **options)
        if view_type != "form" or self._name in ("field.audit.rule", "field.audit.log", "field.audit.log.line"):
            return result
        Rule = self.env["field.audit.rule"]
        if not Rule._fat_is_enabled() or not Rule._fat_model_config(self._name):
            return result
        if not self.env.user.has_group("hx_field_audit_trail.group_audit_viewer"):
            return result
        root = etree.fromstring(result["arch"])
        boxes = root.xpath("//div[@name='button_box']") or root.xpath("//div[contains(concat(' ', normalize-space(@class), ' '), ' oe_button_box ')]")
        if not boxes:
            return result
        box = boxes[0]
        if box.xpath(".//button[@name='action_fat_history']"):
            return result
        button = etree.SubElement(box, "button")
        button.set("name", "action_fat_history")
        button.set("type", "object")
        button.set("class", "oe_stat_button")
        button.set("icon", "fa-history")
        button.set("string", self.env._("History"))
        button.set("invisible", "not id")
        result["arch"] = etree.tostring(root, encoding="unicode")
        return result
