# pos_promotion_groups Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Módulo Odoo 18 independiente `pos_promotion_groups`: "lleve N artículos cualesquiera de este grupo por $X" en el POS.

**Architecture:** Backend: modelo `pos.promotion.group` con sus propias sucursales (`pos.promotion.group.branch`), un Many2one `promotion_group_id` en `product.template` y un asistente para cargar muchos productos juntos. POS: un patch de `PosOrder` recalcula los grupos en cada cambio de la orden y reparte el precio del grupo como el mismo % de descuento en las unidades que entran. Convive con `pos_promotions` sin depender de él: chequea los campos ajenos solo si existen.

**Tech Stack:** Odoo 18 (Python, OWL, POS `_load_pos_data_*`), tests `TransactionCase` + tours `TestPointOfSaleHttpCommon`.

**Spec:** `docs/superpowers/specs/2026-12-21-pos-promotion-groups-design.md`

## Global Constraints

- `depends`: solo `point_of_sale`. Nunca `pos_promotions`.
- Versión inicial `18.0.1.0.0`, licencia LGPL-3, autor "Alexis Medina", `application: True`.
- Textos visibles en español. Nombres técnicos en inglés y snake_case.
- Docstring en cada método Python y JSDoc de una línea en cada método JS.
- Precio fijo por grupo. Sin modo "%".
- Un producto en un solo grupo (`product.template.promotion_group_id`).
- Reparto: mismo % de descuento en todas las unidades que entran. Si sobran, entran las de mayor precio unitario. Múltiplos: `floor(unidades / N)` veces.
- Una línea con `promotion_pack_tmpl_id` (combo fijo de `pos_promotions`) nunca entra en un grupo.
- Candidatas: `qty > 0`, `price_type !== "manual"`, sin `refunded_orderline_id`, sin `combo_parent_id` ni `combo_line_ids`, y sin descuento, salvo el que puso el grupo.
- Las listas de precios no se tocan. El precio base es `line.get_unit_price()` (precio de la lista de la orden).
- El total del grupo tiene que dar exacto al centavo: el % se redondea a 4 decimales.
- Tests en el contenedor `ppg-odoo` (imagen `odoo-test-chrome:18`) contra la base `ppg_test`. Nunca contra `prod`, `pruebas` ni `kiosco`.

## Review Focus

1. **Productos de precios distintos con sobrante** (4 × $900 + 1 × $1.500 en 4×$4.000): entra el de $1.500 y queda afuera un lápiz → Task 4, tour `test_leftover_most_expensive`.
2. **Grupo más caro que los sueltos** (4 × $900 = $3.600 en 4×$4.000): se cobra $4.000 subiendo el precio unitario (Odoo no acepta descuentos negativos) → Task 4, tour `test_surcharge`.
3. **Con `pos_promotions` instalado**: el producto está en un combo fijo completo y en un grupo; gana el combo y el grupo usa solo el resto → Task 4, tour `test_pack_wins`.
4. **Cajero cambia a mano el descuento** de una línea del grupo: la línea sale del grupo y `pos_deletion_reason_log` sí pide motivo → Task 6, tour `test_manual_discount_drops_group`.
5. **Grupo fuera de vigencia o de otra sucursal**: no se aplica ni aparece la burbuja → Task 3 (datos) y Task 4, tour `test_inactive_groups`.

---

### Task 1: Entorno de tests, modelos, permisos y precisión

**Files:**
- Create: `pos_promotion_groups/__init__.py`, `__manifest__.py`, `hooks.py`
- Create: `pos_promotion_groups/models/{__init__,promotion_group,promotion_group_branch,product_template,res_users}.py`
- Create: `pos_promotion_groups/security/{security.xml,ir.model.access.csv}`, `data/promotion_group_branch_data.xml`
- Create: `.superpowers/sdd/2026-12-21-pos-promotion-groups/{odoo.conf,run-tests.sh,run-tour.sh}` (sin commitear)
- Test: `pos_promotion_groups/tests/{__init__,test_promotion_group}.py`

