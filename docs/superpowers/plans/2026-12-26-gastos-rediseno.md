# App Gastos: plan de construcción

**Spec:** `docs/superpowers/specs/2026-12-26-gastos-rediseno-design.md`
**Objetivo:** reemplazar la pantalla de Gastos heredada de Rentabilidad por una propia, sin tocar modelos ni permisos.

## Reglas
- Rentabilidad se ve igual antes y después.
- Escrituras siempre con `allowed_company_ids` = todas las empresas del usuario.
- Una fila `hidden` nunca se abre ni muestra monto.

## Tareas
- [x] **1. Pantalla nueva** en `static/src/expenses_screen/`: `expenses_screen.{js,xml,scss}` y `expense_dialog.{js,xml}`. Mismo tag y ruta. Reutiliza `utils.js` y `today`/`currentPeriod`/`shiftPeriod` de `screen_base.js`.
- [x] **2. Limpieza de Rentabilidad:** `screen_parts.xml`, `screen_base.js` y `profit_screen.scss` pierden todo lo que dependía de `canEdit`; se borran los archivos viejos de Gastos. Manifest 18.0.2.7.0.
- [x] **3. Verificación:** tests del módulo y recorrido en el navegador.

## Casos que hay que probar en el navegador
1. Guardar con error del servidor: la ventana queda abierta con lo escrito.
2. Cambiar rápido de mes: queda el último pedido.
3. Usuario que solo carga: sueldos como "Reservado", sin abrir, y aviso antes de guardar.
4. "Todas las empresas": pide la empresa al cargar.
5. Gasto con fecha de otro mes: avisa en qué mes quedó.
6. Categoría nueva con un nombre que ya existe: usa la existente.
