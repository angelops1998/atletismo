# ATL-QA-01 · Validación integral y dictamen de calidad

- **Repositorio:** `angelops1998/atletismo`
- **Rama:** `qa/validacion-integral` (worktree aislado sobre `46a2c0a740cf96d76786e2a9620997a8693415ac`, `ATL-IMP-08`)
- **Fecha local de ejecución:** 10 de diciembre de 2026 (`America/La_Paz`)
- **Referencias revisadas:** [AUD-01](../auditorias/AUD-01.md), [UX-01](../auditorias/UX-01.md) y [ATL-IMP-01](ATL-IMP-01.md)–[ATL-IMP-08](ATL-IMP-08.md)

---

## 1. Dictamen

| Ámbito evaluado | Dictamen | Alcance y condiciones |
|---|---|---|
| **Calidad técnica y funcional (`qa/validacion-integral`)** | **APTO** | Subsanados los 7 defectos identificados; **708/708** pruebas SQLite y **52/52** pruebas PostgreSQL 16 (migraciones y concurrencia) aprobadas; navegador Chrome (móvil y escritorio, con y sin JS) verificado; oráculos independientes y ensayo `pg_dump`/`pg_restore` sobre datos sintéticos exitosos. |
| **Despliegue directo a producción sin verificación previa** | **NO APTO (bloqueado)** | No se accedió a bases reales ni a Render/Supabase. El pase a producción permanece bloqueado hasta levantar los requisitos operativos previos detallados en la sección 5. |

---

## 2. Correcciones implementadas en `qa/validacion-integral`

1. **Dependencia del calendario en pruebas de retirada semanal (`tests/test_retirada_semanal.py`):**
   - `test_aislamiento_e_integridad_del_historial_semanal` fijaba registros en `hoy - 2`, `hoy - 1`, `hoy` y los comparaba con `lunes_de(hoy)`, fallando los lunes y martes al cruzar de semana. Se fijó el reloj de prueba (`tiempo.ahora` en jueves `2026-12-10`) y se añadió aserción explícita sobre la frontera de semana anterior (`2026-11-30`).
2. **Instrumentación SQL para acreditar el aislamiento semanal (`tests/test_retirada_semanal.py`):**
   - Se incorporó un listener `before_cursor_execute` sobre `db.get_bind().engine` (ejecutado tanto en SQLite como en PostgreSQL 16) durante las rutas de atleta (`/inicio`, `/mis-datos?dias=7`, `/cuenta`, `/parte`, `/parte?fecha=...`), rutas docentes (`/panel`, `/estadisticas`, `/atletas`, `/atletas/{id}`, `/asistencia`, `/marcas`, `/pagos`) y servicios diarios, verificando `len(sql_ejecutado) > 0` y cero referencias a `partes_semanales`.
3. **Protección de semillas frente a bases no descartables (`scripts/seed.py`, `scripts/seed_5_atletas.py`, `tests/test_demo_environment.py`):**
   - Ambos scripts validan ahora la URL con `parse_and_validate_database_url` antes de abrir sesión y ejecutan `validate_before_write(db, settings.database_url)` antes de cualquier lectura, inserción o borrado (`limpiar(db)` también exige la validación). Se agregaron pruebas automatizadas que confirman el fallo cerrado ante URLs de producción, Supabase, bases distintas de `atletismo_demo` y SQLite.
4. **Compatibilidad del script de navegador con el flujo retroactivo y pruebas reproducibles de `ATL-IMP-08` (`scripts/verificar_indicadores_web.py`):**
   - Se corrigió el selector del botón de envío (`form[method="post"][action="/parte"] button[type=submit]` frente al nuevo formulario GET de fecha), la URL de redirección (`**/parte?fecha=<hoy>&ok=1`) y el texto de confirmación (`Ya cargaste el parte de este día. Si algo cambió, corregilo y volvé a guardar.`).
   - Se versionó la **Fase 3 (`ATL-IMP-08`)** en el mismo script verificando en Chrome (`390×844` y `1440×900`, con y sin JavaScript): estados de la tira de 7 días (`Pendiente`, `Registrado`, `Anterior al alta`), creación retroactiva sin alterar el pendiente de hoy en `/inicio`, navegación por `Editar` desde `/mis-datos`, ausencia de enlace de edición en registros `pre_alta`, corrección de un parte `historico_1_10` incompleto sin JavaScript y vista docente con `Registro retroactivo` sin desbordes horizontales.
