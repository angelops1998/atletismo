# ATL-IMP-07 · Retirada operativa del sistema semanal y preservación histórica

Retirada de todas las dependencias operativas del sistema semanal sobre la base `f8ce514ab83ed0a1eddeaa01365ec79d96905b43` (`ATL-IMP-06`), tras [AUD-01](../auditorias/AUD-01.md) y [ATL-IMP-01](ATL-IMP-01.md)–[ATL-IMP-06](ATL-IMP-06.md), preservando íntegramente el historial semanal, las migraciones existentes, las versiones diarias históricas y las agregaciones semanales calculadas desde partes diarios.

---

## 1. Inventario actualizado y acciones ejecutadas

### 1.1 Dependencias extraídas a módulos neutros

| Elemento | Origen previo | Destino independiente | Justificación |
|---|---|---|---|
| `RPE_FRANJAS`, `_RPE_TEXTOS`, `RPE_ESCALA` | `app/services/bienestar.py` | `app/services/rpe.py` | Descriptores Borg CR10 (1–10) y clases CSS `.rpe-1`..`.rpe-5` consumidos por `app/routers/parte.py` y `app/templates/_campos.html` en los formularios diarios (`mclean_1_5` e `historico_1_10`). |

### 1.2 Dependencias operativas retiradas

| Elemento retirado | Ubicación / detalle | Motivo de retirada |
|---|---|---|
| Cálculos y consultas semanales (`bienestar.py`) | Eliminado `app/services/bienestar.py` (`bienestar_total`, `bienestar_pct`, `carga_ua`, `semaforo`, `color_total`, `promedio`, `semanas_hasta_hoy`, `partes_de`, `parte_de_semana`, `serie_individual`, `series_de`, `serie_grupo`, `promedio_items_grupo`, `cruce_con_marcas`, `ITEMS`, `ETIQUETAS`, `MAXIMO`, `MINIMO`, `UMBRAL_*`). | Cero consumidores en rutas, plantillas o scripts activos tras [ATL-IMP-01](ATL-IMP-01.md)–[ATL-IMP-06](ATL-IMP-06.md). |
| Reglas semanales de alertas (`alertas.py`) | Eliminado `app/services/alertas.py` (`acwr`, `_sin_parte`, `_bienestar`, `_molestia`, `_sueno`, `_carga`, `_peso`, `del_atleta`, `del_club`). | Sin consumidores en rutas ni vistas; las incidencias docentes del día operan exclusivamente en `app/routers/panel.py` sobre `ParteDiaria`. |
| Filtros, globales y macros obsoletos | `app/templates_config.py`: retirados `color_bienestar` (`color_total`) y filtro Jinja `semana` (`semana_filter`). `app/templates/_graficos.html` y `app/static/css/main.css`: retiradas las macros sin uso `dispersion` / `barra_item` y reglas `.g-disperso` / `.barra-item*`. | Sin llamadas en ninguna plantilla ni router del proyecto. |
| Importaciones sin uso y textos obsoletos | Retirados imports muertos de `lunes_de` / `lunes_actual` en `app/routers/parte.py`, `app/routers/atletas.py` y `app/services/parte_diaria.py`. Actualizados comentarios y docstrings semanales en `app/auth.py`, `app/config.py`, `app/routers/atletas.py`, `app/routers/parte.py`, `app/services/grafico.py`, `app/templates_config.py`, `app/tiempo.py`. | Evitar referencias engañosas a un flujo semanal operativo inexistente. |
| Semillas y documentación operativa | `scripts/seed.py`, `scripts/seed_5_atletas.py`, `scripts/seed_demo.py`, `README.md`, `docs/DEMO_LOCAL.md`. | Actualizados para poblar y documentar exclusivamente `ParteDiaria` (McLean 1–5, `rpe_diario`, `duracion_total_min`, `tipo_entrenamiento_diario`) y el flujo diario real. |
| Pruebas obsoletas | Eliminadas `tests/test_bienestar.py` y `tests/test_alertas.py`. Actualizadas `tests/test_consultas.py` (poblado con `ParteDiaria` McLean), `tests/test_parte.py` (imports sin uso) y `tests/test_grafico.py` (redacción de casos). | Los módulos bajo prueba fueron retirados; `test_consultas.py` valida ahora el conteo constante de consultas sobre `ParteDiaria`. |

### 1.3 Dependencias conservadas y justificadas

