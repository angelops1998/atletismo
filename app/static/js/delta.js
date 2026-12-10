(function () {
  "use strict";

  var parte = document.querySelector("[data-parte-edicion]");
  if (!parte) return;

  var dialogo = document.querySelector("[data-delta-domingo]");
  if (dialogo && typeof dialogo.showModal === "function") {
    configurarDomingo(dialogo);
  }

  var vista = parte.querySelector("[data-delta-carga]");
  if (vista) {
    var salida = vista.querySelector("[data-delta-carga-valor]");
    var espera = texto(vista, "[data-delta-carga-espera]");
    var formula = texto(vista, "[data-delta-carga-formula]");
    var duracion = parte.elements.namedItem("duracion_total_min");
    function actualizarEstimacion() {
      var entreno = parte.elements.namedItem("entreno_hoy").value === "si";
      var rpe = Number(parte.elements.namedItem("rpe_diario").value);
      var minutos = duracion.valueAsNumber;
      vista.hidden = !entreno;
      if (!entreno) return;
      var estimacion = rpe >= 1 && rpe <= 10 && duracion.validity.valid
        ? formula.replace("{rpe}", rpe).replace("{minutos}", minutos).replace("{carga}", rpe * minutos)
        : espera;
      if (salida.textContent !== estimacion) salida.textContent = estimacion;
    }
    parte.addEventListener("input", actualizarEstimacion);
    parte.addEventListener("change", actualizarEstimacion);
    window.addEventListener("pageshow", actualizarEstimacion);
    actualizarEstimacion();
  }

  function texto(contenedor, selector) {
    return contenedor.querySelector(selector).content.textContent.trim();
  }

  function configurarDomingo(modal) {
    var opciones = parte.elements.namedItem("entreno_hoy");
    var si = parte.querySelector("#entreno_hoy_si");
    var pregunta = modal.querySelector("[data-delta-pregunta]");
    var paso = modal.querySelector("[data-delta-paso]");
    var confirmar = modal.querySelector("[data-delta-confirmar]");
    var cancelar = modal.querySelector('[value="cancelar"]');
    var preguntaInicial = pregunta.textContent.trim();
    var accionInicial = confirmar.textContent.trim();
    var preguntaFinal = texto(modal, "[data-delta-pregunta-final]");
    var accionFinal = texto(modal, "[data-delta-confirmar-final]");
    var anterior = opciones.value;

    parte.addEventListener("change", function (evento) {
      if (evento.target.name !== "entreno_hoy") return;
      if (evento.target !== si || anterior === "si") {
        anterior = opciones.value;
        return;
      }

      // La pregunta se abre con la respuesta previa ya restaurada.
      evento.stopImmediatePropagation();
      si.checked = false;
      opciones.value = anterior;
      si.dispatchEvent(new Event("input", {bubbles: true}));
      paso.textContent = "1";
      pregunta.textContent = preguntaInicial;
      confirmar.textContent = accionInicial;
      modal.returnValue = "";
      modal.showModal();
    }, true);

    modal.querySelector("form").addEventListener("submit", function (evento) {
      if (evento.submitter !== confirmar || paso.textContent !== "1") return;
      evento.preventDefault();
      paso.textContent = "2";
      pregunta.textContent = preguntaFinal;
      confirmar.textContent = accionFinal;
      cancelar.focus();
    });

    modal.addEventListener("close", function () {
      if (modal.returnValue === "confirmar" && paso.textContent === "2") {
        si.checked = true;
        anterior = "si";
        si.dispatchEvent(new Event("change", {bubbles: true}));
      }
      (parte.querySelector('input[name="entreno_hoy"]:checked') || si).focus();
    });
    window.addEventListener("pageshow", function () {
      anterior = opciones.value;
    });
  }
})();
