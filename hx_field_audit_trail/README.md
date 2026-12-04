# Field Audit Trail

Records who changed what, and when, on any Odoo model: old value, new value,
user, date, origin and IP address of every creation, update and deletion of the
fields you choose. No Studio, no XML, no code.

## Features

- One **audit rule** per model: watch a list of fields or every stored field
  (technical fields such as creation stamps, chatter and activities are skipped).
- Events: creations (initial values), updates (old and new value of each changed
  field) and deletions (full snapshot of the watched fields).
- Readable values: related records by name, selection labels, Yes/No, dates in
  the user's time zone, files as their size, HTML as plain text.
- Who, when, from where: user, timestamp, origin (`ui`, `api`, `import`, `cron`,
  `server`) and IP address. Optional filter by user groups.
- **History** stat button on the form of every audited model and an
  **Audit History** entry in the Action menu of its list view.
- Logs are immutable; only audit managers may delete them.
- Retention per rule, enforced by a daily scheduled action, in batches.
- Multi-company record rules on logs and changes.
- Flat **Changes** view (one line per field) with list, pivot and graph.
- Two groups: *Audit Trail / Viewer* and *Audit Trail / Manager*
  (administrators are managers). Viewers read the stored values of every
  audited field, whatever the field-level groups of the original model, so
  choose the audited fields accordingly.
- Secrets (`password`, API keys, tokens, TOTP secrets) are never logged, even
  with *All Fields*.
- Fields inherited through `_inherits` (for instance the partner fields of a
  user) are audited on the inheriting model as well.
- A Python error inside the audit engine is logged and never blocks the
  business operation; database errors propagate.
- Deletions performed by the database itself (`ondelete="cascade"` on a
  many2one, for instance the bank accounts of a deleted contact) do not go
  through the ORM and are therefore not logged; the deletion of the parent
  record is.

## Usage

1. Settings › Audit Trail › Audit Rules › New.
2. Pick the model, tick *All Fields* or choose the fields, choose the events,
   optionally the groups and a retention. Save.
3. Open any record of that model: the **History** button lists its changes.
   Settings › Audit Trail › Audit Logs and › Changes give the global view.

To disable logging for a specific operation from server code, pass
`audit_disable=True` in the context of a superuser environment
(`record.sudo().with_context(audit_disable=True)`). The flag is ignored for
regular users, so it cannot be injected through an RPC call.

## Technical notes

- Engine: `models/base.py` overrides `create`, `write` and `unlink` on the
  `base` abstract model. The rule configuration is cached per model with
  `ormcache` and refreshed whenever a rule changes.
- Snapshots are read as superuser with `bin_size`, so field-level access
  groups never block a change and binary content is never stored.
- `field.audit.log` holds one entry per record and operation;
  `field.audit.log.line` holds one entry per field, with the log's key fields
  denormalised for fast search and grouping.
- Protected models (the audit tables, attachments, mail, sessions, cron
  progress, ...) and transient or abstract models cannot be audited.

## Tests

```bash
python3 odoo-bin -d <db> --addons-path=addons,/path/to/odoo-apps \
  -i hx_field_audit_trail --test-enable --test-tags /hx_field_audit_trail --stop-after-init
```

82 tests: field types, no-change detection, nested creations, one2many
commands, computed fields with inverse, copies, deletions, inherited and custom
fields, secrets, translated fields, truncation limits, group filter, origins
(web, JSON-RPC, XML-RPC, `/json/2` with an API key, `load()` imports, scheduled
actions), client-injected context flags, constraints, retention through the
stored scheduled action, immutability, access rights, multi-company rules,
export and grouping as a viewer, view injection, server action binding
lifecycle, engine failure isolation, query-count budgets, database cascade
limitation, translations.

## License

Odoo Proprietary License v1.0 (OPL-1). See `LICENSE`.
