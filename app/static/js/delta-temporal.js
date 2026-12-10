import {prepararReto} from "./delta-retos.js";
import {crearRotacion, mezclar} from "./delta-rotacion.js";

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
  var resolucion = modal.querySelector("[data-resolucion-contenido]");
  var certificados = new Map(Array.from(modal.querySelectorAll("[data-resolucion-id]"), plantilla =>
    [plantilla.dataset.resolucionId, plantilla]));
  var retos = new Map(Array.from(modal.querySelectorAll("[data-reto-tipo]"), plantilla =>
    [plantilla.dataset.retoTipo, plantilla]));
  var rotacion = crearRotacion([...certificados.keys()], [...retos.keys()]);
  var transportes = modal.querySelector("[data-temporal-transportes]");
  var transporteBase = Array.from(transportes.querySelectorAll("label"));
  var ultimaVariante = new WeakMap();
  var comprobarReto = new Map();
  var reaccion = modal.querySelector("[data-temporal-reaccion]");
  var abandonar = salida.textContent.trim();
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

  function cambiarMensaje(nodo) {
    nodo.firstElementChild.replaceChildren(variante(nodo));
  }

  function configurarIntento() {
    formulario.reset();
    reaccion.hidden = true;
    modal.querySelectorAll("[data-temporal-variantes]").forEach(cambiarMensaje);
    resolucion.replaceChildren();
    transportes.querySelectorAll("label").forEach(opcion => opcion.remove());
    transportes.append(...mezclar([...transporteBase, variante(transportes).firstElementChild]));
    var estaciones = Array.from(modal.querySelectorAll("[data-temporal-desafio]"));
    var recorrido = rotacion.prepararRecorrido(estaciones.length);
    estaciones.forEach(function (nodo, puesto) {
      comprobarReto.set(nodo, prepararReto(nodo, retos.get(recorrido[puesto])));
      nodo.querySelector("[data-temporal-error]").hidden = true;
    });
  }

  function iniciarEspera(panel) {
    var segundos = Number(panel.dataset.temporalEspera);
    var vence = performance.now() + segundos * 1000;
    var pausa = segundos === 15 ? 1.5 : 0;
    var barra = panel.querySelector("progress");
    var restante = panel.querySelector("[data-tiempo-restante]");
    var lista = panel.querySelector("[data-espera-lista]");
    var mensajes = panel.querySelector("[data-temporal-variantes]");
    var ultimoMensaje = 0;
    avance.disabled = true;
    lista.textContent = "";

    function actualizar() {
      var faltan = Math.max(0, (vence - performance.now()) / 1000);
      if (faltan === 0) {
        clearInterval(reloj);
        barra.value = 100;
        avance.disabled = false;
        lista.textContent = textos.lista;
        restante.textContent = textos.lista;
        return;
      }

      var transcurrido = segundos - faltan;
      var enPausa = faltan <= pausa;
      var porcentaje = enPausa ? 99 : Math.floor(99 * transcurrido / (segundos - pausa));
      barra.value = porcentaje;
      restante.textContent = textos.restante.replace("{porcentaje}", porcentaje)
        .replace("{segundos}", Math.ceil(faltan));
      var tramo = enPausa ? 3 : Math.min(2, Math.floor(3 * transcurrido / segundos));
      if (tramo !== ultimoMensaje) {
        ultimoMensaje = tramo;
        if (enPausa) mensajes.querySelector("p").textContent = textos.pausa;
        else cambiarMensaje(mensajes);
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
    if (ultimo) {
      var aprobado = certificados.get(rotacion.emitirCertificado());
      resolucion.replaceChildren(aprobado.content.cloneNode(true));
    }
    modal.classList.toggle("delta-temporal-final", ultimo);
    modal.setAttribute("aria-labelledby", ultimo ? "delta-certificado-sello delta-certificado-titulo" : "delta-temporal-titulo");
    if (ultimo) modal.removeAttribute("aria-describedby");
    else modal.setAttribute("aria-describedby", "delta-temporal-etapa");
    numero.textContent = indice + 1;
    progreso.value = indice + 1;
    avance.textContent = etapa.dataset.temporalAccion || textos.continuar;
    avance.hidden = ultimo;
    avance.disabled = false;
    salida.textContent = ultimo ? textos.cerrar : abandonar;
    var espera = etapa.querySelector("[data-temporal-espera]");
    if (espera) iniciarEspera(espera);
    etapa.scrollTop = 0;
    if (modal.open) etapa.querySelector("h3").focus({preventScroll: true});
  }

  function abrir(activador) {
    if (modal.open) return;
    origen = activador;
    configurarIntento();
    mostrar(0);
    modal.showModal();
    etapas[0].querySelector("h3").focus({preventScroll: true});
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
    if (!modal.open || avance.disabled || avance.hidden) return;
    var reto = etapas[indice].querySelector("[data-temporal-desafio]");
    if (reto && !comprobarReto.get(reto)()) {
      var error = reto.querySelector("[data-temporal-error]");
      cambiarMensaje(error);
      error.hidden = false;
      reto.querySelector("input, button").focus();
      return;
    }
    mostrar(indice + 1);
  });
  formulario.addEventListener("change", function (evento) {
    if (!evento.target.matches("input[data-reaccion]")) return;
    reaccion.replaceChildren(variante(evento.target.closest("label")));
    reaccion.hidden = false;
  });
  salida.addEventListener("click", function () { modal.close(); });
  modal.addEventListener("close", function () {
    if (modal.open) return;
    clearInterval(reloj);
    formulario.reset();
    comprobarReto.clear();
    modal.querySelectorAll("[data-temporal-desafio] fieldset").forEach(function (reto) {
      reto.replaceChildren();
    });
    origen.focus({preventScroll: true});
  });

  fecha.addEventListener("change", revisarFecha);
  fecha.form.addEventListener("submit", function (evento) {
    if (modal.open || revisarFecha()) evento.preventDefault();
  });
  document.querySelectorAll("[data-abrir-temporal]").forEach(function (boton) {
    boton.addEventListener("click", function () { abrir(boton); });
    boton.disabled = false;
  });
  // El calendario nativo debe permitir elegir el futuro solo con el diálogo operativo.
  fecha.removeAttribute("max");
})();
