"""Storage back-ends used by Auto Backup Cloud.

Every destination exposes the same small API so the backup engine does not
care where files end up::

    test()                    -> human readable message, raises on failure
    upload(local_path, name)  -> store a local file under ``name``
    list_files()              -> [{"name": str, "size": int, "mtime": float}]
    download(name, local_path)
    delete(name)

Third party libraries (boto3 for S3, paramiko for SFTP) are imported lazily so
the module installs without them; a clear message tells the administrator what
to install when a destination needs one.
"""

import io
import os
import posixpath
import shutil
import stat

from odoo.exceptions import UserError
from odoo.tools.translate import LazyTranslate

_lt = LazyTranslate(__name__)


class MissingLibrary(UserError):
    def __init__(self, library, purpose):
        super().__init__(
            _lt(
                "The Python library '%(lib)s' is required for %(purpose)s. Install it on the Odoo server with: pip install %(lib)s, then restart Odoo.",
                lib=library,
                purpose=purpose,
            )
        )


class Destination:
    def __init__(self, config):
        self.config = config

    def test(self):
        raise NotImplementedError

    def upload(self, local_path, name):
        raise NotImplementedError

    def list_files(self):
        raise NotImplementedError

    def download(self, name, local_path):
        raise NotImplementedError

    def delete(self, name):
        raise NotImplementedError


class LocalDestination(Destination):
    @property
    def folder(self):
        folder = (self.config.local_path or "").strip()
        if not folder:
            raise UserError(_lt("Please set the local folder of the destination."))
        return os.path.abspath(os.path.expanduser(folder))

    def _path(self, name):
        return os.path.join(self.folder, os.path.basename(name))

    def test(self):
        os.makedirs(self.folder, exist_ok=True)
        probe = os.path.join(self.folder, ".hx_auto_backup_cloud_write_test")
        with open(probe, "wb") as fh:
            fh.write(b"ok")
        os.remove(probe)
        return _lt("Folder %(folder)s is writable.", folder=self.folder)

    def upload(self, local_path, name):
        os.makedirs(self.folder, exist_ok=True)
        shutil.copyfile(local_path, self._path(name))

    def list_files(self):
        if not os.path.isdir(self.folder):
            return []
        result = []
        with os.scandir(self.folder) as it:
            for entry in it:
                if entry.is_file():
                    info = entry.stat()
                    result.append({"name": entry.name, "size": info.st_size, "mtime": info.st_mtime})
        return result

    def download(self, name, local_path):
        shutil.copyfile(self._path(name), local_path)

    def delete(self, name):
        path = self._path(name)
        if os.path.isfile(path):
            os.remove(path)


