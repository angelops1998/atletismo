# ATL-IMP-02 · Componentes visuales compartidos, navegación y gráficos SVG

Implementación de componentes UI compartidos sobre la base `c2e8990e07f905470b60933c46963c2544067881` (`ATL-IMP-01`), atendiendo los hallazgos de [UX-01](../auditorias/UX-01.md) y respetando las restricciones de contratos de datos de [AUD-01](../auditorias/AUD-01.md) antes del rediseño del panel administrativo.

---

## 1. Alcance y principios aplicados

- **Stack conservado:** FastAPI, Jinja2, CSS *mobile-first* con identidad visual **DELTA** (`--brand-black`, `--brand-graphite`, `--brand-red`, `--brand-crimson`, `Barlow Condensed` y `Hanken Grotesk`), SVG generado en servidor (`app/services/grafico.py`) y JavaScript mínimo (`app/static/js/main.js`), sin dependencias externas nuevas.
- **Inmutabilidad de contratos:** no se modificaron fórmulas, permisos, modelos, migraciones ni contratos de formularios o datos.
- **Honestidad temporal en gráficos:** no se inventaron fechas para series que el backend todavía entrega sin eje temporal (`fechas=None`).

---

## 2. Navegación consistente entre escritorio y móvil

| Rol | Escritorio (`≥ 1024px`, `_nav.html`) | Móvil (`< 1024px`, `_tabbar.html`) |
|---|---|---|
| **Profesor** | `Panel`, `Atletas`, `Asistencia`, `Marcas`, `Pagos`, `Estadísticas`, `Ver la página del club`, `Cuenta`, `Cerrar sesión` | `Panel`, `Atletas`, `Asistencia`, `Marcas`, `Más` (`Estadísticas`, `Pagos`, `Cuenta`, `Ver la página del club`, `Cerrar sesión`) |
| **Atleta** | `Inicio`, `Mi parte` (globo diario), `Evolución`, `Cuenta`, `Ver la página del club`, `Cerrar sesión` | `Inicio`, `Mi parte` (globo diario), `Evolución`, `Cuenta` (con acceso a `Ver la página del club` y `Cerrar sesión` dentro de `/cuenta`) |

- Se eliminó el botón flotante `.menu-movil` que tapaba acciones inferiores a la derecha.
- El menú **Más** (`app/templates/_menu_movil.html`) vive dentro de `.tabbar` mediante `<details class="tabbar-mas" id="menu-mas">`: cuando está cerrado no ocupa espacio sobre el contenido, funciona nativamente sin JavaScript y con `main.js` sincroniza `aria-expanded`, cierra al hacer clic fuera o al navegar, y cierra con `Escape` devolviendo el foco a `<summary>`.
- Se incorporó `aria-current="page"`, `aria-label` en barras de navegación, `aria-hidden="true"` en iconos decorativos (`_iconos.html`) y el enlace de salto por teclado `.skip-link` hacia `#contenido-principal` (`base.html`).

---

## 3. Catálogo de componentes UI compartidos (`app/templates/_componentes.html`)

| Macro / Clase | Propósito | Adopción actual |
|---|---|---|
| `tarjeta(...)` / `.card-destacada` | Contenedor uniforme con cabecera opcional, subtítulo y chip de estado. | `inicio.html`, `mis_datos.html`, `cuenta.html` |
| `kpi(...)` / `.kpi` | Indicador numérico tabular con etiqueta y detalle opcional; conserva DOM compatible con pruebas existentes. | `mis_datos.html` |
| `indicador(texto, tono)` / `.chip-*` | Insignias semánticas (`ok`, `atencion`, `mal`, `info`, `tartan`). | `inicio.html` |
| `tabla_responsiva(...)` / `.tabla-responsiva` + `.tabla-sticky-primera` | Región desplazable accesible por teclado (`role="region"`, `tabindex="0"`) con primera columna fija opcional en scroll horizontal. | `mis_datos.html`, `cuenta.html`, `atleta_ficha.html`, `estadisticas.html`, `marcas.html`, `pagos.html`, `_carga_interna.html` |
| `barra_filtros(...)` / `.filtros-barra` + `.filtros-presets` | Barra responsiva para formularios GET de fecha/búsqueda y fila de presets rápidos. | `mis_datos.html`, `panel.html`, `atletas.html`, `atleta_ficha.html`, `estadisticas.html` |
| `estado_vacio(...)` / `.vacio` + `.vacio-compacto` | Estado vacío unificado con icono, mensaje, detalle y acción opcional. | `inicio.html`, `mis_datos.html`, `panel.html`, `atletas.html`, `atleta_ficha.html`, `estadisticas.html`, `marcas.html`, `pagos.html` |
| `.datos-lista` / `.dato-par` | Grilla responsiva para listas `<dl>` clave-valor y `<details>` de respuestas. | `inicio.html` |

