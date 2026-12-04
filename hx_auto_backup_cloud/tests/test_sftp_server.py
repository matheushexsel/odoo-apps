"""Exercise the SFTP destination against a real, in-process SFTP server (paramiko)."""

import io
import os
import shutil
import socket
import tempfile
import threading

from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged
from odoo.tools import mute_logger

try:
    import paramiko
    from paramiko import (
        ServerInterface,
        SFTPAttributes,
        SFTPHandle,
        SFTPServer,
        SFTPServerInterface,
    )
except ImportError:  # pragma: no cover
    paramiko = None

PASSWORD = "sftp-secret"
USERNAME = "odoo"


if paramiko:

    class _Handle(SFTPHandle):
        def stat(self):
            return SFTPAttributes.from_stat(os.fstat(self.readfile.fileno()))

        def chattr(self, attr):
            return paramiko.SFTP_OK

    class _SftpServer(SFTPServerInterface):
        ROOT = None

        def _real(self, path):
            return self.ROOT + self.canonicalize(path)

        def list_folder(self, path):
            real = self._real(path)
            try:
                out = []
                for name in os.listdir(real):
                    attr = SFTPAttributes.from_stat(os.stat(os.path.join(real, name)))
                    attr.filename = name
                    out.append(attr)
                return out
            except OSError as e:
                return SFTPServer.convert_errno(e.errno)

        def stat(self, path):
            try:
                return SFTPAttributes.from_stat(os.stat(self._real(path)))
            except OSError as e:
                return SFTPServer.convert_errno(e.errno)

        lstat = stat

        def open(self, path, flags, attr):
            real = self._real(path)
            try:
                fd = os.open(real, flags | getattr(os, "O_BINARY", 0), attr.st_mode if attr.st_mode else 0o644)
            except OSError as e:
                return SFTPServer.convert_errno(e.errno)
            if flags & os.O_WRONLY:
                mode = "ab" if flags & os.O_APPEND else "wb"
            elif flags & os.O_RDWR:
                mode = "a+b" if flags & os.O_APPEND else "r+b"
            else:
                mode = "rb"
            f = os.fdopen(fd, mode)
            handle = _Handle(flags)
            handle.filename = real
            handle.readfile = f
            handle.writefile = f
            return handle

        def remove(self, path):
            try:
                os.remove(self._real(path))
            except OSError as e:
                return SFTPServer.convert_errno(e.errno)
            return paramiko.SFTP_OK

        def mkdir(self, path, attr):
            try:
                os.mkdir(self._real(path))
            except OSError as e:
                return SFTPServer.convert_errno(e.errno)
            return paramiko.SFTP_OK

        def rmdir(self, path):
            try:
                os.rmdir(self._real(path))
            except OSError as e:
                return SFTPServer.convert_errno(e.errno)
            return paramiko.SFTP_OK

    class _Server(ServerInterface):
        def __init__(self, allowed_key):
            self.allowed_key = allowed_key

        def check_channel_request(self, kind, chanid):
            return paramiko.OPEN_SUCCEEDED if kind == "session" else paramiko.OPEN_FAILED_ADMINISTRATIVELY_PROHIBITED

        def check_auth_password(self, username, password):
            return paramiko.AUTH_SUCCESSFUL if (username, password) == (USERNAME, PASSWORD) else paramiko.AUTH_FAILED

        def check_auth_publickey(self, username, key):
            return paramiko.AUTH_SUCCESSFUL if username == USERNAME and key == self.allowed_key else paramiko.AUTH_FAILED

        def get_allowed_auths(self, username):
            return "password,publickey"


