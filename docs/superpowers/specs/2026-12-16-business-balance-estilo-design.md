# Rentabilidad: lenguaje visual de los dashboards de métricas

**Por qué:** Alexis pidió mejorar el diseño de la pantalla de Rentabilidad usando el lenguaje visual de los dashboards que ya existen (Inventario, Métricas Gerenciales). Hoy es una columna angosta con filtros arriba; los demás son de ancho completo con barra lateral.

**Aprobado (16/12/2026, "ok dale"):** se cambia el aspecto. Los números y las acciones de la pantalla quedan como están.

## Qué cambia
- **Estructura:** barra lateral con filtros (marca "Rentabilidad / Profit Hub"), cabecera con tema, título, indicador "Sincronizado" y botón de recarga, panel principal de ancho completo. Mismo CSS que Inventario con prefijo `bbl-dashboard-wrap`.
- **Barra lateral (borrador + Aplicar/Limpiar):**
  - MES: botones "Este mes" / "Mes anterior" y la navegación ‹ mes ›.
  - IMPORTES: Sin IVA / Con IVA (solo si hay empresas RI).
  - EMPRESA: selección múltiple con búsqueda (vacío = todas). Solo si el usuario tiene más de una empresa.
- **Tarjetas KPI** (`kpi-card shadow-glow`):
  - GANANCIA: verde o rojo según el signo; detalle: variación contra el mes anterior.
  - VENTAS.
  - COMPRAS: solo si se restan; detalle: % de las ventas.
  - GASTOS: detalle: cantidad a confirmar.
- **Paneles `glass-panel`:**
  - Gráfico de 6 meses.
  - Gastos del mes: tabla `data-table` con fecha, concepto, categoría, empresa, monto, estado en pastilla y acciones; edición en línea igual que hoy.
  - Gastos fijos: tabla con concepto, día, monto, próximo, estado (Activo/Pausado) y acciones.
- **Teléfono:** la barra lateral se abre con el botón Filtros, como en los demás.

## Decisiones (de Claude, avisadas a Alexis)
- **Empresa multi-selección:** el cálculo ya acepta varias empresas. Con más de una elegida, el diálogo de alta pide la empresa, como hoy en "Todas".
- **Una sola pantalla** sin pestañas.
- **Se mantiene el gráfico** de 6 meses.
- **El diálogo de alta y edición no cambia:** usa el estilo de Odoo.
