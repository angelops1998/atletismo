# ATL-IMP-03 · Indicadores diarios

Implementa M01–M04 de [AUD-01](../auditorias/AUD-01.md), con los criterios de [UX-01](../auditorias/UX-01.md), el flujo de [ATL-IMP-01](ATL-IMP-01.md) y los componentes de [ATL-IMP-02](ATL-IMP-02.md). Base de trabajo `f19719237423bb232d86527b21f61ec8ffeaad81`.

## Cambios

- Estadísticas, ficha y carga interna usan fechas calendario en el eje X. Cada fecha observada ocupa su posición real. Un corte fechado representa todo intervalo sin observación y los valores nulos de un indicador también cortan su línea. El eje se extiende entre la primera y la última fecha de cada serie; la evolución diaria del atleta conserva el rango solicitado completo. El almacenamiento de la serie administrativa crece con las observaciones, aunque los intervalos entre ellas sean largos.
- La ficha cuenta los partes filtrados, ajusta la página solicitada a la última disponible y aplica el desplazamiento sobre esa página. Una búsqueda vacía conserva la página 1.
- Ficha, evolución y ranking usan orden determinista por fecha e ID para los intentos. Cada intento conserva su fila. Las marcas usan una escala horizontal de fechas y pueden compartir coordenada X. Las unidades y decimales provienen del catálogo de pruebas. El eje está en segundos, metros o puntos y los detalles de tiempos largos usan formato de cronómetro. El progreso compara el primer intento con el último. En tiempos es `100 × (primero − último) / primero`; en distancias y puntos es `100 × (último − primero) / primero`. Sin dos intentos o con base cero se omite.
- `seleccionar_atletas` aplica filtros combinables por IDs y categoría sobre el padrón autorizado por el router. Estadísticas consulta los partes mediante esos IDs y agrega por atleta y fecha. El panel usa el padrón activo al corte de alta conocida para la fecha elegida. Los registros sin fecha de alta siguen visibles y se identifican en el panel.

## Contratos y denominadores

| Indicador | Cálculo y datos ausentes |
|---|---|
| Partes, entrenamiento, descanso, molestias y síntomas | Conteos de filas registradas en el rango inclusivo y sus banderas. Los conteos de molestias y síntomas pueden coincidir en un mismo parte. Los días sin parte carecen de estado. |
| Cobertura nominal de partes | Partes elegibles divididos por días-atleta elegibles, desde el mayor entre el inicio del rango y el alta conocida hasta el menor entre fin del rango y hoy en La Paz. Por persona se devuelve numerador, denominador y porcentaje. Se conservan las observaciones anteriores al alta en los indicadores de observaciones, pero quedan fuera de ambos términos de cobertura. |
| Padrón y denominador desconocido | Estadísticas usa el padrón activo actual. Sin alta conocida, la persona queda fuera del numerador y del denominador de cobertura; se informa cuántas quedan fuera. Una ficha inactiva conserva sus partes, con cobertura desconocida. Si hay cero oportunidades o el denominador es desconocido, se omite el porcentaje. El resultado es nominal y no reconstruye bajas, reactivaciones, asistencia esperada ni días de actividad. |
| Bienestar y sueño | McLean usa partes de esa versión y presenta promedio de sumas (5–25) y promedio por respuesta (1–5). El diario histórico 1–10 usa su propia serie. Horas de sueño comparte unidad entre versiones y se promedia por parte con valor. El resumen expone el número de partes McLean y con horas de sueño. |
| RPE diario medio | Media de RPE presentes en partes con entrenamiento. El denominador cuenta esos entrenamientos, incluso si falta su duración. |
| Carga registrada y cobertura de medición | Suma de cargas observadas. Entrenar requiere RPE y minutos para calcular UA. Descanso declarado vale 0 UA. Si ninguna carga es calculable, la suma queda ausente. La cobertura de mediciones divide partes con carga calculable por partes registrados, con descanso incluido. Es una medida de completitud de datos recogidos. |
| Carga total completa | Requiere una medición en todos los días-atleta aplicables del intervalo. Se excluyen días previos al alta conocida. Si falta el alta, el cálculo conservador exige todos los días del intervalo y se mantiene independiente del porcentaje de cobertura nominal. Un descanso cuenta como medición y no suma UA. La ficha sin límites explícitos usa los extremos de los partes observados para la carga. Los totales semanales requieren una semana completa dentro del rango. Las cargas de sesiones históricas siguen aparte. |

Las medias grupales se calculan sobre los partes aplicables a cada métrica. Cada parte observado tiene el mismo peso; los atletas pueden aportar diferente número de observaciones.

## Verificación reproducible

- SQLite en memoria · 660 aprobadas y 26 deseleccionadas. Se excluyeron PostgreSQL y los tres módulos SQLite con rutinas de migración. Ambas suites emitieron una advertencia deprecatoria de Starlette TestClient.
- PostgreSQL 16 en Docker Desktop local · 21 aprobadas y 28 deseleccionadas. El contenedor efímero publica en loopback y la suite valida de forma independiente su identidad antes de escribir. Ejecutar en PowerShell `./scripts/verificar_indicadores_pg.ps1 -Python <ruta-al-python-del-venv>`. Requiere la imagen local `postgres:16`.
- Chrome autenticado mediante Playwright CLI · profesor en Estadísticas y ficha, atleta en Evolución. Se comprobaron denominador por alta, posición relativa de tres fechas, página excedida, progreso, carga cero y desconocida y dos intentos con unidades en el mismo día. Ejecutar desde la raíz `python -m scripts.verificar_indicadores_web`. El servidor usa SQLite en memoria, escucha en loopback y genera credenciales sintéticas efímeras.
- Las regresiones de `tests/test_indicadores_diarios.py` se ejecutan en ambos motores. Incluyen un atleta inactivo, altas conocidas y desconocidas, escalas mixtas, medición incompleta, carga de sesión separada, distancias temporales y fórmulas deportivas con valores esperados independientes.

## Pendientes

El rediseño administrativo y sus controles de filtro quedan para una fase posterior. Una cobertura histórica de actividad requeriría datos que el padrón actual no recoge. Las verificaciones usan datos sintéticos locales y excluyen suites de migración. No se cambió el esquema ni se usó la base de producción.
