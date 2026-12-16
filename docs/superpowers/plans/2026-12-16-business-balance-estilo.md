# Rentabilidad: estilo de dashboards — plan

**Spec:** docs/superpowers/specs/2026-12-16-business-balance-estilo-design.md
**Ejecución:** inline (Alexis: "tu mismo").

### Task 1: Empresa multi-selección en el controlador
- `_bbl_company_ids(env, company)` acepta lista, JSON de lista, id suelto o `"all"`/vacío. Vacío = todas las del usuario. Una ajena → AccessError. Malformado → AccessError (hoy da 500).
- Tests en `tests/test_controller.py`: `test_company_list`, `test_empty_list_is_all`, `test_company_list_with_foreign_rejected`, `test_malformed_company_rejected`.
- Run: `.superpowers/sdd/<plan>/run_tests.sh` → Expected: 0 failed.

### Task 2: Pantalla con el lenguaje de los dashboards
- `static/src/profit_screen/dashboard.css`: copia de `inventory_dashboard_metrics/static/src/css/dashboard.css` (origin/main) con `inv-` → `bbl-`.
- `profit_screen.scss`: solo los extras (edición en línea, navegación de mes, colores de ganancia, acciones de fila).
- `profit_screen.xml`/`.js`: barra lateral con borrador (`draft.period`, `draft.companies`, `draft.withVat`), Aplicar/Limpiar, MultiSelect de Empresa, tarjetas KPI, tablas.
- Verificar:
  - upgrade en prod local y en el navegador: carga, Aplicar, multiempresa, agregar, editar en línea, confirmar, sin errores en consola;
  - teléfono 390 px con el harness de verify.md.
