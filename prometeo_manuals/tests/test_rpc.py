from odoo.tests import HttpCase, new_test_user, tagged


@tagged("post_install", "-at_install")
class TestRpc(HttpCase):
    """La pantalla pide la URL por RPC: tiene que andar para un usuario común."""

    def test_plain_user_rpc(self):
        """call_kw sobre prometeo.manuals.get_url devuelve la URL."""
        new_test_user(self.env, login="manuals_rpc", password="manuals_rpc", groups="base.group_user")
        self.authenticate("manuals_rpc", "manuals_rpc")
        res = self.make_jsonrpc_request(
            "/web/dataset/call_kw/prometeo.manuals/get_url",
            {"model": "prometeo.manuals", "method": "get_url", "args": [], "kwargs": {}},
        )
        self.assertEqual(res, "https://manuales.prometeo.com.ar/")

    def test_menu_visible_for_users(self):
        """El menú raíz existe y lo ve cualquier usuario interno."""
        menu = self.env.ref("prometeo_manuals.menu_root")
        self.assertEqual(menu.groups_id, self.env.ref("base.group_user"))
        self.assertEqual(menu.action.tag, "prometeo_manuals.viewer")
