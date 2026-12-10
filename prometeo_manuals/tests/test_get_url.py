from odoo.tests import TransactionCase, new_test_user, tagged

DEFAULT_URL = "https://manuales.prometeo.com.ar/"


@tagged("post_install", "-at_install")
class TestGetUrl(TransactionCase):
    """URL del sitio de manuales que muestra la app."""

    def _set_param(self, value):
        """Setea el parámetro de la URL."""
        self.env["ir.config_parameter"].sudo().set_param("prometeo_manuals.url", value)

    def test_default_url(self):
        """Con el parámetro de instalación devuelve el sitio oficial."""
        self.assertEqual(self.env["prometeo.manuals"].get_url(), DEFAULT_URL)

    def test_custom_url(self):
        """Respeta la URL configurada."""
        self._set_param("https://x.test/")
        self.assertEqual(self.env["prometeo.manuals"].get_url(), "https://x.test/")

    def test_empty_param_falls_back(self):
        """Parámetro vacío o borrado → default, nunca un iframe en blanco."""
        self._set_param("")
        self.assertEqual(self.env["prometeo.manuals"].get_url(), DEFAULT_URL)
        self.env["ir.config_parameter"].sudo().search([("key", "=", "prometeo_manuals.url")]).unlink()
        self.assertEqual(self.env["prometeo.manuals"].get_url(), DEFAULT_URL)

    def test_plain_user(self):
        """Un usuario interno sin Ajustes puede leer la URL."""
        user = new_test_user(self.env, login="manuals_plain", groups="base.group_user")
        self.assertEqual(self.env["prometeo.manuals"].with_user(user).get_url(), DEFAULT_URL)
