"""Prueba ambos roles en Chrome local con Playwright CLI y SQLite efímero."""
import json
import os
import secrets
import shutil
import socket
import subprocess
import tempfile
import threading
from datetime import timedelta
from pathlib import Path

import uvicorn
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool


def verificacion():
    playwright = shutil.which("playwright-cli")
    if not playwright:
        raise RuntimeError("Se necesita playwright-cli y Chrome.")
    os.environ.update(DATABASE_URL="sqlite://", SECRET_KEY=secrets.token_hex(32), HTTPS_ONLY="false")
    from app.auth import hash_password
    from app.database import Base, get_db
    from app.main import app
    from app.models import Marca, ParteDiaria, User
    from app.tiempo import hoy

    clave = secrets.token_urlsafe(24)
    motor = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(motor)
    fin = hoy()
    inicio = fin - timedelta(days=12)
    with Session(motor) as db:
        hash_sintetico = hash_password(clave)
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

    def sesiones():
        with Session(motor) as db:
            yield db

    app.dependency_overrides[get_db] = sesiones
    with socket.socket() as listener, tempfile.TemporaryDirectory(prefix="atletismo-verificacion-") as tmp:
        listener.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{listener.getsockname()[1]}"
        rango = f"desde={inicio}&hasta={fin}"
        server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
        hilo = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        hilo.start()
        nombre = "-s=atletismo-" + secrets.token_hex(6)
        escenario = Path(tmp) / "escenario.js"
        datos = json.dumps({"origen": url, "clave": clave, "atleta": atleta_id, "rango": rango})
        escenario.write_text("async page => { const datos = " + datos + """ ;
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
        }""", encoding="utf-8")

        def cli(argumentos):
            resultado = subprocess.run([playwright, nombre, *argumentos], cwd=tmp, capture_output=True, timeout=90)
            # El CLI puede imprimir el código enviado y los datos efímeros.
            if resultado.returncode or b"### Error" in resultado.stdout:
                raise RuntimeError(f"Falló Playwright en {argumentos[0]}.")

        try:
            for _ in range(100):
                if server.started:
                    break
                hilo.join(0.05)
            if not server.started:
                raise RuntimeError("El servidor local no inició.")
            cli(["open", url, "--browser=chrome"])
            cli(["run-code", "--filename", str(escenario)])
            print("Chrome: profesor (estadísticas y ficha) y atleta (evolución) verificados.")
        finally:
            subprocess.run([playwright, nombre, "close"], cwd=tmp, capture_output=True, timeout=30)
            server.should_exit = True
            hilo.join(5)
            motor.dispose()


if __name__ == "__main__":
    verificacion()
