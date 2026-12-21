from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestServerTimeUserTimezone(TransactionCase):
    """Los usuarios siempre quedan con la zona horaria de su empresa."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env["res.company"].create({"name": "Empresa hora"})
        cls.company.partner_id.tz = "America/Argentina/Buenos_Aires"
        cls.other_company = cls.env["res.company"].create({"name": "Empresa Madrid"})
        cls.other_company.partner_id.tz = "Europe/Madrid"

    def _user(self, **vals):
        return self.env["res.users"].with_context(no_reset_password=True).create({
            "name": "Usuario hora", "login": "usuario.hora",
            "company_id": self.company.id,
            "company_ids": [(6, 0, (self.company | self.other_company).ids)],
            **vals,
        })

    def test_create_ignores_given_tz(self):
        """Crear con otra zona: queda la de la empresa."""
        self.assertEqual(self._user(tz="Asia/Tokyo").tz, "America/Argentina/Buenos_Aires")

    def test_create_without_tz(self):
        """Crear sin zona: queda la de la empresa (no la del primer login)."""
        self.assertEqual(self._user().tz, "America/Argentina/Buenos_Aires")

    def test_write_tz_is_ignored(self):
        """Cambiar la zona (preferencias o primer login de Odoo) no tiene efecto."""
        user = self._user()
        user.write({"tz": "Asia/Tokyo", "name": "Otro nombre"})
        self.assertEqual(user.tz, "America/Argentina/Buenos_Aires")
        self.assertEqual(user.name, "Otro nombre")

    def test_company_change_resyncs(self):
        """Cambiar de empresa: toma la zona de la nueva empresa."""
        user = self._user()
        user.company_id = self.other_company
        self.assertEqual(user.tz, "Europe/Madrid")

    def test_company_without_tz_defaults_to_argentina(self):
        """Empresa sin zona cargada: Argentina."""
        self.company.partner_id.tz = False
        self.assertEqual(self._user().tz, "America/Argentina/Buenos_Aires")

    def test_post_init_hook_fixes_existing(self):
        """El hook de instalación corrige usuarios existentes con otra zona."""
        from ..hooks import post_init_hook
        user = self._user()
        user.partner_id.tz = "Asia/Tokyo"
        post_init_hook(self.env)
        self.assertEqual(user.tz, "America/Argentina/Buenos_Aires")
