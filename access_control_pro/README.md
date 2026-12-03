# Access Control Pro

Hide or lock fields, buttons, menus and actions per user group, from a
configuration screen. No Studio, no XML, no code.

## Features

| Restriction | Where it applies | Server-side enforcement |
|-------------|------------------|-------------------------|
| Field read-only / invisible / required | Form, list, kanban and embedded sub-views | Read-only: yes, in strict mode |
| Hide buttons by name | Form, list, kanban | UI only |
| Disable Create / Edit / Delete / Duplicate | Form, list, kanban, calendar | Yes, in strict mode |
| Disable Archive / Unarchive | Form and list action menus | Yes, in strict mode |
| Disable Export / Import | List views | Always |
| Hide menus (with all sub-menus) | Main menu and app switcher | Always |

Rules apply to users who belong to **any** of the selected groups, unless they
also belong to an **exempt** group (Settings administrators by default).

## Strict mode ("Enforce on Server")

By default a rule only shapes the user interface. Turn on *Enforce on Server*
to make the ORM reject the restricted operations for that group, even through
RPC, XML-RPC, imports or custom code running as the user:

* writing a read-only field raises an access error (create and write);
* Create, Edit, Delete, Duplicate and Archive raise an access error.

Operations executed with `sudo()` are never blocked, so system crons and
flows that run as the superuser keep working. Enable strict mode only when
you are sure no business flow needs to update those fields on behalf of the
restricted user.

Export and Import are always enforced on the server because no business
flow depends on them.

## How it works

* `get_view` is extended to patch the view architecture for the current user
  (`readonly`, `invisible`, `required`, `create="0"`, `export_xlsx="0"`, ...).
  Embedded sub-views are patched with the rules of their own model.
* `fields_get` marks restricted fields as read-only so the web client treats
  them consistently (and hides the Archive action when archiving is disabled).
* In strict mode `_has_field_access` denies write access to restricted fields,
  which the ORM checks in both `create` and `write`.
* `ir.ui.menu._visible_menu_ids` removes hidden menus and their descendants.
* Results are cached per user with `ormcache` and invalidated whenever a rule
  changes.

The module's own configuration models can never be restricted, so an
administrator can always undo a rule.

## Limitations

* "Invisible" hides the field in views. It does not prevent reading the value
  through RPC. Use field-level `groups` for confidential data.
* Kanban cards that print values with `t-out` instead of `<field>` tags are
  not affected by field rules.
* Hidden menus do not block direct URLs to the action. Combine with the
  model-level rules when needed.

## Compatibility

Odoo 19.0 Community and Enterprise. Depends on `base` and `web` only.

## Tests

```bash
odoo-bin -d <db> -i access_control_pro --test-enable --test-tags /access_control_pro --stop-after-init
```
