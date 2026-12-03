{
    "name": "Access Control Pro",
    "summary": "Hide or lock fields, buttons, menus and actions per user group, without code",
    "description": """
Access Control Pro lets administrators restrict what each user group can see
and do on any model, from a simple configuration screen:

* Make fields read-only, invisible or required per group
* Hide buttons (header, smart buttons, inline) per group
* Disable Create, Edit, Delete, Duplicate, Export, Import and Archive per group
* Hide menu items per group (including all their sub-menus)
* Optional strict mode: enforce the restrictions on the server (RPC, API, imports)

No Studio, no XML, no code. Works on Odoo Community and Enterprise.
""",
    "version": "19.0.1.0.0",
    "category": "Extra Tools",
    "author": "Matheus Hexsel",
    "website": "https://github.com/matheushexsel/odoomodules",
    "support": "matheus@avalancheesports.com.br",
    "license": "OPL-1",
    "price": 129.0,
    "currency": "USD",
    "depends": ["base", "web"],
    "data": [
        "security/ir.model.access.csv",
        "views/access_control_rule_views.xml",
        "views/menu.xml",
    ],
    "images": ["static/description/banner.png"],
    "installable": True,
    "application": False,
}