**Interfaces:**
- Produces:
  - `pos.promotion.group`: `name` Char req, `quantity` Integer req default 4, `price` Float req digits "Product Price", `active` Boolean default True, `use_dates` Boolean, `date_from`/`date_to` Date, `branch_ids` M2M `pos.promotion.group.branch`, `product_tmpl_ids` O2M `product.template` inverse `promotion_group_id`, `product_count` Integer compute.
  - `pos.promotion.group._domain_for_company(company) -> list` → `[("active","=",True), ("branch_ids.company_id","=",company.id)]` (la vigencia se filtra en la caja con la fecha local).
  - `pos.promotion.group.branch`: `company_id` M2O req unique, `name` related stored. `_sync_branches()` y `_for_companies(companies) -> recordset`. `res.company.create` crea la sucursal. Copiar el patrón de `pos_promotions/models/promotion_branch.py`.
  - `product.template.promotion_group_id`: M2O `pos.promotion.group`, `ondelete="set null"`, `index=True`, `copy=False`.
  - Grupos: categoría "Grupos de promoción", `group_promotion_group_user` ("Lectura") y `group_promotion_group_manager` ("Administrador", implica Lectura). Lectura por defecto vía `base.default_user` en `<data noupdate="1">` (ver `permisos-por-defecto-apps`). La ficha del usuario no ofrece opción vacía (mismo `_get_view` que `pos_promotions/models/res_users.py`).
  - `hooks.post_init_hook(env)`: si `decimal.precision` "Discount" tiene `digits < 4`, lo sube a 4.

- [ ] **Step 1: Armar el entorno de tests**

`odoo.conf` igual a `.superpowers/sdd/2026-11-26-pos-weight-by-amount/odoo.conf`, con `addons_path = /usr/lib/python3/dist-packages/odoo/addons,/mnt/ppg`. Contenedor:

```bash
docker run -d --name ppg-odoo --network odoo_odoo-net --entrypoint sleep \
  -v /home/alexis/Documents/Github/prometeo-odoo-modules/.superpowers/wt/promotion-groups:/mnt/ppg \
  -v /home/alexis/Documents/Github/prometeo-odoo-modules/.superpowers/sdd/2026-12-21-pos-promotion-groups/odoo.conf:/etc/odoo/odoo.conf \
  -v ppg_data:/var/lib/odoo odoo-test-chrome:18 infinity
docker exec ppg-odoo odoo -c /etc/odoo/odoo.conf -d ppg_test -i point_of_sale,pos_promotions,pos_deletion_reason_log --without-demo=False --stop-after-init --no-http
```

`run-tests.sh <TestClass>` y `run-tour.sh <TestClass>` copian `.superpowers/sdd/2026-11-19-pos-category-filter/run-tour.sh`, cambiando `pcf` → `ppg` y el módulo a `pos_promotion_groups`. Expected: la base `ppg_test` queda creada sin errores.

- [ ] **Step 2: Escribir los tests que fallan** en `tests/test_promotion_group.py` (`TransactionCase`, tag `post_install,-at_install`):
  - `test_quantity_at_least_two`: `quantity=1` → `ValidationError`.
  - `test_price_positive`: `price=0` → `ValidationError`.
  - `test_dates_order`: `use_dates=True`, `date_from > date_to` → `ValidationError`.
  - `test_branch_per_company`: `res.company.create` → existe su `pos.promotion.group.branch`.
  - `test_domain_for_company`: un grupo de la sucursal A y otro archivado; `search(_domain_for_company(A))` devuelve solo el primero.
  - `test_viewer_cannot_write`: un usuario con Lectura lee y recibe `AccessError` al escribir. Un usuario con una sola empresa activa abre un grupo que tiene sucursales de otras empresas sin error (mismo caso que `pos_promotions/tests/test_promotion_access.py`).
  - `test_default_user_level`: `base.default_user` tiene `group_promotion_group_user`.
  - `test_discount_precision_hook`: con "Discount" en 2, `post_init_hook(env)` lo deja en 4, y con 6 lo deja en 6.

