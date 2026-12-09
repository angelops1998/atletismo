# ATL-IMP-04 · Rediseño integral del panel administrativo

Rediseño integral de `/panel`, `/atletas`, `/atletas/{id}` y `/estadisticas` sobre la base `ce37550ab18ed0a76155a88dc2591c04b6262445` (`ATL-IMP-03`), reutilizando la identidad visual **DELTA**, los componentes compartidos de [ATL-IMP-02](ATL-IMP-02.md) y los contratos y fórmulas deportivas de [ATL-IMP-03](ATL-IMP-03.md), atendiendo los hallazgos de [AUD-01](../auditorias/AUD-01.md) y [UX-01](../auditorias/UX-01.md).

---

## 1. Alcance y límites respetados

- **Inmutabilidad de reglas de negocio:** no se modificaron fórmulas deportivas, umbrales, permisos, modelos ORM ni migraciones Alembic. No se introdujeron diagnósticos médicos ni alertas con umbrales arbitrarios sin respaldo.
- **Separación de datos incompatibles:** se mantiene la separación estricta entre partes diarios con escala McLean (1–5 / suma 5–25), partes históricos (1–10), RPE diario vs. carga almacenada por sesión histórica, y horas de sueño como magnitud independiente.
- **Ajustes mínimos de routers y servicios:** las extensiones en `app/routers/` y `app/services/seguimiento_diario.py` se limitaron a filtros combinables, agregaciones por rango/categoría/atleta, comparación de hasta 4 atletas y helpers de presentación.

---

## 2. Rediseño por vista y mejoras implementadas

### 2.1 Panel diario (`/panel`)
- **Archivos:** `app/routers/panel.py`, `app/templates/panel/panel.html`.
- **Navegación temporal directa:** barra de fecha con acciones de día anterior, selector calendario, botón `Consultar día`, día siguiente y regreso rápido a `Hoy`.
- **Seguimiento operativo:** KPIs del día consultado (atletas activos al corte por alta, partes enviados, pendientes aplicables, entrenamientos vs. descansos con `0 UA`, molestias y síntomas declarados) y barra de accesos rápidos (`Tomar lista`, `Cargar marca`, `Ver pendientes`, `Estadísticas del día`).
- **Incidencias sin duplicar atletas:** la sección `Reportes para revisar` agrupa una única tarjeta por atleta (priorizada por presencia e intensidad de molestia y síntomas), evitando duplicar al mismo atleta cuando declara ambos eventos en el día.
- **Entrenamiento vs. descanso y pendientes:** separación explícita entre quienes entrenaron, quienes declararon descanso (`0 UA`) y quienes están pendientes de envío para esa fecha.
- **Finanzas separadas:** la lectura mensual de cuotas (`Finanzas del club`) se presenta en una sección propia, diferenciada del seguimiento diario de carga y bienestar.
- **Protección de fechas futuras y altas desconocidas:** al consultar una fecha futura, `/panel` no contabiliza atletas como pendientes; cuando hay atletas activos sin `fecha_alta`, muestra aviso explícito de cobertura nominal desconocida.

### 2.2 Padrón compacto y filtros combinables (`/atletas`)
- **Archivos:** `app/routers/atletas.py`, `app/templates/panel/atletas.html`, `app/services/seguimiento_diario.py`.
- **Filtros combinables con alcance temporal explícito:**
  - *Padrón y cuota (estado actual):* búsqueda por nombre/usuario (`q`), `categoria` (unificando `CATEGORIAS_ESTANDAR` con categorías personalizadas existentes vía `categorias_club`), `estado` en el club (`activos`, `inactivos`, `todos`, conservando compatibilidad con `?bajas=1`) y situación de `cuota` al mes actual (`al_dia`, `debe`, `sin_cuota`).
  - *Parte diario (solo para la fecha elegida):* `fecha`, `estado_parte` (`enviado`, `pendiente`, `entrenaron`, `descanso`, `incompleto`, `no_aplica`), `molestia` (`con`, `sin`) y `sintomas` (`con`, `sin`).
- **Estados semánticos diferenciados en la ficha de lista:**
  - Fecha anterior al alta del atleta: `No aplica (alta ...)` en lugar de pendiente.
  - Fecha futura: `Fecha futura · no aplica`.
  - Atleta sin `fecha_alta` conocida: aviso explícito en metadatos del padrón histórico.
  - Descanso registrado vs. ausencia de parte: diferenciación visual entre `Descanso · 0 UA` y `Sin parte para ...`.

### 2.3 Ficha individual del atleta (`/atletas/{id}`)
- **Archivos:** `app/routers/atletas.py`, `app/templates/panel/atleta_ficha.html`.
- **Organización en 7 secciones con índice de anclaje (`.ficha-indice`):**
  1. `#sec-resumen`: resumen diario, filtro de período (presets `7 días`, `30 días`, `90 días`, `Todo el historial` o rango personalizado), KPIs y cobertura nominal desde `fecha_alta`.
  2. `#sec-bienestar`: evolución McLean (5–25 y promedio 1–5), sueño (h) y promedios; bloque histórico 1–10 aislado aparte cuando existen registros previos.
  3. `#sec-entrenamiento`: bloque compartido `_carga_interna.html` (`Carga registrada` vs. `Total completo`) e indicadores del período.
  4. `#sec-historial`: historial diario sin duplicación visual — tabla completa en escritorio (`>= 1024px`, `.solo-escritorio`) y tarjetas colapsables en móvil (`< 1024px`, `.solo-movil`), permitiendo abrir un registro específico mediante `?detalle=<id>` (`.detalle-seleccionado` / `.fila-seleccionada`).
  5. `#sec-marcas`: evolución y tabla de marcas por prueba con acceso directo a carga.
  6. `#sec-asistencia`: resumen de asistencias del período e historial reciente.
  7. `#sec-administracion`: cuenta, datos de alta/emergencia, pagos/cuotas y edición/estado del atleta.
