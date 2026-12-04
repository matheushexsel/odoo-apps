import base64
import os
import shutil
import tempfile
from contextlib import closing

import odoo
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged
from odoo.tools import SQL


@tagged("post_install", "-at_install", "auto_backup_restore")
class TestRestore(TransactionCase):
    """Restores a real backup into a new database, then drops it."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.tmp = tempfile.mkdtemp(prefix="abc_restore_")
        cls.addClassCleanup(shutil.rmtree, cls.tmp, ignore_errors=True)
        cls.new_db = (cls.env.cr.dbname + "_abc_restore")[:63]
        cls.addClassCleanup(cls._drop_new_db)

    @classmethod
    def _drop_new_db(cls):
        # exp_drop() refuses databases outside --database/--db-filter, so drop it by hand
        if not odoo.service.db.exp_db_exist(cls.new_db):
            return
        odoo.modules.registry.Registry.delete(cls.new_db)
        odoo.sql_db.close_db(cls.new_db)
        with closing(odoo.sql_db.db_connect("postgres").cursor()) as cr:
            cr._cnx.autocommit = True
            odoo.service.db._drop_conn(cr, cls.new_db)
            cr.execute(SQL("DROP DATABASE %s", SQL.identifier(cls.new_db)))
        filestore = odoo.tools.config.filestore(cls.new_db)
        if os.path.exists(filestore):
            shutil.rmtree(filestore)

    def _config(self, **vals):
        base = {"name": "Restore source", "destination_type": "local", "local_path": self.tmp, "include_filestore": False, "notify_on_failure": False}
        base.update(vals)
        return self.env["auto.backup.config"].create(base)

    def _wizard(self, **vals):
        return self.env["auto.backup.restore"].create(vals)

    def test_name_validation(self):
        config = self._config()
        log = config._run_backup()
        self.assertEqual(log.state, "done", log.message)
        for bad in ("has space", "-leading", "a" * 64, self.env.cr.dbname):
            with self.assertRaises(UserError, msg=bad):
                self._wizard(source="log", config_id=config.id, log_id=log.id, new_db_name=bad).action_restore()
        # a missing backup selection is reported before anything is created
        with self.assertRaises(UserError):
            self._wizard(source="log", config_id=config.id, new_db_name=self.new_db).action_restore()
        with self.assertRaises(UserError):
            self._wizard(source="upload", new_db_name=self.new_db).action_restore()
        self.assertFalse(odoo.service.db.exp_db_exist(self.new_db))

    def test_restore_from_log_encrypted(self):
        config = self._config(encrypt=True, encryption_password="restore-pass")
        log = config._run_backup()
        self.assertEqual(log.state, "done", log.message)
        wizard = self._wizard(source="log", config_id=config.id, log_id=log.id, new_db_name=self.new_db, neutralize=True)
        with self.assertRaises(UserError):
            wizard.action_restore()  # password missing
        wizard.password = "nope-nope"
        with self.assertRaises(UserError):
            wizard.action_restore()  # wrong password
        wizard.password = "restore-pass"
        action = wizard.action_restore()
        self.assertEqual(action["params"]["type"], "success")
        self.assertTrue(odoo.service.db.exp_db_exist(self.new_db))
        # the copy has its own dbuuid and is neutralized
        with odoo.sql_db.db_connect(self.new_db).cursor() as cr:
            cr.execute("SELECT value FROM ir_config_parameter WHERE key = 'database.uuid'")
            new_uuid = cr.fetchone()[0]
            cr.execute("SELECT value FROM ir_config_parameter WHERE key = 'database.is_neutralized'")
            neutralized = cr.fetchone()
        self.assertNotEqual(new_uuid, self.env["ir.config_parameter"].sudo().get_param("database.uuid"))
        self.assertTrue(neutralized and neutralized[0] in ("true", "True", "1"))
        # restoring again on the same name is refused
        with self.assertRaises(UserError):
            wizard.action_restore()

    def test_restore_from_upload(self):
        config = self._config(backup_format="zip")
        log = config._run_backup()
        with open(os.path.join(self.tmp, log.name), "rb") as fh:
            data = fh.read()
        self._drop_new_db()
        wizard = self._wizard(source="upload", upload_file=base64.b64encode(data), upload_filename=log.name, new_db_name=self.new_db, neutralize=False)
        wizard.action_restore()
        self.assertTrue(odoo.service.db.exp_db_exist(self.new_db))
        with odoo.sql_db.db_connect(self.new_db).cursor() as cr:
            cr.execute("SELECT count(*) FROM ir_module_module WHERE name = 'hx_auto_backup_cloud' AND state = 'installed'")
            self.assertEqual(cr.fetchone()[0], 1)