class SftpDestination(Destination):
    @property
    def remote_folder(self):
        folder = (self.config.sftp_path or "").strip() or "."
        return posixpath.normpath(folder)

    def _remote_path(self, name):
        return posixpath.join(self.remote_folder, posixpath.basename(name))

    def _load_private_key(self, paramiko):
        text = (self.config.sftp_private_key or "").strip()
        if not text:
            return None
        passphrase = self.config.sftp_password or None
        last_error = None
        for key_class in (paramiko.Ed25519Key, paramiko.ECDSAKey, paramiko.RSAKey):
            try:
                return key_class.from_private_key(io.StringIO(text), password=passphrase)
            except Exception as exc:  # noqa: BLE001 - try the next key type
                last_error = exc
        raise UserError(_lt("The SFTP private key could not be read: %s", last_error))

    def _connect(self):
        """Return an open ``(transport, sftp_client)`` pair."""
        try:
            import paramiko
        except ImportError:
            raise MissingLibrary("paramiko", _lt("SFTP destinations"))
        if not self.config.sftp_host or not self.config.sftp_user:
            raise UserError(_lt("Please fill in the SFTP host and user."))
        transport = paramiko.Transport((self.config.sftp_host, int(self.config.sftp_port or 22)))
        transport.banner_timeout = 30
        try:
            pkey = self._load_private_key(paramiko)
            if pkey is not None:
                transport.connect(username=self.config.sftp_user, pkey=pkey)
            else:
                transport.connect(username=self.config.sftp_user, password=self.config.sftp_password or "")
            sftp = paramiko.SFTPClient.from_transport(transport)
        except Exception:
            transport.close()
            raise
        return transport, sftp

    def _makedirs(self, sftp, folder):
        if folder in ("", ".", "/"):
            return
        try:
            sftp.stat(folder)
            return
        except OSError:
            pass
        self._makedirs(sftp, posixpath.dirname(folder))
        sftp.mkdir(folder)

    def test(self):
        transport, sftp = self._connect()
        try:
            self._makedirs(sftp, self.remote_folder)
            probe = self._remote_path(".hx_auto_backup_cloud_write_test")
            with sftp.open(probe, "wb") as fh:
                fh.write(b"ok")
            sftp.remove(probe)
        finally:
            transport.close()
        return _lt("Connected to %(host)s, folder %(folder)s is writable.", host=self.config.sftp_host, folder=self.remote_folder)

    def upload(self, local_path, name):
        transport, sftp = self._connect()
        try:
            self._makedirs(sftp, self.remote_folder)
            sftp.put(local_path, self._remote_path(name))
        finally:
            transport.close()

    def list_files(self):
        transport, sftp = self._connect()
        try:
            try:
                entries = sftp.listdir_attr(self.remote_folder)
            except OSError:
                return []
            return [{"name": e.filename, "size": e.st_size or 0, "mtime": e.st_mtime or 0} for e in entries if not stat.S_ISDIR(e.st_mode or 0)]
        finally:
            transport.close()

    def download(self, name, local_path):
        transport, sftp = self._connect()
        try:
            sftp.get(self._remote_path(name), local_path)
        finally:
            transport.close()

    def delete(self, name):
        transport, sftp = self._connect()
        try:
            try:
                sftp.remove(self._remote_path(name))
            except FileNotFoundError:
                pass
        finally:
            transport.close()


class S3Destination(Destination):
    @property
    def prefix(self):
        prefix = (self.config.s3_prefix or "").strip().strip("/")
        return prefix + "/" if prefix else ""

    def _key(self, name):
        return self.prefix + posixpath.basename(name)

    def _client(self):
        try:
            import boto3
            from botocore.config import Config
        except ImportError:
            raise MissingLibrary("boto3", _lt("S3 destinations"))
        if not self.config.s3_bucket:
            raise UserError(_lt("Please set the S3 bucket name."))
        kwargs = {
            "aws_access_key_id": self.config.s3_access_key or None,
            "aws_secret_access_key": self.config.s3_secret_key or None,
            "region_name": self.config.s3_region or None,
            "config": Config(signature_version="s3v4", retries={"max_attempts": 3}),
        }
        if self.config.s3_endpoint_url:
            kwargs["endpoint_url"] = self.config.s3_endpoint_url.strip()
        return boto3.client("s3", **kwargs)

    def test(self):
        client = self._client()
        client.head_bucket(Bucket=self.config.s3_bucket)
        probe = self._key(".hx_auto_backup_cloud_write_test")
        client.put_object(Bucket=self.config.s3_bucket, Key=probe, Body=b"ok")
        client.delete_object(Bucket=self.config.s3_bucket, Key=probe)
        return _lt("Bucket %(bucket)s is reachable and writable.", bucket=self.config.s3_bucket)

    def upload(self, local_path, name):
        self._client().upload_file(local_path, self.config.s3_bucket, self._key(name))

    def list_files(self):
        client = self._client()
        paginator = client.get_paginator("list_objects_v2")
        result = []
        for page in paginator.paginate(Bucket=self.config.s3_bucket, Prefix=self.prefix):
            for obj in page.get("Contents", []):
                key = obj["Key"]
                name = key[len(self.prefix) :]
                if not name or "/" in name:
                    continue
                result.append({"name": name, "size": obj.get("Size", 0), "mtime": obj["LastModified"].timestamp()})
        return result

    def download(self, name, local_path):
        self._client().download_file(self.config.s3_bucket, self._key(name), local_path)

    def delete(self, name):
        self._client().delete_object(Bucket=self.config.s3_bucket, Key=self._key(name))


DESTINATIONS = {
    "local": LocalDestination,
    "sftp": SftpDestination,
    "s3": S3Destination,
}


def get_destination(config):
    try:
        return DESTINATIONS[config.destination_type](config)
    except KeyError:
        raise UserError(_lt("Unknown destination type: %s", config.destination_type))
