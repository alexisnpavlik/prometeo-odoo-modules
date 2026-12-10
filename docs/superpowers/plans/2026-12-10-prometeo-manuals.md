# prometeo_manuals Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** App "Manuales" en Odoo 18 que embebe manuales.prometeo.com.ar.

**Architecture:** `AbstractModel` `prometeo.manuals` con `get_url()` que lee `ir.config_parameter`; client action OWL `prometeo_manuals.viewer` que llama a `get_url` y renderiza un iframe a pantalla completa + botón "Abrir en pestaña nueva"; menú raíz con ícono.

**Tech Stack:** Odoo 18, OWL, Python.

**Spec:** `docs/superpowers/specs/2026-12-10-prometeo-manuals-design.md`

## Global Constraints
- Default URL: `https://manuales.prometeo.com.ar/`; parámetro `prometeo_manuals.url`.
- Grupo: `base.group_user`.
- iframe sin `sandbox` (los PDF abren con `target="_blank"`).
- Textos de UI en español.

## Review Focus
- Parámetro vacío o borrado → usar el default, nunca iframe en blanco. (test en Task 1)
- Usuario interno sin permisos de Ajustes → `get_url` igual funciona (lectura con `sudo`). (test en Task 1)
- Clic en manual dentro del iframe → PDF en pestaña nueva (verificación manual Task 2).
- Pantalla chica → el iframe ocupa todo el alto disponible sin doble scroll (verificación manual Task 2).

---

### Task 1: Módulo base + `get_url`

**Files:**
- Create: `prometeo_manuals/__init__.py`, `__manifest__.py`, `models/__init__.py`, `models/prometeo_manuals.py`, `data/ir_config_parameter.xml`, `tests/__init__.py`, `tests/test_get_url.py`, `static/description/icon.png`

**Interfaces:**
- Produces: `env["prometeo.manuals"].get_url() -> str` (`@api.model`).

- [ ] **Step 1: Tests**
  - `test_default_url`: parámetro instalado → `get_url() == "https://manuales.prometeo.com.ar/"`.
  - `test_custom_url`: set `"https://x.test/"` → devuelve eso.
  - `test_empty_param_falls_back`: set `""` → default.
  - `test_plain_user`: `with_user(` usuario solo `base.group_user` `)` → default, sin AccessError.
- [ ] **Step 2: Correr y ver fallar** (módulo inexistente).
- [ ] **Step 3: Implementar** modelo, data `noupdate="1"`, manifest (`depends: ["web"]`, `application: True`, ícono con skill odoo-prometeo-modules).
- [ ] **Step 4:** `docker exec odoo-odoo-1 odoo -d test -i prometeo_manuals --test-tags /prometeo_manuals --stop-after-init --no-http` → 4 tests OK, 0 failed.
- [ ] **Step 5: Commit.**

### Task 2: Client action + menú

**Files:**
- Create: `static/src/manuals_viewer.js`, `static/src/manuals_viewer.xml`, `static/src/manuals_viewer.scss`, `views/menus.xml`
- Modify: `__manifest__.py` (data + `web.assets_backend`)

**Interfaces:**
- Consumes: `prometeo.manuals.get_url`.
- Produces: tag `prometeo_manuals.viewer`, menú raíz `prometeo_manuals.menu_root` ("Manuales", grupo `base.group_user`).

- [ ] **Step 1:** Componente `ManualsViewer` registrado en `registry.category("actions")`; `onWillStart` → `orm.call`; barra superior con botón "Abrir en pestaña nueva" (`window.open(url, "_blank")`) e iframe `flex:1` en contenedor `h-100 d-flex flex-column`.
- [ ] **Step 2:** `ir.actions.client` + `menuitem` con `web_icon="prometeo_manuals,static/description/icon.png"`.
- [ ] **Step 3:** Instalar en `pruebas` (`-i prometeo_manuals --stop-after-init --no-http`), `docker restart odoo-odoo-1`.
- [ ] **Step 4: Verificar en Chrome:** la app aparece en el menú; el sitio carga; clic en un manual abre el PDF en pestaña nueva; botón abre el sitio; sin errores en consola.
- [ ] **Step 5: Commit + PR.**
