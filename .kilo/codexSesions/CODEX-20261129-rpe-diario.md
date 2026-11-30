# RPE diario

- Base verificada: origin/main y main en 5b29e09e7bdac52af8c22a385137663038bf6978. Rama: codex/rpe-diario.
- Selector RPE 1–10 sin valor inicial, obligatorio al entrenar, NULL al descansar. Ediciones de McLean anteriores entrenados requieren RPE; la migración no rellena datos antiguos.
- Migración aditiva c6d8e9f102ab, restricción de rango y actualización del control de revisión de arranque. Sesiones históricas intactas.
- Serialización y huellas de edición/revisión incluyen RPE. Ficha y estadísticas lo muestran separado del RPE de sesiones; los NULL no se promedian.
- Pruebas focalizadas originales: 37 aprobadas; RPE/esquema: 73 aprobadas. Nuevas pruebas finales: 26 aprobadas, 1 omitida.
- Suite final: 680 aprobadas, 17 omitidas, 1 advertencia de deprecación Starlette/httpx. Una primera ejecución falló por preparar SQLite con una migración antigua exclusiva de PostgreSQL; se corrigió la preparación y se repitió la suite completa.
- node --check app/static/js/main.js y git diff --check sobre app/tests/alembic: correctos.
- Pendiente: ejecutar la prueba de migración PostgreSQL aislada; Docker inicialmente no estaba iniciado y, después de iniciarlo el usuario, su API rechazó el acceso de esta sesión. No se creó ni conectó ninguna base PostgreSQL. No se omitieron los controles de aislamiento.
- Se conservaron los archivos sin seguimiento preexistentes. La actualización local desde main encontró acceso restringido a .env.example: su copia de trabajo quedó sin sincronizar y aparece modificada frente a la nueva base; se excluye del commit. No se leyó su contenido ni se modificaron secretos.
- Solo commit local. Sin push, despliegues ni acceso a Render, Supabase o producción.
