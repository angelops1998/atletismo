async (page, datos) => {
  const hoy = "2027-01-10";
  const domingoGuardado = "2027-01-03";
  const domingoPasado = "2026-12-27";
  const futuro = "2027-01-11";

  const comprobar = (resultado, mensaje) => {
    if (!resultado) throw new Error(mensaje);
  };
  const login = async tab => {
    await tab.goto(datos.origen + "/auth/login");
    await tab.locator("input[name=identificador]").fill("atleta_ux06");
    await tab.locator("input[name=password]").fill(datos.clave);
    await tab.getByRole("button", {name: "Entrar"}).click();
  };
  const irAlParte = (tab, fecha = hoy) => tab.goto(datos.origen + "/parte?fecha=" + fecha);
  const preguntarPorEntreno = tab => tab.locator('label[for="entreno_hoy_si"]').click();
  const confirmarDomingo = page.locator("[data-delta-domingo]");
  const temporal = page.locator("[data-delta-temporal]");
  const etapaActiva = temporal.locator("[data-temporal-etapa]:not([hidden])");
  const continuar = temporal.locator("[data-temporal-avanzar]");
  const nombreEtapa = nombre => etapaActiva.getByRole("heading", {name: nombre, exact: true}).waitFor();
  const siguiente = page.getByRole("button", {name: "Siguiente", exact: true});
  const manana = page.getByRole("button", {name: /Mañana$/});
  const dias = page.locator(".parte-dias li");
  const fechasDe = lista => lista.locator("time").evaluateAll(fechas => fechas.map(fecha => fecha.dateTime));
  const borrador = page.locator("#comentarios");
  const fecha = page.locator("#fecha-parte");

  await page.setViewportSize({width: 390, height: 844});
  await login(page);
  await irAlParte(page);
  if (datos.capDir) {
    await page.screenshot({path: datos.capDir + "/atl-ux-06-calendario-390.png", animations: "disabled"});
  }
  const recientes = await fechasDe(dias);
  comprobar(recientes.length === 8 && recientes.at(-2) === hoy && recientes.at(-1) === futuro &&
    recientes.every((dia, indice) => indice === 0 || recientes[indice - 1] < dia),
  "La tira reciente no muestra ocho días en orden, con mañana después de hoy.");
  comprobar(await manana.isEnabled() && await manana.getAttribute("type") === "button",
    "Mañana debe abrir el protocolo mediante un botón.");
  await page.getByRole("link", {name: "Semana anterior"}).click();
  await page.waitForURL("**/parte?fecha=" + domingoGuardado);
  const anteriores = await fechasDe(dias);
  comprobar(anteriores.length === 7 && anteriores.at(-1) === domingoGuardado &&
    anteriores.every((dia, indice) => indice === 0 || anteriores[indice - 1] < dia) &&
    await manana.count() === 0, "La navegación del período anterior cambió.");
  await page.getByRole("link", {name: "Semana siguiente"}).click();
  await page.waitForURL("**/parte?fecha=" + hoy);
  await preguntarPorEntreno(page);
  await confirmarDomingo.getByRole("heading", {name: "¿Entrenaste hoy?", exact: true}).waitFor();
  await confirmarDomingo.getByRole("button", {name: "Continuar"}).click();
  await confirmarDomingo.getByRole("heading", {
    name: "¿Un domingo 10 de enero por la tarde? ¿Y el entrenador aprobó esa decisión?", exact: true
  }).waitFor();
  await page.keyboard.press("Escape");
  await confirmarDomingo.waitFor({state: "hidden"});
  await page.waitForFunction(() => document.activeElement.id === "entreno_hoy_si");
  comprobar(await page.locator('input[name="entreno_hoy"]:checked').count() === 0,
    "Escape no restauró la respuesta dominical vacía.");

  await borrador.fill("Borrador que no viaja");
  const solicitudesParte = [];
  page.on("request", request => {
    if (new URL(request.url()).pathname === "/parte") solicitudesParte.push(request.method());
  });

  await manana.press("Enter");
  await temporal.waitFor({timeout: 5000});
  await nombreEtapa("Anomalía temporal detectada");
  const estadoRotacion = () => page.evaluate(() => JSON.parse(sessionStorage.getItem("delta.temporal.rotacion.v1")));
  const tipos = ["numero", "letras", "cuadricula", "imagenes", "secuencia", "deslizante", "casilla"];
  const rutas = [];
  const vistos = new Set();
  const ordenes = new Set();
  const reacciones = new Set();
  const terminos = new Set();
  const opciones = [
    ["Aprobado en otra línea temporal.", "En esta, no.", "Gracias por perder tu tiempo con nosotros."],
    ["Tu solicitud ha sido aprobada.", "Con efecto a partir de mañana.", "Podías haber esperado."],
    ["El entrenador del futuro respondió.", "Dijo que no.", "Atentamente, administración."],
    ["Encontramos una realidad en la que está permitido.", "Lamentablemente, no es esta.", "Gracias por tu comprensión."],
    ["Enhorabuena. Has superado todas las verificaciones.", "Eso no cambia absolutamente nada.", "Volvé mañana. Literalmente."],
    ["Hemos consultado con tu yo del futuro.", "Dice que todavía no entrenaste.", "Caso cerrado."],
    ["Solicitud denegada por motivos técnicos.", "Mañana todavía no existe.", "Disculpa las molestias."]
  ].map(respuesta => JSON.stringify(respuesta));
  const versiones = await temporal.locator("[data-resolucion-id]").evaluateAll(plantillas =>
    plantillas.map(p => JSON.stringify(Array.from(p.content.children, linea => linea.textContent))));
  comprobar(JSON.stringify(versiones) === JSON.stringify(opciones), "Cambió una resolución aprobada.");

  const registrarRuta = async () => {
    await nombreEtapa("Anomalía temporal detectada");
    const ruta = await temporal.locator("[data-temporal-desafio]").evaluateAll(nodos =>
      nodos.map(nodo => nodo.dataset.temporalDesafio));
    comprobar(ruta.length === 4 && new Set(ruta).size === 4 && ruta.every(tipo => tipos.includes(tipo)),
      "El recorrido no trae cuatro tipos distintos.");
    comprobar(rutas.at(-1) !== ruta.join(","), "Dos intentos consecutivos repitieron exactamente el recorrido.");
    rutas.push(ruta.join(","));
    comprobar(await temporal.locator("[data-resolucion-contenido] > *").count() === 0,
      "Se eligió un certificado antes de completar el trámite.");
    return ruta;
  };
  const cerrar = async etiqueta => {
    await temporal.getByRole("button", {name: etiqueta, exact: true}).click();
    await temporal.waitFor({state: "hidden"});
  };

  await registrarRuta();
  const primerMensaje = await etapaActiva.locator("[data-temporal-variantes] p").textContent();
  await continuar.click();
  await etapaActiva.getByRole("radio", {name: "DeLorean", exact: true}).check();
  await continuar.click();
  await nombreEtapa("Consulta al entrenador del futuro");
  comprobar(await continuar.isDisabled(), "Se puede saltar la consulta ficticia.");
  await cerrar("Abandonar");
  await page.waitForFunction(() => document.activeElement.hasAttribute("data-manana-temporal"));
  comprobar((await estadoRotacion()).ultimoCertificado === null, "Abandonar consumió el primer certificado.");

  await fecha.fill(futuro);
  if (!(await temporal.isVisible())) await fecha.press("Tab");
  await temporal.waitFor({timeout: 5000});
  await registrarRuta();
  comprobar(await etapaActiva.locator("[data-temporal-variantes] p").textContent() !== primerMensaje,
    "La advertencia no cambió en el segundo intento.");
  comprobar(await fecha.inputValue() === hoy, "El calendario conservó una fecha futura.");

  const captura = async nombre => {
    if (datos.capDir) await page.screenshot({path: datos.capDir + "/atl-ux-06-" + nombre + ".png", animations: "disabled"});
  };
  const esperar = async (segundos, real) => {
    const inicio = Date.now();
    await continuar.click();
    const panel = etapaActiva.locator("[data-temporal-espera]");
    comprobar(await panel.getAttribute("data-temporal-espera") === String(segundos) && await continuar.isDisabled(),
      "La espera no comenzó con el plazo esperado.");
    const barra = panel.getByRole("progressbar");
    if (!real) await page.clock.fastForward(segundos * 1000 - 500);
    if (segundos === 15) {
      await panel.getByText("Se quedó en 99 %. Clásico.", {exact: true}).waitFor();
      comprobar(await barra.getAttribute("value") === "99" && await continuar.isDisabled(),
        "La pausa visual no coincide con el último tramo.");
    }
    if (!real) {
      comprobar(await continuar.isDisabled(), "Se puede continuar antes del plazo.");
      await page.clock.fastForward(600);
    }
    await page.waitForFunction(() => !document.querySelector("[data-temporal-avanzar]").disabled);
    if (real) {
      const duracion = Date.now() - inicio;
      comprobar(duracion >= segundos * 1000 && duracion < segundos * 1000 + 1250,
        "La espera real cambió de duración: " + duracion + " ms.");
    }
    comprobar(await barra.getAttribute("value") === "100", "La espera no terminó al 100 %.");
  };

  const marcarCoincidencias = async contenedor => {
    const muestra = (await contenedor.locator("[data-reto-muestra]").textContent()).trim();
    const acertados = contenedor.getByRole("button", {name: new RegExp(": " + muestra + "$")});
    const botones = await acertados.all();
    comprobar(botones.length > 0, "La muestra no tiene una alternativa identificable.");
    for (const boton of botones) {
      await boton.press("Space");
      comprobar(await boton.getAttribute("aria-pressed") === "true", "No funciona la selección por teclado.");
    }
  };

  const resolver = async probarError => {
    const reto = etapaActiva.locator("[data-temporal-desafio]");
    const tipo = await reto.getAttribute("data-temporal-desafio");
    vistos.add(tipo);
    if (probarError) {
      await continuar.click();
      await reto.getByRole("alert").waitFor();
      await captura(tipo);
    }
    if (tipo === "numero" || tipo === "letras") {
      comprobar(await reto.locator("[data-reto-codigo] svg text").count() === 5, "Código SVG incompleto.");
      await reto.getByText("Leer el código en texto").press("Enter");
      const codigo = (await reto.locator("[data-reto-codigo-texto]").textContent()).replaceAll(", ", "");
      comprobar(tipo === "numero" ? /^[2-9]{5}$/.test(codigo) : /^[A-Z]{5}$/.test(codigo), "Tipo de código incorrecto.");
      await reto.getByRole("textbox").fill(codigo.toLowerCase());
    } else if (tipo === "cuadricula" || tipo === "imagenes") {
      await marcarCoincidencias(reto);
    } else if (tipo === "secuencia") {
      const orden = await reto.locator("[data-reto-secuencia-original] li").allTextContents();
      const fichas = reto.locator("[data-reto-secuencia-opciones]");
      comprobar(orden.length === 3, "Secuencia de referencia incompleta.");
      await fichas.getByRole("button", {name: orden[0], exact: true}).click();
      await reto.getByRole("button", {name: "Borrar selección"}).click();
      comprobar(await reto.locator("output").textContent() === "", "No se pudo reiniciar la secuencia.");
      for (const nombre of orden) await fichas.getByRole("button", {name: nombre, exact: true}).press("Enter");
    } else if (tipo === "deslizante") {
      const objetivo = Number((await reto.locator("[data-reto-objetivo]").textContent()).match(/puesto ([2-6])/)[1]);
      const deslizador = reto.getByRole("slider");
      await deslizador.focus();
      for (let paso = 1; paso < objetivo; paso++) await page.keyboard.press("ArrowRight");
      comprobar(await deslizador.getAttribute("aria-valuetext") === "Puesto " + objetivo + " de 6", "Posición inaccesible.");
    } else {
      comprobar(tipo === "casilla", "Tipo de reto desconocido: " + tipo);
      const adicional = reto.locator("[data-reto-adicional]");
      const casilla = reto.getByRole("checkbox");
      comprobar(!await adicional.isVisible(), "La prueba adicional se mostró antes de marcar la casilla.");
      await casilla.press("Space");
      await marcarCoincidencias(adicional);
      await casilla.uncheck();
      comprobar(!await adicional.isVisible() && await adicional.locator('[aria-pressed="true"]').count() === 0,
        "Desmarcar retuvo la selección anterior.");
      await casilla.check();
      await marcarCoincidencias(adicional);
    }
  };

  const completar = async real => {
    await continuar.click();
    await nombreEtapa("Elegí una máquina del tiempo");
    const transportes = etapaActiva.locator("[data-temporal-transportes]");
    ordenes.add(JSON.stringify(await transportes.locator("label").allTextContents()));
    await etapaActiva.getByRole("radio", {name: "DeLorean", exact: true}).check();
    reacciones.add(await etapaActiva.getByRole("status").textContent());
    await esperar(5, real);
    await continuar.click();
    await resolver(real);
    await continuar.click();
    await resolver(real);
    await esperar(10, real);
    await continuar.click();
    await nombreEtapa("Términos y condiciones intertemporales");
    terminos.add(JSON.stringify(await etapaActiva.getByRole("listitem").allTextContents()));
    await resolver(real);
    await continuar.click();
    await nombreEtapa("Confirmación extraordinaria");
    await resolver(real);
    await esperar(15, real);
    await continuar.click();
    await page.getByRole("dialog", {name: /^RECHAZADO /}).waitFor();
    const resolucion = JSON.stringify(await temporal.locator("[data-resolucion-contenido] > *").allTextContents());
    const rotacion = await estadoRotacion();
    comprobar(opciones[Number(rotacion.ultimoCertificado)] === resolucion, "El identificador no coincide con la resolución.");
    return resolucion;
  };

  const certificados = [await completar(true)];
  comprobar(certificados[0] === opciones[0], "El primer recorrido completado no mostró la resolución inaugural.");
  const sello = etapaActiva.getByText("RECHAZADO", {exact: true});
  comprobar(await sello.evaluate(el => getComputedStyle(el).animationName === "delta-sellar"), "Falta la animación del sello.");
  await page.emulateMedia({reducedMotion: "reduce"});
  comprobar(await sello.evaluate(el => getComputedStyle(el).animationName === "none"), "El sello ignora el movimiento reducido.");
  comprobar(!await temporal.locator("#delta-temporal-titulo").isVisible() &&
    await temporal.locator("[data-temporal-progreso]").getAttribute("value") === "10", "Presentación final incorrecta.");
  for (const ancho of [320, 390, 1440]) {
    await page.setViewportSize({width: ancho, height: ancho === 1440 ? 900 : 780});
    const medidas = await sello.evaluate(el => {
      const dialogo = el.closest("dialog");
      const etapa = el.closest("section");
      const {left, right} = dialogo.getBoundingClientRect();
      const css = getComputedStyle(el);
      const matriz = new DOMMatrixReadOnly(css.transform);
      return {left, right, viewport: innerWidth, ancho: etapa.clientWidth, contenido: etapa.scrollWidth,
        borde: css.borderTopStyle, grados: Math.atan2(matriz.b, matriz.a) * 180 / Math.PI, sello: el.offsetWidth};
    });
    comprobar(medidas.left >= 0 && medidas.right <= medidas.viewport && medidas.contenido <= medidas.ancho + 1 &&
      medidas.borde === "double" && Math.abs(medidas.grados + 9) < 0.1 && (ancho !== 1440 || medidas.sello === 250),
    "Composición del certificado incorrecta: " + JSON.stringify(medidas));
    await captura("certificado-" + ancho);
  }
  await cerrar("Volver al parte");
  await page.waitForFunction(() => document.activeElement.id === "fecha-parte");
  comprobar(await borrador.inputValue() === "Borrador que no viaja" && await fecha.inputValue() === hoy &&
    solicitudesParte.length === 0, "El protocolo alteró la fecha, el borrador o realizó una solicitud de registro.");

  await borrador.fill("");
  const guardado = await estadoRotacion();
  await page.reload();
  comprobar(JSON.stringify(await estadoRotacion()) === JSON.stringify(guardado), "La bolsa se perdió al recargar.");
  await page.setViewportSize({width: 390, height: 844});
  await page.clock.install();

  for (let intento = 1; intento < 8; intento++) {
    if (intento === 4) {
      const antes = await estadoRotacion();
      await siguiente.click();
      await registrarRuta();
      await cerrar("Abandonar");
      const despues = await estadoRotacion();
      comprobar(JSON.stringify(despues.certificados) === JSON.stringify(antes.certificados) &&
        despues.ultimoCertificado === antes.ultimoCertificado, "Abandonar gastó una resolución disponible.");
      await page.reload();
      comprobar(JSON.stringify(await estadoRotacion()) === JSON.stringify(despues), "El abandono no sobrevivió a la recarga.");
    }
    await siguiente.click();
    await registrarRuta();
    certificados.push(await completar(false));
    await cerrar("Volver al parte");
  }

  comprobar(new Set(certificados.slice(0, 7)).size === 7, "Hubo certificados repetidos antes de agotar la bolsa.");
  comprobar(certificados[6] !== certificados[7], "Se repitió el certificado al empezar el segundo ciclo.");
  comprobar(vistos.size === 7 && new Set(rutas).size > 1, "No se probaron los siete tipos o las combinaciones no cambiaron.");
  comprobar(ordenes.size > 1 && reacciones.size > 1 && terminos.size > 1, "Las opciones, reacciones o cláusulas no variaron.");
  const persistido = await estadoRotacion();
  comprobar(JSON.stringify(Object.keys(persistido).sort()) === JSON.stringify(
    ["certificados", "recorrido", "retos", "ultimoCertificado"]) &&
    [...persistido.certificados, persistido.ultimoCertificado].every(id => /^[0-6]$/.test(id)) &&
    [...persistido.retos, ...persistido.recorrido].every(id => tipos.includes(id)),
  "La sesión guardó algo distinto de los identificadores anónimos.");

  await irAlParte(page, domingoGuardado);
  comprobar(await page.locator("#entreno_hoy_si").isChecked(), "No se precargó el entrenamiento dominical.");
  comprobar(!(await confirmarDomingo.isVisible()), "Abrir un domingo guardado disparó el diálogo.");
  await preguntarPorEntreno(page);
  comprobar(!(await confirmarDomingo.isVisible()), "Volver a pulsar Sí sin cambio disparó el diálogo.");

  await irAlParte(page, domingoPasado);
  await preguntarPorEntreno(page);
  await confirmarDomingo.getByRole("heading", {name: "¿Entrenaste el 27 de diciembre de 2026?", exact: true}).waitFor();
  await confirmarDomingo.getByRole("button", {name: "Continuar"}).click();
  await confirmarDomingo.getByRole("heading", {
    name: "¿Un domingo 27 de diciembre de 2026 por la tarde? ¿Y el entrenador aprobó esa decisión?", exact: true
  }).waitFor();
  await confirmarDomingo.getByRole("button", {name: "Sí, entrené"}).click();
  await confirmarDomingo.waitFor({state: "hidden"});
  comprobar(await page.locator("#entreno_hoy_si").isChecked(), "La segunda confirmación no aplicó Sí.");

  const noJS = await page.context().browser().newContext({javaScriptEnabled: false});
  try {
    const tab = await noJS.newPage();
    await login(tab);
    await irAlParte(tab);
    comprobar(await tab.locator("#fecha-parte").getAttribute("max") === hoy, "Falta el límite HTML.");
    comprobar(await tab.getByRole("button", {name: "Siguiente", exact: true}).isDisabled() &&
      await tab.getByRole("button", {name: /Mañana$/}).isDisabled() &&
      (await fechasDe(tab.locator(".parte-dias li"))).at(-1) === futuro,
    "Mañana o Siguiente quedaron habilitados sin JavaScript.");
    await tab.locator("#fecha-parte").fill(futuro);
    comprobar(await tab.locator("#fecha-parte").evaluate(el => el.validity.rangeOverflow),
      "HTML acepta una fecha futura.");
    await tab.getByRole("button", {name: "Ir a la fecha"}).click();
    comprobar(tab.url().endsWith("fecha=" + hoy), "El calendario HTML navegó a una fecha futura.");
    comprobar((await tab.request.get(datos.origen + "/parte?fecha=" + futuro)).status() === 422,
      "El servidor aceptó una fecha futura.");
  } finally {
    await noJS.close();
  }
}
