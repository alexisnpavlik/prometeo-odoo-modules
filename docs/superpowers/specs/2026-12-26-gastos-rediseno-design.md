# App Gastos: pantalla propia para cargar

## Por qué
La pantalla de Gastos se heredó de Rentabilidad: es un tablero para mirar, y Gastos es una app para cargar. Alexis la quiere más intuitiva y fácil de usar.

## Objetivos
- Cargar un gasto sin pensar: monto, categoría, guardar.
- Ver de entrada qué falta revisar.
- Corregir tocando el gasto, sin acciones escondidas.
- Que funcione igual de bien en el celular.

## Fuera de alcance
- La app Rentabilidad se ve y funciona igual que hoy.
- No cambian modelos, permisos, reglas de acceso, cron ni datos cargados.
- No se agregan adjuntos, presupuestos ni exportación.

## Caminos considerados
- **A. Pantalla propia de una columna (elegida por Alexis).** Es la más simple de usar; cuesta más código propio.
- **B. Lista y formulario estándar de Odoo.** Poco código y buscador incluido, pero genérica, sin zona de revisión y con los sueldos reservados por resolver aparte.
- **Reordenar la actual.** Descartada: seguiría siendo un tablero.

## Diseño
1. **Arriba:** mes con flechas que cargan al tocarlas (sin "Aplicar"), "+ Agregar gasto" y el total. No se avanza más allá del mes actual. Con más de una empresa, un selector de empresa: todas o una.
2. **Para revisar:** los gastos `to_confirm` que el usuario puede ver, con "Está bien" (`action_confirm`) y "Cambiar monto" (guarda el monto y confirma). Con más de uno, también "Están todos bien". Sin pendientes, el bloque no aparece.
3. **Gastos del mes:** buscador, categorías como botones con su monto (filtran y muestran en qué se gasta) y lista agrupada por día. Los pendientes también figuran, con "sin revisar". Los reservados dicen "Reservado" y no se abren.
4. **Se repiten:** los gastos fijos con su día y si están en pausa.
5. **Ventana de carga y corrección:** monto primero, categorías como botones, detalle opcional (vacío = nombre de la categoría), fecha de hoy y "Se repite todos los meses". Al corregir suma Historial y Anular; en los fijos, Pausar y Eliminar. Anular y Eliminar piden confirmación. Se mantiene el aviso de categoría reservada antes de guardar.
6. **Aspecto:** colores y tipografía de Odoo (Community no trae modo oscuro, así que se ve siempre clara); sin barra lateral, tarjetas ni tema propio.

Avisos: cada guardado confirma con un texto breve abajo, que no tapa los botones como las notificaciones de Odoo. Si falla, se muestra el error y la ventana queda abierta con lo escrito.

## Detalles técnicos
- `ExpensesScreen` deja de extender `BblScreen` y pasa a `static/src/expenses_screen/` con sus propios estilos. Mantiene la ruta `/business_balance/expenses` y el tag de la acción.
- En `screen_parts.xml`, las tablas quedan solo de lectura: se quita lo que dependía de `canEdit`.
- Se conservan el contexto con todas las empresas del usuario al escribir y el descarte de respuestas viejas al cambiar rápido de mes.
- `today` y `currentPeriod` se comparten desde un solo lugar para seguir usando la hora del servidor.
- Sube la versión del módulo.

## Verificación
Tests existentes del módulo en verde y recorrido en el navegador, en computadora y celular, con un usuario que solo carga y otro que ve la rentabilidad. Rentabilidad se compara antes y después.
