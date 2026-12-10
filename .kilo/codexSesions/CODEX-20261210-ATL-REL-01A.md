# ATL-REL-01A · Preparación del candidato

10 de diciembre de 2026, hora del club. Repositorio `angelops1998/atletismo`, worktree aislado en `release/preparacion` desde `7cd34e97a014768fc2e4ee98f9a9d586537dbe57`.

## Acciones

- Revisados ATL-QA-01, ATL-IMP-01 a ATL-IMP-08 y el contexto técnico del proyecto.
- Acotado el desglose semanal a 366 días, con consulta diaria, paginación, detalle y edición retroactiva disponibles.
- Reforzada la validación de la conexión efectiva de las semillas con una marca de aprovisionamiento descartable. El inicializador demo trabaja en una única transacción.
- Reconstruidos y versionados el oráculo de indicadores y sesiones y el ensayo PostgreSQL 16 a partir de la evidencia de ATL-QA-01. Ambos usan datos sintéticos.
- Documentados la revisión objetivo `d7e9f103bc24`, el procedimiento operativo y los criterios en [ATL-REL-01A](../../docs/implementacion/ATL-REL-01A.md).

## Verificaciones

- SQLite con temporal exclusivo: 718 aprobadas, 52 deseleccionadas y 1 advertencia. La ejecución previa falló al limpiar el temporal compartido.
- PostgreSQL 16 local aislado: 52 aprobadas, 718 deseleccionadas y 8 advertencias. Chrome: verificación funcional aprobada.
- Oráculos: `ORACULO_Y_FLUJOS_OK`. Respaldo y restauración: 9 tablas y 8 secuencias verificadas. Semilla: dos ejecuciones y borrado demo en el contenedor efímero, con conservación de los conteos originales tras el borrado.
- Sintaxis PowerShell y validación de espacios en el diff correctas.

## Pendientes de producción

- Inspección autorizada de Supabase y Render, verificación de consumidores externos, prueba de restauración del respaldo real, resolución o aceptación de riesgos de sesión, decisiones de M07 y M08 y autorización de publicación.
- La intervención se limitó a entornos locales sintéticos y a la rama de preparación en GitHub.
