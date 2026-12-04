import os
import tempfile
from unittest import mock

from odoo.exceptions import UserError, ValidationError
from odoo.tests import TransactionCase, tagged

from ..utils import destinations


class FakeSftpAttr:
    def __init__(self, filename, size, is_dir=False):
        self.filename = filename
        self.st_size = size
        self.st_mtime = 1700000000
        self.st_mode = 0o040000 if is_dir else 0o100644


class FakeSftp:
    """Minimal in-memory stand-in for paramiko.SFTPClient."""

    def __init__(self):
        self.files = {}
        self.dirs = {"."}

    def stat(self, path):
        if path in self.dirs or path in self.files:
            return FakeSftpAttr(path, 0, path in self.dirs)
        raise FileNotFoundError(path)

    def mkdir(self, path):
        self.dirs.add(path)

    def put(self, local, remote):
        with open(local, "rb") as fh:
            self.files[remote] = fh.read()

    def get(self, remote, local):
        with open(local, "wb") as fh:
            fh.write(self.files[remote])

    def listdir_attr(self, folder):
        if folder not in self.dirs:
            raise FileNotFoundError(folder)
        out = []
        for path, data in self.files.items():
            head, name = path.rsplit("/", 1) if "/" in path else (".", path)
            if head == folder:
                out.append(FakeSftpAttr(name, len(data)))
        for d in self.dirs:
            head, name = d.rsplit("/", 1) if "/" in d else (".", d)
            if head == folder and d != folder:
                out.append(FakeSftpAttr(name, 0, True))
        return out

    def remove(self, remote):
        if remote not in self.files:
            raise FileNotFoundError(remote)
        del self.files[remote]

    class _Handle:
        def __init__(self, store, path):
            self.store, self.path, self.buf = store, path, b""

        def write(self, data):
            self.buf += data

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.store[self.path] = self.buf

    def open(self, path, mode="rb"):
        return self._Handle(self.files, path)


class FakeTransport:
    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True


@tagged("post_install", "-at_install")
class TestDestinations(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.tmp = tempfile.mkdtemp(prefix="abc_dest_")
        cls.addClassCleanup(lambda: __import__("shutil").rmtree(cls.tmp, ignore_errors=True))
        cls.sample = os.path.join(cls.tmp, "sample.bin")
        with open(cls.sample, "wb") as fh:
            fh.write(b"sample-data" * 10)

    def _config(self, **vals):
        base = {"name": "Dest test", "destination_type": "local", "local_path": os.path.join(self.tmp, "local")}
        base.update(vals)
        return self.env["auto.backup.config"].create(base)

    def _exercise(self, dest):
        self.assertTrue(str(dest.test()))
        dest.upload(self.sample, "db_20240101_000000.zip")
        dest.upload(self.sample, "db_20240102_000000.zip")
        names = sorted(e["name"] for e in dest.list_files())
        self.assertEqual(names, ["db_20240101_000000.zip", "db_20240102_000000.zip"])
        self.assertTrue(all(e["size"] == 110 for e in dest.list_files()))
        target = os.path.join(self.tmp, "downloaded.bin")
        dest.download("db_20240101_000000.zip", target)
        with open(target, "rb") as fh:
            self.assertEqual(fh.read(), b"sample-data" * 10)
        dest.delete("db_20240101_000000.zip")
        self.assertEqual([e["name"] for e in dest.list_files()], ["db_20240102_000000.zip"])
        dest.delete("db_20240101_000000.zip")  # deleting twice is harmless

    def test_local(self):
        config = self._config()
        dest = config._get_destination()
        self.assertIsInstance(dest, destinations.LocalDestination)
        self._exercise(dest)
        self.assertTrue(os.path.isfile(os.path.join(self.tmp, "local", "db_20240102_000000.zip")))

    def test_local_missing_path(self):
        with self.assertRaises(ValidationError):
            self._config(local_path=" ")

    def test_local_not_writable(self):
        config = self._config(local_path="/proc/hx_auto_backup_cloud_cannot_write_here")
        with self.assertRaises(UserError):
            config.action_test_connection()

    def test_sftp_with_fake_client(self):
        config = self._config(destination_type="sftp", sftp_host="sftp.example.com", sftp_user="odoo", sftp_password="x", sftp_path="backups/odoo")
        fake = FakeSftp()
        transports = []

        def connect(self_dest):
            transport = FakeTransport()
            transports.append(transport)
            return transport, fake

        with mock.patch.object(destinations.SftpDestination, "_connect", connect):
            dest = config._get_destination()
            self.assertIsInstance(dest, destinations.SftpDestination)
            self._exercise(dest)
        self.assertIn("backups/odoo", fake.dirs)
        self.assertIn("backups", fake.dirs)
        self.assertTrue(transports and all(t.closed for t in transports))

    def test_sftp_connection_error_is_user_error(self):
        config = self._config(destination_type="sftp", sftp_host="127.0.0.1", sftp_port=1, sftp_user="odoo", sftp_password="x")
        with self.assertRaises(UserError):
            config.action_test_connection()

    def test_s3_with_moto(self):
        try:
            from moto import mock_aws
        except ImportError:
            self.skipTest("moto is not installed")
        config = self._config(
            destination_type="s3",
            s3_bucket="my-backups",
            s3_region="us-east-1",
            s3_access_key="testing",
            s3_secret_key="testing",
            s3_prefix="/odoo/prod/",
        )
        with mock_aws():
            import boto3

            boto3.client("s3", region_name="us-east-1").create_bucket(Bucket="my-backups")
            dest = config._get_destination()
            self.assertIsInstance(dest, destinations.S3Destination)
            self.assertEqual(dest.prefix, "odoo/prod/")
            self._exercise(dest)
            keys = [o["Key"] for o in boto3.client("s3", region_name="us-east-1").list_objects_v2(Bucket="my-backups")["Contents"]]
            self.assertEqual(keys, ["odoo/prod/db_20240102_000000.zip"])

    def test_s3_missing_bucket_is_user_error(self):
        try:
            from moto import mock_aws
        except ImportError:
            self.skipTest("moto is not installed")
        config = self._config(destination_type="s3", s3_bucket="does-not-exist", s3_access_key="a", s3_secret_key="b")
        with mock_aws(), self.assertRaises(UserError):
            config.action_test_connection()

    def test_missing_library_message(self):
        config = self._config(destination_type="s3", s3_bucket="b", s3_access_key="a", s3_secret_key="b")
        with mock.patch.dict("sys.modules", {"boto3": None}), self.assertRaises(UserError) as cm:
            config._get_destination()._client()
        self.assertIn("pip install boto3", str(cm.exception))