5. **Edición de registros históricos incompletos sin inventar mediciones, sesiones ni planificación (`app/services/parte_diaria.py`, `tests/test_partes_retroactivos.py`):**
   - En `save_daily_record`, cuando un registro existente ya tiene `entreno_hoy=True` sin `sesiones` ni `entrenamiento_principal` (histórico `historico_1_10` incompleto), se permite editar y guardar sus campos sin exigir inventar mediciones (`rpe_diario`, `duracion_total_min`, `tipo_entrenamiento_diario`), sesiones ni planificación, manteniendo intacta la exigencia en altas nuevas, al pasar de descanso a entrenamiento o al intentar eliminar la última sesión sin planificación.
6. **Consistencia entre fechas admitidas por registro y filtros docentes (`app/services/fechas_registro.py`, `app/routers/atletas.py`, `app/routers/panel.py`, `app/routers/asistencia.py`, `app/templates/panel/panel.html`, `app/templates/panel/asistencia.html`, `app/templates_config.py`):**
   - Se conserva la edición retroactiva en `/parte` sin límite móvil de antigüedad (`fecha_alta` si es conocida, o `date.min` = `0001-01-01` si es desconocida).
   - Se alineó `fecha_consulta` (filtros docentes `/panel`, `/atletas`, `/atletas/{id}`, `/estadisticas`, `/asistencia`) y `completar_rango` para admitir `0001-01-01` hasta `hoy().year + 5`, conservando `ANIO_MINIMO = 1900` en el alta/edición de `fecha_alta` y en `cobro_desde` (`fecha_razonable`), protegiendo la navegación anterior/siguiente y `fecha_corta` en fechas extremas.
7. **Enlaces de edición de registros y días no elegibles (`app/services/evolucion_atleta.py`, `app/routers/panel.py`, `app/routers/cuenta.py`, `app/templates/atleta/mis_datos.html`, `app/templates/atleta/inicio.html`):**
   - `evolucion_atleta.resumen` marca `editable` mediante `estado_fecha(atleta, parte.fecha, hoy_local) in ("aplicable", "alta_desconocida")`; `mis_datos.html` omite el enlace `Editar` para registros `pre_alta`, futuros o de baja, y tanto `inicio.html` como `mis_datos.html` ocultan la acción `Cargar el parte de hoy` cuando el atleta aún no alcanza su `fecha_alta`.

---

## 3. Evidencias de verificación tras la última edición