---

## 4. Gráficos SVG sin deformaciones (`app/services/grafico.py` y `_graficos.html`)

- **Proporción sin deformación:** se retiró `preserveAspectRatio="none"` de `linea` y `barras` en `_graficos.html`; los SVG escalan de forma uniforme (`xMidYMid meet`) manteniendo círculos redondos y trazos consistentes.
- **Ejes, unidades y fechas:** se añadió un eje Y HTML lateral (`.grafico-eje-y`) alineado con tres líneas guía horizontales (`.g-reja` y `.g-reja-suave`), conservando intacto `MARGEN_X = 8` y `MARGEN_Y = 12` en `grafico.py`. Se muestran unidades (`pts`, `h`, `UA`, `Bs`) y fechas reales donde existen (`etiqueta_min`/`etiqueta_max` y `<title>` con `p.fecha`). Cuando una serie aún no tiene fechas del backend, el pie indica honestamente `Inicio de serie · Orden cronológico`.
- **Ceros frente a datos ausentes:**
  - En `linea`, los valores `0` reciben la propiedad `es_cero` y se renderizan con `.g-punto-cero` (aro `--info` sobre la línea base) y `<title>` explícito con `0`, mientras los `None` cortan el segmento.
  - En `barras`, los valores `0` se dibujan con barra mínima `.g-barra-cero` (`--info`), distintos de los registros ausentes (`None`, `.g-barra-vacia` tenue).
  - Si no hay ninguna observación válida (`tiene_datos=False`), se muestra un estado vacío compacto en lugar de un SVG en blanco.
- **Accesibilidad:** cada `<svg>` incluye `role="img"`, `aria-label` descriptivo con rango y unidades, `<title>` interno y `<title>` por punto o barra.

---

## 5. Contraste, legibilidad, teclado e impresión (`app/static/css/main.css`)

- **Contraste WCAG AA:** se introdujo `--tartan-texto: #FF7184` para texto pequeño y chips rojos sobre fondo oscuro (`--superficie` / `--tartan-tint`), se elevó `--tenue` a `#B0A9AE`, `--mal` a `#FF7D8A` y los `placeholder` a `#A29BA0`.
- **Legibilidad y desbordes:** en `atleta/parte.html` se corrigió el *mojibake* (`Â¿...`) de las tres preguntas condicionales; en `atleta/parte_mclean.html` se vincularon `<label for="molestia_zona_otra">` y `<label for="comentarios">`; en `panel/asistencia.html` se añadió etiqueta accesible y botón `Ir` de respaldo sin JS; se agregó `overflow-wrap: anywhere` en `.tabla-clave-valor td` y `.dato-par dd`.
- **Navegación por teclado:** `.skip-link`, `:focus-visible` en `.tabla-responsiva[tabindex="0"]`, radios `.escala`/`.binario` y manejo de `Escape` en `#menu-mas`.
- **Impresión (`@media print`):** se anularon las variables de color a tema claro (texto `#171516` sobre fondo `#ffffff`) ocultando barras de navegación, filtros, paginación y botones de acción.

---

## 6. Dependencias pendientes para Codex (fuera de alcance en ATL-IMP-02)

1. **`app/routers/estadisticas.py` (`_serie_con_cortes`):** todavía comprime ausencias mayores a un día en un solo `None` y llama a `grafico.linea(...)` sin `fechas=` (`AUD-01` M02). Requiere definir el calendario continuo del período y pasar `fechas=`.
2. **`app/services/seguimiento_diario.py` (`_cargas` y `resumen_diario_atleta`):** `_cargas` invoca `grafico.linea(result["serie"], minimo=0, alto=125)` sin `fechas=`, y `resumen_diario_atleta["series"]` comprime huecos sin `fechas=` (`AUD-01` M02).
3. **`app/routers/atletas.py` (`resumen_pruebas`, línea 354):** invoca `grafico.linea([float(m.valor) for m in cronologico], alto=130)` sin `fechas=` y mantiene orden dependiente en empates de fecha (`AUD-01` M04).
4. **Rediseño del panel administrativo (fase posterior):** filtros combinados en `/atletas` (categoría, parte pendiente, molestia, deuda), simplificación de las tablas de 24 y 17 columnas en `/estadisticas`, eliminación de la duplicación tabla/acordeón en `/atletas/{id}`, y refactor de `rpe_diario`/`molestia_zona` en `parte_mclean.html` coordinado con contratos de formulario y pruebas.

