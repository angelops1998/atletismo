# ATL-IMP-06 · Vistas complementarias, página pública y verificación PG

Completación de la modernización visual y funcional del sitio sobre la base `f870d187b1e1fa68f822191e141107694b57dc96` (`ATL-IMP-05`), consolidando los hallazgos pendientes de [AUD-01](../auditorias/AUD-01.md) y [UX-01](../auditorias/UX-01.md) tras [ATL-IMP-01](ATL-IMP-01.md)–[ATL-IMP-05](ATL-IMP-05.md).

---

## 1. Alcance y límites preservados

- **Contratos invariantes:** no se modificaron permisos/autorización, fórmulas deportivas, reglas financieras, modelos ORM ni migraciones Alembic.
- **Sin afirmaciones no respaldadas:** se retiraron de la página pública las promesas de detección/prevención automática de lesiones ajenas a las funciones reales del sistema.
- **Funcionamiento progresivo sin JS:** todos los flujos modificados mantienen soporte completo mediante HTML/HTTP estándar sin requerir JavaScript.

---

## 2. Mejoras implementadas por área

### 2.1 Parte diario (`/parte` · `app/routers/parte.py`, `app/templates/atleta/parte_mclean.html`, `app/templates/_campos.html`, `app/static/js/main.js`)
- **Escala visual RPE accesible:** se sustituyó el `<select>` numérico por `escala_rpe` (Borg CR10 de 1 a 10 con descriptores y `.rpe-franjas`), conectada a `data-requerido-condicional` dentro de `<fieldset>`/`<legend>`.
- **Selección múltiple de zonas de molestias:** reemplazo del `<input list="zonas-molestia">` por un grupo de casillas de verificación (`<input type="checkbox" name="molestia_zona">`) que admite múltiples zonas en paralelo sin perder compatibilidad con listas CSV; `campos_repetibles` en `app/routers/parte.py` habilita explícitamente `molestia_zona` y `_parse_zonas_form` normaliza ambas entradas.
- **Campos condicionales coherentes:** el campo `molestia_zona_otra` pasa a residir dentro de `#bloque-molestia-otra` (`data-abre-check="bloque-molestia-otra"`), exigiéndose y habilitándose solo cuando `hay_molestia = sí` y se marca «Otro» (permaneciendo visible en `<noscript>` para uso sin JS).
- **Conservación del contrato:** se mantienen `horas_sueno` con paso `0.1` (p. ej. `7.3`), validaciones del servidor (`save_daily_record`), manejo de conflictos (`409`) y el formulario histórico `1–10` (`parte.html`).

### 2.2 Asistencia (`/asistencia` · `app/routers/asistencia.py`, `app/templates/panel/asistencia.html`, `app/static/css/main.css`)
- **Registro optimizado en móvil:** tarjetas apiladas `.item-asistencia` con botones táctiles (`min-height: 44px`) en grilla `2×2` bajo `700 px` y `4×1` en tablet/escritorio, diferenciando visualmente `Presente`, `Ausente`, `Justificado` y `Sin marcar`.
- **Navegación y filtro por turno/categoría:** filtros `GET` opcionales por `categoria` (`categorias_club`) y búsqueda `q`, preservando el listado completo del padrón por defecto, navegando entre fechas sin perder el filtro y manteniendo intacta la atomicidad y validación estricta del `POST /asistencia` de ATL-IMP-05 (sin campos extra en el cuerpo del POST).
- **Resumen del día:** KPIs superiores con conteos reales de `Presentes`, `Ausentes`, `Justificados`, `Sin marcar` y no aplicables (`Anterior al alta`, `Baja actual`, `Fecha futura`).

### 2.3 Marcas (`/marcas` · `app/routers/marcas.py`, `app/templates/panel/marcas.html`, `app/services/pruebas.py`)
- **Unidades, precisión y guía dinámica:** `app/services/pruebas.py` incorpora `metadatos()`, `usa_viento()`, `precision_texto()`, `ejemplo_prueba()` y `formatear_viento()`. Cada opción muestra su unidad (`s`, `m`, `pts`) y el formulario orienta sobre precisión (`0.01 s`, `0.01 m`, `1 pt`, `1 s` en `21 km marcha`), ejemplo, sentido de mejora y aplicabilidad de viento.
- **Filtros combinables y sin JS:** filtros de `prueba`, `atleta_id` (tabla de últimas marcas) y `contexto` (`competencia` / `entrenamiento`) con botón explícito `Filtrar`.
- **Ranking y preservación de intentos del mismo día:** se expone el campo `nota` en el formulario y en la tabla para distinguir series/intentos legítimos de la misma fecha, junto con columna explícita de `Viento` (`0.0 m/s` diferenciado de ausente `—`).

