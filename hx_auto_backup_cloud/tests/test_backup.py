import os
import shutil
import tempfile
import zipfile
from datetime import timedelta
from unittest import mock

import pytz
from odoo import fields
from odoo.exceptions import ValidationError
from odoo.tests import HttpCase, TransactionCase, tagged
from odoo.tools import mute_logger
from psycopg2.errors import CheckViolation

from ..utils import crypto

ENGINE_LOGGER = "odoo.addons.hx_auto_backup_cloud.models.auto_backup_config"


class BackupCase(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.tmp = tempfile.mkdtemp(prefix="abc_backup_")
        cls.addClassCleanup(shutil.rmtree, cls.tmp, ignore_errors=True)
        cls.Config = cls.env["auto.backup.config"]
        cls.Log = cls.env["auto.backup.log"]
        # make sure no pre-existing configuration interferes with the cron tests
        cls.Config.search([]).write({"next_run": fields.Datetime.now() + timedelta(days=365)})

    def _config(self, **vals):
        folder = os.path.join(self.tmp, vals.pop("folder", "default"))
        base = {
            "name": "Test backup",
            "destination_type": "local",
            "local_path": folder,
            "keep_count": 0,
            "notify_on_failure": False,
            "notify_emails": "",
        }
        base.update(vals)
        return self.Config.create(base)


@tagged("post_install", "-at_install")
class TestBackupEngine(BackupCase):
    def test_zip_backup_with_filestore(self):
        config = self._config(folder="zip")
        created_dirs = []
        real_mkdtemp = tempfile.mkdtemp

        def tracking_mkdtemp(*args, **kwargs):
            path = real_mkdtemp(*args, **kwargs)
            created_dirs.append(path)
            return path

        with mock.patch.object(tempfile, "mkdtemp", tracking_mkdtemp):
            log = config._run_backup("manual")
        self.assertEqual(log.state, "done", log.message)
        self.assertEqual(log.trigger, "manual")
        self.assertTrue(log.available)
        self.assertGreater(log.size, 0)
        self.assertGreater(log.duration, 0)
        self.assertEqual(config.last_state, "done")
        self.assertEqual(config.last_run, log.date_start)
        path = os.path.join(self.tmp, "zip", log.name)
        self.assertTrue(os.path.isfile(path))
        self.assertEqual(os.path.getsize(path), log.size)
        self.assertRegex(log.name, rf"^{self.env.cr.dbname}_\d{{8}}_\d{{6}}\.zip$")
        with zipfile.ZipFile(path) as zf:
            names = zf.namelist()
            self.assertIn("dump.sql", names)
            self.assertIn("manifest.json", names)
            self.assertTrue(any(n.startswith("filestore/") for n in names), "filestore missing from zip")
        # the working directory of this run is cleaned up
        self.assertTrue(created_dirs)
        self.assertFalse([d for d in created_dirs if os.path.exists(d)], "temporary directory left behind")

    def test_zip_backup_without_filestore(self):
        config = self._config(folder="nofs", include_filestore=False)
        log = config._run_backup()
        self.assertEqual(log.state, "done", log.message)
        with zipfile.ZipFile(os.path.join(self.tmp, "nofs", log.name)) as zf:
            self.assertFalse(any(n.startswith("filestore/") for n in zf.namelist()))

    def test_dump_format(self):
        config = self._config(folder="dump", backup_format="dump")
        log = config._run_backup()
        self.assertEqual(log.state, "done", log.message)
        self.assertTrue(log.name.endswith(".dump"))
        with open(os.path.join(self.tmp, "dump", log.name), "rb") as fh:
            self.assertEqual(fh.read(5), b"PGDMP", "not a pg_dump custom-format archive")

    def test_encrypted_backup(self):
        config = self._config(folder="enc", encrypt=True, encryption_password="s3cret-pass")
        log = config._run_backup()
        self.assertEqual(log.state, "done", log.message)
        self.assertTrue(log.name.endswith(".zip.enc"))
        self.assertTrue(log.encrypted)
        path = os.path.join(self.tmp, "enc", log.name)
        self.assertTrue(crypto.is_encrypted_file(path))
        self.assertFalse(zipfile.is_zipfile(path))
        plain = os.path.join(self.tmp, "enc", "plain.zip")
        crypto.decrypt_file(path, plain, "s3cret-pass")
        self.assertTrue(zipfile.is_zipfile(plain))
        with self.assertRaises(crypto.DecryptionError):
            crypto.decrypt_file(path, plain + ".bad", "wrong-pass")

    def test_encryption_password_required(self):
        with self.assertRaises(ValidationError):
            self._config(encrypt=True, encryption_password="short")

    def test_rotation(self):
        config = self._config(folder="rot", keep_count=2)
        folder = os.path.join(self.tmp, "rot")
        os.makedirs(folder)
        db = self.env.cr.dbname
        # older backups of this database, one of another database and an unrelated file
        for name in (f"{db}_20200101_000000.zip", f"{db}_20200102_000000.zip", "other_20200103_000000.zip", "notes.txt"):
            with open(os.path.join(folder, name), "wb") as fh:
                fh.write(b"x")
        old_log = self.Log.create({"config_id": config.id, "name": f"{db}_20200101_000000.zip", "state": "done", "available": True})
        log = config._run_backup()
        self.assertEqual(log.state, "done", log.message)
        remaining = sorted(os.listdir(folder))
        self.assertEqual(remaining, sorted([log.name, f"{db}_20200102_000000.zip", "other_20200103_000000.zip", "notes.txt"]))
        self.assertIn(f"{db}_20200101_000000.zip", log.message)
        self.assertFalse(old_log.available)
        self.assertTrue(log.available)

    def test_rotation_disabled(self):
        config = self._config(folder="norot", keep_count=0)
        folder = os.path.join(self.tmp, "norot")
        os.makedirs(folder)
        for i in range(3):
            with open(os.path.join(folder, f"{self.env.cr.dbname}_2020010{i}_000000.zip"), "wb") as fh:
                fh.write(b"x")
        config._run_backup()
        self.assertEqual(len(os.listdir(folder)), 4)

    @mute_logger(ENGINE_LOGGER)
    def test_failure_is_logged_not_raised(self):
        config = self._config(local_path="/proc/hx_auto_backup_cloud_nowhere")
        log = config._run_backup("cron")
        self.assertEqual(log.state, "failed")
        self.assertTrue(log.message)
        self.assertFalse(log.available)
        self.assertEqual(config.last_state, "failed")
        # manual button returns a sticky danger notification instead of raising
        action = config.action_backup_now()
        self.assertEqual(action["params"]["type"], "danger")
        self.assertTrue(action["params"]["sticky"])

    def test_backup_now_notification(self):
        config = self._config(folder="now")
        action = config.action_backup_now()
        self.assertEqual(action["tag"], "display_notification")
        self.assertEqual(action["params"]["type"], "success")
        self.assertEqual(config.log_count, 1)
        logs_action = config.action_view_logs()
        self.assertEqual(logs_action["domain"], [("config_id", "=", config.id)])

    def test_test_connection(self):
        config = self._config(folder="conn")
        action = config.action_test_connection()
        self.assertEqual(action["params"]["type"], "success")
        self.assertTrue(os.path.isdir(os.path.join(self.tmp, "conn")))
        self.assertEqual(os.listdir(os.path.join(self.tmp, "conn")), [])


@tagged("post_install", "-at_install")
class TestScheduling(BackupCase):
    def test_schedule_next_run(self):
        now = fields.Datetime.now()
        config = self._config(folder="sched", interval_number=1, interval_type="days", next_run=now - timedelta(days=3, hours=1))
        config._schedule_next_run(now)
        self.assertGreater(config.next_run, now)
        self.assertLessEqual(config.next_run - now, timedelta(days=1))
        # keeps the original time of day
        self.assertEqual(config.next_run.time(), (now - timedelta(hours=1)).time())
        config.write({"interval_type": "hours", "interval_number": 6, "next_run": now - timedelta(minutes=5)})
        config._schedule_next_run(now)
        self.assertEqual(config.next_run, now + timedelta(hours=6) - timedelta(minutes=5))
        config.write({"interval_type": "weeks", "interval_number": 2, "next_run": now + timedelta(hours=1)})
        config._schedule_next_run(now)
        self.assertEqual(config.next_run, now + timedelta(hours=1), "a future next_run must be left alone")

    def test_default_next_run(self):
        self.env.user.tz = "America/Sao_Paulo"
        config = self._config(folder="default_next")
        now = fields.Datetime.now()
        self.assertGreater(config.next_run, now)
        self.assertLessEqual(config.next_run - now, timedelta(days=2))
        local = pytz.utc.localize(config.next_run).astimezone(pytz.timezone("America/Sao_Paulo"))
        self.assertEqual((local.hour, local.minute, local.second), (2, 0, 0))

    def test_cron_runs_due_configs_only(self):
        now = fields.Datetime.now()
        due = self._config(folder="due", next_run=now - timedelta(minutes=1))
        later = self._config(folder="later", next_run=now + timedelta(hours=2))
        archived = self._config(folder="archived", next_run=now - timedelta(hours=1), active=False)
        self.Config._cron_run_backups()
        self.assertEqual(len(due.log_ids), 1)
        self.assertEqual(due.log_ids.trigger, "cron")
        self.assertEqual(due.log_ids.state, "done", due.log_ids.message)
        self.assertGreater(due.next_run, now)
        self.assertFalse(later.log_ids)
        self.assertFalse(archived.log_ids)
        # running the cron again does nothing until the next interval
        self.Config._cron_run_backups()
        self.assertEqual(len(due.log_ids), 1)

    def test_invalid_interval(self):
        with self.assertRaises(CheckViolation), mute_logger("odoo.sql_db"):
            self._config(interval_number=0)
        with self.assertRaises(CheckViolation), mute_logger("odoo.sql_db"):
            self._config(keep_count=-1)


@tagged("post_install", "-at_install")
class TestNotifications(BackupCase):
    def _mails(self):
        return self.env["mail.mail"].search([("subject", "ilike", "%Notify me%")])

    @mute_logger(ENGINE_LOGGER)
    def test_failure_mail(self):
        config = self._config(name="Notify me", local_path="/proc/nowhere", notify_on_failure=True, notify_emails="ops@example.com, boss@example.com")
        config._run_backup()
        mails = self._mails()
        self.assertEqual(len(mails), 1)
        self.assertIn("FAILED", mails.subject)
        self.assertEqual(mails.email_to, "ops@example.com,boss@example.com")
        self.assertIn("Backup FAILED", mails.body_html)
        self.assertIn(config.db_name, mails.body_html)

    def test_success_mail_optional(self):
        config = self._config(name="Notify me", folder="mail", notify_on_success=False, notify_emails="ops@example.com")
        config._run_backup()
        self.assertFalse(self._mails())
        config.notify_on_success = True
        log = config._run_backup()
        mails = self._mails()
        self.assertEqual(len(mails), 1)
        self.assertIn("succeeded", mails.subject)
        self.assertIn(log.name, mails.body_html)

    @mute_logger(ENGINE_LOGGER)
    def test_no_recipients_no_mail(self):
        config = self._config(name="Notify me", local_path="/proc/nowhere", notify_on_failure=True, notify_emails=" ")
        config._run_backup()
        self.assertFalse(self._mails())


@tagged("post_install", "-at_install")
class TestDownload(HttpCase):
    def test_download_controller(self):
        tmp = tempfile.mkdtemp(prefix="abc_dl_")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        config = self.env["auto.backup.config"].create(
            {"name": "Download", "destination_type": "local", "local_path": tmp, "include_filestore": False, "notify_on_failure": False}
        )
        log = config._run_backup()
        self.assertEqual(log.state, "done", log.message)
        self.authenticate("admin", "admin")
        response = self.url_open(f"/hx_auto_backup_cloud/download/{log.id}")
        self.assertEqual(response.status_code, 200)
        self.assertIn(log.name, response.headers.get("Content-Disposition", ""))
        self.assertEqual(len(response.content), log.size)
        self.assertEqual(response.content[:2], b"PK")
        # rotated-out backups cannot be downloaded
        log.available = False
        response = self.url_open(f"/hx_auto_backup_cloud/download/{log.id}")
        self.assertNotEqual(response.status_code, 200)
        response = self.url_open("/hx_auto_backup_cloud/download/999999999")
        self.assertEqual(response.status_code, 404)

    def test_download_requires_admin(self):
        user = self.env["res.users"].create(
            {"name": "Plain", "login": "plain_abc", "password": "plain_abc_pwd", "group_ids": [(6, 0, [self.env.ref("base.group_user").id])]}
        )
        self.assertTrue(user)
        self.authenticate("plain_abc", "plain_abc_pwd")
        response = self.url_open("/hx_auto_backup_cloud/download/1")
        self.assertIn(response.status_code, (403, 404))