---

## 7. Verificación y capturas representativas

- **Suite automatizada (`pytest`, SQLite en memoria):** `656 passed, 22 skipped, 1 warning` tras el último cambio (incluye `tests/test_componentes_ui.py` y todas las regresiones de `ATL-IMP-01` en `tests/test_evolucion_atleta.py`, `tests/test_grafico.py`, `tests/test_panel_diario.py` y `tests/test_panel_versiones.py`; se excluyeron los tres módulos SQLite de migración según convención del proyecto).
- **Prueba integral en navegador real (Chrome vía `playwright-cli`) con PostgreSQL 16 en Docker aislado (`atletismo_demo` + registros diarios sintéticos con McLean, `0 UA` y huecos):**
  - **75 comprobaciones** de ruta × resolución (`320×720`, `390×844`, `768×1024`, `1024×768`, `1440×900`) sobre rutas públicas (`/club`, `/auth/login`), profesor (`/panel`, `/atletas`, `/atletas/{id}`, `/asistencia`, `/marcas`, `/estadisticas`, `/pagos`, `/cuenta`) y atleta (`/inicio`, `/parte`, `/mis-datos` en `7/30/90` días, `/cuenta`).
  - **Resultados verificados:** cero desbordes horizontales (`scrollWidth <= innerWidth` en las 75 comprobaciones), cero `<svg preserveAspectRatio="none">`, cero círculos SVG deformados, cero botones flotantes `.menu-movil` heredados, foco por teclado en `.skip-link`, apertura/cierre con `Escape` de `#menu-mas` devolviendo el foco a `<summary>`, y estado diario pendiente/cargado correcto para `demo_atleta1` y `demo_atleta3`.

| Captura | Descripción |
|---|---|
| [profesor-panel-390.png](capturas/profesor-panel-390.png) | Panel del profesor en 390 px con barra móvil de 5 ítems (`Panel`, `Atletas`, `Asistencia`, `Marcas`, `Más`). |
| [profesor-menu-mas-390.png](capturas/profesor-menu-mas-390.png) | Menú `Más` abierto sobre la barra inferior en 390 px (`Estadísticas`, `Pagos`, `Cuenta`, página del club y cierre de sesión). |
| [profesor-atletas-320.png](capturas/profesor-atletas-320.png) | Padrón de atletas en 320 px sin desborde horizontal. |
| [profesor-pagos-1024.png](capturas/profesor-pagos-1024.png) | Vista de pagos en 1024 px con gráfico de barras SVG, eje Y, ceros en azul y tabla responsiva. |
| [profesor-estadisticas-1440.png](capturas/profesor-estadisticas-1440.png) | Estadísticas en 1440 px con navegación lateral unificada y tablas responsivas. |
| [profesor-estadisticas-graficos-1440.png](capturas/profesor-estadisticas-graficos-1440.png) | Gráficos de tendencias en 1440 px sin inventar fechas en series sin eje temporal. |
| [atleta-inicio-390.png](capturas/atleta-inicio-390.png) | Inicio del atleta en 390 px con `.datos-lista`, indicadores y barra inferior consistente (`Inicio`, `Mi parte`, `Evolución`, `Cuenta`). |
| [atleta-evolucion-390.png](capturas/atleta-evolucion-390.png) | Evolución del atleta en 390 px con eje Y, unidades, fechas reales, ceros de descanso (`0 UA`), cortes y tabla con primera columna fija. |
| [atleta-evolucion-1440.png](capturas/atleta-evolucion-1440.png) | Evolución del atleta en 1440 px. |
| [atleta-cuenta-390.png](capturas/atleta-cuenta-390.png) | Cuenta del atleta en 390 px con ajuste de textos largos y accesos de club/sesión. |