| Elemento conservado | Ubicación | Justificación |
|---|---|---|
| Modelo y tabla histórica `ParteSemanal` (`partes_semanales`) | `app/models/parte.py`, `app/models/__init__.py` | Conserva íntegramente filas, IDs, fechas (`semana`), campos exclusivos (nutrición, hidratación, suplementos, peso), escalas originales (1–5) y relación FK (`users.id`, `ondelete="CASCADE"`), manteniendo compatibilidad con `Base.metadata` y Alembic sin DDL destructivo. Marcado explícitamente como archivo histórico aislado. |
| Cadena de migraciones Alembic | `alembic/versions/` (`d61e48816ec5` → `d7e9f103bc24`) | Sin alteraciones; ninguna migración existente fue modificada ni se añadieron bajas de tablas/columnas. |
| Agregaciones semanales calculadas desde días | `app/services/carga_interna.py` (`resumen_carga`), `app/services/parte_diaria.py` (`aggregate_week_reported`, `WeeklyAggregation`), `app/templates/panel/_carga_interna.html` | Calculan semanas lunes–domingo exclusivamente desde `ParteDiaria`, conservando `0 UA` en descansos y `None` ante faltantes. |
| Versiones diarias históricas | `ParteDiaria` con `version_cuestionario="historico_1_10"`, `app/templates/atleta/parte.html`, `SesionEntrenamiento` y `EntrenamientoPrincipal` | Preservadas para edición del día actual y lectura diferenciada en ficha/estadísticas sin mezclar escalas. |
| Utilidades de calendario | `app/tiempo.py` (`lunes_de`, `lunes_actual`) | Helpers puros de semana calendario usados en pruebas de agregación diaria e historial. |
| Geometría SVG genérica | `app/services/grafico.py` (`dispersion`, `correlacion`) | Helpers puros sin dependencia de `ParteSemanal` cubiertos por `tests/test_grafico.py`. |
| Helpers de prueba histórica | `tests/conftest.py` (`crear_parte`, `semana`) | Utilizados por `tests/test_panel_diario.py` y `tests/test_evolucion_atleta.py` para demostrar que los flujos diarios ignoran `partes_semanales`. |

---

## 2. Correcciones puntuales y verificación sin JavaScript

1. **Precisión en catálogo de pruebas (`app/services/pruebas.py`):** corregido `precision_texto(clave)` para emitir `0.01 s` y `0.01 m` cuando `decimales(clave) == 2` (`f"0.{'0' * (dec - 1)}1 {u}"`), en lugar de `0.00 s` / `0.00 m`, manteniendo `1 pt (entero)` para combinadas y `1 s (h:mm:ss)` para `21kmarcha`.
2. **Normalización de zonas en formulario histórico (`app/routers/parte.py`, `app/templates/atleta/parte.html`):** `_session_payload` ahora usa `_parse_zonas_form(form)` (admitiendo tanto lista CSV como campos repetidos), `_parse_zonas` normaliza espacios y minúsculas (`.strip().lower()`), y el macro `dato` de `parte.html` recompone `form.getlist('molestia_zona')|join(', ')` al re-renderizar errores 422/409.
3. **Envío completo del parte diario sin JavaScript (`scripts/verificar_indicadores_web.py`):** añadido escenario en Chrome con `javaScriptEnabled: false` para un atleta sin parte del día (`camila_imp04`), comprobando visibilidad nativa `<noscript>` de todos los bloques condicionales, selección de McLean 1–5, `horas_sueno = 7.3`, `entreno_hoy = si`, `velocidad`, `RPE 7`, `55 min`, múltiples zonas (`rodillas`, `pantorrillas`, `otro` + `tendón aquiliano`), dolor/afectación, síntomas, comentarios, redirección `302` a `/parte?ok=1`, persistencia al recargar `/parte` y estado `Parte de hoy cargado` en `/inicio`.

---

## 3. Comparación de indicadores antes y después de la retirada

Se ejecutó un conjunto sintético idéntico (2 atletas activos, 1 `ParteSemanal` histórico con puntuaciones 1/5 y `600 min`, 2 `ParteDiaria` McLean, 1 `ParteDiaria` `historico_1_10` y 1 descanso `0 UA`) antes y después de la retirada:

