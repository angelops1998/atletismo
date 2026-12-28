/* JavaScript mínimo y sin dependencias.

   Todo lo que se puede resolver con HTML y CSS se resuelve así: los formularios
   funcionan aunque este archivo no cargue, que en la pista con mala señal pasa.
   Acá quedan solo las pocas cosas que el HTML no puede hacer solo. */
(function () {
  "use strict";

  // 1) Bloques que aparecen según una respuesta anterior (la molestia del parte).
  //    data-abre="id-del-bloque" en el input que lo dispara.
  function sincronizarChecksAnidados(contenedor, bloquePadreActivo) {
    if (!contenedor) return;
    contenedor.querySelectorAll("[data-abre-check]").forEach(function (chk) {
      var sub = document.getElementById(chk.getAttribute("data-abre-check"));
      if (!sub) return;
      var abierto = bloquePadreActivo && chk.checked;
      sub.classList.toggle("abierto", abierto);
      sub.querySelectorAll("[data-requerido-check]").forEach(function (campo) {
        campo.required = abierto;
        campo.disabled = !abierto;
      });
    });
  }

  document.querySelectorAll("[data-abre]").forEach(function (input) {
    var bloque = document.getElementById(input.getAttribute("data-abre"));
    if (!bloque) return;
    var grupo = document.getElementsByName(input.name);
    function sincronizar() {
      bloque.classList.toggle("abierto", input.checked);
      bloque.querySelectorAll("[data-requerido-condicional]").forEach(function (campo) {
        campo.required = input.checked;
        campo.disabled = !input.checked;
      });
      sincronizarChecksAnidados(bloque, input.checked);
    }
    Array.prototype.forEach.call(grupo, function (otro) {
      otro.addEventListener("change", sincronizar);
    });
    bloque.querySelectorAll("[data-abre-check]").forEach(function (chk) {
      chk.addEventListener("change", function () {
        sincronizarChecksAnidados(bloque, input.checked);
      });
    });
    sincronizar();
  });

  // El calendario y los enlaces navegan por HTML. Protegé solo el borrador.
  var parteEdicion = document.querySelector("[data-parte-edicion]");
  if (parteEdicion) {
    function estadoParte() {
      return JSON.stringify(Array.from(new FormData(parteEdicion)));
    }
    function avisarSalida(evento) {
      evento.preventDefault();
      evento.returnValue = "";
    }
    var estadoInicial = estadoParte();
    var esBorrador = parteEdicion.hasAttribute("data-parte-borrador");
    function actualizarAvisoParte() {
      if (esBorrador || estadoParte() !== estadoInicial) {
        window.addEventListener("beforeunload", avisarSalida);
      } else {
        window.removeEventListener("beforeunload", avisarSalida);
      }
    }
    parteEdicion.addEventListener("input", actualizarAvisoParte);
    parteEdicion.addEventListener("change", actualizarAvisoParte);
    parteEdicion.addEventListener("submit", function () {
      window.removeEventListener("beforeunload", avisarSalida);
    });
    window.addEventListener("pageshow", actualizarAvisoParte);
    actualizarAvisoParte();
  }

  // 2) Confirmación progresiva en formularios sensibles (cobros rápidos, bajas,
  //    borrados o reseteos) sin manejadores inline para respetar la CSP.
  document.querySelectorAll("form[data-confirmar]").forEach(function (form) {
    form.addEventListener("submit", function (e) {
      var mensaje = form.getAttribute("data-confirmar");
      if (mensaje && !window.confirm(mensaje)) e.preventDefault();
    });
  });

  // 3) Campos que envían su formulario al cambiar (el filtro de prueba, el
  //    selector de fecha de la lista). Estaba como onchange="" en el HTML y se
  //    movió acá porque la CSP no admite scripts inline. Ojo: estos dos
  //    formularios no tienen botón de envío, así que dependen de este archivo
  //    igual que antes dependían del onchange — sin JS no filtran. Las flechas
  //    "◀ ▶" y "Hoy" de la lista son links y sí funcionan siempre.
  document.querySelectorAll("[data-autoenviar]").forEach(function (campo) {
    campo.addEventListener("change", function () {
      if (campo.form) campo.form.submit();
    });
  });

  // 4) Filtro de la planilla de pruebas en el formulario de marcas: los radios
  //    con data-filtra-pruebas="id-del-select" esconden las pruebas que no son
  //    de la categoría elegida (cada <option> dice las suyas en data-cat). Al
  //    elegir un atleta, el select con data-elige-categoria marca solo el radio
  //    de su categoría. Sin JS se ven todas las pruebas, que también sirve.
  function filtrarPruebas(radio) {
    var select = document.getElementById(radio.getAttribute("data-filtra-pruebas"));
    if (!select) return;
    var cat = radio.value;
    Array.prototype.forEach.call(select.options, function (op) {
      var cats = op.getAttribute("data-cat");
      if (cats === null) return;
      var oculta = !!cat && cats.split(" ").indexOf(cat) === -1;
      op.hidden = oculta;
      op.disabled = oculta;
      if (oculta && op.selected) select.value = "";
    });
  }
  document.querySelectorAll("[data-filtra-pruebas]").forEach(function (radio) {
    radio.addEventListener("change", function () { if (radio.checked) filtrarPruebas(radio); });
    if (radio.checked) filtrarPruebas(radio);
  });
  document.querySelectorAll("[data-elige-categoria]").forEach(function (select) {
    var grupo = document.getElementById(select.getAttribute("data-elige-categoria"));
    if (!grupo) return;
    select.addEventListener("change", function () {
      var op = select.options[select.selectedIndex];
      var cat = op ? op.getAttribute("data-categoria") : "";
      var radio = grupo.querySelector('input[value="' + (cat || "") + '"]');
      if (radio && !radio.checked) {
        radio.checked = true;
        filtrarPruebas(radio);
      }
    });
  });

  // 5) Marcar a todos presentes de una y actualizar KPIs en vivo en /asistencia.
  var asistenciaKpis = document.querySelector("[data-asistencia-kpis]");
  var asistenciaForm = document.querySelector("form[data-asistencia-form]");
  function actualizarKpisAsistencia() {
    if (!asistenciaKpis || !asistenciaForm) return;
    var conteo = { presente: 0, ausente: 0, justificado: 0, sin_marcar: 0 };
    asistenciaForm.querySelectorAll('.estados-asistencia input[type="radio"]:checked').forEach(function (r) {
      var val = r.value || "sin_marcar";
      if (Object.prototype.hasOwnProperty.call(conteo, val)) {
        conteo[val] += 1;
      }
      var fila = r.closest(".item-asistencia");
      var avatar = fila ? fila.querySelector(".avatar") : null;
      if (avatar) {
        avatar.classList.remove("avatar-ok", "avatar-mal", "avatar-atencion");
        if (val === "presente") avatar.classList.add("avatar-ok");
        else if (val === "ausente") avatar.classList.add("avatar-mal");
        else if (val === "justificado") avatar.classList.add("avatar-atencion");
      }
    });
    Object.keys(conteo).forEach(function (clave) {
      var card = asistenciaKpis.querySelector('[data-asistencia-kpi="' + clave + '"]');
      if (!card) return;
      var valorEl = card.querySelector("[data-kpi-valor]");
      if (valorEl) valorEl.textContent = String(conteo[clave]);
      var tono = card.getAttribute("data-kpi-tono");
      if (tono) card.classList.toggle(tono, conteo[clave] > 0);
    });
  }
  if (asistenciaForm) {
    asistenciaForm.addEventListener("change", function (e) {
      if (e.target && e.target.matches('.estados-asistencia input[type="radio"]')) {
        actualizarKpisAsistencia();
      }
    });
  }
  var todos = document.querySelector("[data-todos-presentes]");
  if (todos) {
    todos.addEventListener("click", function () {
      document.querySelectorAll('input[type="radio"][value="presente"]')
        .forEach(function (r) { r.checked = true; });
      actualizarKpisAsistencia();
    });
  }
  var restoAusente = document.querySelector("[data-resto-ausente]");
  if (restoAusente && asistenciaForm) {
    restoAusente.addEventListener("click", function () {
      asistenciaForm.querySelectorAll(".estados-asistencia").forEach(function (grupo) {
        var marcado = grupo.querySelector('input[type="radio"]:checked');
        if (!marcado || marcado.value === "") {
          var aus = grupo.querySelector('input[type="radio"][value="ausente"]');
          if (aus) aus.checked = true;
        }
      });
      actualizarKpisAsistencia();
    });
  }
  var limpiarAsistencia = document.querySelector("[data-limpiar-asistencia]");
  if (limpiarAsistencia && asistenciaForm) {
    limpiarAsistencia.addEventListener("click", function () {
      asistenciaForm.querySelectorAll('.estados-asistencia input[type="radio"][value=""]')
        .forEach(function (r) { r.checked = true; });
      actualizarKpisAsistencia();
    });
  }

  // 6) Menú "Más" integrado en la barra móvil: sincroniza aria-expanded y cierra
  //    con Escape o clic externo sin impedir el funcionamiento nativo sin JS.
  var menuMas = document.getElementById("menu-mas");
  if (menuMas) {
    var resumenMas = menuMas.querySelector("summary");
    function actualizarEstadoMas() {
      if (resumenMas) {
        resumenMas.setAttribute("aria-expanded", menuMas.open ? "true" : "false");
      }
    }
    menuMas.addEventListener("toggle", actualizarEstadoMas);
    document.addEventListener("click", function (e) {
      if (menuMas.open && !menuMas.contains(e.target)) {
        menuMas.open = false;
      }
    });
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && menuMas.open) {
        menuMas.open = false;
        if (resumenMas) resumenMas.focus();
      }
    });
    menuMas.querySelectorAll("a").forEach(function (enlace) {
      enlace.addEventListener("click", function () { menuMas.open = false; });
    });
    actualizarEstadoMas();
  }

  // 7) Guía dinámica de unidad, precisión y viento en /marcas.
  document.querySelectorAll("[data-guia-prueba]").forEach(function (select) {
    var destino = document.getElementById(select.getAttribute("data-guia-prueba"));
    var valorInput = document.getElementById("valor");
    var unidadSpan = document.getElementById("unidad-marca-label");
    var ayudaViento = document.getElementById("ayuda-viento");
    function actualizarGuia() {
      var op = select.options[select.selectedIndex];
      if (!op || !op.value) {
        if (destino) destino.textContent = "Elegí una prueba para ver unidad, precisión y formato esperado.";
        if (unidadSpan) unidadSpan.textContent = "";
        return;
      }
      var unidad = op.getAttribute("data-unidad") || "";
      var precision = op.getAttribute("data-precision") || "";
      var ejemplo = op.getAttribute("data-ejemplo") || "";
      var sentido = op.getAttribute("data-sentido") || "";
      var viento = op.getAttribute("data-viento") === "si";
      if (destino) {
        destino.textContent = "Unidad: " + unidad + " · Precisión: " + precision + " · Ejemplo: " + ejemplo + " · " + sentido + ".";
      }
      if (unidadSpan && unidad) {
        unidadSpan.textContent = "(" + unidad + ")";
      }
      if (valorInput && ejemplo) {
        valorInput.placeholder = ejemplo;
      }
      if (ayudaViento) {
        ayudaViento.textContent = viento
          ? "Recomendado registrar viento en m/s (+1.8 o -0.4; homologable hasta +2.0 m/s)."
          : "En esta prueba normalmente no se registra medición de viento.";
      }
    }
    select.addEventListener("change", actualizarGuia);
    actualizarGuia();
  });

  // 8) Botones progresivos "Imprimir / PDF" sin manejadores inline (CSP script-src 'self').
  document.querySelectorAll("[data-imprimir]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      window.print();
    });
  });

  // 9) Botón progresivo Mostrar / Ocultar contraseña (accesible y compatible con CSP).
  document.querySelectorAll("[data-toggle-password]").forEach(function (btn) {
    var targetId = btn.getAttribute("data-toggle-password");
    var input = targetId ? document.getElementById(targetId) : null;
    if (!input) return;
    var lblMostrar = btn.getAttribute("data-label-mostrar") || "Mostrar contraseña";
    var lblOcultar = btn.getAttribute("data-label-ocultar") || "Ocultar contraseña";
    function sincronizar() {
      var visible = input.type === "text";
      btn.setAttribute("aria-pressed", visible ? "true" : "false");
      btn.setAttribute("aria-label", visible ? lblOcultar : lblMostrar);
      btn.textContent = visible ? "Ocultar" : "Mostrar";
    }
    btn.addEventListener("click", function () {
      input.type = input.type === "password" ? "text" : "password";
      sincronizar();
    });
    sincronizar();
  });

  // 10) Presets rápidos (tiempos de entrenamiento y horas de sueño) + ajustes +/-.
  //     Rellenan el input numérico y disparan input/change para actualizar la carga UA
  //     y el avance del parte sin requerir teclado en móvil.
  var presetInputs = {};
  document.querySelectorAll("[data-preset-target]").forEach(function (btn) {
    var targetId = btn.getAttribute("data-preset-target");
    var input = targetId ? document.getElementById(targetId) : null;
    if (!input) return;
    if (!presetInputs[targetId]) {
      presetInputs[targetId] = { input: input, botonesValor: [] };
    }
    if (btn.hasAttribute("data-preset-valor")) {
      presetInputs[targetId].botonesValor.push(btn);
    }
    btn.addEventListener("click", function () {
      var valAttr = btn.getAttribute("data-preset-valor");
      var deltaAttr = btn.getAttribute("data-preset-delta");
      var min = input.min !== "" ? Number(input.min) : -Infinity;
      var max = input.max !== "" ? Number(input.max) : Infinity;
      var nuevo;
      if (valAttr !== null) {
        nuevo = valAttr;
      } else if (deltaAttr !== null) {
        var delta = Number(deltaAttr);
        var actual = input.value.trim() === "" ? 0 : Number(input.value);
        if (Number.isNaN(actual)) actual = 0;
        var calculado = actual + delta;
        if (calculado < min) calculado = min;
        if (calculado > max) calculado = max;
        if (input.step === "1") {
          nuevo = String(Math.round(calculado));
        } else {
          var redondeado = Math.round(calculado * 10) / 10;
          nuevo = String(redondeado);
        }
      } else {
        return;
      }
      input.value = nuevo;
      input.dispatchEvent(new Event("input", { bubbles: true }));
      input.dispatchEvent(new Event("change", { bubbles: true }));
    });
  });
  Object.keys(presetInputs).forEach(function (targetId) {
    var item = presetInputs[targetId];
    function sincronizarPresets() {
      var texto = item.input.value.trim();
      var num = texto === "" ? NaN : Number(texto);
      item.botonesValor.forEach(function (b) {
        var bVal = b.getAttribute("data-preset-valor");
        var activo = texto !== "" && !Number.isNaN(num) && Number(bVal) === num;
        b.setAttribute("aria-pressed", activo ? "true" : "false");
        b.classList.toggle("preset-activo", activo);
      });
    }
    item.input.addEventListener("input", sincronizarPresets);
    item.input.addEventListener("change", sincronizarPresets);
    window.addEventListener("pageshow", sincronizarPresets);
    sincronizarPresets();
  });

  // 11) Indicador progresivo de completitud del parte diario McLean.
  var progresoParte = document.querySelector("[data-progreso-parte]");
  if (progresoParte && parteEdicion) {
    progresoParte.hidden = false;
    var progresoTexto = progresoParte.querySelector("[data-progreso-texto]");
    var progresoFaltantes = progresoParte.querySelector("[data-progreso-faltantes]");
    var progresoBarra = progresoParte.querySelector("[data-progreso-barra]");
    var progresoRelleno = progresoParte.querySelector("[data-progreso-relleno]");
    var camposBienestar = [
      "mclean_fatiga", "mclean_sueno", "mclean_dolor_muscular", "mclean_estres", "mclean_animo"
    ];

    function radioMarcado(nombre) {
      var el = parteEdicion.querySelector('input[name="' + nombre + '"]:checked');
      return el ? el.value : "";
    }

    function actualizarProgresoParte() {
      var faltantes = [];
      var okBienestar = camposBienestar.every(function (n) { return radioMarcado(n) !== ""; });
      if (!okBienestar) faltantes.push("Bienestar");

      var suenoEl = document.getElementById("horas_sueno");
      var okSueno = !!(suenoEl && suenoEl.value.trim() !== "" && suenoEl.validity.valid);
      if (!okSueno) faltantes.push("Sueño");

      var entrenoVal = radioMarcado("entreno_hoy");
      var duracionEl = document.getElementById("duracion_total_min");
      var okEntreno = entrenoVal === "no" || (
        entrenoVal === "si" &&
        radioMarcado("tipo_entrenamiento_diario") !== "" &&
        radioMarcado("rpe_diario") !== "" &&
        !!(duracionEl && duracionEl.value.trim() !== "" && duracionEl.validity.valid)
      );
      if (!okEntreno) faltantes.push("Entrenamiento");

      var molestiaVal = radioMarcado("hay_molestia");
      var okMolestia = molestiaVal === "no";
      if (molestiaVal === "si") {
        var zonas = parteEdicion.querySelectorAll('input[name="molestia_zona"]:checked');
        var otraChk = parteEdicion.querySelector('input[name="molestia_zona"][value="otro"]');
        var otraTxt = document.getElementById("molestia_zona_otra");
        var otraOk = !(otraChk && otraChk.checked) || !!(otraTxt && otraTxt.value.trim() !== "");
        okMolestia = zonas.length > 0 && otraOk &&
          radioMarcado("molestia_dolor") !== "" &&
          radioMarcado("afecta_entrenamiento") !== "";
      }
      if (!okMolestia) faltantes.push("Molestias");

      var okSintomas = radioMarcado("sintomas_enfermedad") !== "";
      if (!okSintomas) faltantes.push("Síntomas");

      var total = 5;
      var hechos = total - faltantes.length;
      var pct = Math.round((hechos / total) * 100);
      if (progresoTexto) {
        progresoTexto.textContent = hechos === total
          ? "Parte completo (5 de 5 bloques)"
          : "Completado: " + hechos + " de " + total + " bloques";
      }
      if (progresoFaltantes) {
        progresoFaltantes.textContent = faltantes.length
          ? "Falta: " + faltantes.join(", ")
          : "Listo para enviar";
      }
      if (progresoBarra) progresoBarra.setAttribute("aria-valuenow", String(pct));
      if (progresoRelleno) progresoRelleno.style.width = pct + "%";
      progresoParte.classList.toggle("progreso-completo", hechos === total);
    }

    parteEdicion.addEventListener("input", actualizarProgresoParte);
    parteEdicion.addEventListener("change", actualizarProgresoParte);
    window.addEventListener("pageshow", actualizarProgresoParte);
    actualizarProgresoParte();
  }

  // 12) Filtro instantáneo y búsqueda por nombre en el panel diario del entrenador.
  function normalizarTexto(txt) {
    return (txt || "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");
  }
  document.querySelectorAll("[data-lista-filtrable]").forEach(function (contenedor) {
    var controles = contenedor.querySelector("[data-filtro-controles]");
    var items = contenedor.querySelectorAll("[data-filtro-item]");
    var botones = contenedor.querySelectorAll("[data-filtro-estado]");
    var buscador = contenedor.querySelector("[data-filtro-buscar]");
    var vacio = contenedor.querySelector("[data-filtro-vacio]");
    if (!controles || !items.length) return;
    controles.hidden = false;
    var estadoActivo = "todos";

    function aplicarFiltro() {
      var q = normalizarTexto(buscador ? buscador.value.trim() : "");
      var visibles = 0;
      items.forEach(function (item) {
        var nombre = normalizarTexto(item.getAttribute("data-item-nombre"));
        var est = item.getAttribute("data-item-estado");
        var inc = item.getAttribute("data-item-incidencia");
        var coincideEstado =
          estadoActivo === "todos" ||
          (estadoActivo === "incidencia" ? inc === "si" : est === estadoActivo);
        var coincideTexto = !q || nombre.indexOf(q) !== -1;
        var mostrar = coincideEstado && coincideTexto;
        item.hidden = !mostrar;
        if (mostrar) visibles += 1;
      });
      if (vacio) vacio.hidden = visibles > 0;
    }

    botones.forEach(function (btn) {
      btn.addEventListener("click", function () {
        estadoActivo = btn.getAttribute("data-filtro-estado") || "todos";
        botones.forEach(function (otro) {
          var activo = otro === btn;
          otro.setAttribute("aria-pressed", activo ? "true" : "false");
          otro.classList.toggle("btn-primario", activo);
        });
        aplicarFiltro();
      });
    });
    if (buscador) {
      buscador.addEventListener("input", aplicarFiltro);
    }
  });

  // 13) Copiar texto al portapapeles (recordatorio de pendientes para entrenadores).
  document.querySelectorAll("[data-copiar-texto]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var texto = btn.getAttribute("data-copiar-texto") || "";
      var estadoId = btn.getAttribute("data-copiar-estado");
      var estadoEl = estadoId ? document.getElementById(estadoId) : null;
      function mostrarEstado(msg) {
        if (!estadoEl) return;
        estadoEl.textContent = msg;
        window.setTimeout(function () {
          if (estadoEl.textContent === msg) estadoEl.textContent = "";
        }, 3000);
      }
      if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
        navigator.clipboard.writeText(texto).then(function () {
          mostrarEstado("Copiado");
        }, function () {
          mostrarEstado("No se pudo copiar");
        });
      } else {
        var aux = document.createElement("textarea");
        aux.value = texto;
        aux.setAttribute("readonly", "");
        aux.style.position = "fixed";
        aux.style.opacity = "0";
        document.body.appendChild(aux);
        aux.select();
        try {
          document.execCommand("copy");
          mostrarEstado("Copiado");
        } catch (_err) {
          mostrarEstado("No se pudo copiar");
        }
        document.body.removeChild(aux);
      }
    });
  });
})();
