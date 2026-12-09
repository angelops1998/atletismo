# Sesión ATL-IMP-04 · Rediseño integral del panel administrativo

- **Fecha:** 2026-12-09
- **Rama de trabajo:** `feat/panel-administrativo` (worktree aislado en `C:\SoftwareBaruc\atletismo-wt-imp04`)
- **Commit base:** `ce37550ab18ed0a76155a88dc2591c04b6262445` (`ATL-IMP-03`)

## Acciones realizadas

1. **Panel diario (`/panel`)**:
   - Reorganización enfocada en seguimiento diario, KPIs operativos, navegación de fecha (`anterior`, `día`, `siguiente`, `Hoy`), protección de fechas futuras (no cuentan como pendientes) y aviso de cobertura nominal desconocida si hay activos sin `fecha_alta`.
   - Agrupación de incidencias sin duplicar atletas en `Reportes para revisar`, separación entre entrenamiento vs. descanso (`0 UA`) y pendientes, y aislamiento de `Finanzas del club`.
2. **Padrón (`/atletas`)**:
   - Filtros combinables separados por alcance temporal (padrón/cuota actual vs. estado del parte para la fecha consultada).
   - Identificación clara de pre-alta (`No aplica`), fecha futura (`Fecha futura · no aplica`), descanso (`0 UA`), ausencia y alta desconocida.
3. **Ficha individual (`/atletas/{id}`)**:
   - Estructura en 7 secciones con índice de anclaje (`Resumen`, `Bienestar`, `Entrenamiento`, `Historial diario`, `Marcas`, `Asistencia`, `Administración`), presets `7/30/90` días + personalizado, alerta médica/emergencia al inicio y vista de historial diario adaptada por breakpoint sin duplicación visual.
4. **Estadísticas y comparación (`/estadisticas`)**:
   - Presets `7/30/90` y rango personalizado, filtro de categoría y atleta, comparación de hasta 4 atletas mediante `comparar_atletas` + macro SVG `comparacion` / `comparar_lineas` con escala, unidades y eje calendario compartidos (sin mezclar escala McLean 1–5 con escala histórica 1–10 ni interpolar ausencias).
   - Reemplazo de tablas anchas por vistas temáticas y glosario explícito de cero, ausencia, dato desconocido y no aplicable.
5. **Accesibilidad sin JS en menú `Más`**:
   - Se eliminó el atributo estático `aria-expanded="false"` de `<summary>` en `app/templates/_menu_movil.html`.
6. **Pruebas y scripts de verificación**:
   - Nuevos tests en `tests/test_panel_administrativo.py` (ejecución dual SQLite / PostgreSQL vía fixture `db`).
   - Actualización de `scripts/verificar_indicadores_pg.ps1` y `scripts/verificar_indicadores_web.py` conservando las verificaciones previas de `ATL-IMP-03`.
   - Ajuste final en `app/templates/panel/estadisticas.html` (celda `<td>` de `Carga diaria (UA)`) tras detectar regresión en `tests/test_carga_interna.py::test_historico_sin_duracion_no_calculado_y_vistas_independientes`.

## Verificaciones ejecutadas (tras la última edición)

- **SQLite (`pytest`)**: `666 passed, 32 skipped, 1 warning in 132.87s` (excluyendo `test_duracion_migracion.py`, `test_rpe_diario_migracion.py` y `test_mclean_esquema_migracion.py`).
- **PostgreSQL 16 descartable (`verificar_indicadores_pg.ps1`)**: `27 passed, 34 deselected, 1 warning in 18.49s` (`test_indicadores_diarios.py`, `test_panel_versiones.py`, `test_panel_administrativo.py`).
- **Verificación visual y DOM en Chromium (`verificar_indicadores_web.py`)**: exitosa en resoluciones `320`, `390`, `768`, `1024` y `1440` px, incluyendo prueba con `javaScriptEnabled: false` para menú `Más` y captura de las 8 vistas representativas en `docs/implementacion/capturas/`.

## Pendientes / observaciones

- Integración de `feat/panel-administrativo` hacia `main` y migración/despliegue quedan fuera del alcance de esta tarea y sujetos a revisión de auditoría previa.
