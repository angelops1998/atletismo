# ATL-REL-01A · Candidato de producción

Repositorio `angelops1998/atletismo`. Rama `release/preparacion`, creada desde `7cd34e97a014768fc2e4ee98f9a9d586537dbe57`. Fecha del club 10 de diciembre de 2026.

**Dictamen.** Candidato técnico preparado para revisión. El pase a producción queda bloqueado por la inspección efectiva de Supabase y Render, la restauración del respaldo real, el tratamiento acordado de los riesgos de sesión, las decisiones M07 y M08 y la autorización de publicación. La revisión Alembic exigida por el candidato es `d7e9f103bc24`. El SHA a auditar es el commit publicado en la rama de preparación.

## Contenido del candidato

- En períodos de hasta 366 días inclusive, se calcula y muestra la carga de cada semana de lunes a domingo. Cuando la ficha completa de un atleta abarca más de 366 días, se omite el desglose semanal y se indica cómo consultarlo con un filtro acotado. La ficha sigue mostrando cobertura, carga diaria, gráficos, paginación y detalle, incluso para registros de `0001-01-01`. El límite se aplica al cálculo semanal. El costo del historial y sus métricas diarias continúa dependiendo de las observaciones efectivas.
- En PostgreSQL, las semillas requieren que la URL sea local y que la conexión efectiva confirme nombre, motor y marca de descartabilidad. El iniciador asigna la marca solo al aprovisionar una base local nueva o un contenedor con volumen nuevo. Las bases demo anteriores sin marca quedan preservadas. Para continuar usando la demo se necesita un destino aislado recién aprovisionado. El reinicio de datos de `seed_demo.py` se confirma en una sola transacción.
- Se reconstruyeron los oráculos y el ensayo de respaldo a partir de [ATL-QA-01](ATL-QA-01.md) y su acta. Los archivos efímeros de la ejecución original no estaban en el historial Git accesible ni en el worktree de QA. Los scripts nuevos comparten un escenario sintético que puebla las ocho tablas de aplicación. El oráculo usa SQLite en memoria. El ensayo restaura PostgreSQL 16 en una segunda base nueva del mismo contenedor efímero y valida la revisión, el inventario, las filas y las secuencias.
- Se contrastaron ATL-IMP-01 a ATL-IMP-08, en particular los indicadores diarios de [ATL-IMP-03](ATL-IMP-03.md), los permisos de [ATL-IMP-05](ATL-IMP-05.md), la cobranza de [ATL-IMP-06](ATL-IMP-06.md), el archivo semanal de [ATL-IMP-07](ATL-IMP-07.md) y la edición retroactiva de [ATL-IMP-08](ATL-IMP-08.md).

## Criterios de aceptación

- La ficha docente conserva el historial paginado, el detalle y las métricas diarias. Cuando el intervalo supera 366 días, la vista omite el desglose semanal y permite recuperarlo mediante un filtro acotado. El registro retroactivo conserva sus reglas de elegibilidad.
- Las semillas requieren una marca de base descartable comprobada sobre la conexión efectiva antes de escribir. El iniciador solo asigna la marca al crear almacenamiento nuevo.
- Los oráculos se ejecutan sobre datos sintéticos en memoria. El ensayo de respaldo crea PostgreSQL 16 local aislado, comprueba restauración de todas las tablas y continuidad de secuencias, y descarta la instancia.
- El candidato se verifica con SQLite, PostgreSQL y navegador. La publicación de rama va precedida de la revisión del diff. El pase a producción requiere autorización y resolución de los bloqueos operativos.

## Evidencias reproducibles

Ejecutar desde el worktree con Python del entorno virtual del proyecto. En Windows, elegir un directorio temporal nuevo y exclusivo para pytest. El ensayo PostgreSQL requiere Docker local e imagen `postgres:16` disponible. El recorrido web requiere Chrome y Playwright CLI.

```powershell
$Python = 'C:/SoftwareBaruc/atletismo/.venv/Scripts/python.exe'
$atlTmp = Join-Path $env:TEMP ('atletismo-rel-sqlite-' + [guid]::NewGuid().ToString('N'))
& $Python -m pytest -q -m 'not pg' --basetemp $atlTmp
.\scripts\verificar_indicadores_pg.ps1 -Python $Python -Archivos @('tests') -Filtro ''
& $Python -m scripts.verificar_indicadores_web
& $Python -m scripts.qa_oracle_check
& $Python -m scripts.qa_backup_restore
```