- [ ] **Step 3: Correr y verificar que fallan**: `./run-tests.sh TestPromotionGroup` → se instala el módulo y fallan por falta de modelo o constraint.
- [ ] **Step 4: Implementar** modelos, constraints (`@api.constrains`), seguridad, CSV (grupo: lectura para `base.group_user` y todo para manager; sucursal: lectura para `base.group_user`), data XML que llama a `_sync_branches` y el hook.
- [ ] **Step 5: Correr los tests y verificar que pasan**: `./run-tests.sh TestPromotionGroup` → 0 failed.
- [ ] **Step 6: Commit** `feat(pos_promotion_groups): modelos, sucursales y permisos`.

### Task 2: Pantallas del backend y carga masiva

**Files:**
- Create: `pos_promotion_groups/views/{promotion_group_views,product_template_views,menu_views}.xml`
- Create: `pos_promotion_groups/wizard/{__init__,promotion_group_add_products}.py`, `wizard/promotion_group_add_products_views.xml`
- Modify: `pos_promotion_groups/models/product_template.py`
- Test: `pos_promotion_groups/tests/test_promotion_group_products.py`

**Interfaces:**
- Consumes: modelos de Task 1.
- Produces:
  - Wizard `pos.promotion.group.add.products` (Transient): `group_id` M2O req, `product_tmpl_ids` M2M `product.template` con dominio `[("sale_ok","=",True)]`, `moved_names` Char compute (productos elegidos que hoy están en *otro* grupo). `action_confirm() -> dict`: asigna `promotion_group_id` y devuelve un `ir.actions.client` `display_notification` "N productos agregados" (y "M movidos desde otro grupo: …" si los hay) con `next: {"type": "ir.actions.act_window_close"}`.
  - `pos.promotion.group.action_open_add_products() -> dict`: abre el wizard con `default_group_id`.
  - `product.template.write`: si el usuario tiene `group_promotion_group_manager` y las vals son solo `{"promotion_group_id"}`, escribe con `sudo()`. Cualquier otra combinación sigue el flujo normal.
  - Menú: app raíz "Grupos de promoción" (`web_icon` del módulo) → acción del list/form de `pos.promotion.group`, visible para `group_promotion_group_user`.
  - Formulario: nombre, "Lleve" `quantity`, "por $" `price`, sucursales (widget `many2many_tags`), vigencia (`date_from`/`date_to` visibles con `use_dates`), botón "Agregar productos", lista de productos (`product_tmpl_ids`, con columnas nombre, `default_code` y `list_price`) y botón para quitar (pone el campo en vacío, no borra el producto). El campo `promotion_group_id` va en la ficha del producto, pestaña Punto de venta.

- [ ] **Step 1: Escribir los tests que fallan** (`TransactionCase`):
  - `test_add_products_assigns`: el wizard con 3 productos libres → los 3 quedan en el grupo, la notificación dice "3 productos agregados" y no menciona movidos.
  - `test_add_products_moves`: un producto en el grupo B, agregado al grupo A → queda en A, la notificación lo nombra como movido y `B.product_count` baja en 1.
  - `test_manager_without_product_rights`: un usuario con solo Administrador de grupos (sin `product.group_product_manager`) asigna `promotion_group_id` sin `AccessError` y no puede cambiar `list_price`.
  - `test_remove_keeps_product`: sacar un producto del grupo deja `promotion_group_id` vacío y el producto sigue activo.
- [ ] **Step 2: Correr y verificar que fallan**: `./run-tests.sh TestPromotionGroupProducts`.
- [ ] **Step 3: Implementar** wizard, override de `write`, vistas y menú.
- [ ] **Step 4: Correr y verificar que pasan** (también `TestPromotionGroup`).
- [ ] **Step 5: Commit** `feat(pos_promotion_groups): pantallas y carga masiva de productos`.

### Task 3: Datos para el POS

**Files:**
- Create: `pos_promotion_groups/models/{pos_session,pos_config,product_product,pos_order_line}.py`
- Test: `pos_promotion_groups/tests/test_pos_data.py`

