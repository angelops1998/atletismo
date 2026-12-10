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
    await tab.locator("input[name=identificador]").fill("atleta_ux03");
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
  comprobar(await page.locator('input[name="entreno_hoy"]:checked').count() === 0,
    "Escape no restauró la respuesta dominical vacía.");

  await borrador.fill("Borrador que no viaja");
  const solicitudesParte = [];
  page.on("request", request => {
    if (new URL(request.url()).pathname === "/parte") solicitudesParte.push(request.method());
  });

  await siguiente.focus();
  await page.keyboard.press("Enter");
  await nombreEtapa("Anomalía temporal detectada");
  const primerMensaje = await etapaActiva.locator("[data-temporal-variantes] p").textContent();
  await continuar.click();
  await nombreEtapa("Elegí una máquina del tiempo");
  await etapaActiva.getByRole("radio", {name: "Cronómetro con marcha atrás"}).check();
  await continuar.click();
  await nombreEtapa("Consulta al entrenador del futuro");
  comprobar(await continuar.isDisabled(), "Se puede saltar la consulta ficticia.");
  await temporal.getByRole("button", {name: "Abandonar"}).click();
  await temporal.waitFor({state: "hidden"});
  comprobar(await siguiente.evaluate(el => el === document.activeElement), "No se devolvió el foco a Siguiente.");

  await fecha.fill(futuro);
  await nombreEtapa("Anomalía temporal detectada");
  comprobar(await etapaActiva.locator("[data-temporal-variantes] p").textContent() !== primerMensaje,
    "La advertencia no varió respecto al intento anterior.");
  comprobar(await fecha.inputValue() === hoy, "El calendario conservó una fecha futura.");
  await continuar.click();
  await nombreEtapa("Elegí una máquina del tiempo");
  comprobar(await etapaActiva.locator("input:checked").count() === 0, "Se retuvo una selección ficticia.");
  await etapaActiva.getByRole("radio", {name: "Testigo de relevos a propulsión"}).check();

  const espera = async (titulo, segundos, reducir) => {
    await page.emulateMedia({reducedMotion: reducir ? "reduce" : "no-preference"});
    const inicio = Date.now();
    await continuar.click();
    await nombreEtapa(titulo);
    comprobar(await continuar.isDisabled(), "La espera comenzó habilitada: " + titulo);
    const barra = etapaActiva.getByRole("progressbar", {name: "Tiempo de espera"});
    comprobar(await barra.getAttribute("max") === String(segundos), "Duración incorrecta: " + titulo);
    if (reducir) {
      comprobar(await etapaActiva.locator(".delta-temporal-pista svg").evaluate(el =>
        getComputedStyle(el).animationName === "none"), "La pista ignora el movimiento reducido.");
    } else {
      comprobar(await etapaActiva.locator(".delta-temporal-pista svg").evaluate(el =>
        getComputedStyle(el).animationName === "delta-en-pista"), "Falta la animación de pista.");
    }
    if (datos.capDir && segundos === 10) {
      await page.screenshot({path: datos.capDir + "/atl-ux-03-espera-390.png", animations: "disabled"});
    }
    await page.waitForFunction(() => !document.querySelector("[data-temporal-avanzar]").disabled);
    comprobar(Date.now() - inicio >= segundos * 1000, "La espera se habilitó demasiado pronto: " + titulo);
  };

  await espera("Consulta al entrenador del futuro", 5, true);
  await continuar.click();
  await nombreEtapa("CAPTCHA simulado");
  const captcha = await etapaActiva.locator("legend").textContent();
  await etapaActiva.locator("input:not([data-respuesta])").first().check();
  await continuar.click();
  await etapaActiva.getByRole("alert").waitFor();
  await etapaActiva.locator("[data-respuesta]").check();
  await continuar.click();
  await nombreEtapa("Examen de calendario");
  const examen = await etapaActiva.locator("legend").textContent();
  await etapaActiva.locator("[data-respuesta]").check();

  await espera("Revisión burocrática", 10, false);
  await continuar.click();
  await nombreEtapa("Declaración jurada temporal");
  await continuar.click();
  await nombreEtapa("Declaración jurada temporal");
  await etapaActiva.getByRole("checkbox").check();
  await continuar.click();
  await nombreEtapa("Confirmación extraordinaria");
  comprobar(await continuar.textContent() === "Confirmar lo extraordinario", "Falta la acción de confirmación explícita.");

  await espera("Autorización definitiva", 15, false);
  await continuar.click();
  await nombreEtapa("Certificado ficticio de viajero temporal");
  await etapaActiva.getByText("Rechazado", {exact: true}).waitFor();
  comprobar(await temporal.locator("[data-temporal-progreso]").getAttribute("value") === "10", "El progreso no llegó al final.");
  for (const ancho of [320, 390, 1440]) {
    await page.setViewportSize({width: ancho, height: ancho === 1440 ? 900 : 780});
    comprobar(await temporal.evaluate(el => el.scrollWidth <= el.clientWidth &&
      el.getBoundingClientRect().width < innerWidth), "Desborde del protocolo a " + ancho + " px.");
    if (datos.capDir && ancho !== 320) {
      await page.screenshot({path: datos.capDir + "/atl-ux-03-certificado-" + ancho + ".png", animations: "disabled"});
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
  await continuar.click();
  await etapaActiva.getByRole("radio").first().check();
  await continuar.click();
  await page.waitForFunction(() => !document.querySelector("[data-temporal-avanzar]").disabled);
  await continuar.click();
  await nombreEtapa("CAPTCHA simulado");
  comprobar(await etapaActiva.locator("legend").textContent() !== captcha, "Se repitió el CAPTCHA.");
  await etapaActiva.locator("[data-respuesta]").check();
  await continuar.click();
  await nombreEtapa("Examen de calendario");
  comprobar(await etapaActiva.locator("legend").textContent() !== examen, "Se repitió la pregunta.");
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