### 2.4 Pagos y documentación de M07 (`/pagos`, `/panel` · `app/routers/pagos.py`, `app/templates/panel/pagos.html`, `app/templates/panel/panel.html`)
- **Distinción explícita de conceptos:**
  - Formulario con `<input type="month">` para **Período cubierto (mes y año)** (`_periodo()` acepta tanto `AAAA-MM` como `AAAA-MM-DD` por compatibilidad), separado de **Fecha efectiva de pago** (`fecha_pago`) y mostrando la **Cuota actual** del atleta.
  - Tabla `Últimos pagos registrados` con columnas diferenciadas: `Atleta`, `Período cubierto`, `Fecha efectiva`, `Forma y nota`, `Cuota actual` y `Monto abonado`.
  - Estados vacíos unificados con `estado_vacio(...)` para ausencia de activos, ausencia de deuda y ausencia de movimientos.
- **Documentación del hallazgo M07 (sin modificar reglas financieras):**
  - Tanto en `/pagos` como en `/panel` (`Finanzas del club`) se identifica que «Cobrado para [mes]» suma `Pago.monto` imputados al **período cubierto** de todo el padrón histórico (incluyendo bajas) y no agrupa por **fecha efectiva de pago** (flujo de caja), mientras «Cuotas actuales» suma `cuota_mensual` vigente de atletas activos hoy (sin filtrar por `cobro_desde`).
  - Asimismo, en `estado_cuenta`, cualquier pago registrado para un período marca ese mes como cubierto aunque el monto abonado difiera de la cuota actual; el contrato futuro de pagos parciales, caja por fecha de cobro y cohortes históricas queda documentado sin alterarse en el cálculo.

### 2.5 Cuenta, credenciales provisionales y conservación de fecha (`/cuenta`, `/atletas`, `/atletas/{id}`)
- **`/cuenta` (`app/templates/cuenta.html`):** navegación contextual (`Ir al panel` / `Ir a inicio`, accesos del rol, estado del parte diario y `fecha_alta`), mensajes claros cuando el cambio de contraseña es obligatorio y mejora de contraste/tablas.
- **Credenciales provisionales (`app/templates/panel/atleta_provisoria.html`, `app/routers/atletas.py`):** vista dedicada con cabecera, indicación de alta o restablecimiento, nombre, usuario y credencial en `.credencial-codigo`, aclarando explícitamente su exhibición única privada al profesor (no vuelve a mostrarse en `/atletas/{id}`).
- **Conservación de fecha consultada:** al acceder desde `/atletas?fecha=...` (o desde pendientes de `/panel`), el enlace transfiere `?fecha=AAAA-MM-DD`; `/atletas/{id}` conserva la fecha en el aviso contextual, los accesos de detalle/filtro del día, el formulario de rango y el enlace `Volver al padrón`.

### 2.6 Estadísticas (`/estadisticas` · `app/templates/panel/estadisticas.html`)
- **Independencia explícita de comparación:** se indica tanto en el selector como en la sección `#sec-comparacion` que la comparación de hasta 4 atletas opera sobre todo el padrón activo de forma **independiente del filtro de categoría o atleta individual**.
- **Limitaciones históricas del padrón:** se aclara que el padrón consultado refleja únicamente los atletas activos actuales y no conserva historial de bajas ni cambios pasados de categoría ni calendario real de entrenamientos, por lo que la cobertura es estrictamente nominal.

### 2.7 Página pública (`/` y `/club` · `app/templates/publico/landing.html`, `app/static/css/main.css`)
- **Pirámide Delta corregida:** pendientes laterales alineadas en geometría continua (`56% → 78% → 100%` con `clip-path` colineal), niveles con contraste WCAG AA (`#C81438`, `#8F0C26`, `#3A363B` diferenciados claramente sobre `#171516`) y sincronización cromática con `.etapas`.
- **Adaptación móvil, jerarquía y contraste:** menú móvil nativo `<details class="nav-publica-movil">` sin JS, `scroll-margin-top: 76px` en secciones bajo barra fija, holgura inferior en `.pie` para `.wa-flotante`, reemplazo de estilos inline por clases y mejora de contraste en textos secundarios.
- **Afirmaciones verificadas y visibilidad:** en `#metodo` (solo visible con sesión iniciada), se sustituyó «Prevención de lesiones» («El sistema avisa cuando alguien sube la carga demasiado rápido…») por **«Molestias y carga diaria»** acorde al comportamiento real verificado. Visitantes anónimos siguen sin ver `#metodo`, manteniendo intactos identidad Delta, horarios, precios (`Bs 200`, `Bs 150`), equipo y contacto.

