from odoo.tests import TransactionCase, tagged

from ..models.res_users import DEFAULT_TZ, TZ_PARAM


@tagged("post_install", "-at_install")
class TestServerTimeUserTimezone(TransactionCase):
    """Todos los usuarios quedan con la zona horaria elegida en Ajustes."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.icp = cls.env["ir.config_parameter"].sudo()
        cls.icp.set_param(TZ_PARAM, False)

    def _user(self, login="usuario.hora", **vals):
        return self.env["res.users"].with_context(no_reset_password=True).create({
            "name": "Usuario hora", "login": login, **vals,
        })

    def _save_settings(self, tz):
        self.env["res.config.settings"].create({"server_time_tz": tz}).execute()

    def test_default_is_argentina(self):
        """Sin nada elegido en Ajustes: Argentina/Buenos Aires."""
        self.assertEqual(self._user().tz, DEFAULT_TZ)
        self.assertEqual(self.env["res.config.settings"].create({}).server_time_tz, DEFAULT_TZ)

    def test_create_ignores_given_tz(self):
        """Crear con otra zona: queda la del sistema."""
        self.assertEqual(self._user(tz="Asia/Tokyo").tz, DEFAULT_TZ)

    def test_write_tz_is_ignored(self):
        """Cambiar la zona (preferencias o primer login de Odoo) no tiene efecto."""
        user = self._user()
        user.write({"tz": "Asia/Tokyo", "name": "Otro nombre"})
        self.assertEqual(user.tz, DEFAULT_TZ)
        self.assertEqual(user.name, "Otro nombre")

    def test_settings_change_applies_to_all_users(self):
        """Guardar otra zona en Ajustes la aplica a todos, activos y archivados."""
        active = self._user()
        archived = self._user(login="usuario.archivado")
        archived.active = False
        self._save_settings("America/Argentina/Salta")
        self.assertEqual(self.icp.get_param(TZ_PARAM), "America/Argentina/Salta")
        self.assertEqual(active.tz, "America/Argentina/Salta")
        self.assertEqual(archived.tz, "America/Argentina/Salta")
        self.assertEqual(self.env.ref("base.user_admin").tz, "America/Argentina/Salta")
        self.assertEqual(self._user(login="usuario.nuevo").tz, "America/Argentina/Salta")

    def test_invalid_param_falls_back_to_argentina(self):
        """Un valor roto en el parámetro no rompe nada: Argentina."""
        self.icp.set_param(TZ_PARAM, "Zona/Inventada")
        self.assertEqual(self._user().tz, DEFAULT_TZ)

    def test_post_init_hook_fixes_existing(self):
        """El hook de instalación corrige usuarios existentes con otra zona."""
        from ..hooks import post_init_hook
        user = self._user()
        user.partner_id.tz = "Asia/Tokyo"
        post_init_hook(self.env)
        self.assertEqual(user.tz, DEFAULT_TZ)
