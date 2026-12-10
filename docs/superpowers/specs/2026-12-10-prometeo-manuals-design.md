# prometeo_manuals — diseño

## Intención
Que el usuario del ERP abra los manuales de manuales.prometeo.com.ar desde Odoo,
sin conocer la URL, y que los manuales nuevos aparezcan solos a medida que se
publican en el sitio.

## Objetivos
- App "Manuales" en el menú principal, con ícono propio.
- Muestra el sitio embebido (iframe) a pantalla completa bajo la barra de Odoo.
- Clic en un manual abre el PDF en otra pestaña (el sitio ya usa `target="_blank"`).
- Botón "Abrir en pestaña nueva" para el sitio completo.

## No objetivos
- Ayuda contextual por pantalla (botón "?" en cada app).
- Cambios en el sitio `prometeo-manuales`.
- Lista de manuales dentro de Odoo.

## Restricciones
- El sitio no manda `X-Frame-Options` ni CSP: se puede embeber.
- El iframe no puede bloquear popups (sin `sandbox`, o con `allow-popups`).
- Requiere internet en la PC.

## Enfoques
- **A. Sitio embebido (elegido):** se actualiza solo, 0 mantenimiento; se ve como el sitio.
- B. Registros nativos en Odoo: descartado, hay que cargar cada manual dos veces.
- C. App nativa que lee un `manuales.json` del sitio: se ve nativa, pero obliga a
  cambiar el sitio y cómo se cargan los manuales. Camino de evolución si A no alcanza.

## Decisiones
- Visible para `base.group_user`.
- URL en `ir.config_parameter` `prometeo_manuals.url`, default
  `https://manuales.prometeo.com.ar/` (decisión de Claude: un solo valor, no
  amerita pantalla en Ajustes).
- Implementación: client action OWL que lee la URL por RPC y renderiza el iframe.

## Prueba
Instalar en `pruebas`, reiniciar contenedor, abrir la app, clic en un manual →
el PDF abre en otra pestaña.