| Indicador verificado | Antes de la retirada | Después de la retirada | Diferencia |
|---|---|---|---|
| `evolucion_atleta.resumen` (McLean promedio, sueño promedio, entrenamientos, molestias, serie carga) | `20.5`, `7.5`, `2`, `0`, `[300, 0, 200]` | `20.5`, `7.5`, `2`, `0`, `[300, 0, 200]` | `0` (idéntico) |
| `seguimiento_diario.resumen_reportes` (cobertura %, reportes, carga registrada, RPE medio) | `28.6%`, `4`, `920 UA`, `6.0` | `28.6%`, `4`, `920 UA`, `6.0` | `0` (idéntico) |
| `seguimiento_diario` McLean grupal (`suma`, `promedio`) e histórico (`sueno_calidad`) | `21.7`, `4.3`, `8.0` | `21.7`, `4.3`, `8.0` | `0` (idéntico) |
| `seguimiento_diario.resumen_diario_atleta` (observaciones, McLean promedio, sueño) | `3`, `20.5`, `7.5` | `3`, `20.5`, `7.5` | `0` (idéntico) |
| `parte_diaria.aggregate_week_reported` (`carga_semanal`, `dias_reportados`, `dias_con_entreno`) | `None`, `3`, `2` | `None`, `3`, `2` | `0` (idéntico) |
| Conteo e integridad de fila `ParteSemanal` sintética | `1` fila íntegra | `1` fila íntegra | `0` (intacta) |

Adicionalmente, `tests/test_retirada_semanal.py` (`test_aislamiento_e_integridad_del_historial_semanal`) verifica tanto en SQLite como en PostgreSQL 16 que ninguna ruta operativa (`/inicio`, `/mis-datos`, `/cuenta`, `/parte`, `/panel`, `/estadisticas`, `/atletas`, `/atletas/{id}`) expone ni consulta registros de `partes_semanales`, y que todos sus campos, IDs, fechas, escalas 1–5, campos exclusivos (`peso_kg`, `suplementos`, `alimentacion_calidad`, `hidratacion_litros`), `enviado` y FK a `users.id` permanecen intactos.

---

## 4. Verificaciones ejecutadas tras la última edición

| Verificación | Comando | Resultado observado |
|---|---|---|
| **Suite completa en SQLite** (incluyendo las 3 suites de migración SQLite antes excluidas) | `C:\SoftwareBaruc\atletismo\.venv\Scripts\python.exe -m pytest -q` | **685 passed, 51 skipped**, 1 warning (`StarletteDeprecationWarning`) en `145.64s` |
| **PostgreSQL 16 descartable (suite PG de indicadores, vistas, permisos y retirada)** | `.\scripts\verificar_indicadores_pg.ps1 -Python C:\SoftwareBaruc\atletismo\.venv\Scripts\python.exe` | **44 passed, 50 deselected**, 3 warnings en `32.85s` |
| **PostgreSQL 16 descartable (todos los tests `@pytest.mark.pg` del repo, incluyendo cadena Alembic completa y migraciones pendientes)** | `.\scripts\verificar_indicadores_pg.ps1 -Python C:\SoftwareBaruc\atletismo\.venv\Scripts\python.exe -Archivos $allPg -Filtro ''` | **51 passed, 685 deselected**, 8 warnings en `35.79s` |
| **Navegador headless (Chrome vía Playwright CLI)** | `C:\SoftwareBaruc\atletismo\.venv\Scripts\python.exe -m scripts.verificar_indicadores_web` | **Exitoso** (`ATL-IMP-03`, `ATL-IMP-04`, menú `Más` sin JS, `ATL-IMP-06` y envío completo de `/parte` McLean con `javaScriptEnabled: false`) |
| **Semillas en SQLite en memoria** (`seed.py`, `seed_5_atletas.py`) | Ejecución controlada en memoria | `seed.py` cargó `334` partes diarios (`0` semanales nuevos); `seed_5_atletas.py` cargó `70` partes diarios (`0` semanales nuevos) |

---

## 5. Limitaciones y estrategia de recuperación

- **Limitaciones:** todas las verificaciones de base de datos, migraciones y navegador usaron entornos locales aislados (SQLite en memoria y contenedor Docker efímero PostgreSQL 16 sobre loopback) con datos sintéticos; no se consultó la base de producción ni Render/Supabase, ni se integró en `main`.
- **Estrategia de recuperación:**
  1. Como no se modificaron migraciones Alembic ni se alteró el esquema de `partes_semanales`, los registros históricos y sus relaciones en PostgreSQL permanecen intactos.
  2. Ante cualquier regresión funcional en la retirada de código o en el formulario/catálogo, basta revertir el commit de `feat/retirada-semanal` (`git revert <sha>`) sin intervención de esquema ni migraciones destructivas.
  3. Cualquier futura baja física o archivado externo de `partes_semanales` queda fuera de este alcance y requerirá una aprobación separada, respaldo verificable con restauración ensayada, ventana de observación y verificación de ausencia de consumidores externos.
