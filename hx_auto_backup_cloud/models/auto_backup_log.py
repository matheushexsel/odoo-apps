from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import human_size


class AutoBackupLog(models.Model):
    _name = "auto.backup.log"
    _description = "Auto Backup Log"
    _order = "date_start desc, id desc"

    config_id = fields.Many2one("auto.backup.config", required=True, ondelete="cascade", index=True)
    name = fields.Char(string="File Name", readonly=True)
    db_name = fields.Char(related="config_id.db_name", string="Database")
    destination_type = fields.Selection(related="config_id.destination_type", string="Destination")
    trigger = fields.Selection([("manual", "Manual"), ("cron", "Scheduled")], readonly=True, required=True, default="manual")
    state = fields.Selection(
        [("running", "Running"), ("done", "Success"), ("failed", "Failed")],
        default="running",
        readonly=True,
        required=True,
        index=True,
    )
    date_start = fields.Datetime(string="Started", readonly=True, default=fields.Datetime.now)
    date_end = fields.Datetime(string="Finished", readonly=True)
    duration = fields.Float(string="Duration (s)", readonly=True, digits=(16, 1))
    size = fields.Integer(string="Size (bytes)", readonly=True)
    size_human = fields.Char(string="Size", compute="_compute_size_human")
    message = fields.Text(readonly=True)
    available = fields.Boolean(
        string="Available in Destination",
        default=False,
        readonly=True,
        help="Unchecked once the file has been removed by the retention policy.",
    )
    encrypted = fields.Boolean(compute="_compute_encrypted")

    @api.depends("size")
    def _compute_size_human(self):
        for log in self:
            log.size_human = human_size(log.size or 0) if log.size else ""

    @api.depends("name")
    def _compute_encrypted(self):
        for log in self:
            log.encrypted = bool(log.name and log.name.endswith(".enc"))

    def _check_downloadable(self):
        self.ensure_one()
        if self.state != "done" or not self.available or not self.name:
            raise UserError(self.env._("This backup is not available in its destination anymore."))

    def action_download(self):
        self._check_downloadable()
        return {
            "type": "ir.actions.act_url",
            "url": f"/hx_auto_backup_cloud/download/{self.id}",
            "target": "self",
        }

    def action_restore(self):
        self._check_downloadable()
        action = self.env["ir.actions.actions"]._for_xml_id("hx_auto_backup_cloud.action_auto_backup_restore")
        action["context"] = {"default_source": "log", "default_config_id": self.config_id.id, "default_log_id": self.id}
        return action