| Verificación | Comando / método | Resultado observado |
|---|---|---|
| **Suite completa SQLite** (incluye migraciones SQLite `test_duracion_migracion.py`, `test_rpe_diario_migracion.py`, `test_mclean_esquema_migracion.py` y `test_partes_retroactivos.py`) | `C:\SoftwareBaruc\atletismo\.venv\Scripts\python.exe -m pytest -q -m "not pg"` | **708 passed, 52 deselected**, 1 warning (`StarletteDeprecationWarning`) en `166.98s` |
| **Suite completa PostgreSQL 16** (contenedor Docker `postgres:16` efímero sobre `127.0.0.1`, incluye cadena Alembic y concurrencia) | `.\scripts\verificar_indicadores_pg.ps1 -Python C:\SoftwareBaruc\atletismo\.venv\Scripts\python.exe -Archivos @('tests') -Filtro ''` | **52 passed, 708 deselected**, 8 warnings (`StarletteDeprecationWarning` y `alembic.config`) en `41.84s` |
| **Navegador real (Chrome vía Playwright CLI)** | `C:\SoftwareBaruc\atletismo\.venv\Scripts\python.exe -m scripts.verificar_indicadores_web` | **Exitoso** en `40s`: `ATL-IMP-03`, `ATL-IMP-04`, menú `Más` sin JS, `ATL-IMP-06`, envío McLean sin JS y flujo retroactivo `ATL-IMP-08` (JS y sin JS, `390×844` y `1440×900`, cero desbordes horizontales) |
| **Oráculos independientes y matriz de sesión/seguridad** | Ejecución controlada con datos sintéticos frente a `seguimiento_diario`, `evolucion_atleta`, `resumen_marcas`, `cobranza` y `TestClient` | **Exitoso (`ORACULO_Y_FLUJOS_OK`)**: cobertura nominal `3/6` (`50.0%`), `sin_alta_conocida=1`, McLean `19.0`, sueño `7.4`, carga `300 UA` (histórico sin medición y sesión `999` separados), progreso `100m` `+5.0%` y `largo` `+10.0%`, cambio obligatorio de contraseña, invalidación de JWT anterior por `huella_password`, logout, rechazo a inactivo (`401`), bloqueo de atleta en rutas docentes (`403`), `Cache-Control: private, no-store` y ausencia de `partes_semanales` |
| **Esquema real PG 16, respaldo y restauración** | Migración `alembic upgrade head` + `pg_dump -Fc` + `pg_restore` entre dos bases efímeras en `postgres:16` | **Exitoso (`RESPALDO_Y_RESTAURACION_PG16_OK`)**: igualdad exacta fila por fila y columna por columna en las 9 tablas, `verificar_revision_esquema` válido (`d7e9f103bc24`) y continuidad de secuencias tras restauración |

---

## 4. Esquema real observado en PostgreSQL 16 (`d7e9f103bc24`)

El arranque productivo exige `ESQUEMA_REQUERIDO = "d7e9f103bc24"` (`app/database.py`), validado sobre PostgreSQL 16 tras aplicar las 10 revisiones Alembic (`d61e48816ec5` → `d7e9f103bc24`):

| Tabla | Columnas | Claves foráneas | Restricciones e índices destacados |
|---|---|---|---|
| `alembic_version` | 1 | — | Revisión actual `d7e9f103bc24` |
| `users` | 20 | — | Índices `ix_users_email`, `ix_users_id`, `ix_users_username` |
| `partes_semanales` | 24 | `atleta_id → users` (`CASCADE`) | Única `uq_parte_atleta_semana`; índices `ix_partes_semana`, `ix_partes_semanales_atleta_id` (tabla histórica preservada e inalterada) |
| `partes_diarios` | 29 | `atleta_id → users` (`CASCADE`) | Única `uq_parte_diaria_atleta_fecha`; 12 `CHECK` (`version_bienestar`, rangos `1–10`, `1–5`, `horas_sueno 0–24`, `molestia_dolor`, `afecta_entrenamiento`, `duracion_total_min 1–1440`, `rpe_diario 1–10`, `tipo_entrenamiento_diario`); `molestia_zona` usa `ARRAY(String)` en PG y `JSON` en SQLite |
| `entrenamientos_principales` | 12 | `parte_diaria_id → partes_diarios` (`CASCADE`) | Única `entrenamientos_principales_parte_diaria_id_key`; 5 `CHECK` de tipo, cantidades y orden de intervalos |
| `sesiones_entrenamiento` | 10 | `parte_diaria_id → partes_diarios` (`CASCADE`) | 5 `CHECK` (`duracion_min > 0`, `tipo_duracion`, `rpe 1–10`, `carga_sesion >= 0`, `tipo_entrenamiento`); índice `ix_sesiones_entrenamiento_parte_diaria` |
| `marcas` | 11 | `atleta_id → users` (`CASCADE`) | Índices `ix_marcas_atleta_id`, `ix_marcas_fecha`, `ix_marcas_prueba` |
| `asistencias` | 6 | `atleta_id → users` (`CASCADE`) | Única `uq_asistencia_atleta_fecha`; índices `ix_asistencias_atleta_id`, `ix_asistencias_fecha` |
| `pagos` | 8 | `atleta_id → users` (`CASCADE`) | Única `uq_pago_atleta_periodo`; índices `ix_pagos_atleta_id`, `ix_pagos_periodo` |

