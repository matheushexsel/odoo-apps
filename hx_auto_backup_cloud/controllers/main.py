import mimetypes
import os
import tempfile

from odoo import http
from odoo.exceptions import AccessError
from odoo.http import request


class AutoBackupCloudController(http.Controller):
    @http.route("/hx_auto_backup_cloud/download/<int:log_id>", type="http", auth="user")
    def download(self, log_id, **kwargs):
        if not request.env.user.has_group("base.group_system"):
            raise AccessError(request.env._("Only administrators can download backups."))
        log = request.env["auto.backup.log"].browse(log_id).exists()
        if not log:
            raise request.not_found()
        log._check_downloadable()
        tmp_dir = tempfile.mkdtemp(prefix="hx_auto_backup_cloud_dl_")
        path = os.path.join(tmp_dir, log.name)
        log.config_id._get_destination().download(log.name, path)
        stat = os.stat(path)
        stream = http.Stream(
            type="path",
            path=path,
            download_name=log.name,
            mimetype=mimetypes.guess_type(log.name)[0] or "application/octet-stream",
            size=stat.st_size,
            last_modified=stat.st_mtime,
            etag=False,
            conditional=False,
        )
        response = stream.get_response(as_attachment=True)
        # The file is open by the response; unlinking it now frees the disk once the download ends.
        try:
            os.remove(path)
            os.rmdir(tmp_dir)
        except OSError:
            pass
        return response
