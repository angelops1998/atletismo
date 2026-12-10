"""Prueba ambos roles en Chrome local con Playwright CLI y SQLite efímero."""
import argparse
import json
import os
import secrets
import shutil
import socket
import subprocess
import tempfile
import threading
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import uvicorn
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool


def _arrancar_servidor(app, motor_maker):
    def sesiones():
        with Session(motor_maker()) as db:
            yield db

    from app.database import get_db
    app.dependency_overrides[get_db] = sesiones
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    url = f"http://127.0.0.1:{listener.getsockname()[1]}"
    server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
    hilo = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    hilo.start()
    for _ in range(100):
        if server.started:
            break
        hilo.join(0.05)
    if not server.started:
        raise RuntimeError("El servidor local no inició.")
    return listener, server, hilo, url


def _correr_playwright(playwright, tmp, url, js_code):
    nombre = "-s=atletismo-" + secrets.token_hex(6)
    escenario = Path(tmp) / "escenario.js"
    escenario.write_text(js_code, encoding="utf-8")

    def cli(argumentos):
        resultado = subprocess.run([playwright, nombre, *argumentos], cwd=tmp, capture_output=True, timeout=120)
        if resultado.returncode or b"### Error" in resultado.stdout:
            detalle = resultado.stdout.decode("utf-8", "replace")[-800:]
            raise RuntimeError(f"Falló Playwright en {argumentos[0]}: {detalle}")

    try:
        cli(["open", url, "--browser=chrome"])
        cli(["run-code", "--filename", str(escenario)])
    finally:
        subprocess.run([playwright, nombre, "close"], cwd=tmp, capture_output=True, timeout=30)