### 2.8 Corrección de `scripts/verificar_indicadores_pg.ps1` y acreditación PG
- `$Archivos` dejó de ignorarse en la llamada a `pytest`: ahora el script valida que `-Archivos` no esté vacío, incluye por defecto `tests/test_indicadores_diarios.py`, `tests/test_evolucion_atleta.py`, `tests/test_panel_versiones_pg.py`, `tests/test_panel_administrativo.py`, `tests/test_parte_diaria_concurrency_pg.py`, `tests/test_integridad_permisos.py` y `tests/test_vistas_complementarias.py`, y ejecuta `@Archivos`.

---

## 3. Verificaciones ejecutadas tras la última edición

| Verificación | Comando | Resultado observado |
|---|---|---|
| **Suite SQLite** (excluyendo los 3 módulos de migración ignorados) | `c:\SoftwareBaruc\atletismo\.venv\Scripts\python.exe -m pytest -q --ignore=tests/test_duracion_migracion.py --ignore=tests/test_rpe_diario_migracion.py --ignore=tests/test_mclean_esquema_migracion.py` | **678 passed, 45 skipped**, 1 warning en `144.45s` |
| **PostgreSQL 16 descartable (suite PG completa)** | `.\scripts\verificar_indicadores_pg.ps1 -Python c:\SoftwareBaruc\atletismo\.venv\Scripts\python.exe` | **40 passed, 46 deselected**, 1 warning en `31.41s` |
| **PostgreSQL 16 descartable (`-Archivos tests/test_integridad_permisos.py`)** | `.\scripts\verificar_indicadores_pg.ps1 -Python c:\SoftwareBaruc\atletismo\.venv\Scripts\python.exe -Archivos tests/test_integridad_permisos.py` | **7 passed, 6 deselected**, 1 warning en `6.91s` (acredita el funcionamiento efectivo de `-Archivos` e incluye `test_postgres_asistencia_concurrente_actualiza_una_sola_fila`) |
| **Navegador headless (Playwright + Chromium)** | `c:\SoftwareBaruc\atletismo\.venv\Scripts\python.exe -m scripts.verificar_indicadores_web --capturas docs/implementacion/capturas` | **Exitoso**: `ATL-IMP-03`, `ATL-IMP-04`, menú `Más` sin JS y `ATL-IMP-06` (`/parte`, `/asistencia`, `/marcas`, `/pagos`, `/cuenta`, `/atletas` → `/atletas/{id}?fecha=...`, `/club` anónimo y autenticado) en `320`, `390`, `768`, `1024` y `1440` px sin desbordes horizontales, además de pruebas con `javaScriptEnabled: false` |

> **Nota sobre alcance:** las ejecuciones en SQLite omiten los 45 casos `@pytest.mark.pg` y los tres archivos de migraciones excluidos (`test_duracion_migracion.py`, `test_rpe_diario_migracion.py`, `test_mclean_esquema_migracion.py`), cuya validación equivalente en PostgreSQL 16 se cubre mediante `verificar_indicadores_pg.ps1`.

---

## 4. Capturas representativas (datos sintéticos)

Generadas mediante `scripts/verificar_indicadores_web.py --capturas docs/implementacion/capturas`:

- Página pública / Pirámide Delta (`390×844` y `1440×900`): [`landing-390.png`](capturas/landing-390.png), [`landing-1440.png`](capturas/landing-1440.png)
- Parte diario (`390×844`): [`parte-390.png`](capturas/parte-390.png)
- Asistencia móvil (`390×844`): [`asistencia-390.png`](capturas/asistencia-390.png)
- Marcas (`1440×900`): [`marcas-1440.png`](capturas/marcas-1440.png)
- Pagos y alcance M07 (`1440×900`): [`pagos-1440.png`](capturas/pagos-1440.png)
- Cuenta (`390×844`): [`cuenta-390.png`](capturas/cuenta-390.png)