| Comprobación | Evidencia |
| --- | --- |
| SQLite en memoria | 718 aprobadas, 52 deseleccionadas y 1 advertencia en 157.08 s. En la primera ejecución todos los casos llegaron al 100 %, pero pytest devolvió error durante la limpieza de `pytest-current` en Windows. La repetición con `--basetemp` exclusivo terminó con código 0. |
| PostgreSQL 16 | 52 aprobadas, 718 deseleccionadas y 8 advertencias en 45.02 s. Incluye la cadena Alembic, concurrencia, permisos e integridad del archivo semanal. |
| Chrome | Pasó el recorrido de ATL-IMP-03, ATL-IMP-04, ATL-IMP-06 y ATL-IMP-08 en móvil y escritorio, con y sin JavaScript en los flujos documentados por el script. |
| Oráculos | `ORACULO_Y_FLUJOS_OK`. Cobertura 3/6, una alta desconocida, McLean 19, sueño 7,4, carga diaria registrada 300 UA y sesión histórica 999 UA por separado. Progreso de marcas 5 % y 10 %. Verificados el contrato vigente de cobranza, CSRF, cambio obligatorio, invalidación de la sesión anterior, cierre en el navegador, estado inactivo, restricción por rol, cabeceras privadas y ausencia de consultas operativas al archivo semanal. |
| Respaldo sintético | `RESPALDO_Y_RESTAURACION_PG16_OK (9 tablas, 8 secuencias)`. Igualdad de filas y columnas, claves, índices y estado de validación de CHECK por nombre. Se verificó el siguiente valor de las ocho secuencias. La prueba también constató el rechazo de una base local del mismo nombre sin marca y la aceptación de la base nueva marcada. |
| Semilla de demostración | En PostgreSQL 16 sintético se ejecutó dos veces, se verificaron conteos estables y se borraron los datos demo, con vuelta a los conteos previos en las ocho tablas de aplicación. La rama nativa del iniciador y su aprovisionamiento Docker completo se comprobaron por sintaxis e inspección. |

## Autenticación y sesiones

| Riesgo pendiente | Evidencia y criterio para el pase |
| --- | --- |
| Límite de intentos por proceso | `app/routers/auth.py` cuenta 8 intentos por IP e identificador durante 15 minutos en memoria. El Blueprint declara dos workers. El contador se reparte y se reinicia con los procesos. `_MAX_CLAVES` desencadena limpieza de entradas caducadas y la cantidad de claves vigentes puede superar el umbral. Verificar la cadena de proxies y controlar el límite en todo el servicio mediante un mecanismo compartido o perimetral comprobado. Si se difiere, registrar aceptación, responsable y fecha de revisión. |
| Sesión persistente tras el cierre | El cierre elimina la cookie local. El servidor acepta una copia de un JWT válido hasta su vencimiento mientras conserve la huella de contraseña. El valor declarado es de 60 días con renovación deslizante y sin vencimiento absoluto adicional. La baja bloquea rutas protegidas. Una reactivación con la misma contraseña puede admitir tokens no vencidos. Definir revocación, vigencia por rol, ventana máxima y respuesta a incidentes. Documentar cualquier aceptación temporal antes del pase. |
| Controles de borde y respuesta | Confirmar en Render HTTPS, `HTTPS_ONLY=true` y las banderas de cookies, identidad del proxy que aporta la IP, tiempo efectivo de sesión y protección de secretos. La rotación de `SECRET_KEY` invalida las sesiones de todo el club. Un cambio o restablecimiento de contraseña invalida los JWT de esa cuenta. Las dos operaciones tienen alcances distintos y requieren coordinación. |

## Decisiones de negocio pendientes

| Hallazgo | Decisión indispensable |
| --- | --- |
| M07 · Cobranza | El responsable de cobranza debe definir si el indicador refleja el período de cuota o la fecha de caja y cómo incide la fecha seleccionada en el panel. También debe definir cohortes y corte de altas y bajas, cuota aplicable al período y tratamiento de pagos parciales, excedentes y ajustes. Debe aprobar ejemplos con un pago parcial, un pago atrasado y una baja. El candidato conserva el contrato vigente, incluido que una fila de pago cubre el período aunque el monto sea parcial. |
| M08 · Privacidad docente | El club debe aprobar el acceso al padrón activo e inactivo, partes, pagos, observaciones médicas y contactos de emergencia. Debe decidir si limita por rol, atleta o finalidad, quién puede ver o exportar cada dato, cuánto tiempo se conserva, qué lecturas se auditan y quién revisa los accesos. El candidato conserva el rol docente amplio y el aislamiento de atletas. |

