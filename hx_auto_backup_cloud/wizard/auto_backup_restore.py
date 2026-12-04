import base64
import logging
import os
import re
import tempfile

import odoo
from odoo import api, fields, models
from odoo.exceptions import UserError

from ..utils import crypto

_logger = logging.getLogger(__name__)

DB_NAME_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]*$")


class AutoBackupRestore(models.TransientModel):
    _name = "auto.backup.restore"
    _description = "Restore a Backup into a New Database"

    source = fields.Selection(
        [("log", "A backup made by Auto Backup Cloud"), ("upload", "A backup file from my computer")],
        default="log",
        required=True,
    )
    config_id = fields.Many2one("auto.backup.config", string="Configuration")
    log_id = fields.Many2one(
        "auto.backup.log",
        string="Backup",
        domain="[('config_id', '=', config_id), ('state', '=', 'done'), ('available', '=', True)]",
    )
    upload_file = fields.Binary(string="Backup File")
    upload_filename = fields.Char()
    new_db_name = fields.Char(string="New Database Name", required=True)
    password = fields.Char(
        string="Encryption Password",
        help="Only needed when the backup was encrypted.",
    )
    neutralize = fields.Boolean(
        string="Neutralize (test copy)",
        default=True,
        help="Disable outgoing e-mails, scheduled actions and external integrations in the restored database. Recommended for test copies.",
    )

    @api.onchange("config_id")
    def _onchange_config_id(self):
        if self.log_id and self.log_id.config_id != self.config_id:
            self.log_id = False
        if self.config_id and not self.new_db_name:
            self.new_db_name = f"{self.config_id.db_name}_restored"

    def _check_new_db_name(self):
        name = (self.new_db_name or "").strip()
        if not DB_NAME_RE.match(name) or len(name) > 63:
            raise UserError(self.env._("Invalid database name. Use letters, digits, '_', '-' or '.' only."))
        if name == self.env.cr.dbname:
            raise UserError(self.env._("You cannot overwrite the current database. Choose a new name."))
        if odoo.service.db.exp_db_exist(name):
            raise UserError(self.env._("A database named %s already exists.", name))
        return name

    def _fetch_source(self, tmp_dir):
        """Put the backup file in ``tmp_dir`` and return its path."""
        if self.source == "log":
            if not self.log_id:
                raise UserError(self.env._("Please choose the backup to restore."))
            self.log_id._check_downloadable()
            path = os.path.join(tmp_dir, self.log_id.name)
            self.log_id.config_id._get_destination().download(self.log_id.name, path)
            return path
        if not self.upload_file:
            raise UserError(self.env._("Please upload a backup file."))
        path = os.path.join(tmp_dir, os.path.basename(self.upload_filename or "backup.zip"))
        with open(path, "wb") as fh:
            fh.write(base64.b64decode(self.upload_file))
        return path

    @api.model
    def _restore_database(self, db_name, dump_path, neutralize=False):
        """Create ``db_name`` from ``dump_path`` (zip or pg_dump custom format).

        Uses Odoo's own restore routine; the dbuuid is regenerated so the copy
        never conflicts with the original (enterprise code, cron, IAP).
        """
        if crypto.is_encrypted_file(dump_path):
            raise UserError(self.env._("The file is encrypted; decrypt it first."))
        restore = getattr(odoo.service.db.restore_db, "__wrapped__", odoo.service.db.restore_db)
        try:
            restore(db_name, dump_path, copy=True, neutralize_database=neutralize)
        except Exception as exc:  # give the administrator a readable error
            _logger.exception("Auto Backup Cloud: restore of %s failed", db_name)
            raise UserError(self.env._("Restore failed: %s", exc)) from exc

    def action_restore(self):
        self.ensure_one()
        db_name = self._check_new_db_name()
        tmp_dir = tempfile.mkdtemp(prefix="hx_auto_backup_cloud_restore_")
        try:
            path = self._fetch_source(tmp_dir)
            if crypto.is_encrypted_file(path):
                if not self.password:
                    raise UserError(self.env._("This backup is encrypted. Please enter its password."))
                plain = os.path.join(tmp_dir, "decrypted")
                try:
                    crypto.decrypt_file(path, plain, self.password)
                except crypto.DecryptionError as exc:
                    raise UserError(self.env._("Could not decrypt the backup: %s", exc)) from exc
                os.remove(path)
                path = plain
            self._restore_database(db_name, path, neutralize=self.neutralize)
        finally:
            for name in os.listdir(tmp_dir):
                try:
                    os.remove(os.path.join(tmp_dir, name))
                except OSError:
                    pass
            try:
                os.rmdir(tmp_dir)
            except OSError:
                pass
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": self.env._("Database restored"),
                "message": self.env._("Database %s has been created. Log out and pick it on the login page, or open /web?db=%s", db_name, db_name),
                "type": "success",
                "sticky": True,
                "next": {"type": "ir.actions.act_window_close"},
            },
        }
