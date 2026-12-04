"""Edge cases: scheduling after failures, access rights, rotation with mixed formats,
path handling, translations, cron record and restore of the pg_dump format."""

import base64
import os
import shutil
import tempfile
import zipfile
from datetime import timedelta
from unittest import mock

import odoo
from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, tagged
from odoo.tools import mute_logger

from ..utils import crypto, destinations

ENGINE_LOGGER = "odoo.addons.hx_auto_backup_cloud.models.auto_backup_config"


@tagged("post_install", "-at_install")
class TestExtra(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.tmp = tempfile.mkdtemp(prefix="abc_extra_")
        cls.addClassCleanup(shutil.rmtree, cls.tmp, ignore_errors=True)
        cls.Config = cls.env["auto.backup.config"]
        cls.Config.search([]).write({"next_run": fields.Datetime.now() + timedelta(days=365)})

    def _config(self, **vals):
        folder = os.path.join(self.tmp, vals.pop("folder", "default"))
        base = {"name": "Extra", "destination_type": "local", "local_path": folder, "include_filestore": False, "notify_on_failure": False}
        base.update(vals)
        return self.Config.create(base)

    # -- scheduling robustness -------------------------------------------------
    @mute_logger(ENGINE_LOGGER)
    def test_cron_moves_on_after_failure(self):
        now = fields.Datetime.now()
        broken = self._config(name="broken", local_path="/proc/nowhere", next_run=now - timedelta(hours=1), sequence=1)
        good = self._config(name="good", folder="good", next_run=now - timedelta(hours=1), sequence=2)
        self.Config._cron_run_backups()
        self.assertEqual(broken.log_ids.state, "failed")
        self.assertGreater(broken.next_run, now, "a failing configuration must not be retried in a loop")
        self.assertEqual(good.log_ids.state, "done", good.log_ids.message)
        self.assertGreater(good.next_run, now)

    def test_manual_backup_keeps_schedule(self):
        when = fields.Datetime.now() + timedelta(hours=5)
        config = self._config(folder="manual", next_run=when)
        config.action_backup_now()
        self.assertEqual(config.next_run, when)

    def test_cron_record(self):
        cron = self.env.ref("hx_auto_backup_cloud.ir_cron_auto_backup")
        self.assertTrue(cron.active)
        self.assertEqual(cron.model_id.model, "auto.backup.config")
        self.assertIn("_cron_run_backups", cron.code)
        self.assertEqual((cron.interval_number, cron.interval_type), (1, "hours"))

    # -- access rights ---------------------------------------------------------
    def test_only_admins(self):
        user = self.env["res.users"].create({"name": "Plain", "login": "plain_abc_extra", "group_ids": [(6, 0, [self.env.ref("base.group_user").id])]})
        config = self._config(folder="acl")
        for model in ("auto.backup.config", "auto.backup.log", "auto.backup.restore"):
            with self.assertRaises(AccessError, msg=model):
                self.env[model].with_user(user).check_access("read")
        with self.assertRaises(AccessError):
            config.with_user(user).read(["name"])
        with self.assertRaises(AccessError):
            config.with_user(user).action_backup_now()
        self.assertFalse(config.log_ids)
        # menus are hidden for non-admins
        menu = self.env.ref("hx_auto_backup_cloud.menu_auto_backup_root")
        self.assertNotIn(menu.id, self.env["ir.ui.menu"].with_user(user)._visible_menu_ids())

    # -- rotation and naming ---------------------------------------------------
    def test_rotation_mixed_formats(self):
        config = self._config(folder="mixed", keep_count=3)
        folder = os.path.join(self.tmp, "mixed")
        os.makedirs(folder)
        db = self.env.cr.dbname
        names = [f"{db}_20200101_000000.zip.enc", f"{db}_20200102_000000.dump", f"{db}_20200103_000000.zip", f"{db}_20200104_000000.dump.enc"]
        for name in names + [f"{db}_notabackup.zip", f"{db}_20200105_000000.tar"]:
            with open(os.path.join(folder, name), "wb") as fh:
                fh.write(b"x")
        log = config._run_backup()
        self.assertEqual(log.state, "done", log.message)
        self.assertEqual(sorted(os.listdir(folder)), sorted([log.name, names[2], names[3], f"{db}_notabackup.zip", f"{db}_20200105_000000.tar"]))

    def test_filename_and_extension(self):
        config = self._config(folder="names")
        self.assertTrue(config._build_filename().endswith(".zip"))
        config.write({"backup_format": "dump"})
        self.assertTrue(config._build_filename().endswith(".dump"))
        config.write({"encrypt": True, "encryption_password": "longenough"})
        self.assertTrue(config._build_filename().endswith(".dump.enc"))
        when = fields.Datetime.from_string("2030-05-06 07:08:09")
        self.assertEqual(config._build_filename(when), f"{config.db_name}_20300506_070809.dump.enc")

    def test_local_path_traversal_is_neutralised(self):
        config = self._config(folder="trav")
        dest = config._get_destination()
        self.assertEqual(dest._path("../../etc/passwd"), os.path.join(dest.folder, "passwd"))
        self.assertEqual(destinations.SftpDestination(config)._remote_path("../x.zip"), "x.zip" if not config.sftp_path else config.sftp_path + "/x.zip")
        config.write({"s3_prefix": "/a/b/"})
        self.assertEqual(destinations.S3Destination(config)._key("../y.zip"), "a/b/y.zip")

    def test_same_second_backups_get_distinct_names(self):
        config = self._config(folder="same_second")
        when = fields.Datetime.from_string("2030-01-02 03:04:05")
        with mock.patch.object(fields.Datetime, "now", return_value=when):
            first = config._run_backup()
            second = config._run_backup()
            third = config._run_backup()
        self.assertEqual(
            [first.name, second.name, third.name],
            [f"{config.db_name}_20300102_030405.zip", f"{config.db_name}_20300102_030405-1.zip", f"{config.db_name}_20300102_030405-2.zip"],
        )
        self.assertEqual(len(os.listdir(os.path.join(self.tmp, "same_second"))), 3)
        names = config._own_backup_names(config._get_destination().list_files())
        self.assertEqual(names, [third.name, second.name, first.name], "newest first, sequence number respected")

    def test_download_refused_after_rotation(self):
        config = self._config(folder="dl", keep_count=1)
        first = config._run_backup()
        second = config._run_backup()
        self.assertEqual((first.state, second.state), ("done", "done"))
        self.assertNotEqual(first.name, second.name)
        self.assertFalse(first.available)
        self.assertTrue(second.available)
        with self.assertRaises(UserError):
            first.action_download()
        self.assertEqual(second.action_download()["url"], f"/hx_auto_backup_cloud/download/{second.id}")
        self.assertEqual(second.action_restore()["context"]["default_log_id"], second.id)

    # -- restore wizard --------------------------------------------------------
    def test_wizard_onchange_defaults(self):
        config = self._config(folder="wiz")
        wizard = self.env["auto.backup.restore"].new({"source": "log", "config_id": config.id})
        wizard._onchange_config_id()
        self.assertEqual(wizard.new_db_name, f"{config.db_name}_restored")

    def test_restore_rejects_encrypted_file_without_password(self):
        config = self._config(folder="encwiz", encrypt=True, encryption_password="pw-pw-pw-pw")
        log = config._run_backup()
        with open(os.path.join(self.tmp, "encwiz", log.name), "rb") as fh:
            data = fh.read()
        wizard = self.env["auto.backup.restore"].create(
            {"source": "upload", "upload_file": base64.b64encode(data), "upload_filename": log.name, "new_db_name": "abc_never_created"}
        )
        with self.assertRaises(UserError):
            wizard.action_restore()
        self.assertFalse(odoo.service.db.exp_db_exist("abc_never_created"))
        with self.assertRaises(UserError):
            self.env["auto.backup.restore"]._restore_database("abc_never_created", os.path.join(self.tmp, "encwiz", log.name))

    # -- translations ----------------------------------------------------------
    def test_pt_br_translation_loads(self):
        self.env["res.lang"]._activate_lang("pt_BR")
        self.env.ref("base.module_hx_auto_backup_cloud")._update_translations("pt_BR")
        fields_info = self.Config.with_context(lang="pt_BR").fields_get(["keep_count", "destination_type"])
        self.assertEqual(fields_info["keep_count"]["string"], "Backups a manter")
        self.assertIn(("sftp", "Servidor SFTP"), fields_info["destination_type"]["selection"])
        self.assertEqual(self.env.ref("hx_auto_backup_cloud.menu_auto_backup_root").with_context(lang="pt_BR").name, "Backups")
        self.assertEqual(self.env.ref("hx_auto_backup_cloud.menu_auto_backup_restore").with_context(lang="pt_BR").name, "Restaurar um backup")

    # -- big attachment goes into the zip -------------------------------------
    def test_filestore_attachment_included(self):
        payload = os.urandom(crypto.CHUNK_SIZE + 4096)
        attachment = self.env["ir.attachment"].create({"name": "big.bin", "raw": payload})
        self.env.cr.flush()
        # the attachment lives in the filestore; pg_dump cannot see uncommitted rows, but the file is on disk
        self.assertTrue(attachment.store_fname)
        config = self._config(folder="fs", include_filestore=True, encrypt=True, encryption_password="fs-pass-123")
        log = config._run_backup()
        self.assertEqual(log.state, "done", log.message)
        enc_path = os.path.join(self.tmp, "fs", log.name)
        plain = os.path.join(self.tmp, "fs", "plain.zip")
        crypto.decrypt_file(enc_path, plain, "fs-pass-123")
        with zipfile.ZipFile(plain) as zf:
            member = "filestore/" + attachment.store_fname
            self.assertIn(member, zf.namelist())
            self.assertEqual(zf.getinfo(member).file_size, len(payload))

    # -- missing optional libraries are reported cleanly at backup time ------
    @mute_logger(ENGINE_LOGGER)
    def test_missing_paramiko_logged(self):
        config = self._config(destination_type="sftp", sftp_host="h", sftp_user="u", sftp_password="p")
        with mock.patch.dict("sys.modules", {"paramiko": None}):
            log = config._run_backup()
        self.assertEqual(log.state, "failed")
        self.assertIn("pip install paramiko", log.message)
