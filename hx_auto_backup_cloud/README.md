# Auto Backup Cloud

Scheduled backups of an Odoo database (SQL dump + filestore) to a local folder,
an SFTP server or Amazon S3 / any S3-compatible storage, with retention,
AES-256 encryption, e-mail alerts, a full run log, download and one-click
restore into a new database.

## Features

- Destinations: local folder, SFTP (password or private key), S3 and
  S3-compatible (MinIO, Backblaze B2, Wasabi, DigitalOcean Spaces, Cloudflare R2, ...)
- Schedule every N hours / days / weeks, plus a **Backup Now** button
- Zip format (dump.sql + manifest.json + filestore, restorable from the Odoo
  database manager) or pg_dump custom format
- Keep the last N backups, older ones are deleted from the destination
- Optional AES-256-GCM encryption (password based, streamed in 4 MB chunks)
- E-mail on failure and optionally on success
- Log of every run with size, duration, message, availability
- Download from the log, restore into a **new** database (optionally neutralized)
- Test connection button for every destination

## Requirements

- Odoo 19.0 (Community or Enterprise), on-premise or Odoo.sh
- `pg_dump` / `psql` reachable by the Odoo process (standard installs)
- Python: `cryptography` (ships with Odoo); `boto3` for S3; `paramiko` for SFTP

## Technical notes

- Backups are produced by `odoo.service.db.dump_db`, the same routine as the
  database manager, so zip backups restore anywhere Odoo backups do.
- Restore uses Odoo's `restore_db` with `copy=True` (new dbuuid) and never
  touches the current database. It works even when `list_db = False`.
- The scheduler is one hourly `ir.cron`; each configuration keeps its own
  `next_run`, moved forward by whole intervals after each run.
- Encrypted files start with the magic `ABCENC01`; the format is documented
  in `utils/crypto.py` and can be decrypted outside Odoo with the standard
  `cryptography` library.

## Tests

```bash
python3 odoo-bin -d <db> --addons-path=addons,/path/to/odoo-apps \
  -i hx_auto_backup_cloud --test-enable --test-tags /hx_auto_backup_cloud --stop-after-init
```

54 tests: encryption round-trips and tamper detection, local/SFTP/S3
destinations (SFTP against a real in-process paramiko server with password and
key authentication, S3 with moto), backup engine, rotation with mixed formats,
scheduling (including failures that must not loop), notifications, access
rights, pt_BR translation, download controller and real restores into a new
database for both the zip and the pg_dump formats, also with database listing
disabled (dropped afterwards).