## Procedimiento posterior a ATL-REL-01A

Cada etapa requiere un responsable identificado. La inspección de solo lectura, el respaldo real, cualquier migración, la integración y el despliegue requieren las respectivas autorizaciones. Registrar fecha, revisiones, SHA, resultados y decisiones en un registro de acceso restringido. Mantener cadenas de conexión, credenciales y datos personales fuera de Git, chat y logs compartidos.

### 1. Inspección de Supabase de solo lectura

1. Confirmar proyecto, entorno y región con el propietario. Corroborar la referencia y el destino por el panel de Supabase y el perfil de conexión aprobado. Usar credenciales de solo lectura ya autorizadas, TLS verificado y conexión directa o pooler de sesión según la conectividad. Un nombre de base como `postgres` se comparte entre proyectos. [Conexiones de Supabase](https://supabase.com/docs/guides/database/connecting-to-postgres).
2. Desde una sesión administrativa aislada, ejecutar `psql -X -v ON_ERROR_STOP=1 -d "service=atletismo-inspeccion"` con el perfil configurado por el operador y empezar con este bloque. Si la tabla falta, es inaccesible o el destino no coincide con el inventario, detener la comprobación y registrar el bloqueo.

   ```sql
   BEGIN READ ONLY;
   SET LOCAL statement_timeout = '15s';
   SHOW transaction_read_only;
   SELECT current_database(), current_user, current_setting('server_version');
   SELECT to_regclass('public.alembic_version'), to_regclass('public.partes_semanales');
   ROLLBACK;
   ```

3. Si ambas tablas existen y el destino se confirmó, abrir otra transacción de solo lectura y registrar la revisión y las dependencias visibles.

   ```sql
   BEGIN READ ONLY;
   SET LOCAL statement_timeout = '15s';
   SELECT version_num FROM public.alembic_version ORDER BY version_num;
   SELECT view_schema, view_name
   FROM information_schema.view_table_usage
   WHERE table_schema = 'public' AND table_name = 'partes_semanales';
   SELECT schemaname, matviewname
   FROM pg_catalog.pg_matviews
   WHERE definition ILIKE '%partes_semanales%';
   SELECT routine_schema, routine_name
   FROM information_schema.routines
   WHERE routine_definition ILIKE '%partes_semanales%';
   ROLLBACK;
   ```

4. Contrastar tablas, FKs, índices, CHECK, secuencias, extensiones, RLS y permisos de los roles efectivos con el esquema ensayado. Revisar trabajos, integraciones, exportaciones y logs autorizados con sus responsables. Los catálogos solo muestran lo que el rol puede ver y las referencias externas o dinámicas pueden requerir inventario adicional. Dejar asentada la revisión inicial. Cero revisiones, múltiples revisiones, discrepancias de esquema o consumidores sin responsable bloquean el pase hasta que se resuelvan.

### 2. Respaldo y restauración aislada

1. Acordar ventana, pérdida de datos tolerable (RPO), tiempo de recuperación (RTO), retención y acceso al respaldo. Inventariar el esquema de aplicación, roles, permisos, políticas, extensiones, almacenamiento y servicios externos usados. Definir qué cubre el respaldo lógico y cómo se recupera lo que queda fuera. Si se necesita una referencia exacta previa al corte, detener escrituras autorizadamente o comparar contra la misma instantánea. [Respaldos gestionados y PITR](https://supabase.com/docs/guides/platform/backups).
2. Crear un archivo cifrado o guardarlo en un volumen cifrado con acceso restringido, usando un cliente compatible con la versión observada. Si el inventario confirma que el esquema de la aplicación es `public`, el patrón es `pg_dump -Fc --schema=public --file=RUTA_PROTEGIDA -d "service=atletismo-respaldo"`. Ampliar el conjunto autorizado para incluir dependencias y objetos grandes si el inventario lo exige. Registrar checksum SHA-256, fecha, revisión inicial, tablas, salida, versión de herramientas y alcance. Incluir los roles, permisos y objetos administrados mediante su mecanismo aprobado. [PostgreSQL pg_dump](https://www.postgresql.org/docs/16/app-pgdump.html).
3. Verificar checksum y `pg_restore --list`. Restaurar en una base vacía de una instancia independiente con versión y extensiones compatibles, acceso restringido y tráfico de salida bloqueado hacia servicios reales. Confirmar el destino por una segunda fuente antes de ejecutar `pg_restore --single-transaction --exit-on-error -d "service=atletismo-restauracion-aislada" RUTA_PROTEGIDA`. Resolver previamente roles y propietarios. Si se usan `--no-owner` o `--no-acl`, reconstruir y comprobar esos permisos por separado antes de aceptar el ensayo. [PostgreSQL pg_restore](https://www.postgresql.org/docs/16/app-pgrestore.html).
4. Comparar esquema, revisión, conteos, comprobaciones de datos, claves, restricciones, índices y estados de secuencia con la referencia del respaldo. Probar escrituras y continuidad de identificadores exclusivamente en el destino aislado. Medir tiempo de restauración y verificar si cumple el RTO. Preservar evidencia de que el destino restaurado puede operar con un código compatible.

### 3. Comprobación de Render y publicación

1. Consultar en Render, con acceso autorizado de solo lectura, servicio, región, repositorio, rama, SHA vivo, Python, build, predeploy, start, workers, salud, Auto-Deploy, Auto Sync del Blueprint y disparadores externos. Verificar cómo se identifica la base sin mostrar valores secretos. El Blueprint versionado declara `main`, instalación de dependencias en build, dos workers y salud en `/`. Confirmar la configuración efectiva. [Despliegues de Render](https://render.com/docs/deploys).
2. Auditar el SHA candidato en GitHub. Verificar el arranque y los flujos en un entorno aislado configurado como el objetivo, incluido login, sesión, CSRF, roles y acceso a registros históricos. Confirmar que el despliegue anterior y el candidato pueden convivir con el esquema objetivo durante el corte. Antes de integrar, coordinar Auto-Deploy, Auto Sync y otros disparadores para que el cambio de Git y la migración tengan controles independientes.
3. Si la revisión real ya es `d7e9f103bc24` y el inventario coincide, documentar la compatibilidad. Si es una revisión anterior conocida, ensayar la ruta desde esa revisión sobre la restauración aislada. Solo con autorización expresa y respaldo restaurable, aplicar `alembic upgrade d7e9f103bc24` desde la sesión administrativa destinada a esa base y verificar el resultado de solo lectura. Una revisión desconocida o un esquema incompatible requiere diagnóstico y un plan aprobado antes de continuar.
4. Con los criterios y decisiones anteriores cerrados, integrar mediante el flujo de Git autorizado. Comparar el árbol de la integración con el candidato auditado y registrar el SHA resultante. Autorizar y desplegar ese SHA exacto. Validar estado de Render, SHA vivo, errores de arranque, revisión efectiva y salud HTTP. `/` comprueba disponibilidad básica. Completar el control funcional con cuentas aprobadas y lecturas autorizadas, incluyendo autenticación, permisos y flujo privado. Mantener observación durante la ventana acordada. [Controles de salud de Render](https://render.com/docs/health-checks).

### 4. Recuperación

1. Ante un fallo de aplicación, detener el pase y preservar evidencias. Usar un despliegue anterior con compatibilidad de esquema ya comprobada o aplicar una corrección hacia adelante. Tras el rollback de código, verificar SHA, configuración efectiva, salud, revisión y flujos. Comprobar Auto-Deploy y demás disparadores para evitar reintroducir el despliegue fallido. [Rollback de Render](https://render.com/docs/rollbacks).
2. Ante corrupción o una migración fallida, contener escrituras con autorización, preservar el estado del incidente y recuperar en otro destino aislado a partir del respaldo o PITR aprobado. Cuantificar transacciones posteriores al punto recuperado y acordar reconciliación y pérdida aceptada antes de promover. Mantener la base original disponible para diagnóstico con acceso controlado.
3. Las revisiones `f2a7c94b1d30`, `b395c7281e4a`, `c6d8e9f102ab` y `d7e9f103bc24` bloquean downgrades que perderían información. La recuperación se realiza sobre un esquema compatible o por restauración verificada. `alembic_version` es evidencia de estado y solo la modifica el flujo autorizado de Alembic.
