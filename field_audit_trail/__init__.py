from . import models


def uninstall_hook(env):
    """Remove the 'Audit History' actions bound to the audited models."""
    env.registry._fat_table_ready = False
    rules = env["field.audit.rule"].with_context(active_test=False).sudo().search([])
    rules.action_id.unlink()
