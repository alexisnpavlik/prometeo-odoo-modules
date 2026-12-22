# pos_promotion_groups — Grupos de promoción ("lleve N de este grupo por $X")

## Intención

Un cliente vende muchos artículos de bajo costo (lápiz, goma, sacapuntas…) y quiere
promos por grupo: **cualquier combinación de N artículos del grupo sale $X**
(ej. 4 × $4.000, otro grupo 8 × $8.000). Lo que importa es el total del grupo;
el precio de cada línea solo sirve para que las métricas por producto no se
distorsionen.

Se inspira en `pos_promotions` (combos fijos) pero es **un módulo completamente
independiente**: no depende de él, no reutiliza sus modelos y se instala solo.

## Objetivos

- Ficha **Grupo de promoción**: nombre, cantidad N, precio del grupo, sucursales,
  vigencia, activo, lista de productos (puede ser larga).
- **Carga masiva** de productos desde el grupo (botón "Agregar productos" que
  permite seleccionar muchos de una lista filtrable).
- **Carga desde la ficha del producto**: campo "Grupo de promoción".
- **En la caja**: cualquier combinación de N unidades del grupo se cobra $X; los
  múltiplos se aplican varias veces.
- **Aviso en la caja** cuando el grupo está activo y faltan unidades para
  completarlo (burbuja, al estilo de `pos_promotions`).
- Las líneas cobradas por el grupo muestran el nombre del grupo y el precio de
  lista tachado.

## No objetivos

- Modo "% de descuento" (solo precio fijo por grupo).
- Un producto en varios grupos a la vez.
- Reglas en listas de precios (las listas son el precio de cada sucursal; la
  promo es descuento en la línea, igual que `pos_promotions`).
- Ajustes propios (sucursales permitidas, etc.) en esta primera versión.

## Anti-objetivos (sería un fracaso aunque funcione)

- Que el total del grupo no dé exacto (ej. $3.999,84 en vez de $4.000).
- Que la caja pida motivo de descuento (`pos_deletion_reason_log`) en líneas que
  puso el grupo.
- Que instalar el módulo obligue a tener `pos_promotions`, o que con los dos
  instalados uno pise al otro.

## Enfoques considerados

| Enfoque | Trade-off | Decisión |
|---|---|---|
| A. Tipo nuevo dentro de la Promoción de `pos_promotions` | Reutiliza todo, pero ata los grupos a ese módulo | Descartado: Alexis quiere un módulo independiente |
| B. Ficha propia dentro de `pos_promotions` | Mismo acoplamiento que A | Descartado por lo mismo |
| **C. Módulo propio `pos_promotion_groups`** | Duplica patrones (sucursales, vigencia, burbuja), pero queda independiente | **Elegido por Alexis** |

## Lo que decidió Alexis

- Módulo independiente, inspirado en `pos_promotions`.
- Un grupo = productos + cantidad + precio; cualquier combinación vale.
- Se agregan productos en cantidad desde el grupo y también desde la ficha del
  producto.
- Igual que las promos comunes: se eligen **sucursales** donde vale y se **avisa
  en la caja** cuando está activa.
- El precio individual es secundario (solo para métricas).

## Decisiones de Claude (a confirmar al leer)

1. **Un producto pertenece a un solo grupo** → `product.template.promotion_group_id`
   (Many2one). Agregar desde el grupo un producto que ya está en otro lo **mueve**,
   y el formulario avisa cuáles se movieron.
2. **Reparto proporcional**: las unidades que entran al grupo llevan todas el mismo
   % de descuento = `1 − (veces × precio_grupo) / suma(precios de lista de esas unidades)`.
   Así el margen por producto queda coherente (el promedio ponía el lápiz por
   encima de su precio).
3. **Qué unidades entran** cuando sobran: las **más caras** (el cliente paga lo
   mínimo). Ej.: 5 artículos en un 4×$4.000 → entran los 4 más caros, el más
   barato a precio normal. Si hace falta, una línea se parte en dos (parte en
   promo, parte suelta), como hace `pos_promotions`.
4. **Múltiplos**: 8 unidades en un grupo de 4 = 2 veces el precio.
5. **Convivencia con `pos_promotions`** (sin depender de él): si una línea ya
   tiene un combo fijo (`promotion_pack_tmpl_id`, chequeado solo si el campo
   existe), el grupo no la toca. Gana el combo fijo por ser más específico.
6. **Sucursales**: modelo propio de sucursal, como `pos.promotion.branch`, y no
   un Many2many directo a `res.company`. Motivo: la regla de empresas de Odoo
   impide leer empresas que no están activas en el selector, y el formulario
   falla con "Error de acceso: Empresas" (mismo problema que ya resolvió
   `pos_promotions`).
7. **App propia** "Grupos de promoción" en el menú principal, con permisos
   Lectura / Administrador en la ficha del usuario. Nivel por defecto: Lectura
   (`base.default_user` + post-migrate, como las otras apps propias).
8. **Precisión**: si `decimal.precision` Discount es menor que 4, el hook de
   instalación la sube a 4 (con 2 decimales el total no da exacto).

## Restricciones y gotchas conocidos

- **`pos_deletion_reason_log`** pide motivo con descuento > 30 % y hoy solo
  reconoce `promotion_pack_tmpl_id` en `_isPromotionChange`
  (`pos_deletion_reason_log/static/src/js/pos_store.js:274`). Hay que extenderlo
  para reconocer también la marca de grupo (chequeo blando del campo, sin
  dependencia). Es un cambio en otro módulo, en el mismo PR.
- **Escritura en `product.template`**: el administrador de grupos puede no tener
  permiso de productos. Asignar `promotion_group_id` debe hacerse con sudo
  limitado a ese campo (mismo patrón que `PROMOTION_PRODUCT_FIELDS` en
  `pos_promotions`).
- **POS precarga ~3.000 productos**: los productos de grupos activos tienen que
  estar cargados en la caja (como `_add_missing_products` en `pos_promotions`).
- Las candidatas son las mismas que en `pos_promotions`: cantidad > 0, sin precio
  manual, sin devolución, sin combo nativo y sin descuento del cajero (salvo el
  descuento que puso el propio grupo).
- Las devoluciones se hacen con "Reembolsar", que copia `price_unit` y el
  descuento. Una línea negativa cargada a mano no recibe el precio del grupo.
- **Puestos (`user_job_roles`)**: los grupos de permisos nuevos tienen que quedar
  asignados a los puestos que correspondan.

## Datos

- `pos.promotion.group`: `name`, `quantity` (N ≥ 2), `price`, `active`,
  `use_dates`/`date_from`/`date_to`, `branch_ids`, `product_tmpl_ids`
  (One2many inverso de `product.template.promotion_group_id`), `product_count`.
- `pos.promotion.group.branch`: sucursal por empresa (copia del patrón).
- `product.template.promotion_group_id`.
- `pos.order.line.promotion_group_id` (guardado en el backend para métricas e
  informes).

## Lo que queda al builder

- El diseño exacto del formulario y del asistente "Agregar productos" (lista
  filtrable con selección múltiple).
- Cómo se recalcula en la caja (en qué eventos, sin entrar en bucles con
  `pos_promotions`).
- El texto y el diseño de la burbuja ("Te falta 1 para Librería 4 × $4.000").
- El ícono del módulo (plantilla Cyber-Glassmorphic).
- Tests: Python para la ficha, permisos y sucursales; tour del POS para el
  cálculo (imagen `odoo-test-chrome:18`).
