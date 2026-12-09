# Sesión: ATL-IMP-02 (componentes UI compartidos, navegación y gráficos SVG)

**Fecha:** 2026-12-09  
**Rama:** `feat/componentes-ui` (worktree aislado desde `c2e8990e07f905470b60933c46963c2544067881`)

## Acciones realizadas
- Navegación unificada entre escritorio (`_nav.html`) y móvil (`_tabbar.html`, `_menu_movil.html`, `base.html`, `cuenta.html`): barra móvil del profesor con `Panel`, `Atletas`, `Asistencia`, `Marcas` y `Más` (conteniendo `Estadísticas`, `Pagos`, `Cuenta`, página del club y cierre de sesión, sin FAB flotante superpuesto); navegación del atleta con `Inicio`, `Mi parte`, `Evolución` y `Cuenta`.
- Creación de `_componentes.html` con macros reutilizables (`tarjeta`, `kpi`, `indicador`, `tabla_responsiva`, `barra_filtros`, `estado_vacio`) adoptadas en vistas de atleta y panel sin alterar fórmulas, permisos, modelos, migraciones ni contratos.
- Modernización de gráficos SVG (`app/services/grafico.py`, `_graficos.html`): eliminación de `preserveAspectRatio="none"`, ejes Y, unidades, fechas reales donde existen (sin inventar fechas ausentes), distinción de `0` frente a `None`, `aria-label` y `<title>`.
- Mejoras de contraste WCAG AA, foco/teclado (`.skip-link`, `Escape` en `#menu-mas`), corrección de mojibake en `parte.html`, `<label>` en `parte_mclean.html`, botón de respaldo en `asistencia.html` e impresión en claro (`@media print`).
- Documentación en `docs/implementacion/ATL-IMP-02.md` y 10 capturas representativas en `docs/implementacion/capturas/`.

## Verificaciones
- `pytest` (SQLite en memoria, tras el último cambio): `656 passed, 22 skipped, 1 warning`.
- Chrome vía `playwright-cli` contra PostgreSQL 16 en Docker descartable (`atletismo_demo` + datos diarios sintéticos): 75 comprobaciones en 320, 390, 768, 1024 y 1440 px sin desborde horizontal, sin distorsión SVG y con navegación completa verificada para ambos roles. Contenedor y servidor local retirados al finalizar.

## Pendientes relevantes
- Dependencias de backend para Codex documentadas en `docs/implementacion/ATL-IMP-02.md` (sección 6): `fechas=` y huecos reales en `estadisticas.py`, `seguimiento_diario.py` y `atletas.py` (`AUD-01` M02/M04), y posterior rediseño del panel administrativo.
