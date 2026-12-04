{
    "name": "Field Audit Trail",
    "summary": "Who changed what, and when: old and new value of any field, on any model, without code",
    "description": """
Field Audit Trail records every change made to the fields you choose, on any
model, with the old value, the new value, the user, the date, the origin
(web interface, API, import, scheduled action) and the IP address:

* Pick a model and the fields to watch, or watch every stored field
* Creations, updates and deletions, with a full snapshot on deletion
* Values are stored as readable text: names of related records, selection
  labels, file sizes, dates in the user's timezone
* "History" button on the form of every audited model and in its Action menu
* Logs are read-only and can only be deleted by audit managers
* Retention per rule: purge entries older than N days automatically
* Flat "Changes" view with pivot and graph: changes per user, model, field, day
* Multi-company aware, exportable to CSV / Excel

No Studio, no XML, no code. Works on Odoo Community and Enterprise.
""",
    "version": "19.0.1.0.0",
    "category": "Extra Tools",
    "author": "Matheus Hexsel",
    "website": "https://github.com/matheushexsel/odoo-apps",
    "support": "matheushexsel@gmail.com",
    "license": "OPL-1",
    "price": 59.00,
    "currency": "USD",
    "depends": ["base", "web"],
    "data": [
        "security/field_audit_security.xml",
        "security/ir.model.access.csv",
        "data/ir_cron.xml",
        "views/field_audit_log_views.xml",
        "views/field_audit_rule_views.xml",
        "views/menu.xml",
    ],
    "images": ["static/description/banner.png"],
    "uninstall_hook": "uninstall_hook",
    "installable": True,
    "application": False,
}
