# Rentabilidad: gráficos que se entienden

**Por qué:** el gráfico de ganancia de 6 meses obligaba a leer el eje y no explicaba de dónde salía la ganancia. Alexis pidió algo accesible e intuitivo, orientado por lawsofux.com. Una primera versión quedó "simplificada en exceso"; la segunda, aprobada el 16/12/2026, es esta.

**Cada bloque tiene un título que da la respuesta** y el detalle debajo:

1. **Lo que entró y lo que salió, mes a mes:** 6 meses, ventas al lado de compras + gastos + IVA apilados; ganancia y % debajo. Tocar un mes cambia toda la pantalla.
2. **En qué se va cada $ 100 que vendés:** reparto del mes contra el anterior. Sin gastos cargados avisa que la ganancia real puede ser menor y ofrece cargarlos.
3. **Gastos del mes y gastos fijos:** sin cambios, debajo del primer gráfico; "+ Agregar gasto" también en la cabecera.
4. **Ganancia por sucursal:** solo si se mira más de una empresa.
5. **Cuánto facturaste:** solo si hay alguna empresa Responsable Inscripto.
6. **Los números en una tabla**, plegada.

**Reglas**
- HTML, no canvas: montos completos, teclado, lector de pantalla. Chart.js sale del módulo.
- Pérdida = rojo + signo menos + palabra, nunca solo color. Ventas, Compras, Gastos e IVA tienen el mismo color en tarjetas y gráficos (paleta validada para daltonismo en los dos temas).
- La ventana de 6 meses termina en el mes actual mientras el mes elegido entre en ella: así tocar un mes no hace desaparecer los siguientes.
- Un mes terminado se compara con el mes anterior **completo**; el mes en curso, con los mismos días del anterior.

**Descartado:** torta (no puede mostrar una pérdida) y cascada (hay que saber leerla).

## Permisos (aprobado 16/12/2026)

Dos niveles, se elige uno en el usuario: **Cargar gastos** (gastos y gastos fijos, sin ventas, compras ni ganancia) y **Ver rentabilidad** (todo). El servidor arma una respuesta distinta para cada uno: la pantalla no recibe lo que no puede mostrar.
