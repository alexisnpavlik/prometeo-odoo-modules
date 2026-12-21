def post_init_hook(env):
    """Al instalar, todos los usuarios pasan a la zona horaria de su empresa."""
    env["res.users"].with_context(active_test=False).search([])._server_time_sync_tz()
