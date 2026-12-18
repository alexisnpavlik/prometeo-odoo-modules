# -*- coding: utf-8 -*-
from odoo import http
from odoo.http import request
from odoo.exceptions import AccessError
import datetime
import io
import json
import logging
import pytz
import re
import xlsxwriter

_logger = logging.getLogger(__name__)

class PosMetricsController(http.Controller):

    def _check_access(self):
        if not request.env.user.has_group('pos_management_metrics.group_pos_metrics_user'):
            raise AccessError("No tienes permisos para acceder a las métricas del punto de venta.")

    def _get_timezone(self):
        return request.env.user.tz or 'America/Argentina/Buenos_Aires'

    def _get_lang(self):
        return request.env.context.get('lang') or 'es_AR'

    def _employee_join(self, user_alias, company_expr, alias):
        """LATERAL con el nombre del empleado del usuario, eligiendo el de la empresa de la venta.

        Un usuario con empleado en varias sucursales duplicaba cada línea con un JOIN simple.
        Sin el módulo hr (base kiosco) la tabla hr_employee no existe: se devuelve un LATERAL
        vacío y COALESCE(<alias>.name, <usuario>.login) cae al login.
        """
        if 'hr.employee' not in request.env:
            return f"LEFT JOIN LATERAL (SELECT NULL::varchar AS name) {alias} ON TRUE"
        return (f"LEFT JOIN LATERAL (SELECT e.name FROM hr_employee e WHERE e.user_id = {user_alias}.id "
                f"ORDER BY (e.company_id = {company_expr}) IS TRUE DESC, e.active DESC, e.id LIMIT 1) "
                f"{alias} ON TRUE")

    def _normalize_multi(self, value):
        """Normaliza un filtro que puede llegar como string simple, como lista o como JSON.

        El dashboard envía las multi-selecciones serializadas en JSON (también en los
        export por GET, donde una lista se aplanaría con comas y rompería los nombres
        que ya contienen comas). Devuelve None cuando el filtro equivale a "todas/todos"
        (sin filtrar), o una tupla de valores lista para usar con el operador SQL IN.
        """
        if not value or value == 'all':
            return None
        if isinstance(value, str):
            value = value.strip()
            if value.startswith('['):
                try:
                    value = json.loads(value)
                except ValueError:
                    _logger.warning("Filtro multi-selección con JSON inválido: %s", value)
                    return None
            else:
                value = [value]
        if not isinstance(value, (list, tuple)):
            value = [value]
        values = [v for v in value if v and v != 'all']
        return tuple(values) if values else None

    def _build_where_clause(self, start_date=None, end_date=None, pos='all', cashier='all', company='all', category='all', barcode='all'):
        # Filtro multi-compañía nativo de Odoo
        allowed_companies = tuple(request.env.companies.ids)
        where_clause = "po.state IN ('paid', 'done', 'invoiced') AND po.company_id IN %s"
        params = [allowed_companies]
        
        tz = self._get_timezone()

        if start_date:
            where_clause += " AND po.date_order >= (%s::timestamp AT TIME ZONE %s AT TIME ZONE 'UTC')"
            params.extend([f"{start_date} 00:00:00", tz])
        if end_date:
            where_clause += " AND po.date_order <= (%s::timestamp AT TIME ZONE %s AT TIME ZONE 'UTC')"
            params.extend([f"{end_date} 23:59:59", tz])

        pos_configs = self._normalize_multi(pos)
        if pos_configs:
            where_clause += " AND pc.name IN %s"
            params.append(pos_configs)
        # `emp` es un LATERAL que elige UN empleado por usuario (el de la compañía de la venta):
        # un usuario con empleado en varias sucursales duplicaba cada línea con un JOIN simple.
        if cashier and cashier != 'all':
            where_clause += " AND COALESCE(emp.name, ru.login) = %s"
            params.append(cashier)
        companies = self._normalize_multi(company)
        if companies:
            where_clause += " AND rc.name IN %s"
            params.append(companies)

        # Filtros de línea (Categoría o Código de barras) mediante EXISTS para optimizar y evitar duplicados a nivel orden
        categories = self._normalize_multi(category)
        barcodes = self._normalize_multi(barcode)
        if categories or barcodes:
            where_clause += """ AND EXISTS (
                SELECT 1 FROM pos_order_line pol2
                JOIN product_product pp2 ON pp2.id = pol2.product_id
                JOIN product_template pt2 ON pt2.id = pp2.product_tmpl_id
                LEFT JOIN product_category ic2 ON ic2.id = pt2.categ_id
                WHERE pol2.order_id = po.id
            """
            if categories:
                where_clause += " AND ic2.name IN %s"
                params.append(categories)
            if barcodes:
                where_clause += " AND pp2.barcode IN %s"
                params.append(barcodes)
            where_clause += ")"

        return where_clause, params

    def _tax_join_sql(self, tmpl_expr, company_expr, alias='tx'):
        """LEFT JOIN con las alícuotas del producto en esa empresa, agregadas una sola vez por consulta.

        Columnas: sale_rate / purchase_rate (0.21 = 21%, impuestos porcentuales de venta y de compra)
        e included (el precio de venta trae el IVA adentro: impuesto o empresa en tax_included).
        Un producto sin impuestos queda en NULL: usar COALESCE(..., 0). Antes eran subconsultas
        correlacionadas por línea y el dashboard tardaba minutos en prod.
        """
        return f"""
            LEFT JOIN (
                SELECT x.tmpl_id, x.company_id,
                       SUM(x.sale) / 100.0 AS sale_rate,
                       SUM(x.purchase) / 100.0 AS purchase_rate,
                       BOOL_OR(x.incl) AS included
                FROM (
                    SELECT r.prod_id AS tmpl_id, t.company_id, t.amount AS sale, 0 AS purchase,
                           COALESCE(t.price_include_override, c.account_price_include) = 'tax_included' AS incl
                    FROM product_taxes_rel r
                    JOIN account_tax t ON t.id = r.tax_id AND t.amount_type = 'percent' AND t.active
                    JOIN res_company c ON c.id = t.company_id
                    UNION ALL
                    SELECT r.prod_id, t.company_id, 0, t.amount, FALSE
                    FROM product_supplier_taxes_rel r
                    JOIN account_tax t ON t.id = r.tax_id AND t.amount_type = 'percent' AND t.active
                ) x
                GROUP BY 1, 2
            ) {alias} ON {alias}.tmpl_id = {tmpl_expr} AND {alias}.company_id = {company_expr}"""

    SALE_RATE = "COALESCE(tx.sale_rate, 0)"
    PURCHASE_RATE = "COALESCE(tx.purchase_rate, 0)"
    INCLUDED = "COALESCE(tx.included, FALSE)"

    def _revenue_sql(self, iva_mode):
        """Columna de venta de la línea del POS según el modo de IVA elegido en el dashboard."""
        return "pol.price_subtotal" if self._iva_mode(iva_mode) == 'net' else "pol.price_subtotal_incl"

    def _iva_mode(self, iva_mode):
        """'gross' = márgenes con IVA (precio final contra costo + IVA de compra), si no 'net'."""
        return 'net' if iva_mode == 'net' else 'gross'

    def _surcharge_products_sql(self):
        """Subconsulta con los productos de recargo de las cajas (pos_global_surcharge_button).

        El módulo de recargo no es dependencia de éste: si la columna no existe en la base,
        devuelve una subconsulta vacía para que las consultas sigan funcionando.
        """
        cr = request.env.cr
        cr.execute("""
            SELECT 1 FROM information_schema.columns
            WHERE table_name = 'pos_config' AND column_name = 'surcharge_product_id'
        """)
        if cr.fetchone():
            return "(SELECT surcharge_product_id FROM pos_config WHERE surcharge_product_id IS NOT NULL)"
        return "(SELECT NULL::integer WHERE FALSE)"

    def _discount_products_sql(self):
        """Subconsulta con los productos de descuento global de las cajas (pos_discount).

        pos_discount tampoco es dependencia (la base kiosco no lo tiene): sin la columna,
        subconsulta vacía, igual que con el recargo.
        """
        cr = request.env.cr
        cr.execute("""
            SELECT 1 FROM information_schema.columns
            WHERE table_name = 'pos_config' AND column_name = 'discount_product_id'
        """)
        if cr.fetchone():
            return "(SELECT discount_product_id FROM pos_config WHERE discount_product_id IS NOT NULL)"
        return "(SELECT NULL::integer WHERE FALSE)"

    def _cca_payment_products_sql(self):
        """Subconsulta con el producto de pago de cuenta corriente del POS (customer_checking_account_pos).

        Esas líneas son cobranza de cuotas (plata que entra, no venta): se excluyen de las ventas.
        El módulo puente no es dependencia: sin el xmlid la subconsulta queda vacía y no filtra nada.
        """
        return (
            "(SELECT res_id FROM ir_model_data WHERE module = 'customer_checking_account_pos'"
            " AND name = 'product_cca_pos_payment' AND model = 'product.product')"
        )

    def _non_merchandise_sql(self):
        """Subconsulta con los productos que no son mercadería: descuento global y recargo.

        Entran en la facturación (son plata cobrada o descontada) pero no en rankings ni márgenes.
        """
        return (
            f"(SELECT * FROM {self._discount_products_sql()} d"
            f" UNION SELECT * FROM {self._surcharge_products_sql()} s)"
        )

    def _build_line_filters(self, category='all', barcode='all'):
        clauses = []
        params = []
        categories = self._normalize_multi(category)
        if categories:
            clauses.append("ic.name IN %s")
            params.append(categories)
        # Código de barras de la variante: el nombre se repite entre productos y con traducciones
        barcodes = self._normalize_multi(barcode)
        if barcodes:
            clauses.append("pp.barcode IN %s")
            params.append(barcodes)
        return clauses, params

    @http.route('/pos_management_metrics/barcode_names', type='json', auth='user')
    def get_barcode_names(self, barcodes=None, **kwargs):
        """Nombre del producto de cada código de barras, para confirmar en el filtro lo escaneado."""
        self._check_access()
        codes = self._normalize_multi(barcodes)
        if not codes:
            return {}
        request.env.cr.execute("""
            SELECT pp.barcode, COALESCE(pt.name->>%s, pt.name->>'en_US')
            FROM product_product pp
            JOIN product_template pt ON pt.id = pp.product_tmpl_id
            WHERE pp.barcode IN %s
        """, (self._get_lang(), codes))
        return dict(request.env.cr.fetchall())

    @http.route('/pos_management_metrics/barcode_search', type='json', auth='user')
    def search_barcodes(self, term='', **kwargs):
        """Productos con código de barras que contienen el texto en el código o en el nombre.

        Primero los que empiezan con lo escrito: es lo normal al tipear las primeras cifras del código.
        """
        self._check_access()
        term = (term or '').strip()
        if len(term) < 2:
            return []
        lang = self._get_lang()
        escaped = term.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
        request.env.cr.execute("""
            SELECT pp.barcode, COALESCE(pt.name->>%(lang)s, pt.name->>'en_US') AS name
            FROM product_product pp
            JOIN product_template pt ON pt.id = pp.product_tmpl_id
            WHERE pp.active AND pt.active
              AND COALESCE(pp.barcode, '') <> ''
              AND (pt.company_id IS NULL OR pt.company_id IN %(companies)s)
              AND (pp.barcode ILIKE %(like)s
                   OR COALESCE(pt.name->>%(lang)s, pt.name->>'en_US') ILIKE %(like)s)
            ORDER BY pp.barcode ILIKE %(prefix)s DESC, 2, 1
            LIMIT 15
        """, {
            'lang': lang,
            'companies': tuple(request.env.companies.ids),
            'like': f'%{escaped}%',
            'prefix': f'{escaped}%',
        })
        return request.env.cr.dictfetchall()

    @http.route('/pos_management_metrics/filters', type='json', auth='user')
    def get_filters(self, **kwargs):
        self._check_access()
        cr = request.env.cr
        allowed_companies = tuple(request.env.companies.ids)

        # 1. Cajas
        cr.execute("""
            SELECT DISTINCT pc.name 
            FROM pos_order po 
            JOIN pos_config pc ON pc.id = po.config_id 
            WHERE po.state IN ('paid', 'done', 'invoiced') 
              AND po.company_id IN %s
            ORDER BY pc.name
        """, (allowed_companies,))
        pos_configs = [r[0] for r in cr.fetchall() if r[0]]

        # 2. Cajeros
        cr.execute(f"""
            SELECT DISTINCT COALESCE(emp.name, ru.login) 
            FROM pos_order po 
            JOIN res_users ru ON ru.id = po.user_id 
            {self._employee_join('ru', 'po.company_id', 'emp')}
            WHERE po.state IN ('paid', 'done', 'invoiced') 
              AND po.company_id IN %s
            ORDER BY 1
        """, (allowed_companies,))
        cashiers = [r[0] for r in cr.fetchall() if r[0]]

        # 3. Empresas
        cr.execute("""
            SELECT DISTINCT rc.name 
            FROM pos_order po 
            JOIN res_company rc ON rc.id = po.company_id 
            WHERE po.state IN ('paid', 'done', 'invoiced') 
              AND po.company_id IN %s
            ORDER BY rc.name
        """, (allowed_companies,))
        companies = [r[0] for r in cr.fetchall() if r[0]]

        # 4. Categorías
        cr.execute("""
            SELECT DISTINCT ic.name 
            FROM product_category ic 
            WHERE LOWER(ic.name) NOT IN ('all', 'todos', 'all / saleable')
            ORDER BY ic.name
        """)
        categories = [r[0] for r in cr.fetchall() if r[0]]

        # 5. Rango de fechas min/max
        tz = self._get_timezone()
        cr.execute(f"""
            SELECT 
                MIN(date_order AT TIME ZONE 'UTC' AT TIME ZONE %s)::date, 
                MAX(date_order AT TIME ZONE 'UTC' AT TIME ZONE %s)::date 
            FROM pos_order 
            WHERE state IN ('paid', 'done', 'invoiced')
              AND company_id IN %s
        """, (tz, tz, allowed_companies))
        row = cr.fetchone()
        min_date = row[0].strftime('%Y-%m-%d') if row and row[0] else None
        max_date = row[1].strftime('%Y-%m-%d') if row and row[1] else None

        return {
            "pos_configs": pos_configs,
            "cashiers": cashiers,
            "companies": companies,
            "categories": categories,
            "min_date": min_date,
            "max_date": max_date
        }

    def _get_period_metrics(self, start_date=None, end_date=None, pos='all', cashier='all', company='all', category='all', barcode='all', iva_mode='gross'):
        cr = request.env.cr
        where_clause, params = self._build_where_clause(start_date, end_date, pos, cashier, company, category, barcode)
        
        params_list = list(params)
        
        # La línea de descuento global (pos_discount) entra en la facturación, que debe
        # coincidir con lo cobrado; el costo y las unidades salen sólo de productos reales.
        is_discount = f"pp.id IN {self._discount_products_sql()}"
        is_surcharge = f"pp.id IN {self._surcharge_products_sql()}"
        is_merchandise = f"NOT {is_discount} AND NOT {is_surcharge}"
        unit_cost = "COALESCE((pp.standard_price->>(po.company_id::text))::numeric, 0.0)"
        revenue = self._revenue_sql(iva_mode)
        # Venta y costo del mismo lado del IVA: con IVA, el costo suma el IVA de compra de la ficha
        cost_factor = f" * (1 + {self.PURCHASE_RATE})" if self._iva_mode(iva_mode) == 'gross' else ""
        # El subtotal ya viene neto del descuento de línea: se reconstruye el monto descontado.
        # Al 100% el subtotal es 0 y no hay de dónde despejarlo; se usa qty * price_unit.
        line_discount = f"""CASE
                    WHEN pol.discount >= 100 THEN pol.qty * pol.price_unit
                    WHEN pol.discount > 0 THEN {revenue} * pol.discount / (100 - pol.discount)
                    ELSE 0 END"""

        query = f"""
            SELECT
                SUM({revenue}) AS total_revenue,
                SUM({revenue}) FILTER (WHERE po.amount_total >= 0) AS sales_revenue,
                SUM(pol.qty) FILTER (WHERE {is_merchandise} AND po.amount_total >= 0) AS total_qty,
                SUM({revenue}) FILTER (WHERE {is_merchandise}) AS products_revenue,
                SUM({revenue}) FILTER (WHERE {is_merchandise} AND {unit_cost} > 0) AS costed_revenue,
                SUM(pol.qty * {unit_cost}{cost_factor}) FILTER (WHERE {is_merchandise} AND {unit_cost} > 0) AS total_cost,
                SUM({revenue}) FILTER (WHERE {is_discount}) AS global_discount,
                SUM({revenue}) FILTER (WHERE {is_surcharge}) AS surcharge_total,
                SUM({line_discount}) FILTER (WHERE {is_merchandise}) AS line_discount,
                COUNT(DISTINCT pol.order_id) FILTER (WHERE po.amount_total >= 0) AS total_orders
            FROM pos_order_line pol
            JOIN pos_order po ON po.id = pol.order_id
            JOIN pos_config pc ON pc.id = po.config_id
            JOIN product_product pp ON pp.id = pol.product_id
            JOIN product_template pt ON pt.id = pp.product_tmpl_id
            {self._tax_join_sql('pt.id', 'po.company_id')}
            LEFT JOIN product_category ic ON ic.id = pt.categ_id
            LEFT JOIN res_users ru ON ru.id = po.user_id
            {self._employee_join('ru', 'po.company_id', 'emp')}
            LEFT JOIN res_company rc ON rc.id = po.company_id
            WHERE {where_clause} AND pol.product_id NOT IN {self._cca_payment_products_sql()}
        """

        line_clauses, line_params = self._build_line_filters(category, barcode)
        query += "".join(f" AND {c}" for c in line_clauses)
        params_list.extend(line_params)

        cr.execute(query, params_list)
        res = cr.dictfetchone() or {}

        return {
            "total_revenue": float(res.get("total_revenue") or 0.0),
            "sales_revenue": float(res.get("sales_revenue") or 0.0),
            "total_qty": float(res.get("total_qty") or 0.0),
            "costed_revenue": float(res.get("costed_revenue") or 0.0),
            "products_revenue": float(res.get("products_revenue") or 0.0),
            "total_cost": float(res.get("total_cost") or 0.0),
            # Negativo: es la suma de las líneas de descuento global
            "global_discount": float(res.get("global_discount") or 0.0),
            "line_discount": float(res.get("line_discount") or 0.0),
            "surcharge_total": float(res.get("surcharge_total") or 0.0),
            "total_orders": int(res.get("total_orders") or 0)
        }

    MARGIN_MODE_PARAM = 'pos_management_metrics.margin_iva_mode'

    def _margin_mode(self):
        """Modo de IVA del margen, elegido en Ajustes: 'net' (responsable inscripto) o 'gross' (monotributo)."""
        value = request.env['ir.config_parameter'].sudo().get_param(self.MARGIN_MODE_PARAM, 'net')
        return 'gross' if value == 'gross' else 'net'

    def _margin_summary(self, perf):
        """Ganancia, margen y cobertura de costo a partir de _get_period_metrics.

        El descuento global no se puede atribuir a un producto: se prorratea sobre la parte de la
        venta que tiene costo cargado, la única que entra en el margen. Venta y costo siempre del
        mismo lado del IVA (sep/2026: mezclarlos mostraba 47% contra 36% real).
        """
        costed = perf["costed_revenue"]
        share = perf["global_discount"] * costed / perf["products_revenue"] if perf["products_revenue"] else 0.0
        base = costed + share
        profit = base - perf["total_cost"]
        return {
            "has_cost": base > 0,
            "total_cost": round(perf["total_cost"], 2),
            "gross_profit": round(profit, 2),
            "margin_percent": round(profit / base * 100.0, 2) if base > 0 else 0.0,
            "cost_coverage_percent": round(costed / perf["products_revenue"] * 100.0, 1) if perf["products_revenue"] > 0 else 0.0,
            "costed_revenue": round(costed, 2),
        }

    def _parse_date(self, value):
        """Fecha 'YYYY-MM-DD' o None si falta o es inválida (un valor raro no debe romper el SQL)."""
        try:
            return datetime.datetime.strptime(value, '%Y-%m-%d').date() if value else None
        except (TypeError, ValueError):
            return None

    def _comparison_range(self, start_date, end_date, compare_start=None, compare_end=None):
        """Período contra el que se compara: el que manda el dashboard o, si no, el anterior de igual largo.

        Los días futuros del rango no cuentan (un "Este mes" a mitad de mes no se compara contra
        un mes entero). Devuelve (inicio, fin, inicio_cmp, fin_cmp) como date, o None sin rango.
        """
        tz = self._get_timezone()
        today = datetime.datetime.now(pytz.timezone(tz)).date()
        end_dt = min(self._parse_date(end_date) or today, today)
        start_dt = self._parse_date(start_date)
        if not start_dt or start_dt > end_dt:
            return None
        prev_start, prev_end = self._parse_date(compare_start), self._parse_date(compare_end)
        if not prev_start or not prev_end or prev_start > prev_end:
            days = (end_dt - start_dt).days + 1
            prev_start = start_dt - datetime.timedelta(days=days)
            prev_end = start_dt - datetime.timedelta(days=1)
        return start_dt, end_dt, prev_start, prev_end

    def _get_group_trend(self, group_by, start_date=None, end_date=None, pos='all', cashier='all', company='all', category='all', barcode='all', iva_mode='gross', compare_start=None, compare_end=None):
        """Facturación de cada sucursal (group_by='company') o categoría (group_by='category') en el
        período contra el período de comparación (el que elige el dashboard o el anterior de igual largo).

        La columna clave es la variación relativa al total: (1 + var. del grupo) / (1 + var. del total) - 1.
        Una fecha especial (Día del Niño, primavera) mueve a todos los grupos a la vez; medida contra
        el total no aparece como un cambio de uno solo. El total usa todos los filtros salvo el del
        propio agrupamiento (empresa o categoría), que sólo decide qué filas se muestran.
        """
        cr = request.env.cr
        tz = self._get_timezone()
        non_merch = self._non_merchandise_sql()
        empty = {"rows": [], "chain_growth": None, "prev_start": None, "prev_end": None}

        # Sin fecha de inicio ("Todo") no hay período anterior: se comparan 4 semanas completas
        if not start_date:
            today = datetime.datetime.now(pytz.timezone(tz)).date()
            end_dt = min(self._parse_date(end_date) or today, today)
            start_date = (end_dt - datetime.timedelta(days=27)).strftime('%Y-%m-%d')
        rng = self._comparison_range(start_date, end_date, compare_start, compare_end)
        if not rng:
            return empty
        start_dt, end_dt, prev_start, prev_end = rng
        days = (end_dt - start_dt).days + 1
        # Participación semanal: bloques de 7 días hacia atrás desde el fin. Si el período de
        # comparación es contiguo, la ventana abarca los dos (se ve el escalón); si no, sólo el actual.
        contiguous = prev_end == start_dt - datetime.timedelta(days=1)
        window_start = min(prev_start, start_dt)
        share_start = prev_start if contiguous else start_dt

        if group_by == 'company':
            group_sql = "rc.name"
            visible = self._normalize_multi(company)
            company, extra = 'all', ""
        else:
            # Igual que "Ventas por Categoría": sin descuento/recargo ni las categorías raíz genéricas
            group_sql = "ic.name"
            visible = self._normalize_multi(category)
            category = 'all'
            extra = f" AND pp.id NOT IN {non_merch} AND ic.name IS NOT NULL AND LOWER(ic.name) NOT IN ('all', 'todos', 'all / saleable')"

        where_clause, params = self._build_where_clause(
            window_start.strftime('%Y-%m-%d'), end_dt.strftime('%Y-%m-%d'),
            pos, cashier, company, category, barcode
        )
        query = f"""
            SELECT
                {group_sql} AS grupo,
                (po.date_order AT TIME ZONE 'UTC' AT TIME ZONE %s)::date AS dia,
                SUM({self._revenue_sql(iva_mode)}) AS subtotal,
                SUM(pol.qty) FILTER (WHERE pp.id NOT IN {non_merch}) AS unidades
            FROM pos_order_line pol
            JOIN pos_order po ON po.id = pol.order_id
            JOIN pos_config pc ON pc.id = po.config_id
            JOIN product_product pp ON pp.id = pol.product_id
            JOIN product_template pt ON pt.id = pp.product_tmpl_id
            LEFT JOIN product_category ic ON ic.id = pt.categ_id
            LEFT JOIN res_users ru ON ru.id = po.user_id
            {self._employee_join('ru', 'po.company_id', 'emp')}
            LEFT JOIN res_company rc ON rc.id = po.company_id
            WHERE {where_clause} AND pol.product_id NOT IN {self._cca_payment_products_sql()}{extra}
        """
        query_params = [tz] + list(params)
        line_clauses, line_params = self._build_line_filters(category, barcode)
        query += "".join(f" AND {c}" for c in line_clauses)
        query_params.extend(line_params)
        query += " GROUP BY 1, 2"
        cr.execute(query, query_params)

        current, previous, units_cur, units_prev, group_weeks, chain_weeks = {}, {}, {}, {}, {}, {}
        for grupo, dia, subtotal, unidades in cr.fetchall():
            subtotal = float(subtotal or 0.0)
            unidades = float(unidades or 0.0)
            if start_dt <= dia <= end_dt:
                period, units = current, units_cur
            elif prev_start <= dia <= prev_end:
                period, units = previous, units_prev
            else:
                continue
            period[grupo] = period.get(grupo, 0.0) + subtotal
            units[grupo] = units.get(grupo, 0.0) + unidades
            if dia >= share_start:
                bloque = (end_dt - dia).days // 7
                weeks = group_weeks.setdefault(grupo, {})
                weeks[bloque] = weeks.get(bloque, 0.0) + subtotal
                chain_weeks[bloque] = chain_weeks.get(bloque, 0.0) + subtotal

        chain_current = sum(current.values())
        chain_previous = sum(previous.values())
        chain_ratio = chain_current / chain_previous if chain_previous > 0 else 0.0

        # La participación semanal distingue un escalón (cae una vez y se queda) de una tendencia.
        # El bloque más viejo queda incompleto si el total no es múltiplo de 7 y se descarta:
        # un bloque de un domingo daba 100% a la única sucursal abierta.
        full_blocks = ((end_dt - share_start).days + 1) // 7
        weeks = list(range(full_blocks - 1, -1, -1)) if full_blocks >= 3 else []
        rows = []
        for grupo in set(current) | set(previous):
            if visible and grupo not in visible:
                continue
            cur = current.get(grupo, 0.0)
            prev = previous.get(grupo, 0.0)
            u_cur = units_cur.get(grupo, 0.0)
            u_prev = units_prev.get(grupo, 0.0)
            growth = vs_chain = units_growth = price_growth = None
            if prev > 0:
                growth = round((cur / prev - 1) * 100.0, 1)
                if chain_ratio > 0:
                    vs_chain = round((cur / prev / chain_ratio - 1) * 100.0, 1)
            # Precio promedio = facturación / unidades: separa "se vendió más" de "se vendió más caro"
            if u_prev > 0:
                units_growth = round((u_cur / u_prev - 1) * 100.0, 1)
                if u_cur > 0 and prev > 0:
                    price_growth = round(((cur / u_cur) / (prev / u_prev) - 1) * 100.0, 1)
            # Menos del 1% del total en los dos períodos: sus porcentajes son ruido (+700% sobre casi nada)
            small = (chain_current <= 0 or cur / chain_current < 0.01) and (chain_previous <= 0 or prev / chain_previous < 0.01)
            name = grupo or ''
            if group_by == 'company':
                name = re.sub(r'^Sucursal\s+', '', name, flags=re.IGNORECASE)
            rows.append({
                "key": grupo or '',
                "name": name,
                "revenue": round(cur, 2),
                "prev_revenue": round(prev, 2),
                "share_of_total": round(cur / chain_current * 100.0, 2) if chain_current > 0 else 0.0,
                "growth": growth,
                "vs_chain": vs_chain,
                "units_growth": units_growth,
                "price_growth": price_growth,
                "small": small,
                "share": [
                    round(group_weeks.get(grupo, {}).get(w, 0.0) / chain_weeks[w] * 100.0, 2) if chain_weeks.get(w, 0.0) > 0 else 0.0
                    for w in weeks
                ],
            })
        # Peor primero; los grupos chicos y los sin período anterior (nuevos) van al final
        rows.sort(key=lambda r: (r["small"], r["vs_chain"] is None, r["vs_chain"] or 0.0, -r["revenue"]))

        return {
            "rows": rows,
            "chain_growth": round((chain_ratio - 1) * 100.0, 1) if chain_previous > 0 else None,
            "prev_start": prev_start.strftime('%Y-%m-%d'),
            "prev_end": prev_end.strftime('%Y-%m-%d'),
        }

    def _get_company_breakdown(self, start_date, end_date, pos, cashier, company, category, barcode, margin_mode):
        """Margen, ticket, unidades, ventas con pérdida y arqueo de cada sucursal (tabla Sucursales y avisos).

        Mismas reglas que los KPIs: margen sólo con costo cargado y descuento global prorrateado,
        ticket sin devoluciones, arqueo de las sesiones cerradas en el período.
        """
        cr = request.env.cr
        where_clause, params = self._build_where_clause(start_date, end_date, pos, cashier, company, category, barcode)
        is_discount = f"pp.id IN {self._discount_products_sql()}"
        is_merch = f"pp.id NOT IN {self._non_merchandise_sql()}"
        unit_cost = "COALESCE((pp.standard_price->>(po.company_id::text))::numeric, 0.0)"
        revenue = self._revenue_sql(margin_mode)
        cost_factor = f" * (1 + {self.PURCHASE_RATE})" if margin_mode == 'gross' else ""
        tax_join = self._tax_join_sql('pt.id', 'po.company_id') if margin_mode == 'gross' else ""
        query = f"""
            SELECT
                rc.name AS empresa,
                SUM(pol.price_subtotal_incl) FILTER (WHERE po.amount_total >= 0) AS sales_revenue,
                COUNT(DISTINCT pol.order_id) FILTER (WHERE po.amount_total >= 0) AS orders,
                SUM(pol.qty) FILTER (WHERE {is_merch} AND po.amount_total >= 0) AS qty,
                SUM({revenue}) FILTER (WHERE {is_merch}) AS products_revenue,
                SUM({revenue}) FILTER (WHERE {is_merch} AND {unit_cost} > 0) AS costed_revenue,
                SUM(pol.qty * {unit_cost}{cost_factor}) FILTER (WHERE {is_merch} AND {unit_cost} > 0) AS total_cost,
                SUM({revenue}) FILTER (WHERE {is_discount}) AS global_discount,
                COUNT(*) FILTER (WHERE {is_merch} AND {unit_cost} > 0 AND pol.qty > 0
                                 AND pol.qty * {unit_cost}{cost_factor} > {revenue}) AS neg_lines,
                SUM(pol.qty * {unit_cost}{cost_factor} - {revenue}) FILTER (WHERE {is_merch} AND {unit_cost} > 0 AND pol.qty > 0
                                 AND pol.qty * {unit_cost}{cost_factor} > {revenue}) AS neg_loss
            FROM pos_order_line pol
            JOIN pos_order po ON po.id = pol.order_id
            JOIN pos_config pc ON pc.id = po.config_id
            JOIN product_product pp ON pp.id = pol.product_id
            JOIN product_template pt ON pt.id = pp.product_tmpl_id
            {tax_join}
            LEFT JOIN product_category ic ON ic.id = pt.categ_id
            LEFT JOIN res_users ru ON ru.id = po.user_id
            {self._employee_join('ru', 'po.company_id', 'emp')}
            LEFT JOIN res_company rc ON rc.id = po.company_id
            WHERE {where_clause} AND pol.product_id NOT IN {self._cca_payment_products_sql()}
        """
        params_list = list(params)
        line_clauses, line_params = self._build_line_filters(category, barcode)
        query += "".join(f" AND {c}" for c in line_clauses)
        params_list.extend(line_params)
        query += " GROUP BY rc.name"
        cr.execute(query, params_list)
        out = {}
        for r in cr.dictfetchall():
            products = float(r["products_revenue"] or 0.0)
            costed = float(r["costed_revenue"] or 0.0)
            cost = float(r["total_cost"] or 0.0)
            share = float(r["global_discount"] or 0.0) * costed / products if products else 0.0
            base = costed + share
            orders = int(r["orders"] or 0)
            out[r["empresa"]] = {
                "margin_percent": round((base - cost) / base * 100.0, 2) if base > 0 else None,
                "cost_coverage_percent": round(costed / products * 100.0, 1) if products > 0 else 0.0,
                "ticket_average": round(float(r["sales_revenue"] or 0.0) / orders, 2) if orders else 0.0,
                "orders": orders,
                "qty": float(r["qty"] or 0.0),
                "neg_lines": int(r["neg_lines"] or 0),
                "neg_loss": round(float(r["neg_loss"] or 0.0), 2),
                "cash_difference": 0.0,
            }
        # Arqueo de las sesiones cerradas en el período, por sucursal
        cr.execute(*self._cash_difference_sql(start_date, end_date, pos, cashier, company, group_by_company=True))
        for empresa, diff in cr.fetchall():
            out.setdefault(empresa, {"margin_percent": None, "cost_coverage_percent": 0.0, "ticket_average": 0.0,
                                     "orders": 0, "qty": 0.0, "neg_lines": 0, "neg_loss": 0.0})
            out[empresa]["cash_difference"] = round(float(diff or 0.0), 2)
        return out

    def _cash_difference_sql(self, start_date, end_date, pos='all', cashier='all', company='all', group_by_company=False):
        """Consulta de la diferencia de arqueo (contado menos esperado) de las sesiones cerradas en el período."""
        tz = self._get_timezone()
        select = "rc.name, " if group_by_company else ""
        sql = f"""
            SELECT {select}SUM(
                ps.cash_register_balance_end_real
                - ps.cash_register_balance_start
                - COALESCE(cash.cobrado_efectivo, 0)
                - ps.cash_real_transaction
            ) AS total_diff
            FROM pos_session ps
            JOIN pos_config pc ON pc.id = ps.config_id
            LEFT JOIN (
                SELECT po.session_id, SUM(pay.amount) AS cobrado_efectivo
                FROM pos_payment pay
                JOIN pos_payment_method pm ON pm.id = pay.payment_method_id
                JOIN pos_order po          ON po.id = pay.pos_order_id
                WHERE pm.is_cash_count = TRUE
                GROUP BY po.session_id
            ) cash ON cash.session_id = ps.id
            LEFT JOIN res_company rc ON rc.id = pc.company_id
            LEFT JOIN res_users ru ON ru.id = ps.user_id
            {self._employee_join('ru', 'pc.company_id', 'emp')}
            WHERE ps.state = 'closed'
              AND pc.company_id IN %s
        """
        params = [tuple(request.env.companies.ids)]
        if start_date:
            sql += " AND ps.stop_at >= (%s::timestamp AT TIME ZONE %s AT TIME ZONE 'UTC')"
            params.extend([f"{start_date} 00:00:00", tz])
        if end_date:
            sql += " AND ps.stop_at <= (%s::timestamp AT TIME ZONE %s AT TIME ZONE 'UTC')"
            params.extend([f"{end_date} 23:59:59", tz])
        pos_configs = self._normalize_multi(pos)
        if pos_configs:
            sql += " AND pc.name IN %s"
            params.append(pos_configs)
        companies = self._normalize_multi(company)
        if companies:
            sql += " AND rc.name IN %s"
            params.append(companies)
        if cashier and cashier != 'all':
            sql += " AND COALESCE(emp.name, ru.login) = %s"
            params.append(cashier)
        if group_by_company:
            sql += " GROUP BY rc.name"
        return sql, params

    def _get_cca_metrics(self, start_date=None, end_date=None, company='all', category='all', barcode='all', iva_mode='gross'):
        """Ventas en cuenta corriente (customer_checking_account): no pasan por el POS.

        Cuenta los retiros confirmados (pendiente, pago parcial o pagado) por su fecha.
        Los filtros de caja y cajero no aplican. El recargo por financiación queda fuera
        del margen, igual que el recargo del POS. Sin el módulo instalado devuelve None.
        """
        if 'cca.withdrawal' not in request.env:
            return None
        cr = request.env.cr
        where = ["w.state IN ('pending', 'partial', 'paid')", "w.company_id IN %s"]
        params = [tuple(request.env.companies.ids)]
        if start_date:
            where.append("w.date >= %s")
            params.append(start_date)
        if end_date:
            where.append("w.date <= %s")
            params.append(end_date)
        companies = self._normalize_multi(company)
        if companies:
            where.append("rc.name IN %s")
            params.append(companies)
        line_clauses, line_params = self._build_line_filters(category, barcode)
        where += line_clauses
        params += line_params
        unit_cost = "COALESCE((pp.standard_price->>(w.company_id::text))::numeric, 0.0)"
        # El precio del retiro es el de la ficha: con o sin IVA según el impuesto/la empresa.
        # Venta y costo se pasan al lado del IVA elegido (ver _iva_mode).
        sale_rate, purchase_rate, included = self.SALE_RATE, self.PURCHASE_RATE, self.INCLUDED
        if self._iva_mode(iva_mode) == 'gross':
            sale = f"CASE WHEN {included} THEN l.price_subtotal ELSE l.price_subtotal * (1 + {sale_rate}) END"
            margin_cost = f"l.quantity * {unit_cost} * (1 + {purchase_rate})"
        else:
            sale = f"CASE WHEN {included} THEN l.price_subtotal / (1 + {sale_rate}) ELSE l.price_subtotal END"
            margin_cost = f"l.quantity * {unit_cost}"
        cr.execute(f"""
            WITH lines AS (
                SELECT w.id AS withdrawal_id, {sale} AS sale, {margin_cost} AS cost,
                       {unit_cost} > 0 AS has_cost
                FROM cca_withdrawal_line l
                JOIN cca_withdrawal w ON w.id = l.withdrawal_id
                JOIN product_product pp ON pp.id = l.product_id
                JOIN product_template pt ON pt.id = pp.product_tmpl_id
                {self._tax_join_sql('pt.id', 'w.company_id')}
                LEFT JOIN product_category ic ON ic.id = pt.categ_id
                LEFT JOIN res_company rc ON rc.id = w.company_id
                WHERE {' AND '.join(where)}
            )
            SELECT
                (SELECT COUNT(DISTINCT withdrawal_id) FROM lines) AS withdrawals,
                (SELECT SUM(sale) FROM lines) AS sales,
                (SELECT SUM(sale) FROM lines WHERE has_cost) AS costed_revenue,
                (SELECT SUM(cost) FROM lines WHERE has_cost) AS cost,
                (SELECT SUM(w.amount_surcharge) FROM cca_withdrawal w
                 WHERE w.id IN (SELECT withdrawal_id FROM lines)) AS surcharge,
                (SELECT SUM(w.amount_residual) FROM cca_withdrawal w
                 WHERE w.id IN (SELECT withdrawal_id FROM lines)) AS residual
        """, params)
        res = cr.dictfetchone() or {}
        sales = float(res.get("sales") or 0.0)
        surcharge = float(res.get("surcharge") or 0.0)
        costed_revenue = float(res.get("costed_revenue") or 0.0)
        gross_profit = round(costed_revenue - float(res.get("cost") or 0.0), 2)
        withdrawals = int(res.get("withdrawals") or 0)
        kpis = {
            "withdrawals": withdrawals,
            "sales": round(sales, 2),
            "surcharge": round(surcharge, 2),
            "total": round(sales + surcharge, 2),
            "average": round((sales + surcharge) / withdrawals, 2) if withdrawals else 0.0,
            "residual": round(float(res.get("residual") or 0.0), 2),
            "gross_profit": gross_profit,
            "margin_percent": round(gross_profit / costed_revenue * 100.0, 2) if costed_revenue > 0 else 0.0,
            "cost_coverage_percent": round(costed_revenue / sales * 100.0, 1) if sales > 0 else 0.0,
        }

        # Detalle: los mismos retiros que suman los KPIs, del más nuevo al más viejo
        cr.execute(f"""
            SELECT w.id, w.name, w.date, COALESCE(p.complete_name, p.name) AS cliente, w.state,
                   w.amount_total AS total, w.amount_residual AS saldo
            FROM cca_withdrawal w
            JOIN res_partner p ON p.id = w.partner_id
            WHERE w.id IN (
                SELECT w.id FROM cca_withdrawal_line l
                JOIN cca_withdrawal w ON w.id = l.withdrawal_id
                JOIN product_product pp ON pp.id = l.product_id
                JOIN product_template pt ON pt.id = pp.product_tmpl_id
                LEFT JOIN product_category ic ON ic.id = pt.categ_id
                LEFT JOIN res_company rc ON rc.id = w.company_id
                WHERE {' AND '.join(where)}
            )
            ORDER BY w.date DESC, w.id DESC
            LIMIT 500
        """, params)
        rows = [
            {**row, "date": row["date"].isoformat(), "total": float(row["total"] or 0.0),
             "saldo": float(row["saldo"] or 0.0)}
            for row in cr.dictfetchall()
        ]
        return {"kpis": kpis, "withdrawals": rows}

    @http.route('/pos_management_metrics/cca', type='json', auth='user')
    def get_cca(self, start_date=None, end_date=None, company='all', category='all', barcode='all', iva_mode='gross', **kwargs):
        """Pestaña Cuenta corriente: None si customer_checking_account no está instalado."""
        self._check_access()
        return self._get_cca_metrics(start_date, end_date, company, category, barcode, iva_mode)

    @http.route('/pos_management_metrics/stock_value', type='json', auth='user')
    def get_stock_value(self, company='all', category='all', barcode='all', iva_mode='gross', **kwargs):
        """Valor del stock actual por sucursal, a precio de venta y a precio de costo.

        Es una foto del momento: ignora fechas, caja y cajero. Sólo cuenta stock positivo en
        ubicaciones internas (los quants negativos son errores de carga, no mercadería).
        Precio de venta: precio fijo de la lista de la caja de la sucursal; si el producto no
        está en la lista, el list_price. Los precios < $1 son relleno y se dejan afuera.
        iva_mode 'net' valúa venta y costo sin IVA; 'gross', los dos con IVA (costo + IVA de compra).
        """
        gross = self._iva_mode(iva_mode) == 'gross'
        sale_rate, purchase_rate, included = self.SALE_RATE, self.PURCHASE_RATE, self.INCLUDED
        raw_price = "COALESCE(lpv.fixed_price, lpt.fixed_price, pt.list_price, 0.0)"
        raw_cost = "COALESCE((pp.standard_price->>(s.company_id::text))::numeric, 0.0)"
        if gross:
            sale_expr = f"CASE WHEN {included} THEN {raw_price} ELSE {raw_price} * (1 + {sale_rate}) END"
            cost_expr = f"{raw_cost} * (1 + {purchase_rate})"
        else:
            sale_expr = f"CASE WHEN {included} THEN {raw_price} / (1 + {sale_rate}) ELSE {raw_price} END"
            cost_expr = raw_cost
        self._check_access()
        cr = request.env.cr
        params = [tuple(request.env.companies.ids)]
        extra = []
        companies = self._normalize_multi(company)
        if companies:
            extra.append("rc.name IN %s")
            params.append(companies)
        line_clauses, line_params = self._build_line_filters(category, barcode)
        extra.extend(line_clauses)
        params.extend(line_params)
        extra_sql = "".join(f" AND {c}" for c in extra)

        query = f"""
            WITH company_pricelist AS (
                SELECT DISTINCT ON (pc.company_id) pc.company_id, pc.pricelist_id
                FROM pos_config pc
                WHERE pc.active AND pc.pricelist_id IS NOT NULL
                ORDER BY pc.company_id, pc.id
            ),
            -- Precio fijo vigente de cada producto en cada lista, calculado una vez (un LATERAL con OR
            -- por producto tardaba ~1 min en prod). Variante gana sobre plantilla; a igualdad, el último.
            list_prices AS (
                SELECT DISTINCT ON (i.pricelist_id, i.applied_on, COALESCE(i.product_id, 0), i.product_tmpl_id)
                       i.pricelist_id, i.applied_on, i.product_id, i.product_tmpl_id, i.fixed_price
                FROM product_pricelist_item i
                WHERE i.pricelist_id IN (SELECT pricelist_id FROM company_pricelist)
                  AND i.compute_price = 'fixed'
                  AND i.applied_on IN ('0_product_variant', '1_product')
                  AND COALESCE(i.min_quantity, 0) <= 1
                  AND (i.date_start IS NULL OR i.date_start <= NOW())
                  AND (i.date_end IS NULL OR i.date_end >= NOW())
                ORDER BY i.pricelist_id, i.applied_on, COALESCE(i.product_id, 0), i.product_tmpl_id, i.id DESC
            ),
            stock AS (
                SELECT sq.company_id, sq.product_id, SUM(sq.quantity) AS qty
                FROM stock_quant sq
                JOIN stock_location sl ON sl.id = sq.location_id AND sl.usage = 'internal'
                WHERE sq.company_id IN %s
                GROUP BY 1, 2
                HAVING SUM(sq.quantity) > 0
            ),
            valued AS (
                SELECT rc.name AS company, s.qty,
                    {raw_price} AS list_price,
                    {sale_expr} AS sale_price,
                    {cost_expr} AS unit_cost
                FROM stock s
                JOIN res_company rc ON rc.id = s.company_id
                JOIN product_product pp ON pp.id = s.product_id
                JOIN product_template pt ON pt.id = pp.product_tmpl_id
                {self._tax_join_sql('pt.id', 's.company_id')}
                LEFT JOIN product_category ic ON ic.id = pt.categ_id
                LEFT JOIN company_pricelist cp ON cp.company_id = s.company_id
                LEFT JOIN list_prices lpv ON lpv.pricelist_id = cp.pricelist_id
                     AND lpv.applied_on = '0_product_variant' AND lpv.product_id = pp.id
                LEFT JOIN list_prices lpt ON lpt.pricelist_id = cp.pricelist_id
                     AND lpt.applied_on = '1_product' AND lpt.product_tmpl_id = pt.id
                WHERE pp.active AND pt.active AND pt.is_storable{extra_sql}
            )
            SELECT company,
                COUNT(*) AS products,
                SUM(qty) AS qty,
                SUM(qty * sale_price) FILTER (WHERE list_price >= 1) AS sale_value,
                SUM(qty * unit_cost) FILTER (WHERE unit_cost > 0) AS cost_value,
                SUM(qty * sale_price) FILTER (WHERE list_price >= 1 AND unit_cost > 0) AS costed_sale_value,
                COUNT(*) FILTER (WHERE list_price >= 1) AS with_price,
                COUNT(*) FILTER (WHERE unit_cost > 0) AS with_cost
            FROM valued
            GROUP BY company
            ORDER BY sale_value DESC NULLS LAST
        """
        cr.execute(query, params)
        rows = []
        for r in cr.dictfetchall():
            rows.append({
                "company": r["company"],
                "products": int(r["products"] or 0),
                "qty": float(r["qty"] or 0.0),
                "sale_value": float(r["sale_value"] or 0.0),
                "cost_value": float(r["cost_value"] or 0.0),
                "costed_sale_value": float(r["costed_sale_value"] or 0.0),
                "with_price": int(r["with_price"] or 0),
                "with_cost": int(r["with_cost"] or 0),
            })

        def total(key):
            return sum(r[key] for r in rows)

        products = total("products")
        costed_sale = total("costed_sale_value")
        cost_value = total("cost_value")
        return {
            "rows": rows,
            "iva_mode": 'gross' if gross else 'net',
            "totals": {
                "products": products,
                "qty": total("qty"),
                "sale_value": total("sale_value"),
                "cost_value": cost_value,
                "with_price": total("with_price"),
                "with_cost": total("with_cost"),
                "with_cost_percent": round(total("with_cost") * 100.0 / products, 1) if products else 0.0,
                # Margen potencial sólo sobre productos con costo: mezclar los sin costo lo infla
                "potential_margin": costed_sale - cost_value,
                "potential_margin_percent": round((costed_sale - cost_value) * 100.0 / costed_sale, 1) if costed_sale else 0.0,
            },
        }

    @http.route('/pos_management_metrics/metrics', type='json', auth='user')
    def get_metrics(self, start_date=None, end_date=None, pos='all', cashier='all', company='all', category='all', barcode='all', iva_mode='gross', compare_start=None, compare_end=None, **kwargs):
        """Todo el tablero de un período. Las ventas van en el modo de IVA pedido (el dashboard pide
        con IVA: lo cobrado); los márgenes, siempre en el modo de Ajustes (_margin_mode). compare_start /
        compare_end fijan el período de comparación (si faltan: el anterior de igual largo)."""
        self._check_access()
        iva_mode = self._iva_mode(iva_mode)
        margin_mode = self._margin_mode()
        revenue = self._revenue_sql(iva_mode)
        cr = request.env.cr
        tz = self._get_timezone()
        lang = self._get_lang()
        allowed_companies = tuple(request.env.companies.ids)

        # Construir cláusula de filtrado
        where_clause, params = self._build_where_clause(start_date, end_date, pos, cashier, company, category, barcode)

        # Obtener IDs de órdenes que coinciden con los filtros y la compañía permitida
        query_orders = f"""
            SELECT DISTINCT po.id
            FROM pos_order po
            JOIN pos_config pc ON pc.id = po.config_id
            LEFT JOIN res_users ru ON ru.id = po.user_id
            {self._employee_join('ru', 'po.company_id', 'emp')}
            LEFT JOIN res_company rc ON rc.id = po.company_id
            WHERE {where_clause}
              AND EXISTS (
                  SELECT 1 FROM pos_order_line pol3
                  WHERE pol3.order_id = po.id AND pol3.product_id NOT IN {self._cca_payment_products_sql()}
              )
        """
        cr.execute(query_orders, params)
        order_ids = [r[0] for r in cr.fetchall()]

        empty_response = {
            "kpis": {
                "total_revenue": 0,
                "total_orders": 0,
                "refund_orders": 0,
                "ticket_average": 0,
                "cash_difference": 0,
                "discount_total": 0,
                "discount_global": 0,
                "discount_line": 0,
                "discount_percent": 0,
                "surcharge_total": 0,
                "surcharge_percent": 0
            },
            "charts": {
                "sales_trend": {"labels": [], "values": [], "timeframe": "Diario"},
                "pos_trend": {"labels": [], "configs": {}, "timeframe": "Diario"},
                "sales_by_pos": {"labels": [], "values": []},
                "payment_methods": {"labels": [], "values": []},
                "company_trend": {"rows": [], "chain_growth": None, "prev_start": None, "prev_end": None},
                "category_trend": {"rows": [], "chain_growth": None, "prev_start": None, "prev_end": None},
                "top_products": {"labels": [], "values": []},
                "top_categories": {"labels": [], "values": []},
                "sales_by_weekday": {"labels": [], "values": []},
                "sales_by_hour": {"labels": [], "values": []}
            },
            "comparison": None,
            "profitability": {
                "product_margins": [],
                "category_margins": [],
                "iva_mode": margin_mode,
                "costed_revenue": 0.0,
                "category_coverage": [],
                "mom_growth_revenue": None,
                "yoy_growth_revenue": None,
                "unidades_por_ticket": 0.0,
                "total_cost": 0.0,
                "gross_profit": 0.0,
                "margin_percent": 0.0,
                "cost_coverage_percent": 0.0,
                "products_sold": 0,
                "products_with_cost": 0,
                "products_with_cost_percent": 0.0,
                "top_profitable": [],
                "bottom_profitable": []
            }
        }

        if not order_ids:
            return empty_response

        order_ids_tuple = tuple(order_ids)

        # Generar cláusulas de filtrado a nivel de línea
        line_clauses, line_params = self._build_line_filters(category, barcode)
        non_merch = self._non_merchandise_sql()

        # 1. KPIs principales de líneas
        kpi_query = f"""
            SELECT
                SUM({revenue}) AS total_revenue,
                SUM({revenue}) FILTER (WHERE po.amount_total >= 0) AS sales_revenue,
                COUNT(DISTINCT pol.order_id) FILTER (WHERE po.amount_total >= 0) AS total_orders,
                COUNT(DISTINCT pol.order_id) FILTER (WHERE po.amount_total < 0) AS refund_orders
            FROM pos_order_line pol
            JOIN pos_order po ON po.id = pol.order_id
            JOIN product_product pp ON pp.id = pol.product_id
            JOIN product_template pt ON pt.id = pp.product_tmpl_id
            LEFT JOIN product_category ic ON ic.id = pt.categ_id
            WHERE pol.order_id IN %s AND pol.product_id NOT IN {self._cca_payment_products_sql()}
        """
        kpi_params = [order_ids_tuple]
        kpi_query += "".join(f" AND {c}" for c in line_clauses)
        kpi_params.extend(line_params)
            
        cr.execute(kpi_query, kpi_params)
        kpi_row = cr.dictfetchone()
        total_rev = float(kpi_row['total_revenue'] or 0.0)
        # Las devoluciones (orden con total negativo) restan facturación pero no son tickets:
        # contarlas como transacciones bajaba el ticket promedio.
        total_orders = int(kpi_row['total_orders'] or 0)
        refund_orders = int(kpi_row['refund_orders'] or 0)
        sales_revenue = float(kpi_row['sales_revenue'] or 0.0)
        ticket_avg = sales_revenue / total_orders if total_orders > 0 else 0.0

        # 2. Diferencia de arqueo de caja (Sesiones) respetando las compañías permitidas
        cr.execute(*self._cash_difference_sql(start_date, end_date, pos, cashier, company))
        diff_row = cr.fetchone()
        cash_diff = float(diff_row[0]) if diff_row and diff_row[0] is not None else 0.0

        kpis = {
            "total_revenue": round(total_rev, 2),
            "total_orders": total_orders,
            "refund_orders": refund_orders,
            "ticket_average": round(ticket_avg, 2),
            "cash_difference": round(cash_diff, 2)
        }

        # --- Gráficos ---

        # 3. Tendencia de Ventas (por hora o día) agrupada por Empresa
        is_small_range = False
        if start_date and end_date:
            d1 = datetime.datetime.strptime(start_date, '%Y-%m-%d')
            d2 = datetime.datetime.strptime(end_date, '%Y-%m-%d')
            if (d2 - d1).days <= 1:
                is_small_range = True

        if is_small_range:
            trend_query = f"""
                SELECT
                    EXTRACT(hour FROM (po.date_order AT TIME ZONE 'UTC' AT TIME ZONE %s))::integer AS hora,
                    rc.name AS empresa,
                    pc.name AS caja,
                    SUM({revenue}) AS subtotal
                FROM pos_order_line pol
                JOIN pos_order po ON po.id = pol.order_id
                JOIN pos_config pc ON pc.id = po.config_id
                JOIN res_company rc ON rc.id = po.company_id
                JOIN product_product pp ON pp.id = pol.product_id
                JOIN product_template pt ON pt.id = pp.product_tmpl_id
                LEFT JOIN product_category ic ON ic.id = pt.categ_id
                WHERE pol.order_id IN %s AND pol.product_id NOT IN {self._cca_payment_products_sql()}
            """
            trend_params = [tz, order_ids_tuple]
            trend_query += "".join(f" AND {c}" for c in line_clauses)
            trend_params.extend(line_params)
                
            trend_query += """
                GROUP BY hora, rc.name, pc.name
                ORDER BY hora, rc.name, pc.name
            """
            cr.execute(trend_query, trend_params)
            trend_rows = cr.fetchall()
            
            unique_times = sorted(list(set(row[0] for row in trend_rows)))
            trend_labels = [f"{h}:00" for h in unique_times]
            timeframe = "Horario"
        else:
            trend_query = f"""
                SELECT
                    (po.date_order AT TIME ZONE 'UTC' AT TIME ZONE %s)::date AS fecha,
                    rc.name AS empresa,
                    pc.name AS caja,
                    SUM({revenue}) AS subtotal
                FROM pos_order_line pol
                JOIN pos_order po ON po.id = pol.order_id
                JOIN pos_config pc ON pc.id = po.config_id
                JOIN res_company rc ON rc.id = po.company_id
                JOIN product_product pp ON pp.id = pol.product_id
                JOIN product_template pt ON pt.id = pp.product_tmpl_id
                LEFT JOIN product_category ic ON ic.id = pt.categ_id
                WHERE pol.order_id IN %s AND pol.product_id NOT IN {self._cca_payment_products_sql()}
            """
            trend_params = [tz, order_ids_tuple]
            trend_query += "".join(f" AND {c}" for c in line_clauses)
            trend_params.extend(line_params)
                
            trend_query += """
                GROUP BY fecha, rc.name, pc.name
                ORDER BY fecha, rc.name, pc.name
            """
            cr.execute(trend_query, trend_params)
            trend_rows = cr.fetchall()
            
            unique_times = sorted(list(set(row[0] for row in trend_rows if row[0])))
            trend_labels = [d.strftime('%d/%m/%Y') for d in unique_times]
            timeframe = "Diario"

        unique_companies = sorted(list(set(row[1] for row in trend_rows if row[1])))
        unique_configs = sorted(list(set(row[2] for row in trend_rows if row[2])))

        subtotal_map = {}
        config_map = {}
        for time_key, company_name, config_name, subtotal in trend_rows:
            amount = round(float(subtotal or 0.0), 2)
            subtotal_map[(time_key, company_name)] = round(subtotal_map.get((time_key, company_name), 0.0) + amount, 2)
            config_map[(time_key, config_name)] = round(config_map.get((time_key, config_name), 0.0) + amount, 2)

        companies_data = {}
        for company_name in unique_companies:
            companies_data[company_name] = [
                subtotal_map.get((time_key, company_name), 0.0)
                for time_key in unique_times
            ]

        configs_data = {}
        for config_name in unique_configs:
            configs_data[config_name] = [
                config_map.get((time_key, config_name), 0.0)
                for time_key in unique_times
            ]

        sales_trend = {
            "labels": trend_labels,
            "companies": companies_data,
            "timeframe": timeframe
        }

        # Misma evolución temporal, pero comparando cajas (pos.config)
        pos_trend = {
            "labels": trend_labels,
            "configs": configs_data,
            "timeframe": timeframe
        }

        # 4. Ventas por Caja
        pos_query = f"""
            SELECT
                pc.name AS punto_venta,
                SUM({revenue}) AS subtotal,
                COUNT(DISTINCT pol.order_id) FILTER (WHERE po.amount_total >= 0) AS ordenes
            FROM pos_order_line pol
            JOIN pos_order po ON po.id = pol.order_id
            JOIN pos_config pc ON pc.id = po.config_id
            JOIN product_product pp ON pp.id = pol.product_id
            JOIN product_template pt ON pt.id = pp.product_tmpl_id
            LEFT JOIN product_category ic ON ic.id = pt.categ_id
            WHERE pol.order_id IN %s AND pol.product_id NOT IN {self._cca_payment_products_sql()}
        """
        pos_params = [order_ids_tuple]
        pos_query += "".join(f" AND {c}" for c in line_clauses)
        pos_params.extend(line_params)
            
        pos_query += """
            GROUP BY pc.name
            ORDER BY subtotal DESC
        """
        cr.execute(pos_query, pos_params)
        pos_rows = cr.fetchall()
        sales_by_pos = {
            "labels": [r[0] for r in pos_rows],
            "values": [round(float(r[1]), 2) for r in pos_rows],
            "orders": [int(r[2] or 0) for r in pos_rows]
        }

        # 5. Métodos de Pago
        cr.execute("""
            SELECT
                COALESCE(pm.name->>%s, pm.name->>'en_US', 'Desconocido') AS metodo_pago,
                SUM(pay.amount) AS subtotal
            FROM pos_payment pay
            JOIN pos_payment_method pm ON pm.id = pay.payment_method_id
            WHERE pay.pos_order_id IN %s
            GROUP BY 1
            ORDER BY subtotal DESC
        """, (lang, order_ids_tuple))
        pay_rows = cr.fetchall()
        payment_methods = {
            "labels": [r[0] for r in pay_rows],
            "values": [round(float(r[1]), 2) for r in pay_rows]
        }

        # 5b. Tendencia por sucursal y por categoría contra el total
        company_trend = self._get_group_trend('company', start_date, end_date, pos, cashier, company, category, barcode, iva_mode, compare_start, compare_end)
        category_trend = self._get_group_trend('category', start_date, end_date, pos, cashier, company, category, barcode, iva_mode, compare_start, compare_end)

        # 6. Top 10 Productos
        prod_query = f"""
            SELECT
                COALESCE(pt.name->>%s, pt.name->>'en_US') AS producto,
                SUM({revenue}) AS subtotal
            FROM pos_order_line pol
            JOIN pos_order po ON po.id = pol.order_id
            JOIN product_product pp ON pp.id = pol.product_id
            JOIN product_template pt ON pt.id = pp.product_tmpl_id
            LEFT JOIN product_category ic ON ic.id = pt.categ_id
            WHERE pol.order_id IN %s AND pol.product_id NOT IN {self._cca_payment_products_sql()} AND pp.id NOT IN {non_merch}
        """
        prod_params = [lang, order_ids_tuple]
        prod_query += "".join(f" AND {c}" for c in line_clauses)
        prod_params.extend(line_params)
            
        prod_query += """
            GROUP BY producto
            ORDER BY subtotal DESC
            LIMIT 10
        """
        cr.execute(prod_query, prod_params)
        prod_rows = cr.fetchall()
        top_products = {
            "labels": [r[0] for r in prod_rows],
            "values": [round(float(r[1]), 2) for r in prod_rows]
        }

        # 7. Top 10 Categorías
        cat_query = f"""
            SELECT
                ic.name AS categoria,
                SUM({revenue}) AS subtotal
            FROM pos_order_line pol
            JOIN pos_order po ON po.id = pol.order_id
            JOIN product_product pp ON pp.id = pol.product_id
            JOIN product_template pt ON pt.id = pp.product_tmpl_id
            JOIN product_category ic ON ic.id = pt.categ_id
            WHERE pol.order_id IN %s
              AND LOWER(ic.name) NOT IN ('all', 'todos', 'all / saleable')
              AND pol.product_id NOT IN {self._cca_payment_products_sql()} AND pp.id NOT IN {non_merch}
        """
        cat_params = [order_ids_tuple]
        cat_query += "".join(f" AND {c}" for c in line_clauses)
        cat_params.extend(line_params)
            
        cat_query += """
            GROUP BY ic.name
            ORDER BY subtotal DESC
            LIMIT 10
        """
        cr.execute(cat_query, cat_params)
        cat_rows = cr.fetchall()
        top_categories = {
            "labels": [r[0] for r in cat_rows],
            "values": [round(float(r[1]), 2) for r in cat_rows]
        }

        # 8. Ventas por Día de la Semana
        order_days = ['Lunes', 'Martes', 'Miércoles', 'Jueves', 'Viernes', 'Sábado', 'Domingo']
        dow_query = f"""
            SELECT
                EXTRACT(dow FROM (po.date_order AT TIME ZONE 'UTC' AT TIME ZONE %s))::integer AS dow,
                SUM({revenue}) AS subtotal
            FROM pos_order_line pol
            JOIN pos_order po ON po.id = pol.order_id
            JOIN product_product pp ON pp.id = pol.product_id
            JOIN product_template pt ON pt.id = pp.product_tmpl_id
            LEFT JOIN product_category ic ON ic.id = pt.categ_id
            WHERE pol.order_id IN %s AND pol.product_id NOT IN {self._cca_payment_products_sql()}
        """
        dow_params = [tz, order_ids_tuple]
        dow_query += "".join(f" AND {c}" for c in line_clauses)
        dow_params.extend(line_params)
            
        dow_query += " GROUP BY dow"
        cr.execute(dow_query, dow_params)
        dow_data = {r[0]: float(r[1]) for r in cr.fetchall()}

        # Promedio por día calendario: un mes con 5 viernes y 4 sábados no debe
        # inflar el viernes. Un día sin ventas (local cerrado) cuenta como 0.
        if start_date and end_date:
            first_day = datetime.datetime.strptime(start_date, '%Y-%m-%d').date()
            last_day = datetime.datetime.strptime(end_date, '%Y-%m-%d').date()
        else:
            cr.execute("""
                SELECT MIN((date_order AT TIME ZONE 'UTC' AT TIME ZONE %s)::date),
                       MAX((date_order AT TIME ZONE 'UTC' AT TIME ZONE %s)::date)
                FROM pos_order WHERE id IN %s
            """, (tz, tz, order_ids_tuple))
            first_day, last_day = cr.fetchone()
            if start_date:
                first_day = datetime.datetime.strptime(start_date, '%Y-%m-%d').date()
            if end_date:
                last_day = datetime.datetime.strptime(end_date, '%Y-%m-%d').date()
        # Los días futuros del rango todavía no existen: no deben bajar el promedio
        last_day = min(last_day, datetime.datetime.now(pytz.timezone(tz)).date())
        weekday_counts = {k: 0 for k in range(7)}
        day = first_day
        while day <= last_day:
            weekday_counts[day.isoweekday() % 7] += 1  # mismo índice que EXTRACT(dow): domingo = 0
            day += datetime.timedelta(days=1)

        sales_by_weekday = {
            "labels": order_days,
            "values": [
                round(dow_data.get(k, 0.0) / weekday_counts[k], 2) if weekday_counts[k] else 0.0
                for k in [1, 2, 3, 4, 5, 6, 0]
            ]
        }

        # 9. Distribución Horaria
        hour_query = f"""
            SELECT
                EXTRACT(hour FROM (po.date_order AT TIME ZONE 'UTC' AT TIME ZONE %s))::integer AS hora,
                SUM({revenue}) AS subtotal,
                COUNT(DISTINCT pol.order_id) FILTER (WHERE po.amount_total >= 0) AS ordenes
            FROM pos_order_line pol
            JOIN pos_order po ON po.id = pol.order_id
            JOIN product_product pp ON pp.id = pol.product_id
            JOIN product_template pt ON pt.id = pp.product_tmpl_id
            LEFT JOIN product_category ic ON ic.id = pt.categ_id
            WHERE pol.order_id IN %s AND pol.product_id NOT IN {self._cca_payment_products_sql()}
        """
        hour_params = [tz, order_ids_tuple]
        hour_query += "".join(f" AND {c}" for c in line_clauses)
        hour_params.extend(line_params)
            
        hour_query += """
            GROUP BY hora
            ORDER BY hora
        """
        cr.execute(hour_query, hour_params)
        hour_rows = cr.fetchall()
        hour_data = {r[0]: float(r[1]) for r in hour_rows}
        hour_orders = {r[0]: int(r[2] or 0) for r in hour_rows}
        sales_by_hour = {
            "labels": [f"{h}:00" for h in range(24)],
            "values": [round(hour_data.get(h, 0.0), 2) for h in range(24)],
            "orders": [hour_orders.get(h, 0) for h in range(24)]
        }

        # --- Rentabilidad y comparación ---
        # Ventas, descuentos y unidades en el modo de IVA pedido; margen en el de Ajustes
        sales_perf = self._get_period_metrics(start_date, end_date, pos, cashier, company, category, barcode, iva_mode)
        current_perf = sales_perf if margin_mode == iva_mode else self._get_period_metrics(
            start_date, end_date, pos, cashier, company, category, barcode, margin_mode)
        gross = margin_mode == 'gross'
        summary = self._margin_summary(current_perf)
        total_cost = summary["total_cost"]
        gross_profit = summary["gross_profit"]
        margin_percent = summary["margin_percent"]
        cost_coverage_percent = summary["cost_coverage_percent"]

        discount_total = sales_perf["line_discount"] - sales_perf["global_discount"]
        gross_sales = sales_perf["total_revenue"] + discount_total
        kpis["discount_total"] = round(discount_total, 2)
        kpis["discount_global"] = round(-sales_perf["global_discount"], 2)
        kpis["discount_line"] = round(sales_perf["line_discount"], 2)
        kpis["discount_percent"] = round(discount_total / gross_sales * 100.0, 2) if gross_sales > 0 else 0.0
        surcharge_total = sales_perf["surcharge_total"]
        kpis["surcharge_total"] = round(surcharge_total, 2)
        kpis["surcharge_percent"] = round(surcharge_total / sales_perf["total_revenue"] * 100.0, 2) if sales_perf["total_revenue"] > 0 else 0.0
        kpis["total_qty"] = round(sales_perf["total_qty"], 2)
        units_per_ticket = round(sales_perf["total_qty"] / sales_perf["total_orders"], 2) if sales_perf["total_orders"] > 0 else 0.0

        # Período de comparación (el del dashboard o el anterior de igual largo) y mismo período del año pasado.
        # Sin datos en el período de referencia el crecimiento es None ("sin datos"), nunca un +100% inventado.
        comparison = None
        mom_growth_revenue = None
        yoy_growth_revenue = None
        rng = self._comparison_range(start_date, end_date, compare_start, compare_end)
        if rng:
            start_dt, end_dt, prev_start, prev_end = rng
            fmt = lambda d: d.strftime('%Y-%m-%d')
            prev_sales = self._get_period_metrics(fmt(prev_start), fmt(prev_end), pos, cashier, company, category, barcode, iva_mode)
            prev_margin = prev_sales if margin_mode == iva_mode else self._get_period_metrics(
                fmt(prev_start), fmt(prev_end), pos, cashier, company, category, barcode, margin_mode)
            prev_summary = self._margin_summary(prev_margin)
            comparison = {
                "start": fmt(prev_start),
                "end": fmt(prev_end),
                "total_revenue": round(prev_sales["total_revenue"], 2),
                "total_orders": prev_sales["total_orders"],
                "ticket_average": round(prev_sales["sales_revenue"] / prev_sales["total_orders"], 2) if prev_sales["total_orders"] else 0.0,
                "total_qty": round(prev_sales["total_qty"], 2),
                "margin_percent": prev_summary["margin_percent"] if prev_summary["has_cost"] else None,
                "cost_coverage_percent": prev_summary["cost_coverage_percent"],
            }
            if prev_sales["total_revenue"] > 0:
                mom_growth_revenue = round((sales_perf["total_revenue"] / prev_sales["total_revenue"] - 1) * 100.0, 2)
            try:
                yoy_start, yoy_end = start_dt.replace(year=start_dt.year - 1), end_dt.replace(year=end_dt.year - 1)
            except ValueError:
                yoy_start, yoy_end = start_dt - datetime.timedelta(days=365), end_dt - datetime.timedelta(days=365)
            yoy_perf = self._get_period_metrics(fmt(yoy_start), fmt(yoy_end), pos, cashier, company, category, barcode, iva_mode)
            if yoy_perf["total_revenue"] > 0:
                yoy_growth_revenue = round((sales_perf["total_revenue"] / yoy_perf["total_revenue"] - 1) * 100.0, 2)

        # Desglose por sucursal para la tabla Sucursales y los avisos
        breakdown = self._get_company_breakdown(start_date, end_date, pos, cashier, company, category, barcode, margin_mode)
        for row in company_trend["rows"]:
            row.update(breakdown.get(row["key"], {}))

        # 10. Margen de ganancia por producto (net_revenue = venta del lado del IVA elegido)
        margin_revenue_sql = self._revenue_sql(margin_mode)
        tax_join = self._tax_join_sql('pt.id', 'po.company_id') if gross else ""
        margin_cost_sql = "COALESCE((pp.standard_price->>(po.company_id::text))::numeric, 0.0)"
        if gross:
            margin_cost_sql += f" * (1 + {self.PURCHASE_RATE})"
        prod_margin_query = f"""
            SELECT
                COALESCE(pt.name->>%s, pt.name->>'en_US') AS producto,
                SUM(pol.qty) AS total_qty,
                SUM({margin_revenue_sql}) AS net_revenue,
                SUM(pol.qty * {margin_cost_sql}) AS total_cost,
                SUM({margin_revenue_sql}) - SUM(pol.qty * {margin_cost_sql}) AS gross_profit
            FROM pos_order_line pol
            JOIN pos_order po ON po.id = pol.order_id
            JOIN pos_config pc ON pc.id = po.config_id
            JOIN product_product pp ON pp.id = pol.product_id
            JOIN product_template pt ON pt.id = pp.product_tmpl_id
            {tax_join}
            LEFT JOIN product_category ic ON ic.id = pt.categ_id
            LEFT JOIN res_users ru ON ru.id = po.user_id
            {self._employee_join('ru', 'po.company_id', 'emp')}
            LEFT JOIN res_company rc ON rc.id = po.company_id
            WHERE {where_clause} AND pol.product_id NOT IN {self._cca_payment_products_sql()} AND pp.id NOT IN {non_merch}
              AND COALESCE((pp.standard_price->>(po.company_id::text))::numeric, 0.0) > 0
        """
        prod_margin_params = [lang] + list(params)
        prod_margin_query += "".join(f" AND {c}" for c in line_clauses)
        prod_margin_params.extend(line_params)
            
        prod_margin_query += """
            GROUP BY producto
            ORDER BY net_revenue DESC
            LIMIT 100
        """
        cr.execute(prod_margin_query, prod_margin_params)
        product_margins = cr.dictfetchall()
        for p in product_margins:
            p['total_qty'] = round(float(p['total_qty'] or 0.0), 2)
            p['net_revenue'] = round(float(p['net_revenue'] or 0.0), 2)
            p['total_cost'] = round(float(p['total_cost'] or 0.0), 2)
            p['gross_profit'] = round(float(p['gross_profit'] or 0.0), 2)
            p['margin_percent'] = round((p['gross_profit'] / p['net_revenue'] * 100.0), 2) if p['net_revenue'] > 0 else 0.0
            p['unit_cost'] = round(p['total_cost'] / p['total_qty'], 2) if p['total_qty'] else 0.0
            p['unit_price'] = round(p['net_revenue'] / p['total_qty'], 2) if p['total_qty'] else 0.0
        # Descartar productos con costo no cargado o erróneo (margen >= 95% se considera dato basura)
        product_margins = [p for p in product_margins if p['margin_percent'] < 95.0]

        # 11. Margen de ganancia por categoría
        cat_margin_query = f"""
            SELECT
                ic.name AS categoria,
                SUM(pol.qty) AS total_qty,
                SUM({margin_revenue_sql}) AS net_revenue,
                SUM(pol.qty * {margin_cost_sql}) AS total_cost,
                SUM({margin_revenue_sql}) - SUM(pol.qty * {margin_cost_sql}) AS gross_profit
            FROM pos_order_line pol
            JOIN pos_order po ON po.id = pol.order_id
            JOIN pos_config pc ON pc.id = po.config_id
            JOIN product_product pp ON pp.id = pol.product_id
            JOIN product_template pt ON pt.id = pp.product_tmpl_id
            {tax_join}
            JOIN product_category ic ON ic.id = pt.categ_id
            LEFT JOIN res_users ru ON ru.id = po.user_id
            {self._employee_join('ru', 'po.company_id', 'emp')}
            LEFT JOIN res_company rc ON rc.id = po.company_id
            WHERE {where_clause} AND pol.product_id NOT IN {self._cca_payment_products_sql()} AND pp.id NOT IN {non_merch}
              AND LOWER(ic.name) NOT IN ('all', 'todos', 'all / saleable')
              AND COALESCE((pp.standard_price->>(po.company_id::text))::numeric, 0.0) > 0
        """
        cat_margin_params = list(params)
        cat_margin_query += "".join(f" AND {c}" for c in line_clauses)
        cat_margin_params.extend(line_params)
            
        cat_margin_query += """
            GROUP BY ic.name
            ORDER BY net_revenue DESC
        """
        cr.execute(cat_margin_query, cat_margin_params)
        category_margins = cr.dictfetchall()
        for c in category_margins:
            c['total_qty'] = round(float(c['total_qty'] or 0.0), 2)
            c['net_revenue'] = round(float(c['net_revenue'] or 0.0), 2)
            c['total_cost'] = round(float(c['total_cost'] or 0.0), 2)
            c['gross_profit'] = round(float(c['gross_profit'] or 0.0), 2)
            c['margin_percent'] = round((c['gross_profit'] / c['net_revenue'] * 100.0), 2) if c['net_revenue'] > 0 else 0.0
            c['unit_cost'] = round(c['total_cost'] / c['total_qty'], 2) if c['total_qty'] else 0.0
        category_margins = [c for c in category_margins if c['margin_percent'] < 95.0]

        # 11b. Cobertura de costo: cuántos productos vendidos y qué parte de la venta tienen costo
        # cargado, total y por categoría. El margen sólo habla de esa parte; esto dice cuánto vale.
        # El costo es por compañía: un producto cuenta "con costo" si alguna de sus líneas lo tuvo.
        coverage_query = f"""
            SELECT
                COALESCE(ic.name, 'Sin categoría') AS categoria,
                COUNT(DISTINCT pp.id) AS productos,
                COUNT(DISTINCT pp.id) FILTER (WHERE COALESCE((pp.standard_price->>(po.company_id::text))::numeric, 0.0) > 0) AS productos_con_costo,
                SUM({margin_revenue_sql}) AS venta,
                SUM({margin_revenue_sql}) FILTER (WHERE COALESCE((pp.standard_price->>(po.company_id::text))::numeric, 0.0) > 0) AS venta_con_costo
            FROM pos_order_line pol
            JOIN pos_order po ON po.id = pol.order_id
            JOIN pos_config pc ON pc.id = po.config_id
            JOIN product_product pp ON pp.id = pol.product_id
            JOIN product_template pt ON pt.id = pp.product_tmpl_id
            LEFT JOIN product_category ic ON ic.id = pt.categ_id
            LEFT JOIN res_users ru ON ru.id = po.user_id
            {self._employee_join('ru', 'po.company_id', 'emp')}
            LEFT JOIN res_company rc ON rc.id = po.company_id
            WHERE {where_clause} AND pol.product_id NOT IN {self._cca_payment_products_sql()} AND pp.id NOT IN {non_merch}
        """
        coverage_params = list(params)
        coverage_query += "".join(f" AND {c}" for c in line_clauses)
        coverage_params.extend(line_params)
        coverage_query += " GROUP BY 1 ORDER BY venta DESC NULLS LAST"
        cr.execute(coverage_query, coverage_params)
        category_coverage = []
        for row in cr.dictfetchall():
            productos = int(row['productos'] or 0)
            con_costo = int(row['productos_con_costo'] or 0)
            venta = float(row['venta'] or 0.0)
            venta_con_costo = float(row['venta_con_costo'] or 0.0)
            category_coverage.append({
                "categoria": row['categoria'],
                "productos": productos,
                "productos_con_costo": con_costo,
                "productos_percent": round(con_costo / productos * 100.0, 1) if productos else 0.0,
                "venta": round(venta, 2),
                "venta_percent": round(venta_con_costo / venta * 100.0, 1) if venta > 0 else 0.0,
            })
        total_products = sum(c['productos'] for c in category_coverage)
        total_products_with_cost = sum(c['productos_con_costo'] for c in category_coverage)
        products_with_cost_percent = round(total_products_with_cost / total_products * 100.0, 1) if total_products else 0.0

        # 12. Productos con mayor rentabilidad absoluta y fugas de rentabilidad (solo margen negativo)
        top_profitable = sorted([p for p in product_margins if p['gross_profit'] > 0], key=lambda x: x['gross_profit'], reverse=True)[:5]
        bottom_profitable = sorted(
            [p for p in product_margins if p['net_revenue'] > 0 and p['margin_percent'] < 0],
            key=lambda x: x['margin_percent']
        )[:5]

        return {
            "kpis": kpis,
            "charts": {
                "sales_trend": sales_trend,
                "pos_trend": pos_trend,
                "sales_by_pos": sales_by_pos,
                "payment_methods": payment_methods,
                "company_trend": company_trend,
                "category_trend": category_trend,
                "top_products": top_products,
                "top_categories": top_categories,
                "sales_by_weekday": sales_by_weekday,
                "sales_by_hour": sales_by_hour
            },
            "comparison": comparison,
            "profitability": {
                "iva_mode": margin_mode,
                "costed_revenue": summary["costed_revenue"],
                "category_coverage": category_coverage,
                "product_margins": product_margins,
                "category_margins": category_margins,
                "mom_growth_revenue": mom_growth_revenue,
                "yoy_growth_revenue": yoy_growth_revenue,
                "unidades_por_ticket": units_per_ticket,
                "total_cost": total_cost,
                "gross_profit": gross_profit,
                "margin_percent": margin_percent,
                "cost_coverage_percent": cost_coverage_percent,
                "products_sold": total_products,
                "products_with_cost": total_products_with_cost,
                "products_with_cost_percent": products_with_cost_percent,
                "top_profitable": top_profitable,
                "bottom_profitable": bottom_profitable
            }
        }

    @http.route('/pos_management_metrics/sessions', type='json', auth='user')
    def get_sessions(self, start_date=None, end_date=None, pos='all', cashier='all', company='all', **kwargs):
        self._check_access()
        cr = request.env.cr
        tz = self._get_timezone()
        allowed_companies = tuple(request.env.companies.ids)

        session_filters = ""
        extra_params = []
        if start_date:
            session_filters += " AND ps.start_at >= (%s::timestamp AT TIME ZONE %s AT TIME ZONE 'UTC')"
            extra_params.extend([f"{start_date} 00:00:00", tz])
        if end_date:
            session_filters += " AND ps.start_at <= (%s::timestamp AT TIME ZONE %s AT TIME ZONE 'UTC')"
            extra_params.extend([f"{end_date} 23:59:59", tz])
        pos_configs = self._normalize_multi(pos)
        if pos_configs:
            session_filters += " AND pc.name IN %s"
            extra_params.append(pos_configs)
        companies = self._normalize_multi(company)
        if companies:
            session_filters += " AND rc.name IN %s"
            extra_params.append(companies)
        if cashier and cashier != 'all':
            session_filters += " AND COALESCE(emp_open.name, ru_o.login) = %s"
            extra_params.append(cashier)

        cca_sql = self._cca_payment_products_sql()
        query = f"""
            SELECT
                ps.id                               AS sesion_id,
                ps.name                             AS sesion,
                pc.name                             AS punto_venta,
                (ps.start_at AT TIME ZONE 'UTC' AT TIME ZONE %s) AS apertura,
                (ps.stop_at  AT TIME ZONE 'UTC' AT TIME ZONE %s) AS cierre,
                EXTRACT(epoch FROM (ps.stop_at - ps.start_at))/3600 AS horas_abierta,
                COALESCE(emp_open.name, ru_o.login)  AS abierta_por,
                ps.cash_register_balance_start      AS efectivo_apertura,
                ps.cash_real_transaction            AS efectivo_retiros,
                (ps.cash_register_balance_start
                 + COALESCE(cash.cobrado_efectivo, 0)
                 + ps.cash_real_transaction)        AS efectivo_esperado,
                ps.cash_register_balance_end_real   AS efectivo_contado,
                (ps.cash_register_balance_end_real
                 - ps.cash_register_balance_start
                 - COALESCE(cash.cobrado_efectivo, 0)
                 - ps.cash_real_transaction)        AS diferencia_caja,
                COUNT(DISTINCT po.id) FILTER (WHERE EXISTS (
                    SELECT 1 FROM pos_order_line pol3
                    WHERE pol3.order_id = po.id AND pol3.product_id NOT IN {cca_sql}
                ))                                  AS cant_ordenes,
                COALESCE(cash.cobrado_efectivo, 0)  AS total_efectivo_cobrado,
                COALESCE(SUM(po.amount_total), 0) - COALESCE(SUM((
                    SELECT SUM(pol4.price_subtotal_incl) FROM pos_order_line pol4
                    WHERE pol4.order_id = po.id AND pol4.product_id IN {cca_sql}
                )), 0)                              AS total_vendido,
                ps.state                            AS estado_sesion,
                rc.name                             AS empresa
            FROM pos_session              ps
            JOIN pos_config               pc       ON pc.id = ps.config_id
            LEFT JOIN res_users           ru_o     ON ru_o.id = ps.user_id
            {self._employee_join('ru_o', 'pc.company_id', 'emp_open')}
            LEFT JOIN pos_order           po       ON po.session_id = ps.id
                                                     AND po.state IN ('paid', 'done', 'invoiced')
            LEFT JOIN res_company         rc       ON rc.id = pc.company_id
            LEFT JOIN (
                SELECT
                    po.session_id,
                    SUM(pay.amount) AS cobrado_efectivo
                FROM pos_payment pay
                JOIN pos_payment_method pm ON pm.id = pay.payment_method_id
                JOIN pos_order po          ON po.id = pay.pos_order_id
                WHERE pm.is_cash_count = TRUE
                GROUP BY po.session_id
            ) cash ON cash.session_id = ps.id
            WHERE pc.company_id IN %s{session_filters}
            GROUP BY
                ps.id, ps.name, pc.name,
                ps.start_at, ps.stop_at,
                ru_o.login, emp_open.name,
                ps.cash_register_balance_start,
                ps.cash_register_balance_end_real,
                ps.cash_real_transaction,
                cash.cobrado_efectivo,
                ps.state, rc.name
            ORDER BY ps.start_at DESC;
        """
        cr.execute(query, [tz, tz, allowed_companies] + extra_params)
        sessions = cr.dictfetchall()

        # Limpiar registros para serialización JSON segura (evitar NaT/NaN)
        for s in sessions:
            if s['apertura']:
                s['apertura'] = s['apertura'].strftime('%Y-%m-%d %H:%M:%S')
            if s['cierre']:
                s['cierre'] = s['cierre'].strftime('%Y-%m-%d %H:%M:%S')
            s['efectivo_apertura'] = float(s['efectivo_apertura'] or 0.0)
            s['efectivo_retiros'] = float(s['efectivo_retiros'] or 0.0)
            s['efectivo_esperado'] = float(s['efectivo_esperado'] or 0.0)
            s['efectivo_contado'] = float(s['efectivo_contado'] or 0.0)
            s['diferencia_caja'] = float(s['diferencia_caja'] or 0.0)
            s['total_efectivo_cobrado'] = float(s['total_efectivo_cobrado'] or 0.0)
            s['total_vendido'] = float(s['total_vendido'] or 0.0)
            s['horas_abierta'] = float(s['horas_abierta'] or 0.0) if s['horas_abierta'] else 0.0

        return {"sessions": sessions}

    @http.route('/pos_management_metrics/top_articles', type='json', auth='user')
    def get_top_articles(self, start_date=None, end_date=None, pos='all', cashier='all', company='all', category='all', barcode='all', limit=50, iva_mode='gross', **kwargs):
        """Top de artículos por facturación y por unidades vendidas, respetando los filtros del dashboard."""
        self._check_access()
        cr = request.env.cr
        lang = self._get_lang()

        where_clause, params = self._build_where_clause(start_date, end_date, pos, cashier, company, category, barcode)
        non_merch = self._non_merchandise_sql()
        # Margen del artículo en el modo de Ajustes, sólo con costo cargado (igual que la pestaña Márgenes)
        margin_mode = self._margin_mode()
        unit_cost = "COALESCE((pp.standard_price->>(po.company_id::text))::numeric, 0.0)"
        margin_revenue = self._revenue_sql(margin_mode)
        cost_factor = f" * (1 + {self.PURCHASE_RATE})" if margin_mode == 'gross' else ""
        tax_join = self._tax_join_sql('pt.id', 'po.company_id') if margin_mode == 'gross' else ""

        query = f"""
            SELECT
                COALESCE(pt.name->>%s, pt.name->>'en_US') AS producto,
                COALESCE(ic.name, 'Sin categoría')        AS categoria,
                SUM({self._revenue_sql(iva_mode)}) AS facturacion,
                SUM(pol.qty)                              AS unidades,
                SUM({margin_revenue}) FILTER (WHERE {unit_cost} > 0) AS venta_con_costo,
                SUM(pol.qty * {unit_cost}{cost_factor}) FILTER (WHERE {unit_cost} > 0) AS costo
            FROM pos_order_line pol
            JOIN pos_order po ON po.id = pol.order_id
            JOIN pos_config pc ON pc.id = po.config_id
            JOIN product_product pp ON pp.id = pol.product_id
            JOIN product_template pt ON pt.id = pp.product_tmpl_id
            {tax_join}
            LEFT JOIN product_category ic ON ic.id = pt.categ_id
            LEFT JOIN res_users ru ON ru.id = po.user_id
            {self._employee_join('ru', 'po.company_id', 'emp')}
            LEFT JOIN res_company rc ON rc.id = po.company_id
            WHERE {where_clause} AND pol.product_id NOT IN {self._cca_payment_products_sql()} AND pp.id NOT IN {non_merch}
        """
        params_list = [lang] + list(params)

        line_clauses, line_params = self._build_line_filters(category, barcode)
        query += "".join(f" AND {c}" for c in line_clauses)
        params_list.extend(line_params)

        query += " GROUP BY 1, 2"

        cr.execute(query, params_list)
        rows = [
            {
                "producto": r["producto"],
                "categoria": r["categoria"],
                "facturacion": float(r["facturacion"] or 0.0),
                "unidades": float(r["unidades"] or 0.0),
                "precio_unitario": round(float(r["facturacion"] or 0.0) / float(r["unidades"]), 2) if r["unidades"] else 0.0,
                "margen": round((1 - float(r["costo"]) / float(r["venta_con_costo"])) * 100.0, 1) if r["venta_con_costo"] else None,
            }
            for r in cr.dictfetchall()
        ]

        limit = int(limit or 50)
        by_revenue = sorted(rows, key=lambda r: r["facturacion"], reverse=True)[:limit]
        by_units = sorted(rows, key=lambda r: r["unidades"], reverse=True)[:limit]

        return {"by_revenue": by_revenue, "by_units": by_units}

    @http.route('/pos_management_metrics/export_top_articles', type='http', auth='user')
    def export_top_articles_xlsx(self, start_date=None, end_date=None, pos='all', cashier='all', company='all', category='all', barcode='all', limit=50, iva_mode='gross', **kwargs):
        """Exporta a Excel el top de artículos en dos hojas: por total vendido y por unidades."""
        try:
            self._check_access()

            # Sanitizar filtros en caso de peticiones http GET planas
            start_date = start_date if start_date and start_date not in ('null', '') else None
            end_date = end_date if end_date and end_date not in ('null', '') else None
            pos = pos or 'all'
            cashier = cashier or 'all'
            company = company or 'all'
            category = category or 'all'
            barcode = barcode or 'all'
            try:
                limit = int(limit or 50)
            except (TypeError, ValueError):
                limit = 50

            data = self.get_top_articles(
                start_date=start_date, end_date=end_date, pos=pos, cashier=cashier,
                company=company, category=category, barcode=barcode, limit=limit, iva_mode=iva_mode
            )

            output = io.BytesIO()
            workbook = xlsxwriter.Workbook(output, {'in_memory': True})
            fmt_title = workbook.add_format({'bold': True, 'font_size': 12})
            fmt_header = workbook.add_format({
                'bold': True, 'bg_color': '#1e293b', 'font_color': '#ffffff',
                'border': 1, 'align': 'center', 'valign': 'vcenter'
            })
            fmt_text = workbook.add_format({'border': 1})
            fmt_money = workbook.add_format({'border': 1, 'num_format': '#,##0.00'})
            fmt_qty = workbook.add_format({'border': 1, 'num_format': '#,##0'})

            iva_txt = "sin IVA" if self._iva_mode(iva_mode) == 'net' else "con IVA"
            periodo = f"Período: {start_date or 'inicio'} a {end_date or 'hoy'} · Importes {iva_txt}"
            sheets = [
                (f"Top {limit} por Total Facturado", data.get("by_revenue") or []),
                (f"Top {limit} por Unidades", data.get("by_units") or []),
            ]

            for sheet_name, rows in sheets:
                sheet = workbook.add_worksheet(sheet_name[:31])
                sheet.set_column(0, 0, 6)
                sheet.set_column(1, 1, 50)
                sheet.set_column(2, 2, 30)
                sheet.set_column(3, 5, 18)

                sheet.write(0, 0, sheet_name, fmt_title)
                sheet.write(1, 0, periodo)
                for col, header in enumerate(['#', 'Artículo', 'Categoría', 'Total Facturado', 'Unidades', 'Precio Unitario']):
                    sheet.write(3, col, header, fmt_header)

                for idx, row in enumerate(rows):
                    line = 4 + idx
                    sheet.write_number(line, 0, idx + 1, fmt_text)
                    sheet.write_string(line, 1, row.get('producto') or '', fmt_text)
                    sheet.write_string(line, 2, row.get('categoria') or '', fmt_text)
                    sheet.write_number(line, 3, float(row.get('facturacion') or 0.0), fmt_money)
                    sheet.write_number(line, 4, round(float(row.get('unidades') or 0.0)), fmt_qty)
                    sheet.write_number(line, 5, float(row.get('precio_unitario') or 0.0), fmt_money)

                sheet.freeze_panes(4, 0)

            workbook.close()
            xlsx_data = output.getvalue()
            output.close()

            filename = f"top_articulos_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
            return request.make_response(
                xlsx_data,
                headers=[
                    ('Content-Type', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'),
                    ('Content-Disposition', f'attachment; filename="{filename}"'),
                    ('Content-Length', str(len(xlsx_data))),
                ]
            )
        except Exception as e:
            _logger.exception("Error exportando top de artículos POS")
            return request.make_response(str(e), status=500)
