# ATL-IMP-01 · Flujo diario del atleta

Implementación de A01, A02 y B02 de [AUD-01](../auditorias/AUD-01.md), con los criterios para Inicio, Evolución y gráficos de [UX-01](../auditorias/UX-01.md). Base de trabajo `94d9f5259423b2855fe9d62b7f7f1d59a5b94f21`.

## Cambios y decisiones

- Inicio, Mi evolución y Cuenta consultan `ParteDiaria` con el ID autenticado. La consulta compartida de hoy usa el calendario `America/La_Paz`; los routers que arman un período reutilizan la misma fecha en toda la respuesta.
- Inicio indica si falta el parte de hoy y muestra el registro más reciente de los últimos siete días. Inicio y Cuenta enlazan a `/parte`, que conserva la edición exclusiva del día actual. Se retiraron el enlace de recuperación semanal y el mensaje de guardado obsoleto. El formulario sigue mostrando el estado del parte guardado.
- Mi evolución ofrece 7, 30 y 90 días calendario inclusivos, con 30 por defecto. El historial está ordenado de la observación más antigua a la más reciente. Los contadores reflejan partes observados, días con entrenamiento y días con molestias.
- El promedio y la tendencia de bienestar usan exclusivamente McLean (suma 5–25). El histórico diario 1–10 muestra sus respuestas en el historial con su propia etiqueta. Las horas de sueño son una observación común a ambas versiones diarias.
- La carga usa RPE diario y duración total. El descanso registrado vale 0 UA. Un entrenamiento sin alguna de las dos medidas queda sin carga calculada. Los días sin parte y las mediciones faltantes dejan huecos en los gráficos. Las posiciones horizontales usan días transcurridos, y cada punto registra su fecha. Las marcas conservan su serie independiente, con fechas reales y desempate por ID.
- Las marcas y la asistencia mantienen su alcance completo; el filtro de días se aplica a partes diarios. Inicio sigue mostrando la cuota y las últimas marcas. Se preservan autenticación, CSRF, roles, relaciones y accesos docentes.

## Verificación

- Regresiones sintéticas en SQLite y PostgreSQL 16 para ausencia de partes, parte semanal sin diario, diario sin semanal, ambos, escalas mixtas, descanso, falta de medición, huecos, períodos, medianoche de La Paz y aislamiento entre atletas. También se comprobó Cuenta ante un error de validación y el destino del formulario al recibir una fecha anterior.
- SQLite en memoria. 651 aprobadas y 22 deseleccionadas en la suite sin PostgreSQL y con exclusión de los tres módulos SQLite de migración. Ambas ejecuciones emitieron una advertencia deprecatoria de Starlette TestClient.
- PostgreSQL en Docker descartable con verificación independiente de identidad. 17 aprobadas y 24 deseleccionadas en la selección de flujo diario, concurrencia y agregados mixtos. Se utilizaron tablas sintéticas mediante fixtures.
- Chrome local autenticado mediante Playwright con SQLite en memoria. Se verificaron Inicio, Evolución y Cuenta, selección de 7 y 90 días con 30 inicial, carga visible de cero y no calculada, corte del gráfico, navegación a `/parte` y ausencia de desborde horizontal en Evolución a 390 px.

## Exclusiones y pendientes

El histórico semanal permanece en la base y queda fuera de estas vistas. Quedan para otra intervención su archivo o retiro y los hallazgos docentes, de integridad y UX ajenos a A01, A02 y B02. La validación se hizo localmente con datos sintéticos. Se excluyeron las suites de migración y no se hicieron cambios de esquema, migraciones, despliegues ni acciones sobre producción.