**Interfaces:**
- Consumes: `_domain_for_company`.
- Produces:
  - `pos.session._load_pos_data_models` agrega `"pos.promotion.group"`.
  - `pos.promotion.group._load_pos_data_domain(data)` = `_domain_for_company(config.company_id)`. `_load_pos_data_fields` = `["id","name","quantity","price","use_dates","date_from","date_to"]`.
  - `product.product._load_pos_data_fields` agrega `"promotion_group_id"`. `_add_missing_products` agrega las variantes de los productos de los grupos cargados (patrón de `pos_promotions/models/product_product.py`).
  - `pos.config._get_available_product_domain`: si la caja limita categorías, suma por OR los productos de grupos activos de su empresa (patrón de `pos_promotions/models/pos_config.py`).
  - `pos.order.line.promotion_group_id`: M2O `pos.promotion.group`, `index="btree_not_null"`, en `_load_pos_data_fields`.

- [ ] **Step 1: Escribir los tests que fallan** (`TestPointOfSaleCommon` o `TransactionCase` con una `pos.config`):
  - `test_loads_company_groups`: `session.load_data(...)` (o `_load_pos_data`) incluye el grupo de la sucursal de la caja y no incluye el de otra sucursal ni el archivado.
  - `test_missing_products_loaded`: un producto del grupo que no entra en la precarga aparece en los productos cargados.
  - `test_limited_categories`: la caja limita a una categoría ajena y el producto del grupo sigue disponible.
  - `test_line_field_saved`: una `pos.order` creada por `sync_from_ui` con `promotion_group_id` en la línea lo guarda.
- [ ] **Step 2: Correr y verificar que fallan**: `./run-tests.sh TestPosData`.
- [ ] **Step 3: Implementar.**
- [ ] **Step 4: Correr y verificar que pasan.**
- [ ] **Step 5: Commit** `feat(pos_promotion_groups): carga de grupos en la caja`.

### Task 4: Cálculo en la caja

**Files:**
- Create: `pos_promotion_groups/static/src/js/promotion_groups.js`, `static/src/xml/orderline.xml`, `static/src/scss/orderline.scss`
- Create: `pos_promotion_groups/static/tests/tours/promotion_groups_tour.js`
- Modify: `__manifest__.py` (assets `point_of_sale._assets_pos` y `web.assets_tests`)
- Test: `pos_promotion_groups/tests/test_promotion_groups_tour.py`

**Interfaces:**
- Consumes: modelos POS `pos.promotion.group`, `product.product.promotion_group_id`, `pos.order.line.promotion_group_id`.
- Produces (patch de `PosOrder`):
  - `getActivePromotionGroups() -> Array<{group, quantity, price}>`: los vigentes hoy (fecha local `AAAA-MM-DD`, como `_getPromotionToday` de `pos_promotions`).
  - `_isPromotionGroupCandidate(line) -> boolean`: las candidatas de las Global Constraints y `!line.promotion_pack_tmpl_id`.
  - `applyPromotionGroups()`: recálculo completo con guardas `_applyingPromotionGroups`, `_promotionGroupsPaused` y `finalized`.
  - Patch de `PosOrderline`: `set_discount`/`set_unit_price` sacan `promotion_group_id` si el cambio no vino del recálculo. `set_quantity` llama a `applyPromotionGroups`.
  - Patch de `PosStore.addLineToOrder` (pausa durante el `super`, después recalcula). `removeOrderline` y `set_pricelist` recalculan.
  - Línea: etiqueta con el nombre del grupo y precio de lista tachado si `promotion_group_id` (copiar el patrón de `pos_promotions/static/src/xml/orderline.xml` con clases propias `o_promotion_group_*`).

Algoritmo de `applyPromotionGroups()` (orden fijo; es lo que garantiza que gane el combo fijo sin importar en qué orden cargue Odoo los assets de los dos módulos):

