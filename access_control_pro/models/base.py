from lxml import etree

from odoo import api, models
from odoo.exceptions import AccessError

# Tags that start a (sub)view inside an architecture.
VIEW_ROOT_TAGS = {
    "form", "list", "tree", "kanban", "calendar", "search", "pivot", "graph",
    "activity", "gantt", "cohort", "map", "hierarchy",
}
CREATE_TAGS = {"form", "list", "tree", "kanban", "calendar", "activity"}
EDIT_TAGS = {"form", "list", "tree", "kanban", "calendar"}
DELETE_TAGS = {"form", "list", "tree", "kanban"}
IMPORT_TAGS = {"list", "tree", "kanban"}


class Base(models.AbstractModel):
    _inherit = "base"

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    @api.model
    def _acp_restrictions(self):
        return self.env["access.control.rule"]._get_restrictions(self._name)

    @api.model
    def _acp_deny(self, message):
        raise AccessError(
            self.env._("%(message)s (model %(model)s, Access Control Pro)", message=message, model=self._name)
        )

    # ------------------------------------------------------------------
    # View architecture
    # ------------------------------------------------------------------
    @api.model
    def get_view(self, view_id=None, view_type="form", **options):
        result = super().get_view(view_id, view_type, **options)
        Rule = self.env["access.control.rule"]
        if not Rule._acp_is_enabled() or not Rule._acp_user_has_rules():
            return result
        root = etree.fromstring(result["arch"])
        if self._acp_apply_to_arch(root):
            result["arch"] = etree.tostring(root, encoding="unicode")
        return result

    @api.model
    def _acp_apply_to_arch(self, root):
        """Apply the user restrictions to ``root`` (the view of ``self``)
        and to every embedded sub-view. Returns True when something changed."""
        Rule = self.env["access.control.rule"]
        changed = False
        # stack of (node, model_name, root_tag)
        stack = [(root, self._name, root.tag)]
        restrictions_cache = {}

        def restrictions_for(model_name):
            if model_name not in restrictions_cache:
                value = Rule._get_restrictions(model_name) if model_name in self.env else None
                restrictions_cache[model_name] = value["ui"] if value else None
            return restrictions_cache[model_name]

        # apply root level flags of the top view
        changed |= self._acp_apply_root_flags(root, restrictions_for(self._name))

        while stack:
            node, model_name, root_tag = stack.pop()
            ui = restrictions_for(model_name)
            for child in node:
                if not isinstance(child.tag, str):
                    continue
                tag = child.tag
                if tag == "field":
                    fname = child.get("name")
                    if ui:
                        changed |= self._acp_apply_field(child, fname, ui, root_tag)
                    # embedded sub-views belong to the comodel
                    field = self.env[model_name]._fields.get(fname) if model_name in self.env else None
                    comodel = field.comodel_name if field and field.relational else None
                    for sub in child:
                        if not isinstance(sub.tag, str):
                            continue
                        if sub.tag in VIEW_ROOT_TAGS and comodel:
                            changed |= self.env[comodel]._acp_apply_root_flags(sub, restrictions_for(comodel))
                            stack.append((sub, comodel, sub.tag))
                        else:
                            stack.append((sub, model_name, root_tag))
                    continue
                if tag == "groupby" and child.get("name"):
                    # <groupby> children (buttons, fields) belong to the comodel
                    field = self.env[model_name]._fields.get(child.get("name")) if model_name in self.env else None
                    comodel = field.comodel_name if field and field.relational else model_name
                    stack.append((child, comodel, root_tag))
                    continue
                if ui:
                    if tag == "button" and child.get("name") in ui["buttons"]:
                        child.set("invisible", "True")
                        changed = True
                    elif tag == "label" and child.get("for") in ui["invisible"]:
                        child.set("invisible", "True")
                        changed = True
                stack.append((child, model_name, root_tag))
        return changed

    @api.model
    def _acp_apply_root_flags(self, node, ui):
        if not ui or node.tag not in VIEW_ROOT_TAGS:
            return False
        flags = ui["flags"]
        changed = False
        tag = node.tag
        if "create" in flags and tag in CREATE_TAGS:
            node.set("create", "0")
            changed = True
        if ("edit" in flags or "readonly_all" in flags) and tag in EDIT_TAGS:
            node.set("edit", "0")
            changed = True
        if "delete" in flags and tag in DELETE_TAGS:
            node.set("delete", "0")
            changed = True
        if "duplicate" in flags and tag == "form":
            node.set("duplicate", "0")
            changed = True
        if "export" in flags and tag in ("list", "tree"):
            node.set("export_xlsx", "0")
            changed = True
        if "import" in flags and tag in IMPORT_TAGS:
            node.set("import", "0")
            changed = True
        return changed

    @api.model
    def _acp_apply_field(self, node, fname, ui, root_tag):
        changed = False
        if fname in ui["invisible"]:
            if root_tag in ("list", "tree"):
                node.set("column_invisible", "True")
            node.set("invisible", "True")
            changed = True
        if root_tag == "search":
            return changed
        if fname in ui["readonly"] or "readonly_all" in ui["flags"]:
            node.set("readonly", "True")
            changed = True
        if fname in ui["required"]:
            node.set("required", "True")
            changed = True
        return changed

    # ------------------------------------------------------------------
    # Field metadata
    # ------------------------------------------------------------------
    @api.model
    def fields_get(self, allfields=None, attributes=None):
        result = super().fields_get(allfields=allfields, attributes=attributes)
        restrictions = self._acp_restrictions()
        if not restrictions:
            return result
        ui = restrictions["ui"]
        readonly = set(ui["readonly"])
        if "archive" in ui["flags"] and self._active_name:
            readonly.add(self._active_name)
        for fname in readonly:
            description = result.get(fname)
            if description is not None and (attributes is None or "readonly" in attributes):
                description["readonly"] = True
        return result

    @api.model
    def _has_field_access(self, field, operation):
        if operation == "write" and not self.env.su:
            restrictions = self._acp_restrictions()
            if restrictions:
                strict = restrictions["strict"]
                if (
                    field.name in strict["readonly"]
                    or "readonly_all" in strict["flags"]
                    or ("archive" in strict["flags"] and field.name == self._active_name)
                ):
                    return False
        return super()._has_field_access(field, operation)

    # ------------------------------------------------------------------
    # Server-side enforcement
    # ------------------------------------------------------------------
    def export_data(self, fields_to_export):
        restrictions = self._acp_restrictions()
        if restrictions and "export" in restrictions["ui"]["flags"]:
            self._acp_deny(self.env._("You are not allowed to export these records."))
        return super().export_data(fields_to_export)

    @api.model
    def load(self, fields, data):
        restrictions = self._acp_restrictions()
        if restrictions and "import" in restrictions["ui"]["flags"]:
            self._acp_deny(self.env._("You are not allowed to import records."))
        return super().load(fields, data)

    def copy(self, default=None):
        restrictions = self._acp_restrictions()
        if restrictions and "duplicate" in restrictions["strict"]["flags"]:
            self._acp_deny(self.env._("You are not allowed to duplicate these records."))
        return super().copy(default=default)

    def action_archive(self):
        restrictions = self._acp_restrictions()
        if restrictions and "archive" in restrictions["strict"]["flags"]:
            self._acp_deny(self.env._("You are not allowed to archive these records."))
        return super().action_archive()

    def action_unarchive(self):
        restrictions = self._acp_restrictions()
        if restrictions and "archive" in restrictions["strict"]["flags"]:
            self._acp_deny(self.env._("You are not allowed to unarchive these records."))
        return super().action_unarchive()

    @api.model_create_multi
    def create(self, vals_list):
        restrictions = self._acp_restrictions()
        if restrictions and "create" in restrictions["strict"]["flags"]:
            self._acp_deny(self.env._("You are not allowed to create records."))
        return super().create(vals_list)

    def write(self, vals):
        restrictions = self._acp_restrictions()
        strict_flags = restrictions["strict"]["flags"] if restrictions else ()
        if "edit" in strict_flags or "readonly_all" in strict_flags:
            self._acp_deny(self.env._("You are not allowed to modify these records."))
        return super().write(vals)

    def unlink(self):
        restrictions = self._acp_restrictions()
        if restrictions and "delete" in restrictions["strict"]["flags"]:
            self._acp_deny(self.env._("You are not allowed to delete these records."))
        return super().unlink()
