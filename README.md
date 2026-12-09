# Sistema del club de atletismo

Gestión de los afiliados de un club de atletismo: padrón, cuotas, asistencia,
marcas y un **parte diario** (escala McLean 1–5) que cada atleta carga desde el
celular con su bienestar, horas de sueño, esfuerzo percibido (RPE), duración,
molestias y síntomas. El sistema presenta esos partes en el panel docente, la
ficha individual, las estadísticas diarias y la evolución del atleta.

Incluye además la **página pública** de promoción del club, que es lo único que
se ve sin cuenta.

## Cómo está hecho

FastAPI + Jinja2 renderizado en el servidor, SQLAlchemy 2.0 con Alembic sobre
PostgreSQL, sesión JWT en cookie httpOnly con renovación deslizante y protección
CSRF propia. El CSS está escrito a mano y es **mobile first**: los atletas cargan
el parte desde el teléfono. No hay frameworks de frontend ni librerías de
gráficos — los SVG se generan en el servidor (`app/services/grafico.py`), así la
página abre rápido con datos móviles. Por el mismo motivo **no se carga nada de
otro origen**: las tipografías se sirven desde `app/static/fonts`
(`scripts/bajar_fuentes.py` las rearma) y la CSP no habilita ningún externo.

Mismo stack y mismas convenciones que el proyecto `pami`.

```
app/
├── main.py              middlewares (CSRF, sesión deslizante) y manejadores de error
├── auth.py              login, roles y control de la contraseña provisoria
├── tiempo.py            hora local del club (America/La_Paz) y utilidades de calendario
├── models/              users · partes_diarios · entrenamientos_principales · sesiones_entrenamiento · marcas · asistencias · pagos · partes_semanales (archivo histórico)
├── routers/             una pantalla por archivo
├── services/
│   ├── parte_diaria.py  validación, tokens, concurrencia y agregaciones diarias
│   ├── seguimiento_diario.py consultas, filtros y comparaciones docentes diarias
│   ├── evolucion_atleta.py   resumen y gráficos diarios del atleta
│   ├── carga_interna.py      carga diaria y semanas calculadas desde días
│   ├── rpe.py           escala Borg CR10 (1–10) y franjas de intensidad
│   ├── cobranza.py      estado de cuenta, deuda y cobranza del mes
│   ├── pruebas.py       catálogo de pruebas de atletismo
│   └── grafico.py       geometría de los gráficos SVG
├── templates/
└── static/css/main.css  mobile first: las media queries son todas min-width
```

## Instalación

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt
createdb atletismo
cp .env.example .env      # completar DATABASE_URL, SECRET_KEY y los datos del club
.venv/bin/alembic upgrade head
.venv/bin/python scripts/crear_profesor.py
```

La `SECRET_KEY` de producción se genera con:

```bash
python -c "import secrets; print(secrets.token_hex(64))"
```

Para levantarlo en desarrollo (puerto 8002):

```bash
.venv/bin/python run.py
```

En producción corre en **Render** con la base en **Supabase**, y las variables
salen del panel de Render, no de un `.env` (`HTTPS_ONLY=true` entre ellas, para
que las cookies de sesión no viajen por HTTP). Todo el procedimiento está en
[`DEPLOY.md`](DEPLOY.md); el despliegue lo describe [`render.yaml`](render.yaml)
y un `git push origin main` alcanza para publicar.

## Datos de ejemplo

```bash
.venv/bin/python scripts/seed.py
```

Carga un profesor, doce atletas y treinta días de partes diarios McLean, marcas,
asistencias y pagos, cubriendo partes pendientes, descanso (`0 UA`), molestias,
síntomas y atletas con deuda.

- Profesor: usuario `profe`, contraseña `profesor123`
- Atleta: usuario `lfernandez`, contraseña `atletismo123`

`scripts/seed.py --borrar` vacía la base y la vuelve a cargar. **No usarlo en
producción.**

## Tests

```bash
.venv/bin/pytest
```

Corren sobre SQLite en memoria: no hace falta Postgres ni el `.env`, y no hay
forma de que toquen los datos del club. Cubren los cálculos diarios —bienestar
McLean, carga interna (`RPE × minutos`), cobertura nominal, deuda, progreso de
marcas— junto con concurrencia, aislamiento histórico de `partes_semanales`,
control CSRF, separación de roles, destinos de redirección y rangos de entrada.

## Cómo se usa

**El atleta** entra cada día y completa el parte diario McLean: cinco ítems de
bienestar de 1 a 5, horas de sueño, entrenamiento o descanso (`0 UA`), tipo de
entrenamiento, esfuerzo percibido (RPE 1 a 10 con la escala de descriptores del
club), duración total, molestias por zona y síntomas. Después consulta su inicio,
evolución diaria (7, 30 o 90 días), asistencia, cuota y marcas.

**El profesor** abre `/panel` para seguir la fecha elegida: partes enviados,
pendientes aplicables, descansos, reportes con molestias o síntomas e ingresos
del mes; y profundiza en `/atletas`, `/atletas/{id}`, `/estadisticas`,
`/asistencia`, `/marcas` y `/pagos`.

## Decisiones que conviene conocer antes de tocar el código

- **Un parte por día local, identificado por `(atleta_id, fecha)`.** La fecha la
  asigna el servidor en `America/La_Paz` (`app/tiempo.py`). Las altas actuales
  usan McLean (`mclean_1_5`); los partes diarios previos `historico_1_10` y las
  sesiones individuales conservan su semántica original al editarse el mismo día.
- **Archivo histórico semanal aislado.** La tabla `partes_semanales`
  (`ParteSemanal`) se conserva íntegra como historial solo de referencia en
  esquema, sin consumidores operativos ni migraciones destructivas.
- **Nada calculado se guarda en el flujo diario actual.** El bienestar McLean, la
  carga diaria (`rpe_diario × duracion_total_min`), las agregaciones semanales
  calculadas desde días y la deuda se calculan al vuelo. Los días sin parte y
  las mediciones incompletas permanecen como ausentes (nunca cero).
- **La deuda sale de comparar meses.** `users.cobro_desde` contra los `periodo`
  de la tabla `pagos`. Por eso `periodo` (el mes que cubre el pago) es distinto
  de `fecha_pago`: en marzo se cobra marzo y también el febrero que quedó
  debiendo.
- **A los atletas no se los borra**, se los da de baja. Sus partes, marcas y
  pagos son el historial del club, y el que se va suele volver al año siguiente.
- **Las contraseñas las da el profesor en mano** y la app obliga a cambiarlas al
  entrar. No hay registro público ni recuperación por correo: son 30 personas y
  varias no tienen mail propio.

## Qué falta / qué habría que cambiar al ponerlo en producción

- El plan free de Render duerme el servicio a los 15 minutos sin visitas: la
  primera del día tarda ~50 s en abrir. Se saca pasando a Starter (US$7/mes).
- La zona horaria está fijada en `app/tiempo.py` (`America/La_Paz`).
  Si el club no está en Bolivia, es lo único que hay que tocar.
- El staff y los atletas destacados de la página pública están escritos en
  `app/templates/publico/landing.html` — hay que reemplazarlos por los del club
  de verdad, con sus fotos.
- El resto de los datos del club (nombre, teléfono, WhatsApp, dirección, redes)
  salen del `.env`.
