# -*- coding: utf-8 -*-
"""Permisos de fábrica de cada puesto. Se cargan una sola vez: después manda la pantalla Puestos."""

import logging

_logger = logging.getLogger(__name__)

# Los que ya tienen por defecto todos los usuarios internos en las apps propias.
COMMON = [
    "base.group_user",
    "base.group_partner_manager",
    "stock_branch_transfer.group_branch_transfer_user",
    "stock_expiry_control.group_expiry_manager",
    "business_balance.group_bbl_expense",
    "pos_promotions.group_promotion_user",
    "pos_promotion_groups.group_promotion_group_user",
]

CASHIER = COMMON + [
    "base.group_allow_export",
    # Sin esto el cajero no puede abrir una factura: varios campos del formulario
    # (partner_credit_warning, invoice_payments_widget...) piden contabilidad.
    "account.group_account_readonly",
    "pos_user_readonly.group_pos_user_readonly",
    "checking_account_withdrawals.group_cc_user",
]

BUYER = COMMON + [
    "base.group_allow_export",
    "product.group_product_manager",
    "barcodes_generator_abstract.generate_barcode",
    "purchase.group_purchase_user",
    "stock.group_stock_user",
    "pos_promotions.group_promotion_manager",
    "stock_branch_transfer.group_branch_transfer_manager",
    "inventory_dashboard_metrics.group_inventory_metrics_user",
    "pricelist_management_metrics.group_pricelist_metrics_user",
    "prometeo_ai_agent.group_admin",
]

# Grupos de promoción: los editan Compras y todo puesto por encima (Supervisor, Administración, Owner).
PROMOTION_GROUPS_MANAGER = "pos_promotion_groups.group_promotion_group_manager"
BUYER.append(PROMOTION_GROUPS_MANAGER)

SUPERVISOR = BUYER + [
    "point_of_sale.group_pos_manager",
    "checking_account_withdrawals.group_cc_manager",
    "pos_deletion_reason_log.group_pos_deletion_audit",
    "pos_cash_metrics.group_pos_cash_metrics_user",
    "pos_management_metrics.group_pos_metrics_user",
]

ADMINISTRATION = SUPERVISOR + [
    "account.group_account_manager",
    "account.group_validate_bank_account",
    "account_management_metrics.group_account_metrics_user",
    "business_balance.group_bbl_user",
    "hr.group_hr_manager",
    "pos_sales_advisor.group_pos_advisor_metrics",
    "purchase.group_purchase_manager",
    "sales_team.group_sale_manager",
    "spreadsheet_dashboard.group_dashboard_manager",
    "stock.group_stock_manager",
    "stock.group_stock_multi_warehouses",
]

ROLE_GROUPS = {
    "role_owner": ADMINISTRATION + ["base.group_system"],
    "role_administration": ADMINISTRATION,
    "role_supervisor": SUPERVISOR,
    "role_buyer": BUYER,
    "role_cashier": CASHIER,
}


PENDING_PARAM = "user_job_roles.pending_groups"


def post_init_hook(env):
    """Carga los permisos de cada puesto; los de módulos no instalados quedan pendientes."""
    add_groups(env, [f"{role}:{xmlid}" for role, xmlids in ROLE_GROUPS.items() for xmlid in xmlids])


def add_groups(env, entries):
    """Suma a cada puesto los permisos que ya existen ("puesto:xmlid") y guarda los que faltan."""
    found, pending = {}, []
    for entry in entries:
        role_name, xmlid = entry.split(":")
        role = env.ref(f"user_job_roles.{role_name}", raise_if_not_found=False)
        group = env.ref(xmlid, raise_if_not_found=False)
        if not group:
            pending.append(entry)
        elif role:
            found[role] = found.get(role, env["res.groups"]) | group
    for role, groups in found.items():
        role.group_ids |= groups
        _logger.info("user_job_roles: %s recibe %s", role.name, groups.mapped("full_name"))
    if found or not env["ir.config_parameter"].get_param(PENDING_PARAM):
        env["ir.config_parameter"].set_param(PENDING_PARAM, ",".join(pending))