---

## 5. Bloqueos de producción, M07, privacidad docente y recuperación

### Bloqueos de producción (pendientes fuera del repositorio)
1. **Revisión efectiva de Supabase sin comprobar:** `app/database.py` exige `d7e9f103bc24` al arrancar y `render.yaml` no ejecuta Alembic en `buildCommand`. Antes de desplegar código nuevo debe verificarse por solo lectura qué revisión tiene aplicada la base real y ejecutar `alembic upgrade head` manualmente si está atrasada, previo respaldo.
2. **Consumidores externos de `partes_semanales`:** no se comprobó si existen consultas externas, vistas o exportaciones sobre `partes_semanales` en Supabase; su tabla y datos permanecen intactos.
3. **Limitador de login en memoria y workers múltiples:** `render.yaml` define `--workers 2` y `app/routers/auth.py` mantiene `_fallos` en memoria por proceso; el límite por IP+usuario no es compartido entre workers.
4. **Revocación de JWT al cerrar sesión:** `POST /auth/logout` elimina la cookie `access_token` en el navegador, pero no mantiene lista de revocación en servidor si un token fue extraído antes (el cambio de contraseña sí invalida tokens previos mediante `huella_password`).

### M07 (Cobranza)
- Se mantiene documentado y sin alteración silenciosa del contrato financiero: `cobranza.resumen_club` suma `Pago.monto` por **período cubierto** del mes en curso sobre todo el padrón histórico (incluyendo bajas) sin filtrar por fecha efectiva de pago (flujo de caja), mientras lo esperado suma `cuota_mensual` vigente de atletas activos hoy sin acotar por `cobro_desde`. En `estado_cuenta`, cualquier fila en `pagos` para un período marca ese mes como cubierto aunque el monto abonado difiera de la cuota actual (p. ej. pago parcial de `50` sobre cuota `150` cubrió el período en el ensayo de oráculo). Requiere definición de negocio antes de modificar fórmulas.

### Privacidad docente (M08)
- El rol `profesor` conserva acceso completo al padrón activo e inactivo, fichas clínicas (`observaciones_medicas`, `contacto_emergencia`), partes diarios, marcas, asistencias y pagos; no existe un tercer rol administrativo ni registro de auditoría de lecturas docentes.
- Todas las respuestas no estáticas emiten `Cache-Control: private, no-store`, las contraseñas provisorias se muestran una sola vez al profesor tras el alta o restablecimiento, y los atletas quedan aislados por su ID autenticado (`403` ante cualquier ruta docente o acceso cruzado).

### Estrategia de recuperación
1. **Respaldo previo obligatorio:** antes de cualquier cambio en producción, generar respaldo consistente con `pg_dump -Fc` (procedimiento validado en PG 16 con restauración íntegra a base limpia y conservación de secuencias).
2. **Sin downgrades destructivos:** las revisiones `f2a7c94b1d30`, `b395c7281e4a`, `c6d8e9f102ab` y `d7e9f103bc24` bloquean explícitamente `downgrade()` para impedir pérdida de respuestas McLean o mediciones diarias; no sortear ese bloqueo ni alterar `alembic_version` a mano.
3. **Recuperación hacia adelante o restauración verificada:** ante un incidente de aplicación, desplegar una corrección compatible hacia adelante sobre `d7e9f103bc24` o revertir únicamente el código compatible con ese esquema; ante corrupción lógica, restaurar el respaldo `pg_dump -Fc` en una base aislada, verificar conteos, `alembic_version` y secuencias, y validar con autorización expresa antes de promover.
