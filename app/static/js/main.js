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
})();
