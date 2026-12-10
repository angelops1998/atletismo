# ATL-UX-02 · Interacciones Delta

10 de diciembre de 2026. Rama `feat/parte-diario-ux`, base `6c038405c1c4a90963b6dcaf8de76bd2b80ebfba`.

## Cambios

- Confirmación dominical en dos pasos al cambiar a Sí, con la fecha seleccionada del club. Cancelar o pulsar Escape restaura el estado anterior, incluso una respuesta vacía. La carga inicial y una respuesta Sí ya guardada no abren el diálogo.
- Estimación visual de RPE por duración. El guardado y la carga registrada siguen a cargo del servidor.
- Confirmaciones de parte y asistencia con movimiento opcional. La semana completa se comprueba de lunes a domingo y cuenta también los descansos. El récord personal requiere una mejora estricta desde la primera marca comparable, según el sentido de la prueba.
- Componentes, textos y animaciones compartidos. Ruta inexistente con estado HTTP 404, motivo deportivo y un detalle opcional accesible por teclado. Formularios y mensajes esenciales disponibles sin JavaScript.

## Verificaciones

- 194 pruebas focalizadas aprobadas. Las 52 pruebas marcadas para PostgreSQL aprobaron en un PostgreSQL 16 descartable aparte. Se mantienen advertencias de deprecación de dependencias.
- Chrome a 320, 390 y 1440 px. Se comprobaron ambos pasos, foco, teclado, cancelación, visita a domingo guardado, estimación y valor persistido, guardado retroactivo sin JavaScript, asistencia, récord, movimiento reducido y página 404. Los cambios de datos de esta verificación se limitaron a las cuentas sintéticas.
- Demo nueva en `http://127.0.0.1:8004/parte?fecha=2026-12-06`, abierta en Chrome con una cuenta sintética. PostgreSQL local descartable, iniciado desde la cadena de migraciones existente. La demo anterior conserva sus datos.
- Publicación limitada a la rama de trabajo. El esquema, las fórmulas y los controles existentes de guardado se conservaron.
