// Helpers compartidos por todas las vistas (Alpine.js)

async function api(url, options = {}) {
  const opts = { headers: { "Content-Type": "application/json" }, ...options };
  if (opts.body && typeof opts.body !== "string") opts.body = JSON.stringify(opts.body);
  const res = await fetch(url, opts);
  if (res.status === 401) { window.location = "/login"; return; }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || `Error ${res.status}`);
  return data;
}

function money(v) {
  return "$ " + (Number(v) || 0).toLocaleString("es-AR", {
    minimumFractionDigits: 2, maximumFractionDigits: 2,
  });
}

function hoyISO() {
  return new Date().toISOString().slice(0, 10);
}

// Muestra el PDF en el cuadro de impresión y manda directo a imprimir (sin descargar).
// Usa un iframe oculto en la misma página: no lo bloquean los popups y funciona
// incluso después de una acción asíncrona (por ej. tras registrar un pago).
function imprimirPDF(url) {
  const previo = document.getElementById("__print_frame");
  if (previo) previo.remove();

  const frame = document.createElement("iframe");
  frame.id = "__print_frame";
  frame.style.position = "fixed";
  frame.style.right = "0";
  frame.style.bottom = "0";
  frame.style.width = "0";
  frame.style.height = "0";
  frame.style.border = "0";
  frame.onload = function () {
    setTimeout(function () {
      try {
        frame.contentWindow.focus();
        frame.contentWindow.print();
      } catch (e) {
        window.open(url, "_blank"); // si algo falla, mostrar el PDF en una pestaña
      }
    }, 300);
  };
  frame.src = url;
  document.body.appendChild(frame);
}

// Compatibilidad: abrirPDF ahora también muestra + imprime
function abrirPDF(url) {
  imprimirPDF(url);
}

// ── Buscador-select reutilizable (autocompletar en tiempo real) ──────────────
// Lee y escribe el campo del formulario directamente vía getValor/setValor,
// así siempre refleja el valor actual (incluso al editar un registro).
// Uso en el HTML:
//   <div class="relative" x-data="buscadorSelect()" @click.outside="abierto=false"
//        x-init="getOpciones=()=>inscriptos;
//                getValor=()=>form.codigo_inscripcion; setValor=v=>form.codigo_inscripcion=v;
//                clave=o=>o.codigo; etiqueta=o=>o.nombre_completo; placeholder='Buscar...';">
//     ...input + dropdown...
//   </div>
document.addEventListener("alpine:init", () => {
  Alpine.data("buscadorSelect", () => ({
    abierto: false,
    busqueda: "",
    getOpciones: () => [],           // función que devuelve la lista actual
    getValor: () => null,            // lee el campo del form del padre
    setValor: () => {},              // escribe el campo del form del padre
    clave: (o) => o.id,              // valor a guardar
    etiqueta: (o) => o.nombre,       // texto a mostrar
    placeholder: "🔍 Escribí para buscar...",
    estaDeshabilitado: () => false,
    filtradas() {
      const ops = this.getOpciones() || [];
      const s = (this.busqueda || "").toLowerCase().trim();
      if (!s) return ops.slice(0, 50);
      return ops.filter(o => this.etiqueta(o).toLowerCase().includes(s)).slice(0, 50);
    },
    etiquetaActual() {
      const ops = this.getOpciones() || [];
      const v = this.getValor();
      const sel = ops.find(o => String(this.clave(o)) === String(v));
      return sel ? this.etiqueta(sel) : "";
    },
    abrir() {
      if (this.estaDeshabilitado()) return;
      // Mostrar el nombre actual como texto editable (se borra con la tecla de borrar)
      this.busqueda = this.etiquetaActual();
      this.abierto = true;
    },
    alTipear(texto) {
      this.busqueda = texto;
      this.abierto = true;
      // Si el campo queda vacío (borrado con teclado), se quita la selección
      if (!texto.trim()) this.setValor(null);
    },
    elegir(o) {
      this.setValor(this.clave(o));
      this.busqueda = "";
      this.abierto = false;
    },
  }));
});