- **Prioridad clínica/seguridad:** observaciones médicas y contacto de emergencia destacados al inicio de la ficha cuando están presentes.

### 2.4 Estadísticas y comparación multiatleta (`/estadisticas`)
- **Archivos:** `app/routers/estadisticas.py`, `app/templates/panel/estadisticas.html`, `app/templates/panel/_carga_interna.html`, `app/services/seguimiento_diario.py`, `app/services/grafico.py`, `app/templates/_graficos.html`.
- **Filtros:** presets rápidos de `7`, `30` y `90` días, rango personalizado (`desde` / `hasta`), filtro por `categoria`, filtro individual `atleta_id` y selector `comparar` de hasta 4 atletas (con aviso cuando la URL intenta exceder el límite de 4).
- **Separación en capas:**
  - *Resumen general:* cobertura atleta-día nominal (o denominador desconocido si falta `fecha_alta` en activos), partes diarios, carga registrada vs. total completo, RPE medio, molestias y síntomas, promedios McLean, actividad/descanso/sesiones históricas y bloque separado de escala histórica 1–10.
  - *Comparación de hasta 4 atletas (`comparar_atletas` + `comparar_lineas`):* eje temporal calendario compartido, escala Y común, unidades explícitas y series diferenciadas (`.serie-1` a `.serie-4`), en paneles separados para **Suma McLean (5–25 pts)**, **Horas de sueño (h)**, **Carga diaria (UA)** y **Sueño histórico (escala 1–10)** sin mezclar escalas. Los ausentes cortan la línea sin interpolación falsa y los descansos (`0 UA`) se dibujan como cero sobre la línea base.
  - *Tendencias y vistas temáticas:* las tablas anchas originales se dividieron en tablas temáticas (`Cobertura, actividad e incidencias`, `Bienestar McLean y sueño`, `Carga interna diaria (UA)`, `Datos históricos por atleta` y `Mediciones diarias de carga registradas`) manteniendo encabezados claros y scroll horizontal accesible en `.tabla-responsiva`.
  - *Glosario explícito:* distinción visible entre `0 UA` (descanso declarado), ausencia de parte, dato desconocido (p. ej. sin fecha de alta) y día no aplicable (antes del alta o fecha futura).

### 2.5 Corrección de accesibilidad del menú móvil `Más` sin JavaScript
- **Archivo:** `app/templates/_menu_movil.html`.
- Se retiró `aria-expanded="false"` fijo en `<summary class="tabbar-mas-btn">` para no contradecir el estado nativo del elemento `<details>` cuando JavaScript no está disponible; con JS activo (`app/static/js/main.js`), `aria-expanded` continúa sincronizándose dinámicamente en el evento `toggle`.

---

## 3. Verificaciones ejecutadas tras la última edición

| Verificación | Comando | Resultado observado |
|---|---|---|
| **Suite SQLite** (excluyendo migraciones Postgres/esquema específicas ignoradas por entorno) | `c:\SoftwareBaruc\atletismo\.venv\Scripts\python.exe -m pytest -q --ignore=tests/test_duracion_migracion.py --ignore=tests/test_rpe_diario_migracion.py --ignore=tests/test_mclean_esquema_migracion.py` | **666 passed, 32 skipped**, 1 warning en `132.87s` |
| **PostgreSQL 16 descartable (Docker)** | `.\scripts\verificar_indicadores_pg.ps1 -Python c:\SoftwareBaruc\atletismo\.venv\Scripts\python.exe` | **27 passed, 34 deselected**, 1 warning en `18.49s` |
| **Navegador headless (Playwright + Chromium)** | `c:\SoftwareBaruc\atletismo\.venv\Scripts\python.exe -m scripts.verificar_indicadores_web --capturas docs/implementacion/capturas` | **Exitoso** (`ATL-IMP-03`, `ATL-IMP-04` en `320`, `390`, `768`, `1024`, `1440` px sin desbordes horizontales, comparación hasta 4 atletas, menú `Más` sin JS) |

> **Nota sobre alcance:** las pruebas en SQLite omiten los 32 tests marcados como `@pytest.mark.pg` y los 3 archivos de migración ignorados explícitamente; la validación específica en PostgreSQL 16 se cubre mediante `verificar_indicadores_pg.ps1` ejecutando `test_indicadores_diarios.py`, `test_panel_versiones.py` y `test_panel_administrativo.py`.

---

## 4. Capturas representativas (datos sintéticos)

Las capturas se generaron con datos de demostración ficticios mediante `scripts/verificar_indicadores_web.py --capturas docs/implementacion/capturas`:

### Móvil (`390×844`)
- Panel diario: [`panel-390.png`](capturas/panel-390.png)
- Padrón y filtros: [`atletas-390.png`](capturas/atletas-390.png)
- Ficha individual: [`ficha-390.png`](capturas/ficha-390.png)
- Estadísticas y comparación: [`estadisticas-390.png`](capturas/estadisticas-390.png)

### Escritorio (`1440×900`)
- Panel diario: [`panel-1440.png`](capturas/panel-1440.png)
- Padrón y filtros: [`atletas-1440.png`](capturas/atletas-1440.png)
- Ficha individual: [`ficha-1440.png`](capturas/ficha-1440.png)
- Estadísticas y comparación: [`estadisticas-1440.png`](capturas/estadisticas-1440.png)
