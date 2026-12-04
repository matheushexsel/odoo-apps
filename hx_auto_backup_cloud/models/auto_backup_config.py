import logging
import os
import re
import tempfile
import time
from datetime import timedelta

import odoo
import pytz
from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools import human_size

from ..utils import crypto
from ..utils.destinations import get_destination

_logger = logging.getLogger(__name__)

BACKUP_NAME_RE = re.compile(r"^(?P<db>.+)_(?P<ts>\d{8}_\d{6})(?:-(?P<seq>\d+))?\.(?P<ext>zip|dump)(?P<enc>\.enc)?$")


def _interval_delta(interval_type, number):
    return timedelta(**{interval_type: number})


class AutoBackupConfig(models.Model):
    _name = "auto.backup.config"
    _description = "Auto Backup Configuration"
    _inherit = "mail.thread"
    _order = "sequence, id"

    name = fields.Char(required=True, tracking=True)
    active = fields.Boolean(default=True, tracking=True)
    sequence = fields.Integer(default=10)
    db_name = fields.Char(
        string="Database",
        default=lambda self: self.env.cr.dbname,
        required=True,
        readonly=True,
        help="Backups always cover the database this configuration lives in.",
    )
    backup_format = fields.Selection(
        [("zip", "Zip (SQL dump + filestore, restorable from Odoo)"), ("dump", "pg_dump custom format (database only)")],
        default="zip",
        required=True,
        tracking=True,
    )
    include_filestore = fields.Boolean(
        default=True,
        help="Include attachments and documents (the filestore) in zip backups.",
    )

    # Schedule
    interval_number = fields.Integer(string="Run Every", default=1, required=True)
    interval_type = fields.Selection(
        [("hours", "Hours"), ("days", "Days"), ("weeks", "Weeks")],
        default="days",
        required=True,
    )
    next_run = fields.Datetime(
        string="Next Run",
        default=lambda self: self._default_next_run(),
        required=True,
        help="The scheduler (which runs every hour) starts the backup at the first run after this date.",
    )
    last_run = fields.Datetime(string="Last Run", readonly=True)
    last_state = fields.Selection(
        [("done", "Success"), ("failed", "Failed")],
        string="Last Result",
        readonly=True,
    )

    # Destination
    destination_type = fields.Selection(
        [
            ("local", "Local folder on the server"),
            ("sftp", "SFTP server"),
            ("s3", "Amazon S3 / S3-compatible storage"),
        ],
        default="local",
        required=True,
        tracking=True,
    )
    local_path = fields.Char(string="Folder", help="Absolute path on the Odoo server, e.g. /var/backups/odoo")
    sftp_host = fields.Char(string="Host")
    sftp_port = fields.Integer(string="Port", default=22)
    sftp_user = fields.Char(string="User")
    sftp_password = fields.Char(string="Password", help="Password, or passphrase of the private key.")
    sftp_private_key = fields.Text(
        string="Private Key",
        help="Optional. Paste the private key (OpenSSH, Ed25519, ECDSA or RSA) to authenticate with a key instead of a password.",
    )
    sftp_path = fields.Char(string="Remote Folder", default="odoo-backups")
    s3_endpoint_url = fields.Char(
        string="Endpoint URL",
        help="Leave empty for Amazon S3. Set it for S3-compatible providers, e.g. https://s3.us-west-002.backblazeb2.com or http://minio:9000",
    )
    s3_region = fields.Char(string="Region", default="us-east-1")
    s3_bucket = fields.Char(string="Bucket")
    s3_access_key = fields.Char(string="Access Key")
    s3_secret_key = fields.Char(string="Secret Key")
    s3_prefix = fields.Char(string="Folder / Prefix", default="odoo-backups")

    # Retention and security
    keep_count = fields.Integer(
        string="Backups to Keep",
        default=7,
        help="Keep only the most recent N backups in the destination. 0 keeps everything.",
    )
    encrypt = fields.Boolean(string="Encrypt Backups", tracking=True)
    encryption_password = fields.Char(
        help="AES-256 password. Keep it safe: an encrypted backup cannot be restored without it.",
    )

    # Notifications
    notify_on_failure = fields.Boolean(default=True)
    notify_on_success = fields.Boolean(default=False)
    notify_emails = fields.Char(
        string="Notify",
        help="Comma separated e-mail addresses.",
        default=lambda self: self.env.user.email or "",
    )

    log_ids = fields.One2many("auto.backup.log", "config_id", string="Logs")
    log_count = fields.Integer(compute="_compute_log_count")
    notes = fields.Text()

    _check_interval = models.Constraint(
        "CHECK(interval_number > 0)",
        "The schedule interval must be greater than zero.",
    )
    _check_keep_count = models.Constraint(
        "CHECK(keep_count >= 0)",
        "The number of backups to keep cannot be negative.",
    )

    @api.model
    def _default_next_run(self):
        """Tomorrow at 02:00 in the user's timezone, a quiet hour on most servers."""
        tz = pytz.timezone(self.env.user.tz or "UTC")
        local_now = fields.Datetime.now().replace(tzinfo=pytz.utc).astimezone(tz)
        target = (local_now + timedelta(days=1)).replace(hour=2, minute=0, second=0, microsecond=0)
        return target.astimezone(pytz.utc).replace(tzinfo=None)

    @api.depends("log_ids")
    def _compute_log_count(self):
        counts = dict(self.env["auto.backup.log"]._read_group([("config_id", "in", self.ids)], ["config_id"], ["__count"]))
        for config in self:
            config.log_count = counts.get(config, 0)

    @api.constrains("encrypt", "encryption_password")
    def _check_encryption_password(self):
        for config in self:
            if config.encrypt and len(config.encryption_password or "") < 8:
                raise ValidationError(self.env._("The encryption password must be at least 8 characters long."))

    @api.constrains("destination_type", "local_path", "sftp_host", "sftp_user", "s3_bucket")
    def _check_destination(self):
        for config in self:
            if config.destination_type == "local" and not (config.local_path or "").strip():
                raise ValidationError(self.env._("Please set the local folder of the destination."))
            if config.destination_type == "sftp" and not (config.sftp_host and config.sftp_user):
                raise ValidationError(self.env._("Please fill in the SFTP host and user."))
            if config.destination_type == "s3" and not (config.s3_bucket or "").strip():
                raise ValidationError(self.env._("Please set the S3 bucket name."))

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _get_destination(self):
        self.ensure_one()
        return get_destination(self)

    def _backup_extension(self):
        self.ensure_one()
        ext = "." + self.backup_format
        if self.encrypt:
            ext += crypto.ENCRYPTED_SUFFIX
        return ext

    def _build_filename(self, when=None, seq=0):
        self.ensure_one()
        when = when or fields.Datetime.now()
        suffix = f"-{seq}" if seq else ""
        return f"{self.db_name}_{when.strftime('%Y%m%d_%H%M%S')}{suffix}{self._backup_extension()}"

    def _unique_filename(self, when=None):
        """A file name no previous run of this configuration has used.

        Two backups started within the same second (Backup Now clicked twice,
        cron and manual run together) would otherwise overwrite each other.
        """
        self.ensure_one()
        Log = self.env["auto.backup.log"].sudo()
        seq = 0
        while True:
            name = self._build_filename(when, seq)
            if not Log.search_count([("config_id", "=", self.id), ("name", "=", name)]):
                return name
            seq += 1

    @staticmethod
    def _backup_sort_key(name):
        match = BACKUP_NAME_RE.match(name)
        return (match.group("ts"), int(match.group("seq") or 0))

    def _own_backup_names(self, entries):
        """Backups of this database found in the destination, newest first."""
        self.ensure_one()
        names = []
        for entry in entries:
            match = BACKUP_NAME_RE.match(entry["name"])
            if match and match.group("db") == self.db_name:
                names.append(entry["name"])
        return sorted(names, key=self._backup_sort_key, reverse=True)

    def _notification(self, title, message, sticky=False, warning=False):
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": title,
                "message": message,
                "type": "danger" if warning else "success",
                "sticky": sticky,
                "next": {"type": "ir.actions.act_window_close"},
            },
        }

    # ------------------------------------------------------------------
    # Backup engine
    # ------------------------------------------------------------------
    def _dump_to_file(self, path):
        """Dump the database to ``path`` using Odoo's own dump routine."""
        self.ensure_one()
        with open(path, "wb") as stream:
            odoo.service.db.dump_db(
                self.db_name,
                stream,
                backup_format=self.backup_format,
                with_filestore=self.backup_format == "zip" and self.include_filestore,
            )

    def _rotate(self, destination, log=None):
        """Delete backups beyond ``keep_count``; returns the removed names."""
        self.ensure_one()
        if not self.keep_count:
            return []
        names = self._own_backup_names(destination.list_files())
        removed = names[self.keep_count :]
        for name in removed:
            destination.delete(name)
        if removed:
            self.env["auto.backup.log"].sudo().search([("config_id", "=", self.id), ("name", "in", removed), ("available", "=", True)]).write(
                {"available": False}
            )
        return removed

    def _run_backup(self, trigger="manual"):
        """Run one backup, log the result and never raise.

        :return: the ``auto.backup.log`` record of this run
        """
        self.ensure_one()
        Log = self.env["auto.backup.log"].sudo()
        log = Log.create(
            {
                "config_id": self.id,
                "trigger": trigger,
                "state": "running",
                "date_start": fields.Datetime.now(),
            }
        )
        start = time.monotonic()
        filename = self._unique_filename(log.date_start)
        tmp_dir = tempfile.mkdtemp(prefix="hx_auto_backup_cloud_")
        try:
            raw_path = os.path.join(tmp_dir, "backup." + self.backup_format)
            self._dump_to_file(raw_path)
            final_path = raw_path
            if self.encrypt:
                final_path = raw_path + crypto.ENCRYPTED_SUFFIX
                crypto.encrypt_file(raw_path, final_path, self.encryption_password)
                os.remove(raw_path)
            size = os.path.getsize(final_path)
            destination = self._get_destination()
            destination.upload(final_path, filename)
            removed = self._rotate(destination, log)
            message = self.env._("Backup uploaded successfully.")
            if removed:
                message += "\n" + self.env._("Removed %(count)s old backup(s): %(names)s", count=len(removed), names=", ".join(removed))
            log.write(
                {
                    "name": filename,
                    "state": "done",
                    "size": size,
                    "duration": time.monotonic() - start,
                    "date_end": fields.Datetime.now(),
                    "message": message,
                    "available": True,
                }
            )
            self.write({"last_run": log.date_start, "last_state": "done"})
        except Exception as exc:  # a backup failure must be logged, not raised
            _logger.exception("Auto Backup Cloud: backup %s failed", self.name)
            log.write(
                {
                    "name": filename,
                    "state": "failed",
                    "duration": time.monotonic() - start,
                    "date_end": fields.Datetime.now(),
                    "message": str(exc),
                    "available": False,
                }
            )
            self.write({"last_run": log.date_start, "last_state": "failed"})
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
        self._send_notification(log)
        return log

    def _send_notification(self, log):
        self.ensure_one()
        if log.state == "failed" and not self.notify_on_failure:
            return
        if log.state == "done" and not self.notify_on_success:
            return
        emails = [e.strip() for e in (self.notify_emails or "").split(",") if e.strip()]
        if not emails:
            return
        if log.state == "done":
            subject = self.env._("[Odoo] Backup succeeded: %(name)s", name=self.name)
        else:
            subject = self.env._("[Odoo] BACKUP FAILED: %(name)s", name=self.name)
        body = self.env["ir.qweb"]._render(
            "hx_auto_backup_cloud.mail_backup_result",
            {"config": self, "log": log, "size": human_size(log.size or 0)},
            minimal_qcontext=True,
        )
        self.env["mail.mail"].sudo().create(
            {
                "subject": subject,
                "email_to": ",".join(emails),
                "body_html": body,
                "auto_delete": True,
            }
        )
        cron = self.env.ref("mail.ir_cron_mail_scheduler_action", raise_if_not_found=False)
        if cron:
            cron._trigger()

    def _schedule_next_run(self, now=None):
        """Move ``next_run`` forward by whole intervals until it is in the future."""
        now = now or fields.Datetime.now()
        for config in self:
            delta = _interval_delta(config.interval_type, config.interval_number)
            next_run = config.next_run or now
            while next_run <= now:
                next_run += delta
            config.next_run = next_run

    @api.model
    def _cron_run_backups(self):
        now = fields.Datetime.now()
        configs = self.search([("next_run", "<=", now)])
        _logger.info("Auto Backup Cloud: %s backup(s) due", len(configs))
        cron = self.env["ir.cron"]
        in_cron = "ir_cron_progress_id" in self.env.context
        for index, config in enumerate(configs):
            config._schedule_next_run(now)
            if in_cron:
                # persist the new schedule first so a crash cannot re-run the same backup in a loop
                cron._commit_progress(0, remaining=len(configs) - index)
            config._run_backup(trigger="cron")
            if in_cron:
                cron._commit_progress(1)
        return True

    # ------------------------------------------------------------------
    # Buttons
    # ------------------------------------------------------------------
    def action_backup_now(self):
        self.ensure_one()
        log = self._run_backup(trigger="manual")
        if log.state == "done":
            return self._notification(
                self.env._("Backup done"),
                self.env._("%(file)s (%(size)s) uploaded in %(seconds).1f s.", file=log.name, size=log.size_human, seconds=log.duration),
            )
        return self._notification(self.env._("Backup failed"), log.message, sticky=True, warning=True)

    def action_test_connection(self):
        self.ensure_one()
        try:
            message = self._get_destination().test()
        except UserError:
            raise
        except Exception as exc:  # surface any connection error to the user
            raise UserError(self.env._("Connection failed: %s", exc)) from exc
        return self._notification(self.env._("Connection successful"), str(message))

    def action_view_logs(self):
        self.ensure_one()
        action = self.env["ir.actions.actions"]._for_xml_id("hx_auto_backup_cloud.action_auto_backup_log")
        action["domain"] = [("config_id", "=", self.id)]
        action["context"] = {"default_config_id": self.id, "search_default_config_id": self.id}
        return action

    def action_open_restore_wizard(self):
        self.ensure_one()
        action = self.env["ir.actions.actions"]._for_xml_id("hx_auto_backup_cloud.action_auto_backup_restore")
        action["context"] = {"default_source": "log", "default_config_id": self.id}
        return action
