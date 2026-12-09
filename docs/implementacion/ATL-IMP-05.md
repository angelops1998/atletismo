# ATL-IMP-05 · Integridad y permisos

Implementación sobre `67adcacf238dedd790b9aed7db94e1a3d59da1ec`. Se revisaron AUD-01 original en la copia local, [UX-01](../auditorias/UX-01.md), [ATL-IMP-01](ATL-IMP-01.md), [ATL-IMP-02](ATL-IMP-02.md), [ATL-IMP-03](ATL-IMP-03.md) y [ATL-IMP-04](ATL-IMP-04.md). Esta edición pública describe controles y resultados sin incluir detalles operativos de seguridad ni datos reales.

## Contratos aplicados

| Objetivo | Comportamiento |
|---|---|
| M05 · Parte diario | Las escrituras validan titular, vigencia, versión del cuestionario, rangos y condiciones del entrenamiento. Se rechazan los valores booleanos inválidos y los campos singulares repetidos. El contrato vigente conserva las estructuras y las sesiones anteriores. La validación de estructuras separa cantidades enteras de duraciones hasta 24 h y verifica el orden de los intervalos. |
| M05 · Indicadores e historia | Las clasificaciones de entrenamiento solo cuentan en partes que indican entrenamiento. Se conserva el cero en descansos y la carga desconocida cuando falta medición. Las sesiones históricas permanecen separadas. El guardado de observaciones nuevas y sus ediciones aplica el contrato de la versión vigente o histórica que corresponda. |
| M06 · Asistencia | Una fecha ausente, inválida o futura, un estado inesperado, un identificador no habilitado o un campo repetido rechazan la lista completa. Solo la opción explícita «Sin marcar» elimina una marca de asistencia. Los atletas con alta desconocida pueden tomar lista y se identifican como tales. La selección y la escritura se ejecutan en una transacción, con bloqueo de filas en PostgreSQL. |
| B01 · Precisión | Sueño en horas de 0 a 24 con paso de 0,1, equivalente al decimal almacenado. Se admite 7,3 h y se rechaza un valor cuya precisión excede el almacenamiento, sin redondearlo. Molestias, síntomas y comentarios respetan los límites del formulario y del servicio. |
| M08 · Permisos y datos privados | Se mantiene el alcance docente actual y el aislamiento de atletas. Las respuestas dinámicas privadas evitan caché. El alta y el restablecimiento presentan la credencial provisional en una respuesta privada al profesor y mantienen el cambio obligatorio. Se verificó el tratamiento de la sesión durante el cambio de contraseña, el cierre de sesión y la validación CSRF de formularios. Los errores de validación del framework devuelven un mensaje genérico sin repetir valores enviados. |
| Estados temporales | Fecha futura, pre-alta y baja actual se distinguen de ausencia de parte con alta conocida y ausencia con alta desconocida. Las observaciones guardadas siguen legibles con los permisos vigentes. El atleta puede cargar el día actual desde su fecha de alta, o si el alta es desconocida. El tablero excluye el alta desconocida de pendientes nominales, y conserva su recuento aparte. |
| Límites de consulta | Se valida el calendario ISO desde 1900 hasta cinco años después del actual. Los rangos explícitos de ficha y estadísticas admiten hasta 366 días inclusivos. La vista de historial completo de la ficha sigue disponible. Se acotan los identificadores, la paginación, la cantidad de parámetros de comparación, el tamaño de filtros y el tamaño de la consulta. |

## Verificación

- Se probaron envíos válidos e inválidos, atomicidad de asistencia, conservación de partes, precisión decimal, autorización docente, aislamiento por atleta, estados temporales, protección de sesión y límites. Se usaron exclusivamente datos sintéticos.
- SQLite en memoria: 672 aprobadas y 39 deseleccionadas. PostgreSQL 16 descartable: 27 aprobadas y 34 deseleccionadas. Ambas ejecuciones emitieron una advertencia deprecatoria del cliente de pruebas. Incluye solicitudes concurrentes de asistencia y concurrencia previa del parte diario. Las suites se ejecutaron con las fixtures de aislamiento del repositorio.
- Se excluyeron las pruebas de migraciones en las selecciones de verificación. El cambio no contiene DDL ni operaciones sobre una base real.

## Pendientes

El control de integridad cubre las escrituras de la aplicación. Para aplicar garantías equivalentes a escrituras externas directas se necesitarían primero un inventario autorizado de datos existentes y una propuesta de migración aditiva. Su impacto dependería de la compatibilidad con las versiones históricas; un plan de reversión debe retirar únicamente las restricciones nuevas y preservar las filas. No se incluyen migraciones ni se corrigen datos históricos de forma masiva.

La política de acceso del profesor, la retención, la trazabilidad y el ciclo de vida de sesiones en un entorno con varios procesos requieren revisión de producto y operación. El padrón disponible sigue describiendo el estado actual. El sistema carece de datos para reconstruir bajas o actividad histórica.
