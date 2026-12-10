const clave = "delta.temporal.rotacion.v1";

export function mezclar(opciones) {
  const lista = [...opciones];
  for (let i = lista.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [lista[i], lista[j]] = [lista[j], lista[i]];
  }
  return lista;
}

function leer() {
  try {
    return JSON.parse(sessionStorage.getItem(clave)) || {};
  } catch {
    return {};
  }
}

function idsValidos(valores, permitidos) {
  return Array.isArray(valores) ? [...new Set(valores.filter(id => permitidos.includes(id)))] : [];
}

export function crearRotacion(certificados, retos) {
  const previo = leer();
  const estado = {
    certificados: idsValidos(previo.certificados, certificados),
    ultimoCertificado: certificados.includes(previo.ultimoCertificado) ? previo.ultimoCertificado : null,
    retos: idsValidos(previo.retos, retos),
    recorrido: idsValidos(previo.recorrido, retos)
  };

  function persistir() {
    try {
      sessionStorage.setItem(clave, JSON.stringify(estado));
    } catch {
      // Si el navegador bloquea el almacenamiento, se conserva la rotación en la página actual.
    }
  }

  return {
    emitirCertificado() {
      if (!estado.certificados.length) {
        const primero = certificados[0];
        const ronda = estado.ultimoCertificado === null
          ? [primero, ...mezclar(certificados.slice(1))]
          : mezclar(certificados);
        if (ronda[0] === estado.ultimoCertificado) {
          const j = 1 + Math.floor(Math.random() * (ronda.length - 1));
          [ronda[0], ronda[j]] = [ronda[j], ronda[0]];
        }
        estado.certificados = ronda;
      }
      estado.ultimoCertificado = estado.certificados.shift();
      persistir();
      return estado.ultimoCertificado;
    },

    prepararRecorrido(cantidad) {
      const seleccion = [];
      while (seleccion.length < cantidad) {
        if (!estado.retos.length) estado.retos = mezclar(retos);
        const indice = estado.retos.findIndex(id => !seleccion.includes(id));
        seleccion.push(estado.retos.splice(indice, 1)[0]);
      }
      const recorrido = mezclar(seleccion);
      if (recorrido.every((tipo, i) => tipo === estado.recorrido[i])) {
        [recorrido[0], recorrido[1]] = [recorrido[1], recorrido[0]];
      }
      estado.recorrido = recorrido;
      persistir();
      return recorrido;
    }
  };
}