@tagged("post_install", "-at_install")
class TestSftpRealServer(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if not paramiko:
            raise cls.skipTest(cls, "paramiko is not installed")
        cls.root = tempfile.mkdtemp(prefix="abc_sftp_root_")
        cls.tmp = tempfile.mkdtemp(prefix="abc_sftp_tmp_")
        cls.addClassCleanup(shutil.rmtree, cls.root, ignore_errors=True)
        cls.addClassCleanup(shutil.rmtree, cls.tmp, ignore_errors=True)
        _SftpServer.ROOT = cls.root
        cls.host_key = paramiko.RSAKey.generate(2048)
        cls.client_key = paramiko.ECDSAKey.generate()
        buf = io.StringIO()
        cls.client_key.write_private_key(buf)
        cls.client_key_text = buf.getvalue()
        cls.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        cls.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        cls.sock.bind(("127.0.0.1", 0))
        cls.sock.listen(8)
        cls.port = cls.sock.getsockname()[1]
        cls._stop = threading.Event()
        cls._transports = []
        cls._thread = threading.Thread(target=cls._serve, daemon=True)
        cls._thread.start()
        cls.addClassCleanup(cls._shutdown)
        cls.sample = os.path.join(cls.tmp, "sample.bin")
        with open(cls.sample, "wb") as fh:
            fh.write(os.urandom(300_000))

    @classmethod
    def _serve(cls):
        cls.sock.settimeout(0.5)
        while not cls._stop.is_set():
            try:
                conn, _ = cls.sock.accept()
            except TimeoutError:
                continue
            except OSError:
                break
            transport = paramiko.Transport(conn)
            transport.add_server_key(cls.host_key)
            transport.set_subsystem_handler("sftp", SFTPServer, _SftpServer)
            try:
                transport.start_server(server=_Server(cls.client_key))
            except Exception:  # noqa: BLE001 - a failed handshake must not kill the server loop
                transport.close()
                continue
            cls._transports.append(transport)

    @classmethod
    def _shutdown(cls):
        cls._stop.set()
        for t in cls._transports:
            t.close()
        cls.sock.close()
        cls._thread.join(timeout=5)

    def _config(self, **vals):
        base = {
            "name": "Real SFTP",
            "destination_type": "sftp",
            "sftp_host": "127.0.0.1",
            "sftp_port": self.port,
            "sftp_user": USERNAME,
            "sftp_password": PASSWORD,
            "sftp_path": "backups/odoo/prod",
            "notify_on_failure": False,
        }
        base.update(vals)
        return self.env["auto.backup.config"].create(base)

    @mute_logger("paramiko.transport")
    def test_password_auth_full_cycle(self):
        config = self._config()
        dest = config._get_destination()
        self.assertIn("127.0.0.1", str(dest.test()))
        self.assertTrue(os.path.isdir(os.path.join(self.root, "backups", "odoo", "prod")))
        dest.upload(self.sample, "db_20240101_000000.zip")
        dest.upload(self.sample, "db_20240102_000000.zip")
        self.assertEqual(sorted(e["name"] for e in dest.list_files()), ["db_20240101_000000.zip", "db_20240102_000000.zip"])
        self.assertTrue(all(e["size"] == 300_000 for e in dest.list_files()))
        target = os.path.join(self.tmp, "back.bin")
        dest.download("db_20240102_000000.zip", target)
        with open(self.sample, "rb") as a, open(target, "rb") as b:
            self.assertEqual(a.read(), b.read())
        dest.delete("db_20240101_000000.zip")
        dest.delete("db_20240101_000000.zip")
        self.assertEqual([e["name"] for e in dest.list_files()], ["db_20240102_000000.zip"])

    @mute_logger("paramiko.transport")
    def test_private_key_auth(self):
        config = self._config(sftp_password="", sftp_private_key=self.client_key_text, sftp_path="keyauth")
        dest = config._get_destination()
        self.assertTrue(str(dest.test()))
        dest.upload(self.sample, "x.zip")
        self.assertEqual([e["name"] for e in dest.list_files()], ["x.zip"])

    @mute_logger("paramiko.transport")
    def test_wrong_password_and_bad_key(self):
        config = self._config(sftp_password="nope")
        with self.assertRaises(UserError):
            config.action_test_connection()
        config = self._config(sftp_password="", sftp_private_key="-----BEGIN GARBAGE-----\nabc\n-----END GARBAGE-----")
        with self.assertRaises(UserError) as cm:
            config.action_test_connection()
        self.assertIn("private key", str(cm.exception).lower())

    @mute_logger("paramiko.transport", "odoo.addons.hx_auto_backup_cloud.models.auto_backup_config")
    def test_real_backup_over_sftp_with_rotation(self):
        config = self._config(sftp_path="rotation", keep_count=2, include_filestore=False, encrypt=True, encryption_password="sftp-enc-pass")
        folder = os.path.join(self.root, "rotation")
        os.makedirs(folder)
        db = self.env.cr.dbname
        for name in (f"{db}_20200101_000000.zip.enc", f"{db}_20200102_000000.zip"):
            with open(os.path.join(folder, name), "wb") as fh:
                fh.write(b"old")
        log = config._run_backup("cron")
        self.assertEqual(log.state, "done", log.message)
        self.assertEqual(sorted(os.listdir(folder)), sorted([log.name, f"{db}_20200102_000000.zip"]))
        self.assertEqual(os.path.getsize(os.path.join(folder, log.name)), log.size)
        # the file in the server is the encrypted one
        with open(os.path.join(folder, log.name), "rb") as fh:
            self.assertEqual(fh.read(8), b"ABCENC01")
        # unreachable port -> failed log, no exception
        config.write({"sftp_port": 1})
        log = config._run_backup("cron")
        self.assertEqual(log.state, "failed")
        self.assertTrue(log.message)