```
1. Para cada línea con promotion_group_id: descuento 0, precio = precio de lista
   (como en pos_promotions) y promotion_group_id = false.
2. Si existe this.applyPromotionPacks: llamarlo (los combos fijos toman primero sus líneas).
3. Para cada grupo activo:
   unidades = expandir las candidatas cuyo product.promotion_group_id es el grupo,
              ordenadas por get_unit_price() desc (empate: orden de la línea)
   veces = floor(unidades.length / quantity); si 0 → seguir
   tomadas = primeras veces*quantity unidades; base = suma de sus precios
   ratio = 1 - veces*price / base
   por línea: si toma menos que su qty → partir la línea (el resto va a una línea nueva
   sin descuento, como _splitPromotionPackLine).
   ratio >= 0 → set_discount(round(ratio*100, 4))
   ratio <  0 → set_unit_price(precio * (1 - ratio))   // recargo
   line.update({promotion_group_id: grupo})
```

- [ ] **Step 1: Escribir los tours que fallan** (`TestPointOfSaleHttpCommon`, productos sin impuestos y grupo "Librería 4 x $4.000" con lápiz $900, goma $1.200, sacapuntas $1.500 y regla $1.000):
  - `test_mixed_four`: lápiz, goma, sacapuntas y regla → total $4.000,00 y las 4 líneas muestran "Librería 4 x $4.000".
  - `test_leftover_most_expensive`: 4 lápices + 1 sacapuntas → total $4.000 + $900 = $4.900,00, y la línea de lápiz sin promo es de 1 unidad.
  - `test_multiples`: 8 reglas → $8.000,00. 9 reglas → $9.000,00 (8 en promo + 1 a $1.000).
  - `test_surcharge`: 4 lápices → $4.000,00.
  - `test_pack_wins`: con `pos_promotions`, un combo "2 reglas $1.500" + 6 reglas → combo $1.500 sobre 2 reglas y grupo $4.000 sobre las otras 4 → $5.500,00. Saltear con `skipTest` si `pos_promotions` no está instalado.
  - `test_inactive_groups`: grupo vencido (`date_to` = ayer) y grupo de otra sucursal → 4 productos a precio normal.
  - `test_remove_line_recomputes`: 5 productos y borrar uno → el total vuelve a ser $4.000.
  - Al validar la orden de `test_mixed_four`, las 4 `pos.order.line` tienen `promotion_group_id` y `amount_total == 4000`.
- [ ] **Step 2: Correr y verificar que fallan**: `./run-tour.sh TestPromotionGroupsTour`.
- [ ] **Step 3: Implementar** `promotion_groups.js`, la plantilla de línea y el SCSS.
- [ ] **Step 4: Correr y verificar que pasan** (más `./run-tour.sh TestPromotionHintsTour` de `pos_promotions`, que tiene que seguir verde).
- [ ] **Step 5: Commit** `feat(pos_promotion_groups): grupos aplicados en la caja`.

### Task 5: Burbuja de aviso en la caja

**Files:**
- Create: `pos_promotion_groups/static/src/js/{promotion_group_hints,product_screen_patch}.js`, `static/src/xml/promotion_group_hints.xml`, `static/src/scss/promotion_group_hints.scss`
- Modify: `__manifest__.py`, `static/tests/tours/promotion_groups_tour.js`, `tests/test_promotion_groups_tour.py`

**Interfaces:**
- Consumes: `getActivePromotionGroups`, `_isPromotionGroupCandidate`.
- Produces:
  - `PosOrder.getPromotionGroupHints() -> Array<{groupId, name, missing, price}>`: grupos activos con al menos 1 unidad candidata fuera de promo, con `missing = quantity - (sueltas % quantity)`, sin los descartados (`uiState.dismissedPromotionGroupHints`), hasta 3, ordenados por `missing` ascendente.
  - Componente `PromotionGroupHints` en la `ProductScreen`, junto a la burbuja de `pos_promotions` si existe. Texto exacto: `Te falta 1 para Librería 4 x $4.000` / `Te faltan 2 para …`. Botón × para descartar. Copiar los estilos de `pos_promotions/static/src/scss/promotion_hints.scss` con clases propias.

- [ ] **Step 1: Escribir los tours que fallan**:
  - `test_hint_missing`: 3 productos del grupo → burbuja "Te falta 1 para Librería 4 x $4.000". Al agregar el cuarto, la burbuja desaparece.
  - `test_hint_dismiss`: × la oculta y no vuelve en esa orden. En una orden nueva vuelve.
  - `test_hint_inactive`: un grupo vencido no muestra burbuja.
