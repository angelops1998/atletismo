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
    await tab.locator("input[name=identificador]").fill("atleta_ux04");
    await tab.locator("input[name=password]").fill(datos.clave);
    await tab.getByRole("button", {name: "Entrar"}).click();
  };
  const irAlParte = (tab, fecha = hoy) => tab.goto(datos.origen + "/parte?fecha=" + fecha);
  const preguntarPorEntreno = tab => tab.locator('label[for="entreno_hoy_si"]').click();
  const confirmarDomingo = page.locator("[data-delta-domingo]");
  const temporal = page.getByRole("dialog", {name: "Departamento de Viajes Temporales de Delta"});
  const etapaActiva = temporal.locator("[data-temporal-etapa]:not([hidden])");
  const continuar = temporal.locator("[data-temporal-avanzar]");
  const nombreEtapa = nombre => etapaActiva.getByRole("heading", {name: nombre, exact: true}).waitFor();
  const siguiente = page.getByRole("button", {name: "Siguiente", exact: true});
  const borrador = page.locator("#comentarios");
  const fecha = page.locator("#fecha-parte");

  await page.setViewportSize({width: 390, height: 844});
  await login(page);
  await irAlParte(page);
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

  await siguiente.press("Enter");
  await temporal.waitFor({timeout: 5000});
  await nombreEtapa("Anomalía temporal detectada");
  const variantes = await temporal.locator("[data-temporal-etapa]").evaluateAll(etapas =>
    etapas.map(etapa => etapa.querySelectorAll("[data-temporal-variantes] > template").length));
  comprobar(variantes.length === 10 && variantes.every(total => total >= 5), "Alguna etapa tiene menos de cinco mensajes.");
  const primerMensaje = await etapaActiva.locator("[data-temporal-variantes] p").textContent();
  await continuar.click();
  await nombreEtapa("Elegí una máquina del tiempo");
  await etapaActiva.getByRole("radio", {name: "DeLorean", exact: true}).check();
  await etapaActiva.getByRole("status").filter({hasText: "nafta del futuro"}).waitFor();
  await continuar.click();
  await nombreEtapa("Consulta al entrenador del futuro");
  comprobar(await continuar.isDisabled(), "Se puede saltar la consulta ficticia.");
  await temporal.getByRole("button", {name: "Abandonar"}).click();
  await temporal.waitFor({state: "hidden"});
  comprobar(await siguiente.evaluate(el => el === document.activeElement), "No se devolvió el foco a Siguiente.");

  await fecha.fill(futuro);
  if (!(await temporal.isVisible())) await fecha.press("Tab");
  await temporal.waitFor({timeout: 5000});
  await nombreEtapa("Anomalía temporal detectada");
  comprobar(await etapaActiva.locator("[data-temporal-variantes] p").textContent() !== primerMensaje,
    "La advertencia no varió respecto al intento anterior.");
  comprobar(await fecha.inputValue() === hoy, "El calendario conservó una fecha futura.");
  await continuar.click();
  await nombreEtapa("Elegí una máquina del tiempo");
  comprobar(await etapaActiva.locator("input:checked").count() === 0, "Se retuvo una selección ficticia.");
  comprobar(await etapaActiva.getByRole("radio").count() === 5, "Falta un transporte.");
  await etapaActiva.getByRole("radio", {name: "Cabina telefónica azul"}).check();
  await etapaActiva.getByRole("status").filter({hasText: "Parece chica"}).waitFor();
  await etapaActiva.getByRole("radio", {name: "Información clasificada"}).check();
  await etapaActiva.getByRole("status").filter({hasText: "misterioso"}).waitFor();

  const captura = async nombre => {
    if (datos.capDir) await page.screenshot({path: datos.capDir + "/atl-ux-04-" + nombre + ".png", animations: "disabled"});
  };
  const espera = async (titulo, segundos) => {
    const inicio = Date.now();
    await continuar.click();
    await nombreEtapa(titulo);
    comprobar(await continuar.isDisabled(), "La espera comenzó habilitada: " + titulo);
    const panel = etapaActiva.locator("[data-temporal-espera]");
    comprobar(await panel.getAttribute("data-temporal-espera") === String(segundos), "Duración incorrecta: " + titulo);
    const barra = etapaActiva.getByRole("progressbar", {name: "Progreso de la espera"});
    const mensajes = panel.locator("[data-temporal-variantes] p");
    const primero = await mensajes.textContent();
    await page.waitForFunction(anterior =>
      document.querySelector("[data-temporal-etapa]:not([hidden]) [data-temporal-variantes] p").textContent !== anterior,
    primero);
    comprobar(await continuar.isDisabled(), "Cambiar el mensaje saltó la espera: " + titulo);
    if (segundos === 15) {
      await panel.getByText("Se quedó en 99 %. Clásico.", {exact: true}).waitFor();
      comprobar((await barra.getAttribute("value")) === "99" && await continuar.isDisabled(),
        "La pausa al 99 % no retuvo el avance.");
      await captura("pausa-99");
    }
    await page.waitForFunction(() => !document.querySelector("[data-temporal-avanzar]").disabled);
    const duracion = Date.now() - inicio;
    comprobar(duracion >= segundos * 1000 && duracion < segundos * 1000 + 1250,
      "La espera cambió de duración: " + titulo + " (" + duracion + " ms).");
    comprobar(await barra.getAttribute("value") === "100", "La espera no terminó al 100 %.");
  };

  const alternarSimbolos = async () => {
    const muestra = (await etapaActiva.locator("[data-reto-muestra]").textContent()).trim();
    const coincidencias = etapaActiva.getByRole("button", {name: new RegExp(": " + muestra + "$")});
    for (const boton of await coincidencias.all()) {
      await boton.focus();
      await page.keyboard.press("Space");
      comprobar(await boton.getAttribute("aria-pressed") === "true", "No se alternó la casilla por teclado.");
    }
    return coincidencias;
  };

  await espera("Consulta al entrenador del futuro", 5);
  await continuar.click();
  await nombreEtapa("CAPTCHA de la oficina");
  comprobar(await etapaActiva.locator("[data-reto-codigo] svg text").count() === 5, "El código no se dibujó en SVG.");
  await captura("codigo-390");
  const entrada = etapaActiva.getByRole("textbox", {name: "Código de la fotocopia"});
  await entrada.fill("???");
  await continuar.click();
  const error = etapaActiva.getByRole("alert");
  await error.waitFor();
  const primerError = await error.textContent();
  await continuar.click();
  comprobar(await error.textContent() !== primerError, "El mensaje de error no varió.");
  await etapaActiva.getByText("Leer el código en texto").focus();
  await page.keyboard.press("Enter");
  const codigo = (await etapaActiva.locator("[data-reto-codigo-texto]").textContent()).replaceAll(", ", " ");
  comprobar(/^(?:[A-Z2-9] ){4}[A-Z2-9]$/.test(codigo) && /[A-Z]/.test(codigo) && /[2-9]/.test(codigo),
    "La alternativa no contiene letras y números legibles.");
  await entrada.fill(codigo.toLowerCase());
  await continuar.click();

  await nombreEtapa("Comprobación visual");
  await page.setViewportSize({width: 320, height: 640});
  const fichas = etapaActiva.getByRole("button", {name: /^Casilla /});
  comprobar(await fichas.count() === 6 && await fichas.locator("svg").count() === 6, "La cuadrícula no tiene seis dibujos.");
  await captura("cuadricula-320");
  await continuar.click();
  await etapaActiva.getByRole("alert").waitFor();
  comprobar(await (await alternarSimbolos()).count() === 2, "La cuadrícula no tiene dos coincidencias.");

  await page.setViewportSize({width: 390, height: 844});
  await espera("Revisión burocrática", 10);
  await continuar.click();
  await nombreEtapa("Declaración jurada temporal");
  await continuar.click();
  await etapaActiva.getByRole("alert").waitFor();
  await captura("deslizante-390");
  const objetivo = Number((await etapaActiva.locator("[data-reto-objetivo]").textContent()).match(/puesto ([2-6])/)[1]);
  const deslizador = etapaActiva.getByRole("slider", {name: "Posición de la pieza"});
  await deslizador.focus();
  for (let paso = 1; paso < objetivo; paso++) await page.keyboard.press("ArrowRight");
  comprobar(await deslizador.getAttribute("aria-valuetext") === "Puesto " + objetivo + " de 6", "El deslizador no informa su posición.");

  await continuar.click();
  await nombreEtapa("Confirmación extraordinaria");
  comprobar(await continuar.textContent() === "Confirmar lo extraordinario", "Falta la acción de confirmación explícita.");
  const adicional = etapaActiva.locator("[data-reto-adicional]");
  comprobar(!(await adicional.isVisible()), "La comprobación se anticipó a la casilla.");
  const casilla = etapaActiva.getByRole("checkbox");
  await casilla.focus();
  await page.keyboard.press("Space");
  await adicional.waitFor();
  await continuar.click();
  await etapaActiva.getByRole("alert").waitFor();
  await alternarSimbolos();
  await page.setViewportSize({width: 320, height: 640});
  comprobar(await temporal.getByRole("button", {name: "Abandonar"}).evaluate(el =>
    el.getBoundingClientRect().bottom <= innerHeight), "La salida no queda a la vista con el reto abierto.");
  await adicional.getByRole("button").last().scrollIntoViewIfNeeded();
  comprobar(await temporal.evaluate(el => {
    const pie = el.querySelector(".delta-dialogo-acciones").getBoundingClientRect().top;
    return Array.from(el.querySelectorAll("[data-reto-adicional] button")).every(boton =>
      boton.getBoundingClientRect().bottom <= pie);
  }), "Los botones del pie tapan la última comprobación.");
  await captura("casilla-320");
  await casilla.uncheck();
  comprobar(!(await adicional.isVisible()), "Desmarcar no ocultó la comprobación.");
  await casilla.check();
  comprobar(await adicional.locator('[aria-pressed="true"]').count() === 0, "Se conservó una comprobación desmarcada.");
  await alternarSimbolos();
  await page.setViewportSize({width: 390, height: 844});

  await espera("Autorización definitiva", 15);
  await continuar.click();
  await nombreEtapa("Certificado ficticio de viajero temporal");
  const sello = etapaActiva.getByText("Rechazado", {exact: true});
  await sello.waitFor();
  const resolucion = await etapaActiva.locator("[data-temporal-variantes] p").textContent();
  comprobar(await sello.evaluate(el => getComputedStyle(el).animationName === "delta-sellar"), "Falta la animación del sello.");
  await page.emulateMedia({reducedMotion: "reduce"});
  comprobar(await sello.evaluate(el => getComputedStyle(el).animationName === "none"), "El sello ignora el movimiento reducido.");
  comprobar(await temporal.locator("[data-temporal-progreso]").getAttribute("value") === "10", "El progreso no llegó al final.");
  for (const ancho of [320, 390, 1440]) {
    await page.setViewportSize({width: ancho, height: ancho === 1440 ? 900 : 780});
    const medidas = await temporal.evaluate(el => {
      const etapa = el.querySelector("[data-temporal-etapa]:not([hidden])");
      const {left, right} = el.getBoundingClientRect();
      return {left, right, viewport: innerWidth, ancho: etapa.clientWidth, contenido: etapa.scrollWidth};
    });
    comprobar(medidas.left >= 0 && medidas.right <= medidas.viewport && medidas.contenido <= medidas.ancho + 1,
      "Desborde horizontal del protocolo: " + JSON.stringify(medidas));
    if (datos.capDir && ancho !== 320) {
      await page.screenshot({path: datos.capDir + "/atl-ux-04-certificado-" + ancho + ".png", animations: "disabled"});
    }
  }
  await temporal.getByRole("button", {name: "Volver al parte"}).click();
  await temporal.waitFor({state: "hidden"});
  comprobar(await borrador.inputValue() === "Borrador que no viaja" && await fecha.inputValue() === hoy,
    "Se perdió el borrador o la fecha válida.");
  comprobar(await fecha.evaluate(el => el === document.activeElement), "El foco no volvió al calendario.");
  comprobar(solicitudesParte.length === 0 && page.url().endsWith("fecha=" + hoy),
    "La simulación navegó o pidió guardar el parte.");

  await siguiente.click();
  const nuevoCertificado = temporal.locator("[data-temporal-etapa]").last().locator("[data-temporal-variantes] p");
  comprobar(await nuevoCertificado.textContent() !== resolucion, "La resolución final no cambió en el nuevo intento.");
  const reiniciado = temporal.locator('[data-temporal-desafio="codigo"] input');
  comprobar(await reiniciado.inputValue() === "", "Se retuvo el código del intento previo.");
  await page.keyboard.press("Escape");
  await temporal.waitFor({state: "hidden"});

  // Aceptamos descartar el borrador de prueba para comprobar otras fechas.
  page.once("dialog", dialogo => dialogo.accept());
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
    comprobar(await tab.getByRole("button", {name: "Siguiente", exact: true}).count() === 0,
      "Se ofrece el procedimiento sin JavaScript.");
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
