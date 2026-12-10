// Dibujos y comprobaciones de ficción. El formulario del parte no interviene.
const formas = [
  {nombre: "Luna", dibujo: "M17 3a9 9 0 1 0 4 14A8 8 0 0 1 17 3Z"},
  {nombre: "Estrella", dibujo: "m12 2 3 6 7 1-5 5 1 7-6-3-6 3 1-7-5-5 7-1Z"},
  {nombre: "Planeta", dibujo: "M19 12a7 7 0 1 1-14 0 7 7 0 0 1 14 0ZM3 16c-4-2 15-11 19-9s-15 11-19 9Z"},
  {nombre: "Rombo", dibujo: "m12 2 9 10-9 10-9-10Z"}
];

function elegir(opciones) {
  return opciones[Math.floor(Math.random() * opciones.length)];
}

function mezclar(opciones) {
  const lista = [...opciones];
  for (let i = lista.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [lista[i], lista[j]] = [lista[j], lista[i]];
  }
  return lista;
}

function svg(etiqueta, attrs, texto) {
  const elemento = document.createElementNS("http://www.w3.org/2000/svg", etiqueta);
  for (const [nombre, valor] of Object.entries(attrs)) elemento.setAttribute(nombre, valor);
  if (texto) elemento.textContent = texto;
  return elemento;
}

function simbolo(forma) {
  const dibujo = svg("svg", {viewBox: "0 0 24 24", "aria-hidden": "true"});
  dibujo.append(svg("path", {d: forma.dibujo}));
  return dibujo;
}

function codigo(campos) {
  const letras = "ABCDEFGHJKLMNPQRSTUVWXYZ";
  const numeros = "23456789";
  const caracteres = mezclar([elegir(letras), elegir(letras), elegir(letras), elegir(numeros), elegir(numeros)]);
  const dibujo = svg("svg", {viewBox: "0 0 280 74", "aria-hidden": "true"});
  dibujo.append(svg("path", {
    d: "M0 32q38-24 75 0t75 0 75 0 55 0M0 52q40 20 80 0t80 0 80 0 40-9",
    class: "delta-reto-interferencia"
  }));
  caracteres.forEach((caracter, indice) => {
    const x = 46 + indice * 47;
    const y = elegir([43, 49, 54]);
    const rotacion = elegir([-22, -13, 11, 21]);
    dibujo.append(svg("text", {x, y, transform: "rotate(" + rotacion + " " + x + " " + y + ")"}, caracter));
  });
  campos.querySelector("[data-reto-codigo]").append(dibujo);
  campos.querySelector("[data-reto-codigo-texto]").textContent = caracteres.join(", ");
  const entrada = campos.querySelector("input");
  return () => entrada.value.toUpperCase().replace(/\s/g, "") === caracteres.join("");
}

function cuadricula(campos, multiple = true) {
  const objetivo = elegir(formas);
  const muestra = campos.querySelector("[data-reto-muestra]");
  muestra.append(simbolo(objetivo), objetivo.nombre);
  const otras = formas.filter(forma => forma !== objetivo);
  const fichas = multiple ? mezclar([objetivo, objetivo, ...otras, elegir(otras)]) : mezclar(formas);
  const grupo = campos.querySelector("[data-reto-cuadricula]");
  const botones = fichas.map((forma, indice) => {
    const boton = document.createElement("button");
    boton.type = "button";
    boton.setAttribute("aria-pressed", "false");
    boton.setAttribute("aria-label", "Casilla " + (indice + 1) + ": " + forma.nombre);
    boton.append(simbolo(forma), forma.nombre);
    boton.addEventListener("click", () => {
      const activar = boton.getAttribute("aria-pressed") === "false";
      if (!multiple) grupo.querySelectorAll("button").forEach(casilla => casilla.setAttribute("aria-pressed", "false"));
      boton.setAttribute("aria-pressed", String(activar));
    });
    grupo.append(boton);
    return boton;
  });
  return () => botones.every((boton, indice) => (boton.getAttribute("aria-pressed") === "true") === (fichas[indice] === objetivo));
}

function deslizante(campos) {
  const entrada = campos.querySelector('input[type="range"]');
  const objetivo = elegir([2, 3, 4, 5, 6]);
  const x = puesto => 25 + (puesto - 1) * 46;
  const contorno = "M-16-15h10a6 6 0 1 1 12 0h10v30h-32Z";
  const dibujo = svg("svg", {viewBox: "0 0 280 60", "aria-hidden": "true"});
  dibujo.append(svg("path", {d: "M25 42H255", class: "delta-reto-guia"}));
  for (let puesto = 1; puesto <= 6; puesto++) {
    dibujo.append(svg("circle", {cx: x(puesto), cy: "42", r: "3", class: "delta-reto-marca"}));
  }
  dibujo.append(svg("path", {d: contorno, class: "delta-reto-hueco", transform: "translate(" + x(objetivo) + " 26)"}));
  const pieza = svg("path", {d: contorno, class: "delta-reto-pieza"});
  dibujo.append(pieza);
  campos.querySelector("[data-reto-pieza]").append(dibujo);
  campos.querySelector("[data-reto-objetivo]").textContent = "Hueco en el puesto " + objetivo + " de 6.";
  const posicion = campos.querySelector("[data-reto-posicion]");
  function mover() {
    pieza.setAttribute("transform", "translate(" + x(Number(entrada.value)) + " 26)");
    const puesto = "Puesto " + entrada.value + " de 6";
    entrada.setAttribute("aria-valuetext", puesto);
    posicion.textContent = puesto;
  }
  entrada.addEventListener("input", mover);
  mover();
  return () => Number(entrada.value) === objetivo;
}

function casilla(campos) {
  const entrada = campos.querySelector("[data-reto-casilla]");
  const adicional = campos.querySelector("[data-reto-adicional]");
  const coincide = cuadricula(adicional, false);
  entrada.addEventListener("change", () => {
    adicional.hidden = !entrada.checked;
    if (!entrada.checked) {
      adicional.querySelectorAll("button").forEach(boton => boton.setAttribute("aria-pressed", "false"));
    }
  });
  return () => entrada.checked && coincide();
}

const retos = {codigo, cuadricula, deslizante, casilla};

export function prepararReto(nodo) {
  const campos = nodo.querySelector("fieldset");
  campos.replaceChildren(nodo.querySelector("[data-reto-cuerpo]").content.cloneNode(true));
  return retos[nodo.dataset.temporalDesafio](campos);
}
