# ATL-IMP-08 · Partes diarios retroactivos

Rama `feat/partes-retroactivos` de `angelops1998/atletismo`, basada en `2517f8e56af5472495838eeb6b7fd86d80fe8fb8`.

## Comportamiento

- `/parte` abre el día actual de La Paz. El selector, Anterior, Siguiente, Hoy y los siete días recientes funcionan con enlaces y un formulario GET. Los estados recientes son Registrado, Pendiente y Anterior al alta.
- El atleta activo puede abrir y guardar cualquier fecha de calendario hasta hoy, desde su alta si es conocida. Con alta desconocida conserva el acceso y la fecha de alta queda vacía. El servidor valida la fecha en la consulta y en el guardado.
- Mi evolución incluye Editar junto a cada fecha registrada. La vista carga el cuestionario de la fecha elegida. Un día sin parte abre McLean con las respuestas en blanco. Entrenamiento, molestias y síntomas requieren una respuesta explícita en McLean.
- El encabezado fijo, el botón de envío, la confirmación y las vistas de error del formulario indican la fecha seleccionada. Después de guardar, el sistema vuelve a esa fecha y actualiza sus indicadores. Inicio y Cuenta siguen consultando el día actual.
- En la ficha docente, un parte se identifica como retroactivo si el día local de `enviado` es posterior a la fecha del parte. Se muestran el envío y la última actualización en La Paz. Si todavía no hubo edición, la última actualización muestra la hora de envío. Los ajustes de sesiones o planificación también registran la actualización.

## Integridad del guardado

- El POST exige CSRF y un contexto firmado de 24 horas que vincula al atleta autenticado, la fecha y el ID del parte si ya existía. Comprueba la fecha explícita del formulario antes de leer el parte. Alterar la fecha, reutilizar el contexto con otra cuenta o enviar un contexto inválido impide la escritura. Esta firma puede seguir vigente durante un cambio de día.
- Los tokens de estado, revisión y descarte conservan su propósito y su vigencia. Para editar, el servicio comprueba el estado persistido bajo bloqueo de fila en PostgreSQL. La restricción única por atleta y fecha resuelve carreras de alta. Si el estado cambió, el flujo devuelve 409 y permite revisar el parte de esa fecha.
- Los partes existentes conservan su versión de cuestionario. Un parte histórico con sesiones realizadas puede corregirse aunque carezca de planificación. Las sesiones siguen sujetas a las reglas de conservación y confirmación de descarte. Los días sin parte siguen siendo huecos en el historial. Se reutilizó el esquema existente.

## Verificación

| Comprobación | Evidencia |
| --- | --- |
| SQLite | 699 pruebas aprobadas. `tests/test_partes_retroactivos.py` cubre creación, corrección, límites de fecha, alta desconocida, contexto manipulado, aislamiento, cambio de día a las 00:00 en La Paz, conflictos, sesiones históricas, indicadores y timestamps docentes. |
| PostgreSQL 16 descartable | 52 pruebas aprobadas en dos ejecuciones. La suite ejecutó 51 y una ejecución focalizada cubrió la carrera de inserción SQL directa tras restituir su marca `pg`. Los contenedores fueron temporales, con puerto de loopback. La carrera HTTP de una fecha anterior produjo un 302 y un 409, con una sola fila persistida. Una edición obsoleta posterior conservó la escritura ganadora. |
| Chrome móvil | Dos contextos a 390 × 844, con y sin JavaScript, usando SQLite en memoria y cuentas sintéticas. Se comprobaron la navegación, los estados recientes, el encabezado fijo, el cambio de Pendiente a Registrado, el acceso vía Editar y la persistencia de las correcciones McLean e histórica. El parte histórico conservó su sesión y su planificación vacía. Hoy siguió pendiente y la página no presentó desborde horizontal. |

```powershell
.\.venv\Scripts\python.exe -m pytest -q -m 'not pg'
.\scripts\verificar_indicadores_pg.ps1 -Archivos @('tests') -Filtro ''
```
