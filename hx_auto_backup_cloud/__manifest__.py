{
    "name": "Auto Backup Cloud",
    "summary": "Scheduled database backups to local folder, SFTP or S3, with rotation, encryption, alerts and one-click restore",
    "description": """
Auto Backup Cloud schedules full backups of your Odoo database (SQL dump and
filestore) and ships them to a safe place, from a simple configuration screen:

* Destinations: local folder, SFTP server, Amazon S3 and any S3-compatible
  storage (MinIO, Backblaze B2, Wasabi, DigitalOcean Spaces, Cloudflare R2, ...)
* Schedule every N hours, days or weeks; run a backup on demand at any time
* Zip (restorable through the Odoo database manager) or raw pg_dump format
* Retention: keep the last N backups per destination, older ones are removed
* Optional AES-256 encryption with a password you control
* E-mail alerts on failure (and optionally on success)
* Detailed log of every run: size, duration, destination, error message
* Download any backup from Odoo and restore it into a new database in one click
* Test connection button for every destination

Works on Odoo Community and Enterprise.
""",
    "version": "19.0.1.0.0",
    "category": "Extra Tools",
    "author": "Matheus Hexsel",
    "website": "https://github.com/matheushexsel/odoo-apps",
    "support": "matheushexsel@gmail.com",
    "license": "OPL-1",
    "price": 69.00,
    "currency": "USD",
    "depends": ["base", "mail"],
    "data": [
        "security/ir.model.access.csv",
        "data/ir_cron.xml",
        "data/mail_templates.xml",
        "views/auto_backup_log_views.xml",
        "views/auto_backup_config_views.xml",
        "wizard/auto_backup_restore_views.xml",
        "views/menu.xml",
    ],
    "images": ["static/description/banner.png"],
    "installable": True,
    "application": False,
}