- [ ] **Step 2: Correr y verificar que fallan.**
- [ ] **Step 3: Implementar.**
- [ ] **Step 4: Correr y verificar que pasan.**
- [ ] **Step 5: Commit** `feat(pos_promotion_groups): aviso de grupo incompleto en la caja`.

### Task 6: Convivencia con pos_deletion_reason_log

**Files:**
- Modify: `pos_deletion_reason_log/static/src/js/pos_store.js:213` y `:274-278`; `pos_deletion_reason_log/__manifest__.py` (subir la versión patch)
- Test: `pos_promotion_groups/tests/test_promotion_groups_tour.py`, tour en `promotion_groups_tour.js`

**Interfaces:**
- Produces: el snapshot `before.promotion` = `Boolean(line.promotion_pack_tmpl_id || line.promotion_group_id)`. `_isPromotionChange` considera aplicada la promo con cualquiera de los dos campos. Actualizar el JSDoc: "pos_promotions o pos_promotion_groups". `pos_deletion_reason_log` sigue sin depender de ninguno de los dos.

- [ ] **Step 1: Escribir los tours que fallan** (saltear si `pos_deletion_reason_log` no está instalado):
  - `test_group_discount_no_reason`: grupo con 45% de descuento (4 × $1.800 en 4×$4.000) → no aparece el popup de motivo y el total es $4.000.
  - `test_manual_discount_drops_group`: poner a mano 50% en una línea del grupo → aparece el popup de motivo y la línea pierde la etiqueta del grupo.
- [ ] **Step 2: Correr y verificar que fallan.**
- [ ] **Step 3: Implementar** los dos cambios en `pos_store.js`.
- [ ] **Step 4: Correr y verificar que pasan**, también los tests propios de `pos_deletion_reason_log`: `docker exec ppg-odoo odoo -c /etc/odoo/odoo.conf -d ppg_test -u pos_deletion_reason_log --test-tags /pos_deletion_reason_log --stop-after-init --http-port 8070 --workers 0`.
- [ ] **Step 5: Commit** `feat(pos_deletion_reason_log): reconocer descuentos de grupos de promoción`.

### Task 7: Ícono, descripción, vault y PR

**Files:**
- Create: `pos_promotion_groups/static/description/icon.png` (plantilla Cyber-Glassmorphic de la skill `odoo-prometeo-modules`; motivo: varias cajitas agrupadas con una etiqueta de precio)
- Modify: `__manifest__.py` (`description` con qué hace, el reparto proporcional, las reglas de convivencia con `pos_promotions` y la precisión de Discount)
- Create: `/home/alexis/ObsidianVault/02-Prometeo/01-Odoo/Modulos/pos_promotion_groups.md` (tags `subsistema/pos`, `odoo`, `modulo`, `pos`, `owl`, `propio`), agregarla a la sección `## #subsistema/pos` del MOC `Modulos` y en "Ver también" explicitar la diferencia con `pos_promotions` (grupo libre vs. combo fijo).

- [ ] **Step 0: Puestos**: preguntar a Alexis qué puestos de `user_job_roles` llevan Administrador de grupos (el resto, Lectura) y agregarlo al mapa de puestos de ese módulo (los grupos de un módulo no instalado van por `user_job_roles.pending_groups`).
- [ ] **Step 1: Correr la suite completa**: `./run-tests.sh` (todo `/pos_promotion_groups`) y `./run-tour.sh TestPromotionHintsTour` → 0 failed.
- [ ] **Step 2: Generar el ícono y verificar** que se ve en el menú de apps de `ppg_test` (captura).
- [ ] **Step 3: Commit** del ícono y el manifest. La nota del vault se commitea en su propio repo.
- [ ] **Step 4: Push y PR** a `main` con un resumen de lo que hace, cómo probarlo y el aviso de que instalarlo sube "Discount" a 4 decimales (la `prod` local hoy está en 2).
- [ ] **Step 5: Limpieza**: `docker rm -f ppg-odoo`, `docker volume rm ppg_data` y `DROP DATABASE ppg_test`, solo después de que Alexis revise en el navegador.
