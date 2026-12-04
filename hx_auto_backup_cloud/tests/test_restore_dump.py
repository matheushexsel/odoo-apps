"""Restore of the pg_dump custom format and restore while database listing is disabled."""

import os
import shutil
import tempfile
from contextlib import closing
from unittest import mock

import odoo
from odoo.tests import TransactionCase, tagged
from odoo.tools import SQL


@tagged("post_install", "-at_install", "auto_backup_restore")
class TestRestoreDump(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.tmp = tempfile.mkdtemp(prefix="abc_restore_dump_")
        cls.addClassCleanup(shutil.rmtree, cls.tmp, ignore_errors=True)
        cls.new_db = (cls.env.cr.dbname + "_abc_rdump")[:63]
        cls.addClassCleanup(cls._drop_new_db)

    @classmethod
    def _drop_new_db(cls):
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

    def test_restore_dump_format_with_list_db_disabled(self):
        config = self.env["auto.backup.config"].create(
            {
                "name": "dump",
                "destination_type": "local",
                "local_path": self.tmp,
                "backup_format": "dump",
                "encrypt": True,
                "encryption_password": "dump-pass-1",
                "notify_on_failure": False,
            }
        )
        log = config._run_backup()
        self.assertEqual(log.state, "done", log.message)
        self.assertTrue(log.name.endswith(".dump.enc"))
        wizard = self.env["auto.backup.restore"].create(
            {"source": "log", "config_id": config.id, "log_id": log.id, "new_db_name": self.new_db, "password": "dump-pass-1", "neutralize": False}
        )
        with mock.patch.dict(odoo.tools.config.options, {"list_db": False}):
            action = wizard.action_restore()
        self.assertEqual(action["params"]["type"], "success")
        self.assertTrue(odoo.service.db.exp_db_exist(self.new_db))
        with odoo.sql_db.db_connect(self.new_db).cursor() as cr:
            cr.execute("SELECT count(*) FROM res_users")
            self.assertGreater(cr.fetchone()[0], 0)
            cr.execute("SELECT value FROM ir_config_parameter WHERE key = 'database.uuid'")
            self.assertNotEqual(cr.fetchone()[0], self.env["ir.config_parameter"].sudo().get_param("database.uuid"))