def verificacion(capturas_dir: Path | None = None):
    playwright = shutil.which("playwright-cli")
    if not playwright:
        raise RuntimeError("Se necesita playwright-cli y Chrome.")
    os.environ.update(DATABASE_URL="sqlite://", SECRET_KEY=secrets.token_hex(32), HTTPS_ONLY="false")
    from app.auth import hash_password
    from app.database import Base
    from app.main import app
    from app.models import Asistencia, Marca, Pago, ParteDiaria, User
    from app.tiempo import hoy

    clave = secrets.token_urlsafe(24)
    hash_sintetico = hash_password(clave)
    fin = hoy()
    inicio = fin - timedelta(days=12)

    # --- Fase 1: regresiones exactas de indicadores (ATL-IMP-03) ---
    motor1 = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(motor1)
    with Session(motor1) as db:
        atleta = User(username="sintetico_atleta", role="atleta", hashed_password=hash_sintetico,
                      fecha_alta=inicio + timedelta(days=1))
        profe = User(username="sintetico_profe", role="profesor", hashed_password=hash_sintetico)
        db.add_all([atleta, profe])
        db.flush()
        atleta_id = atleta.id
        for dia, entreno, minutos in ((0, True, None), (1, False, None), (12, True, 40)):
            db.add(ParteDiaria(
                atleta_id=atleta_id, fecha=inicio + timedelta(days=dia), version_cuestionario="mclean_1_5",
                mclean_sueno=4, mclean_fatiga=3, mclean_dolor_muscular=5, mclean_estres=4, mclean_animo=4,
                horas_sueno=7.5, entreno_hoy=entreno, rpe_diario=5 if entreno else None, duracion_total_min=minutos,
            ))
        for valor in ("12.00", "11.05"):
            db.add(Marca(atleta_id=atleta_id, fecha=fin, prueba="100m", valor=valor))
        db.commit()

    # --- Fase 2: verificación integral ATL-IMP-04 (5 resoluciones, filtros, comparación y sin JS) ---
    motor2 = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(motor2)
    with Session(motor2) as db:
        profe2 = User(username="profe_imp04", full_name="Entrenador Principal", role="profesor", hashed_password=hash_sintetico)
        mes_actual = fin.replace(day=1)
        a_inc = User(
            username="lucia_imp04", full_name="Lucía Mendoza", role="atleta", hashed_password=hash_sintetico,
            categoria="Juveniles", prueba_principal="100 m llanos", fecha_alta=inicio,
            cuota_mensual=Decimal("150.00"), cobro_desde=mes_actual,
            observaciones_medicas="Control de isquiotibial izquierdo antes de series máximas",
            contacto_emergencia="Elena Mendoza · 70001122",
        )
        a_desc = User(
            username="mateo_imp04", full_name="Mateo Vargas", role="atleta", hashed_password=hash_sintetico,
            categoria="Mayores", prueba_principal="400 m llanos", fecha_alta=inicio,
            cuota_mensual=Decimal("150.00"), cobro_desde=mes_actual,
        )
        a_hist = User(
            username="camila_imp04", full_name="Camila Rojas", role="atleta", hashed_password=hash_sintetico,
            categoria="Juveniles", prueba_principal="Salto en largo", fecha_alta=None,
            cuota_mensual=Decimal("150.00"), cobro_desde=mes_actual,
        )
        a_pre = User(
            username="bruno_imp04", full_name="Bruno Paz", role="atleta", hashed_password=hash_sintetico,
            categoria="Menores (10 a 13)", fecha_alta=fin + timedelta(days=2),
        )
        a_baja = User(
            username="sofia_imp04", full_name="Sofía Ríos", role="atleta", is_active=False,
            hashed_password=hash_sintetico, categoria="Mayores", fecha_alta=inicio,
        )
        db.add_all([profe2, a_inc, a_desc, a_hist, a_pre, a_baja])
        db.flush()
        ficha_id = a_inc.id
        comp_ids = [a_inc.id, a_desc.id, a_hist.id]

        # Lucía: serie McLean + molestia y síntomas juntos hoy + carga completa/descanso
        for offset, (s, f, d, e, a, ent, rpe, mins, hs) in (
            (0, (4, 4, 4, 4, 5, True, 5, 45, Decimal("8.0"))),
            (4, (4, 3, 4, 4, 4, False, None, None, Decimal("7.5"))),
            (8, (3, 3, 3, 4, 4, True, 7, 60, Decimal("7.0"))),
            (12, (2, 2, 2, 3, 3, True, 8, 50, Decimal("6.5"))),
        ):
            db.add(ParteDiaria(
                atleta_id=a_inc.id, fecha=inicio + timedelta(days=offset), version_cuestionario="mclean_1_5",
                mclean_sueno=s, mclean_fatiga=f, mclean_dolor_muscular=d, mclean_estres=e, mclean_animo=a,
                horas_sueno=hs, entreno_hoy=ent, rpe_diario=rpe, duracion_total_min=mins,
                tipo_entrenamiento_diario="velocidad" if ent else None,
                hay_molestia=(offset == 12), molestia_zona=["isquiotibiales"] if offset == 12 else [],
                molestia_dolor=6 if offset == 12 else None, afecta_entrenamiento=2 if offset == 12 else None,
                sintomas_enfermedad=(offset == 12), detalle_sintomas="Congestión leve" if offset == 12 else None,
                comentarios="Avisé antes de entrar a pista" if offset == 12 else None,
            ))

        # Mateo: descanso hoy (0 UA), cargas previas + deuda
        for offset, (s, f, d, e, a, ent, rpe, mins, hs) in (
            (0, (5, 4, 5, 4, 5, True, 6, 55, Decimal("8.5"))),
            (5, (4, 4, 4, 4, 4, True, 7, 70, Decimal("8.0"))),
            (12, (4, 3, 4, 4, 4, False, None, None, Decimal("7.5"))),
        ):
            db.add(ParteDiaria(
                atleta_id=a_desc.id, fecha=inicio + timedelta(days=offset), version_cuestionario="mclean_1_5",
                mclean_sueno=s, mclean_fatiga=f, mclean_dolor_muscular=d, mclean_estres=e, mclean_animo=a,
                horas_sueno=hs, entreno_hoy=ent, rpe_diario=rpe, duracion_total_min=mins,
                tipo_entrenamiento_diario="aerobico" if ent else None,
            ))

        # Camila: sin alta conocida, 1 registro histórico 1-10 + 1 McLean con carga incompleta (sin parte hoy)
        db.add(ParteDiaria(
            atleta_id=a_hist.id, fecha=inicio + timedelta(days=2), version_cuestionario="historico_1_10",
            sueno_calidad=7, fatiga=4, dolor_muscular=3, estres=4, animo=8,
            horas_sueno=Decimal("7.0"), entreno_hoy=True, rpe_diario=6, duracion_total_min=None,
        ))
        db.add(ParteDiaria(
            atleta_id=a_hist.id, fecha=inicio + timedelta(days=9), version_cuestionario="mclean_1_5",
            mclean_sueno=4, mclean_fatiga=4, mclean_dolor_muscular=4, mclean_estres=4, mclean_animo=4,
            horas_sueno=Decimal("8.0"), entreno_hoy=True, rpe_diario=5, duracion_total_min=40,
            tipo_entrenamiento_diario="fuerza",
        ))
        # Inactivo con historial
        db.add(ParteDiaria(
            atleta_id=a_baja.id, fecha=inicio + timedelta(days=1), version_cuestionario="mclean_1_5",
            mclean_sueno=3, mclean_fatiga=3, mclean_dolor_muscular=3, mclean_estres=3, mclean_animo=3,
            horas_sueno=Decimal("7.0"), entreno_hoy=False,
        ))
        db.add(Pago(atleta_id=a_inc.id, periodo=mes_actual, monto=Decimal("150.00"), fecha_pago=fin, metodo="efectivo"))
        db.add(Marca(atleta_id=a_inc.id, fecha=inicio + timedelta(days=2), prueba="100m", valor=Decimal("12.40")))
        db.add(Marca(atleta_id=a_inc.id, fecha=fin, prueba="100m", valor=Decimal("12.15"), lugar="Pista principal"))
        db.add(Asistencia(atleta_id=a_inc.id, fecha=fin - timedelta(days=2), estado="presente"))
        db.add(Asistencia(atleta_id=a_inc.id, fecha=fin, estado="presente"))
        db.commit()

    motor_activo = motor1
    listener, server, hilo, url = _arrancar_servidor(app, lambda: motor_activo)
    try:
        with tempfile.TemporaryDirectory(prefix="atletismo-verificacion-") as tmp:
            # Fase 1: ATL-IMP-03 exact checks
            datos1 = json.dumps({"origen": url, "clave": clave, "atleta": atleta_id, "rango": f"desde={inicio}&hasta={fin}"})
            js1 = "async page => { const datos = " + datos1 + """;
              const login = async usuario => {
                await page.goto(datos.origen + "/auth/login");
                await page.locator("input[name=identificador]").fill(usuario);
                await page.locator("input[name=password]").fill(datos.clave);
                await page.locator('form[action="/auth/login"] button[type=submit]').click();
                await page.waitForURL(url => !url.pathname.startsWith("/auth/"));
              };
              const visible = texto => page.getByText(texto, {exact:true}).first().waitFor();
              const cargar = async ruta => {
                if (!(await page.goto(datos.origen + ruta)).ok()) throw Error("Respuesta inesperada");
              };
              await login("sintetico_profe");
              await cargar("/estadisticas?" + datos.rango);
              await visible("16.7%");
              await visible("Incompleto");
              const puntos = page.locator('svg[aria-label^="Suma · McLean"]').locator('circle');
              const posiciones = await puntos.evaluateAll(ns => ns.map(n => +n.getAttribute('cx')));
              if (posiciones.length !== 3 || Math.abs((posiciones[1]-posiciones[0]) /
                  (posiciones[2]-posiciones[0]) - 1/12) > 0.0001) throw Error("Eje temporal incorrecto");
              await cargar("/atletas/" + datos.atleta + "?pagina=50&" + datos.rango);
              await visible("+7.92%");
              if (await page.locator(".tabla-historial-diario tbody tr").count() !== 3)
                throw Error("Se perdieron filas al ajustar la página");
              await page.context().clearCookies();
              await login("sintetico_atleta");
              await cargar("/mis-datos?dias=30");
              await visible("0 UA");
              await visible("No calculada");
              if (await page.locator('svg[aria-label^="100 m llanos (s)"] circle').count() !== 2)
                throw Error("Se perdieron intentos o unidades");
            }"""
            _correr_playwright(playwright, tmp, url, js1)

            # Fase 2: ATL-IMP-04 (5 viewports, filtros, no duplicación, comparación, sin JS, capturas)
            motor_activo = motor2
            cap_abs = capturas_dir.resolve() if capturas_dir else None
            cap_str = str(cap_abs).replace("\\", "/") if cap_abs else ""
            if cap_abs:
                cap_abs.mkdir(parents=True, exist_ok=True)
            datos2 = json.dumps({
                "origen": url,
                "clave": clave,
                "ficha": ficha_id,
                "comp": comp_ids,
                "hoy": fin.isoformat(),
                "futura": (fin + timedelta(days=3)).isoformat(),
                "rango": f"desde={inicio}&hasta={fin}",
                "capDir": cap_str,
            })
            js2 = "async page => { const d = " + datos2 + """;
              const widths = [[320, 720], [390, 844], [768, 1024], [1024, 768], [1440, 900]];
              await page.goto(d.origen + "/auth/login");
              await page.locator("input[name=identificador]").fill("profe_imp04");
              await page.locator("input[name=password]").fill(d.clave);
              await page.locator('form[action="/auth/login"] button[type=submit]').click();
              await page.waitForURL("**/panel");

              const rutas = [
                ["/panel?fecha=" + d.hoy, "panel"],
                ["/panel?fecha=" + d.futura, "panel-futuro"],
                ["/atletas?fecha=" + d.hoy, "atletas"],
                ["/atletas?fecha=" + d.hoy + "&categoria=Juveniles&molestia=si&cuota=al_dia", "atletas-filtrados"],
                ["/atletas/" + d.ficha + "?" + d.rango, "ficha"],
                ["/estadisticas?" + d.rango + "&comparar=" + d.comp.join("&comparar="), "estadisticas-comp"],
              ];

              for (const [ruta, nombre] of rutas) {
                const resp = await page.goto(d.origen + ruta, { waitUntil: "networkidle" });
                if (!resp.ok()) throw Error("HTTP " + resp.status() + " en " + ruta);
                for (const [w, h] of widths) {
                  await page.setViewportSize({ width: w, height: h });
                  await page.waitForTimeout(60);
                  const chk = await page.evaluate(() => {
                    const doc = document.documentElement;
                    const badSvg = Array.from(document.querySelectorAll(".grafico svg"))
                      .filter(s => s.getAttribute("preserveAspectRatio") === "none").length;
                    return { overflow: doc.scrollWidth > window.innerWidth, sw: doc.scrollWidth, iw: window.innerWidth, badSvg };
                  });
                  if (chk.overflow) throw Error(`Desborde horizontal en ${nombre} a ${w}px (${chk.sw} > ${chk.iw})`);
                  if (chk.badSvg) throw Error(`SVG con preserveAspectRatio=none en ${nombre}`);
                }
              }

              // Panel: una sola tarjeta de incidencia para Lucía aunque declare molestia y síntomas
              await page.goto(d.origen + "/panel?fecha=" + d.hoy, { waitUntil: "networkidle" });
              if (await page.locator(".reporte-alerta").count() !== 1) throw Error("Incidencia duplicada en /panel");

              // Ficha: sin duplicación visual de historial en escritorio (1024+) ni en móvil (390)
              await page.goto(d.origen + "/atletas/" + d.ficha + "?" + d.rango, { waitUntil: "networkidle" });
              await page.setViewportSize({ width: 1280, height: 800 });
              if (!(await page.locator(".solo-escritorio table.tabla-historial-diario").isVisible()))
                throw Error("Falta tabla de historial en escritorio");
              if (await page.locator(".reporte-diario.solo-movil:visible").count() !== 0)
                throw Error("Historial duplicado visible en escritorio");
              await page.setViewportSize({ width: 390, height: 844 });
              if (await page.locator(".solo-escritorio").isVisible())
                throw Error("Tabla ancha visible en móvil");
              if (await page.locator(".reporte-diario.solo-movil:visible").count() === 0)
                throw Error("Faltan tarjetas móviles en ficha");

              // Comparación en /estadisticas
              await page.goto(d.origen + "/estadisticas?" + d.rango + "&comparar=" + d.comp.join("&comparar="), { waitUntil: "networkidle" });
              await page.getByText("Comparación de atletas (3/4)", { exact: true }).waitFor();
              await page.getByText("Comparación · Suma McLean", { exact: true }).waitFor();
              await page.getByText("Comparación · Sueño histórico (separado)", { exact: true }).waitFor();

              // Capturas representativas móvil (390) y escritorio (1440) si se solicita
              if (d.capDir) {
                for (const [ruta, nombre, w, h, scrollSel] of [
                  ["/panel?fecha=" + d.hoy, "panel-390.png", 390, 844, null],
                  ["/panel?fecha=" + d.hoy, "panel-1440.png", 1440, 900, null],
                  ["/atletas?fecha=" + d.hoy, "atletas-390.png", 390, 844, null],
                  ["/atletas?fecha=" + d.hoy + "&categoria=Juveniles", "atletas-1440.png", 1440, 900, null],
                  ["/atletas/" + d.ficha + "?" + d.rango, "ficha-390.png", 390, 844, null],
                  ["/atletas/" + d.ficha + "?" + d.rango, "ficha-1440.png", 1440, 900, "#sec-historial"],
                  ["/estadisticas?" + d.rango + "&comparar=" + d.comp.join("&comparar="), "estadisticas-390.png", 390, 844, "#sec-comparacion"],
                  ["/estadisticas?" + d.rango + "&comparar=" + d.comp.join("&comparar="), "estadisticas-1440.png", 1440, 900, "#sec-comparacion"],
                  ["/asistencia?fecha=" + d.hoy, "asistencia-390.png", 390, 844, null],
                  ["/marcas?prueba=100m", "marcas-1440.png", 1440, 900, null],
                  ["/pagos", "pagos-1440.png", 1440, 900, null],
                  ["/cuenta", "cuenta-390.png", 390, 844, null],
                ]) {
                  await page.setViewportSize({ width: w, height: h });
                  await page.goto(d.origen + ruta, { waitUntil: "networkidle" });
                  if (scrollSel) {
                    await page.evaluate(sel => document.querySelector(sel)?.scrollIntoView({ block: "start" }), scrollSel);
                    await page.waitForTimeout(80);
                  }
                  await page.screenshot({ path: `${d.capDir}/${nombre}`, fullPage: false });
                }
              }

              // Menú Más sin JavaScript: bloquear main.js y verificar apertura nativa sin aria-expanded obsoleto
              const ctxNoJs = await page.context().browser().newContext({ javaScriptEnabled: false });
              const pNoJs = await ctxNoJs.newPage();
              await pNoJs.setViewportSize({ width: 390, height: 844 });
              const cookies = await page.context().cookies();
              await ctxNoJs.addCookies(cookies);
              await pNoJs.goto(d.origen + "/panel?fecha=" + d.hoy);
              const attrs = await pNoJs.locator("#menu-mas > summary").evaluate(el => ({
                hasAriaExpanded: el.hasAttribute("aria-expanded"),
              }));
              if (attrs.hasAriaExpanded) throw Error("El menú Más tiene aria-expanded estático sin JS");
              await pNoJs.locator("#menu-mas > summary").click();
              const abierto = await pNoJs.locator("#menu-mas").evaluate(el => el.open);
              if (!abierto) throw Error("El menú Más no abrió nativamente sin JS");
              // ATL-IMP-06 sin JS: /asistencia, /marcas, /pagos y /club en 320..1440px
              for (const ruta of ["/asistencia?fecha=" + d.hoy, "/marcas?prueba=100m", "/pagos", "/club"]) {
                const rNoJs = await pNoJs.goto(d.origen + ruta);
                if (!rNoJs.ok()) throw Error("Fallo sin JS en " + ruta);
              }
              await pNoJs.setViewportSize({ width: 390, height: 844 });
              await pNoJs.locator(".nav-publica-movil > summary").click();
              const pubAbierto = await pNoJs.locator(".nav-publica-movil").evaluate(el => el.open);
              if (!pubAbierto) throw Error("Navegación móvil pública no abrió sin JS");
              await ctxNoJs.close();

              // ATL-IMP-06 con JS: vistas complementarias del profesor en 5 resoluciones
              for (const [ruta, nombre] of [
                ["/asistencia?fecha=" + d.hoy, "asistencia"],
                ["/marcas?prueba=100m", "marcas"],
                ["/pagos", "pagos"],
                ["/cuenta", "cuenta"],
                ["/club", "club-auth"],
              ]) {
                const r6 = await page.goto(d.origen + ruta, { waitUntil: "networkidle" });
                if (!r6.ok()) throw Error("HTTP " + r6.status() + " en " + ruta);
                for (const [w, h] of widths) {
                  await page.setViewportSize({ width: w, height: h });
                  await page.waitForTimeout(50);
                  const ov = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
                  if (ov) throw Error(`Desborde horizontal en ${nombre} a ${w}px`);
                }
              }

              // Conservación de fecha consultada desde padrón hacia ficha
              await page.goto(d.origen + "/atletas?fecha=" + d.hoy, { waitUntil: "networkidle" });
              await page.locator(".item-atleta-diario").first().click();
              await page.waitForLoadState("networkidle");
              if (!page.url().includes("fecha=" + d.hoy)) throw Error("La ficha no conservó fecha del padrón");
              await page.getByText("Volver al padrón").waitFor();

              // Atleta en ATL-IMP-06: /parte (escala RPE, zonas múltiples y condicional) + /club anónimo
              const ctxAtleta = await page.context().browser().newContext();
              const pAtl = await ctxAtleta.newPage();
              await pAtl.goto(d.origen + "/auth/login", { waitUntil: "networkidle" });
              await pAtl.locator("input[name=identificador]").fill("lucia_imp04");
              await pAtl.locator("input[name=password]").fill(d.clave);
              await pAtl.locator('form[action="/auth/login"] button[type=submit]').click();
              await pAtl.waitForURL("**/inicio");
              await pAtl.goto(d.origen + "/parte", { waitUntil: "networkidle" });
              await pAtl.locator('label[for="entreno_hoy_si"]').click();
              await pAtl.locator(".escala-rpe").waitFor();
              await pAtl.locator('label[for="hay_molestia_si"]').click();
              await pAtl.locator('#zonas-molestia input[value="otro"]').check();
              await pAtl.locator("#bloque-molestia-otra").waitFor();
              for (const [w, h] of widths) {
                await pAtl.setViewportSize({ width: w, height: h });
                await pAtl.waitForTimeout(40);
                const ov = await pAtl.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
                if (ov) throw Error(`Desborde horizontal en /parte a ${w}px`);
              }
              if (d.capDir) {
                await pAtl.setViewportSize({ width: 390, height: 844 });
                await pAtl.screenshot({ path: `${d.capDir}/parte-390.png`, fullPage: false });
              }
              await ctxAtleta.close();

              // ATL-IMP-07 sin JS: envío completo del parte diario McLean desde login hasta persistencia
              const ctxParteNoJs = await page.context().browser().newContext({ javaScriptEnabled: false });
              const pParteNoJs = await ctxParteNoJs.newPage();
              await pParteNoJs.setViewportSize({ width: 390, height: 844 });
              await pParteNoJs.goto(d.origen + "/auth/login");
              await pParteNoJs.locator("input[name=identificador]").fill("camila_imp04");
              await pParteNoJs.locator("input[name=password]").fill(d.clave);
              await pParteNoJs.locator('form[action="/auth/login"] button[type=submit]').click();
              await pParteNoJs.waitForURL("**/inicio");
              await pParteNoJs.goto(d.origen + "/parte");
              for (const sel of ["#bloque-entrenamiento", "#bloque-molestia", "#bloque-molestia-otra", "#bloque-sintomas"]) {
                if (!(await pParteNoJs.locator(sel).isVisible())) {
                  throw Error("Bloque condicional oculto sin JS en /parte: " + sel);
                }
              }
              await pParteNoJs.locator('label[for="mclean_fatiga_4"]').click();
              await pParteNoJs.locator('label[for="mclean_sueno_4"]').click();
              await pParteNoJs.locator('label[for="mclean_dolor_muscular_3"]').click();
              await pParteNoJs.locator('label[for="mclean_estres_4"]').click();
              await pParteNoJs.locator('label[for="mclean_animo_5"]').click();
              await pParteNoJs.locator("#horas_sueno").fill("7.3");
              await pParteNoJs.locator('label[for="entreno_hoy_si"]').click();
              await pParteNoJs.locator("#tipo_entrenamiento_diario").selectOption("velocidad");
              await pParteNoJs.locator('label[for="rpe_diario_7"]').click();
              await pParteNoJs.locator("#duracion_total_min").fill("55");
              await pParteNoJs.locator('label[for="hay_molestia_si"]').click();
              await pParteNoJs.locator('#zonas-molestia input[value="rodillas"]').check();
              await pParteNoJs.locator('#zonas-molestia input[value="pantorrillas"]').check();
              await pParteNoJs.locator('#zonas-molestia input[value="otro"]').check();
              await pParteNoJs.locator("#molestia_zona_otra").fill("tendón aquiliano");
              await pParteNoJs.locator('label[for="molestia_dolor_5"]').click();
              await pParteNoJs.locator('label[for="afecta_entrenamiento_2"]').click();
              await pParteNoJs.locator('label[for="sintomas_enfermedad_si"]').click();
              await pParteNoJs.locator("#detalle_sintomas").fill("Congestión leve");
              await pParteNoJs.locator("#comentarios").fill("Envío completo sin JS");
              await pParteNoJs.getByRole("button", { name: /^(Enviar parte|Guardar cambios) del / }).click();
              await pParteNoJs.waitForURL("**/parte?fecha=" + d.hoy + "&ok=1");
              await pParteNoJs.getByRole("heading", { name: "Resumen del parte registrado" }).waitFor();
              if ((await pParteNoJs.locator("#horas_sueno").inputValue()) !== "7.3") throw Error("No persistió horas_sueno sin JS");
              if ((await pParteNoJs.locator("#duracion_total_min").inputValue()) !== "55") throw Error("No persistió duracion_total_min sin JS");
              if ((await pParteNoJs.locator("#molestia_zona_otra").inputValue()) !== "tendón aquiliano") throw Error("No persistió molestia_zona_otra sin JS");
              if (!(await pParteNoJs.locator('#zonas-molestia input[value="rodillas"]').isChecked())) throw Error("No persistió rodillas sin JS");
              if (!(await pParteNoJs.locator('#zonas-molestia input[value="pantorrillas"]').isChecked())) throw Error("No persistió pantorrillas sin JS");
              await pParteNoJs.goto(d.origen + "/inicio");
              await pParteNoJs.getByText("Parte de hoy cargado", { exact: true }).waitFor();
              await ctxParteNoJs.close();

              // Landing pública anónima en 5 resoluciones y capturas
              const ctxPub = await page.context().browser().newContext();
              const pPub = await ctxPub.newPage();
              await pPub.goto(d.origen + "/club", { waitUntil: "networkidle" });
              const textoPub = await pPub.textContent("body");
              if (textoPub.includes("Prevención de lesiones")) throw Error("Landing pública conserva afirmación no verificada");
              for (const [w, h] of widths) {
                await pPub.setViewportSize({ width: w, height: h });
                await pPub.waitForTimeout(40);
                const ov = await pPub.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
                if (ov) throw Error(`Desborde horizontal en /club a ${w}px`);
              }
              if (d.capDir) {
                await pPub.setViewportSize({ width: 390, height: 844 });
                await pPub.evaluate(() => document.querySelector("#club")?.scrollIntoView({ block: "start" }));
                await pPub.waitForTimeout(80);
                await pPub.screenshot({ path: `${d.capDir}/landing-390.png`, fullPage: false });
                await pPub.setViewportSize({ width: 1440, height: 900 });
                await pPub.evaluate(() => document.querySelector("#club")?.scrollIntoView({ block: "start" }));
                await pPub.waitForTimeout(80);
                await pPub.screenshot({ path: `${d.capDir}/landing-1440.png`, fullPage: false });
              }
              await ctxPub.close();
            }"""
            _correr_playwright(playwright, tmp, url, js2)

            # Fase 3: ATL-IMP-08 (flujo retroactivo, edición desde evolución, histórico incompleto y enlaces no elegibles)
            motor3 = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
            Base.metadata.create_all(motor3)
            ayer = fin - timedelta(days=1)
            hist_dia = fin - timedelta(days=2)
            pre_alta_dia = fin - timedelta(days=5)
            alta_dia = fin - timedelta(days=4)
            with Session(motor3) as db:
                profe3 = User(username="profe_imp08", full_name="Docente Retroactivo", role="profesor", hashed_password=hash_sintetico)
                atleta3 = User(username="atleta_imp08", full_name="Atleta Retroactivo", role="atleta",
                               hashed_password=hash_sintetico, fecha_alta=alta_dia)
                db.add_all([profe3, atleta3])
                db.flush()
                atl3_id = atleta3.id
                db.add(ParteDiaria(
                    atleta_id=atl3_id, fecha=pre_alta_dia, version_cuestionario="mclean_1_5",
                    mclean_sueno=4, mclean_fatiga=4, mclean_dolor_muscular=4, mclean_estres=4, mclean_animo=4,
                    horas_sueno=Decimal("7.5"), entreno_hoy=False,
                ))
                db.add(ParteDiaria(
                    atleta_id=atl3_id, fecha=hist_dia, version_cuestionario="historico_1_10",
                    sueno_calidad=7, fatiga=4, dolor_muscular=3, estres=4, animo=6,
                    horas_sueno=Decimal("7.5"), entreno_hoy=True, comentarios="incompleto previo",
                ))
                db.commit()

            motor_activo = motor3
            datos3 = json.dumps({
                "origen": url,
                "clave": clave,
                "hoy": fin.isoformat(),
                "ayer": ayer.isoformat(),
                "hist": hist_dia.isoformat(),
                "preAlta": pre_alta_dia.isoformat(),
                "atletaId": atl3_id,
            })
            js3 = "async page => { const d = " + datos3 + """;
              const login = async (p, usuario) => {
                await p.goto(d.origen + "/auth/login");
                await p.locator("input[name=identificador]").fill(usuario);
                await p.locator("input[name=password]").fill(d.clave);
                await p.locator('form[action="/auth/login"] button[type=submit]').click();
                await p.waitForURL(u => !u.pathname.startsWith("/auth/"));
              };
              const checkOverflow = async (p, nombre, w, h) => {
                await p.setViewportSize({ width: w, height: h });
                await p.waitForTimeout(40);
                const ov = await p.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
                if (ov) throw Error(`Desborde horizontal en ${nombre} a ${w}px`);
              };

              // Contexto móvil con JS: alta retroactiva en ayer + edición desde /mis-datos
              await page.setViewportSize({ width: 390, height: 844 });
              await login(page, "atleta_imp08");
              await page.goto(d.origen + "/parte", { waitUntil: "networkidle" });
              await page.getByText("Anterior al alta").first().waitFor();
              await page.locator(`a.parte-dia[href="/parte?fecha=${d.ayer}"]`).click();
              await page.waitForURL(`**/parte?fecha=${d.ayer}`);
              await checkOverflow(page, "parte-retro-390", 390, 844);
              await checkOverflow(page, "parte-retro-1440", 1440, 900);
              await page.setViewportSize({ width: 390, height: 844 });
              await page.locator('label[for="mclean_fatiga_4"]').click();
              await page.locator('label[for="mclean_sueno_5"]').click();
              await page.locator('label[for="mclean_dolor_muscular_4"]').click();
              await page.locator('label[for="mclean_estres_4"]').click();
              await page.locator('label[for="mclean_animo_5"]').click();
              await page.locator("#horas_sueno").fill("8.0");
              await page.locator('label[for="entreno_hoy_no"]').click();
              await page.locator('label[for="hay_molestia_no"]').click();
              await page.locator('label[for="sintomas_enfermedad_no"]').click();
              await page.locator("#comentarios").fill("Carga retroactiva JS");
              await page.getByRole("button", { name: /^(Enviar parte|Guardar cambios) del / }).click();
              await page.waitForURL(`**/parte?fecha=${d.ayer}&ok=1`);
              await page.locator(`a.parte-dia[href="/parte?fecha=${d.ayer}"]`).getByText("Registrado").waitFor();

              // Hoy sigue pendiente en /inicio
              await page.goto(d.origen + "/inicio", { waitUntil: "networkidle" });
              await page.getByText("Falta tu parte de hoy", { exact: true }).waitFor();

              // /mis-datos muestra Editar para ayer y omite Editar para pre_alta
              await page.goto(d.origen + "/mis-datos?dias=30", { waitUntil: "networkidle" });
              if (await page.locator(`a[href="/parte?fecha=${d.preAlta}"]`).count() !== 0)
                throw Error("Se mostró enlace de edición para registro pre_alta");
              await page.locator(`a[href="/parte?fecha=${d.ayer}"]`).click();
              await page.waitForURL(`**/parte?fecha=${d.ayer}`);
              await page.locator("#comentarios").fill("Corregido desde evolucion");
              await page.getByRole("button", { name: /^(Enviar parte|Guardar cambios) del / }).click();
              await page.waitForURL(`**/parte?fecha=${d.ayer}&ok=1`);
              if ((await page.locator("#comentarios").inputValue()) !== "Corregido desde evolucion")
                throw Error("No persistió edición desde /mis-datos");

              // Contexto móvil sin JS: editar registro histórico incompleto sin inventar mediciones, sesiones ni planificación
              const ctxNoJs = await page.context().browser().newContext({ javaScriptEnabled: false });
              const pNoJs = await ctxNoJs.newPage();
              await pNoJs.setViewportSize({ width: 390, height: 844 });
              await login(pNoJs, "atleta_imp08");
              await pNoJs.goto(d.origen + `/parte?fecha=${d.hist}`);
              await pNoJs.getByText("Escala 1 a 10").waitFor();
              await pNoJs.locator('textarea[name="comentarios"]').fill("Histórico editado sin JS");
              await pNoJs.getByRole("button", { name: /^(Enviar parte|Guardar cambios) del / }).click();
              await pNoJs.waitForURL(`**/parte?fecha=${d.hist}&ok=1`);
              if ((await pNoJs.locator('textarea[name="comentarios"]').inputValue()) !== "Histórico editado sin JS")
                throw Error("No persistió edición histórica incompleta sin JS");
              await ctxNoJs.close();

              // Profesor verifica indicador retroactivo en ficha
              const ctxProf = await page.context().browser().newContext();
              const pProf = await ctxProf.newPage();
              await login(pProf, "profe_imp08");
              await pProf.goto(d.origen + `/atletas/${d.atletaId}?desde=${d.ayer}&hasta=${d.ayer}`, { waitUntil: "networkidle" });
              await pProf.getByText("Registro retroactivo").first().waitFor();
              await checkOverflow(pProf, "ficha-retro-390", 390, 844);
              await checkOverflow(pProf, "ficha-retro-1440", 1440, 900);
              await ctxProf.close();
            }"""
            _correr_playwright(playwright, tmp, url, js3)
            with Session(motor3) as db:
                viajero = User(username="atleta_ux06", role="atleta", hashed_password=hash_sintetico)
                db.add(viajero)
                db.flush()
                db.add(ParteDiaria(
                    atleta_id=viajero.id, fecha=datetime(2027, 1, 3).date(),
                    version_cuestionario="mclean_1_5", mclean_sueno=4, mclean_fatiga=4,
                    mclean_dolor_muscular=4, mclean_estres=4, mclean_animo=4, horas_sueno=8,
                    entreno_hoy=True, rpe_diario=6, duracion_total_min=30, tipo_entrenamiento_diario="aerobico",
                ))
                db.commit()

            from app.tiempo import TZ
            viajes = Path(__file__).with_name("verificar_viajes_temporales.js").read_text(encoding="utf-8")
            datos_viajes = json.dumps({"origen": url, "clave": clave, "capDir": cap_str})
            fecha_fija = datetime(2027, 1, 10, 14, tzinfo=TZ)
            with patch("app.tiempo.ahora", return_value=fecha_fija):
                _correr_playwright(playwright, tmp, url, f"async page => await ({viajes})(page, {datos_viajes})")
            print("Chrome: confirmaciones dominicales y ocho recorridos ATL-UX-06 verificados.")
            motor3.dispose()
            print("Chrome: indicadores ATL-IMP-03, panel ATL-IMP-04, menú Más sin JS, vistas ATL-IMP-06 y flujo retroactivo ATL-IMP-08 verificados.")
    finally:
        server.should_exit = True
        hilo.join(5)
        listener.close()
        motor1.dispose()
        motor2.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Verificación web local con Playwright CLI")
    parser.add_argument("--capturas", type=Path, default=None, help="Carpeta opcional para guardar capturas PNG")
    args = parser.parse_args()
    verificacion(capturas_dir=args.capturas)
