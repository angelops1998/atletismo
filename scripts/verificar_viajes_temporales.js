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
    await tab.locator("input[name=identificador]").fill("atleta_ux05");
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
    await page.screenshot({path: datos.capDir + "/atl-ux-05-calendario-390.png", animations: "disabled"});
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
  const variantes = await temporal.locator("[data-temporal-etapa]").evaluateAll(etapas =>
    etapas.map(etapa => etapa.querySelectorAll(":is([data-temporal-variantes], [data-temporal-resolucion]) > template").length));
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
  comprobar(await manana.evaluate(el => el === document.activeElement), "No se devolvió el foco a Mañana.");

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
    if (datos.capDir) await page.screenshot({path: datos.capDir + "/atl-ux-05-" + nombre + ".png", animations: "disabled"});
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
  await nombreEtapa("Términos y condiciones intertemporales");
  const terminos = await etapaActiva.getByRole("listitem").allTextContents();
  comprobar(JSON.stringify(terminos) === JSON.stringify([
    "Me comprometo a no dar spoilers del futuro.",
    "Comprendo que Delta no cubre daños ocasionados por paradojas temporales.",
    "Acepto que el entrenador de esta dimensión tiene la última palabra.",
    "Reconozco que probablemente habría sido más fácil esperar hasta mañana."
  ]) && await continuar.textContent() === "Aceptar y continuar", "Los términos intertemporales cambiaron.");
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
  const sello = etapaActiva.getByText("RECHAZADO", {exact: true});
  await sello.waitFor();
  const opciones = [
    ["Aprobado en otra línea temporal.", "En esta, no.", "Gracias por perder tu tiempo con nosotros."],
    ["Tu solicitud ha sido aprobada.", "Con efecto a partir de mañana.", "Podías haber esperado."],
    ["El entrenador del futuro respondió.", "Dijo que no.", "Atentamente, administración."],
    ["Encontramos una realidad en la que está permitido.", "Lamentablemente, no es esta.", "Gracias por tu comprensión."],
    ["Enhorabuena. Has superado todas las verificaciones.", "Eso no cambia absolutamente nada.", "Volvé mañana. Literalmente."],
    ["Hemos consultado con tu yo del futuro.", "Dice que todavía no entrenaste.", "Caso cerrado."],
    ["Solicitud denegada por motivos técnicos.", "Mañana todavía no existe.", "Disculpa las molestias."]
  ].map(respuesta => JSON.stringify(respuesta));
  const versiones = await etapaActiva.locator("[data-temporal-resolucion] > template").evaluateAll(plantillas =>
    plantillas.map(p => JSON.stringify(Array.from(p.content.children, linea => linea.textContent))));
  const lineas = etapaActiva.locator("[data-resolucion-contenido] > *");
  const resolucion = JSON.stringify(await lineas.allTextContents());
  comprobar(JSON.stringify(versiones) === JSON.stringify(opciones) && opciones.includes(resolucion),
    "La resolución no coincide con una de las siete opciones exactas de tres líneas.");
  comprobar(!await temporal.locator("#delta-temporal-titulo").isVisible() &&
    !await temporal.locator("[data-temporal-progreso]").isVisible() &&
    await temporal.locator("[data-temporal-progreso]").getAttribute("value") === "10",
  "La resolución conserva encabezados del trámite o se adelantó al final.");
  comprobar(await page.getByRole("dialog", {name: /^RECHAZADO /}).isVisible(),
    "El nombre accesible del certificado no anuncia el rechazo.");
  comprobar(await sello.evaluate(el => getComputedStyle(el).animationName === "delta-sellar"), "Falta la animación del sello.");
  await page.emulateMedia({reducedMotion: "reduce"});
  comprobar(await sello.evaluate(el => getComputedStyle(el).animationName === "none"), "El sello ignora el movimiento reducido.");
  for (const ancho of [320, 390, 1440]) {
    await page.setViewportSize({width: ancho, height: ancho === 1440 ? 900 : 780});
    const medidas = await temporal.evaluate(el => {
      const etapa = el.querySelector("[data-temporal-etapa]:not([hidden])");
      const {left, right} = el.getBoundingClientRect();
      return {left, right, viewport: innerWidth, ancho: etapa.clientWidth, contenido: etapa.scrollWidth};
    });
    comprobar(medidas.left >= 0 && medidas.right <= medidas.viewport && medidas.contenido <= medidas.ancho + 1,
      "Desborde horizontal del protocolo: " + JSON.stringify(medidas));
    const estilo = await sello.evaluate(el => {
      const css = getComputedStyle(el);
      const giro = new DOMMatrixReadOnly(css.transform);
      return {borde: css.borderTopStyle, grados: Math.atan2(giro.b, giro.a) * 180 / Math.PI,
        ancho: el.offsetWidth, centrado: getComputedStyle(el.parentElement).textAlign};
    });
    comprobar(estilo.borde === "double" && Math.abs(estilo.grados + 9) < 0.1 && estilo.centrado === "center" &&
      (ancho !== 1440 || estilo.ancho === 250), "El sello no respeta la composición: " + JSON.stringify(estilo));
    if (datos.capDir && ancho !== 320) {
      await page.screenshot({path: datos.capDir + "/atl-ux-05-certificado-" + ancho + ".png", animations: "disabled"});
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
  const nuevoCertificado = JSON.stringify(await temporal.locator("[data-resolucion-contenido] > *").allTextContents());
  comprobar(nuevoCertificado !== resolucion && opciones.includes(nuevoCertificado),
    "La resolución del nuevo intento no cambió o no coincide con las opciones.");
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
