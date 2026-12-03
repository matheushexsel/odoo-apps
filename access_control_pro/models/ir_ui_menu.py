from odoo import api, models


class IrUiMenu(models.Model):
    _inherit = "ir.ui.menu"

    @api.model
    def _visible_menu_ids(self, debug=False):
        visible = super()._visible_menu_ids(debug)
        hidden = self.env["access.control.rule"]._get_hidden_menu_ids()
        if hidden:
            return set(visible) - set(hidden)
        return visible
