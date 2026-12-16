# -*- coding: utf-8 -*-
from odoo import SUPERUSER_ID, fields, models

DEFAULT_TZ = "America/Argentina/Buenos_Aires"


class BblAuditMixin(models.AbstractModel):
    _name = "bbl.audit.mixin"
    _inherit = ["mail.thread"]
    _description = "Quién cargó y quién modificó un registro"

    def _bbl_local_time(self, moment):
        """Fecha y hora UTC como "YYYY-MM-DD HH:MM" en la zona horaria del usuario."""
        local = fields.Datetime.context_timestamp(self.with_context(tz=self.env.user.tz or DEFAULT_TZ), moment)
        return local.strftime("%Y-%m-%d %H:%M")

    def _bbl_audit(self):
        """{id: quién lo creó y quién lo modificó por última vez, con fecha}. Sin nombre = lo hizo el sistema.

        La última modificación sale del historial y no de `write_uid`, que también cambia con
        escrituras internas (generar el mes deja como autor a quien abrió la pantalla).
        """
        messages = self.env["mail.message"].sudo().search([
            ("model", "=", self._name), ("res_id", "in", self.ids), ("tracking_value_ids", "!=", False),
        ], order="id desc")
        last_edit = {}
        for message in messages:
            last_edit.setdefault(message.res_id, message)
        system_partner = self.env["res.users"].sudo().browse(SUPERUSER_ID).partner_id
        result = {}
        for record in self.sudo():
            edit = last_edit.get(record.id)
            result[record.id] = {
                "created_by": record.create_uid.id != SUPERUSER_ID and record.create_uid.name,
                "created_on": self._bbl_local_time(record.create_date),
                "edited_by": bool(edit) and edit.author_id != system_partner and edit.author_id.name,
                "edited_on": bool(edit) and self._bbl_local_time(edit.date),
            }
        return result
