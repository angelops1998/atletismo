(function () {
  "use strict";

  var modal = document.querySelector("[data-delta-temporal]");
  var fecha = document.getElementById("fecha-parte");
  if (!modal || typeof modal.showModal !== "function" || !fecha || !fecha.max) return;

  var formulario = modal.querySelector("form");
  var etapas = Array.from(modal.querySelectorAll("[data-temporal-etapa]"));
  var textos = modal.querySelector("[data-temporal-textos]").dataset;
  var salida = modal.querySelector("[data-temporal-salir]");
  var avance = modal.querySelector("[data-temporal-avanzar]");
  var numero = modal.querySelector("[data-temporal-numero]");
  var progreso = modal.querySelector("[data-temporal-progreso]");
  var siguiente = document.querySelector("[data-siguiente-temporal]");
  var ultimaVariante = new WeakMap();
  var limite = Date.parse(fecha.max);
  var fechaValida = fecha.value;
  var indice = 0;
  var reloj;
  var origen;

  function variante(nodo) {
    var anterior = ultimaVariante.get(nodo);
    var opciones = Array.from(nodo.querySelectorAll(":scope > template")).filter(function (opcion) {
      return opcion !== anterior;
    });
    var elegida = opciones[Math.floor(Math.random() * opciones.length)];
    ultimaVariante.set(nodo, elegida);
    return elegida.content.cloneNode(true);
  }

  function configurarIntento() {
    formulario.reset();
    modal.querySelectorAll("[data-temporal-variantes]").forEach(function (nodo) {
      nodo.querySelector("p").replaceChildren(variante(nodo));
    });
    modal.querySelectorAll("[data-temporal-desafio]").forEach(function (nodo) {
      nodo.querySelector("fieldset").replaceChildren(variante(nodo));
      nodo.querySelector("[data-temporal-error]").hidden = true;
    });
  }

  function iniciarEspera(panel) {
    var segundos = Number(panel.dataset.temporalEspera);
    var vence = performance.now() + segundos * 1000;
    var barra = panel.querySelector("progress");
    var restante = panel.querySelector("[data-tiempo-restante]");
    var lista = panel.querySelector("[data-espera-lista]");
    avance.disabled = true;
    panel.classList.add("delta-temporal-en-curso");
    lista.textContent = "";

    function actualizar() {
      var faltan = Math.max(0, vence - performance.now());
      barra.value = segundos - faltan / 1000;
      restante.textContent = textos.restante.replace("{segundos}", Math.ceil(faltan / 1000));
      if (faltan === 0) {
        clearInterval(reloj);
        panel.classList.remove("delta-temporal-en-curso");
        avance.disabled = false;
        lista.textContent = textos.lista;
        restante.textContent = textos.lista;
      }
    }
    reloj = setInterval(actualizar, 100);
    actualizar();
  }

  function mostrar(paso) {
    clearInterval(reloj);
    indice = paso;
    var etapa = etapas[indice];
    etapas.forEach(function (panel) {
      panel.hidden = panel !== etapa;
      var campos = panel.querySelector("[data-temporal-campos]");
      if (campos) campos.disabled = panel !== etapa;
    });
    var ultimo = indice === etapas.length - 1;
    numero.textContent = indice + 1;
    progreso.value = indice + 1;
    avance.textContent = etapa.dataset.temporalAccion || textos.continuar;
    avance.hidden = ultimo;
    avance.disabled = false;
    salida.textContent = ultimo ? textos.cerrar : salida.dataset.temporalSalir;
    var espera = etapa.querySelector("[data-temporal-espera]");
    if (espera) iniciarEspera(espera);
    modal.scrollTop = 0;
    etapa.querySelector("h3").focus({preventScroll: true});
  }

  function abrir(activador) {
    if (modal.open) return;
    origen = activador;
    configurarIntento();
    modal.showModal();
    mostrar(0);
  }

  function revisarFecha() {
    if (fecha.valueAsNumber > limite) {
      fecha.value = fechaValida;
      abrir(fecha);
      return true;
    }
    if (fecha.value && fecha.validity.valid) fechaValida = fecha.value;
    return false;
  }

  formulario.addEventListener("submit", function (evento) {
    evento.preventDefault();
    if (avance.disabled || avance.hidden) return;
    var reto = etapas[indice].querySelector("[data-temporal-desafio]");
    if (reto && !reto.querySelector("input[data-respuesta]:checked")) {
      reto.querySelector("[data-temporal-error]").hidden = false;
      reto.querySelector("input:checked").focus();
      return;
    }
    mostrar(indice + 1);
  });
  salida.dataset.temporalSalir = salida.textContent.trim();
  salida.addEventListener("click", function () { modal.close(); });
  modal.addEventListener("close", function () {
    if (modal.open) return;
    clearInterval(reloj);
    formulario.reset();
    modal.querySelectorAll("[data-temporal-desafio] fieldset").forEach(function (reto) {
      reto.replaceChildren();
    });
    origen.focus({preventScroll: true});
  });

  fecha.addEventListener("change", revisarFecha);
  fecha.form.addEventListener("submit", function (evento) {
    if (modal.open || revisarFecha()) evento.preventDefault();
  });
  if (siguiente) {
    siguiente.addEventListener("click", function () { abrir(siguiente); });
    siguiente.hidden = false;
    document.querySelector("[data-siguiente-estatico]").hidden = true;
  }
  // El calendario nativo debe permitir elegir el futuro solo con el diálogo operativo.
  fecha.removeAttribute("max");
})();
