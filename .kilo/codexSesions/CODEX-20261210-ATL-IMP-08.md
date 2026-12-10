# ATL-IMP-08 · Sesión de implementación

Fecha local del club · 10 de diciembre de 2026

## Acciones

- Worktree aislado en `feat/partes-retroactivos`, desde `2517f8e56af5472495838eeb6b7fd86d80fe8fb8`.
- Selección de fecha en el parte, edición desde Mi evolución y timestamps locales en el detalle docente. El contexto de guardado firma el atleta, la fecha y el ID del registro si existe.
- Se mantuvieron el esquema, las versiones de cuestionario, los bloqueos, la unicidad y la confirmación de descarte de sesiones. Los partes históricos con sesiones y sin planificación se pueden corregir con los datos existentes.

## Verificaciones

- SQLite en memoria: 699 pruebas aprobadas.
- PostgreSQL 16 descartable: 52 pruebas aprobadas entre la suite y la ejecución focalizada de la carrera de inserción directa. Se verificó el conflicto HTTP concurrente y la persistencia de una sola fila.
- Chrome móvil a 390 × 844 con y sin JavaScript: navegación, creación McLean, edición desde evolución, corrección de un registro histórico sin planificación y persistencia en SQLite local.
- Documentación de alcance y comandos en `docs/implementacion/ATL-IMP-08.md`. La publicación se limita a la rama de trabajo, con comprobación del SHA mediante `git ls-remote`.
