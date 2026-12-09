// Citadino · comportamiento de la tienda (sin dependencias)
(function () {
  "use strict";

  // ---------- Franja de búsqueda ----------
  var franja = document.getElementById("ct-busqueda");
  var abrir = document.querySelector("[data-abrir-busqueda]");
  if (franja && abrir) {
    var entrada = franja.querySelector("input[type=search]");
    var mostrar = function (si) {
      franja.hidden = !si;
      abrir.setAttribute("aria-expanded", si ? "true" : "false");
      if (si) { entrada.focus(); } else { abrir.focus(); }
    };
    abrir.addEventListener("click", function () { mostrar(franja.hidden); });
    franja.querySelectorAll("[data-cerrar-busqueda]").forEach(function (b) {
      b.addEventListener("click", function () { mostrar(false); });
    });
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && !franja.hidden) { mostrar(false); }
    });
  }

  // ---------- Galería del producto ----------
  var principal = document.querySelector("[data-foto-principal]");
  document.querySelectorAll("[data-miniatura]").forEach(function (m, _, todas) {
    m.addEventListener("click", function () {
      principal.src = m.dataset.miniatura;
      todas.forEach(function (o) { o.setAttribute("aria-pressed", o === m ? "true" : "false"); });
    });
  });

  // ---------- Cantidad con − / + ----------
  document.querySelectorAll("[data-cantidad]").forEach(function (caja) {
    var input = caja.querySelector("input");
    var menos = caja.querySelector("[data-menos]");
    var mas = caja.querySelector("[data-mas]");
    var ajustar = function (n) {
      var max = parseInt(input.max || "99", 10), min = parseInt(input.min || "1", 10);
      input.value = Math.max(min, Math.min(max, n));
      menos.disabled = +input.value <= min;
      mas.disabled = +input.value >= max;
    };
    menos.addEventListener("click", function () { ajustar(+input.value - 1); });
    mas.addEventListener("click", function () { ajustar(+input.value + 1); });
    input.addEventListener("change", function () { ajustar(+input.value || 1); });
    ajustar(+input.value || 1);
    // Al cambiar de color, el máximo es el de ese color.
    document.querySelectorAll('input[name="variante"][data-max]').forEach(function (r) {
      r.addEventListener("change", function () { input.max = r.dataset.max; ajustar(+input.value); });
    });
  });

  // ---------- Código postal: llena colonia, ciudad y estado ----------
  var cp = document.querySelector("input[data-cp]");
  if (cp && cp.form && cp.form.dataset.urlCp) {
    var formulario = cp.form;
    var lista = document.getElementById("colonias-cp");
    var ayuda = document.getElementById("cp-ayuda");
    var colonia = formulario.querySelector('[name="colonia"]');
    var ciudad = formulario.querySelector('[name="ciudad"]');
    var estado = formulario.querySelector('[name="estado_envio"]');
    var ultimo = "";
    var avisar = function (texto, error) {
      if (!ayuda) { return; }
      ayuda.textContent = texto;
      ayuda.classList.toggle("error", !!error);
    };
    var buscar = function () {
      var valor = cp.value.replace(/\D/g, "").slice(0, 5);
      if (valor !== cp.value) { cp.value = valor; }
      if (valor.length !== 5 || valor === ultimo) { return; }
      ultimo = valor;
      fetch(formulario.dataset.urlCp.replace("00000", valor), { headers: { Accept: "application/json" } })
        .then(function (r) { return r.ok ? r.json() : { encontrado: false }; })
        .then(function (d) {
          if (!d.encontrado) {
            avisar("No encontramos ese código postal. Escribe tu colonia, ciudad y estado.", true);
            return;
          }
          lista.innerHTML = "";
          d.colonias.forEach(function (c) {
            var o = document.createElement("option");
            o.value = c;
            lista.appendChild(o);
          });
          if (d.colonias.length === 1) { colonia.value = d.colonias[0]; }
          else if (d.colonias.indexOf(colonia.value) === -1) { colonia.value = ""; }
          ciudad.value = d.ciudad;
          estado.value = d.estado;
          estado.dispatchEvent(new Event("change"));
          avisar(d.colonias.length === 1 ? "Listo, llenamos tu colonia, ciudad y estado." : "Listo. Elige tu colonia de la lista.");
          if (d.colonias.length > 1) { colonia.focus(); }
        })
        .catch(function () { avisar("No pudimos consultar el código postal. Escribe tus datos a mano.", true); });
    };
    cp.addEventListener("input", buscar);
    if (cp.value) { buscar(); }
  }

  // Costo de envío según el estado (tarifas por zona calculadas en el servidor).
  var datosEnvio = document.getElementById("costos-envio");
  var selEstado = document.querySelector('select[name="estado_envio"]');
  if (datosEnvio && selEstado) {
    var costos = JSON.parse(datosEnvio.textContent);
    var celdaEnvio = document.getElementById("envio-costo");
    var celdaTotal = document.getElementById("envio-total");
    var subtotal = parseFloat(celdaTotal.dataset.subtotal);
    var pesos = function (n) {
      return "$" + n.toLocaleString("es-MX", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    };
    var actualizar = function () {
      var c = costos[selEstado.value];
      if (c === undefined) {
        celdaEnvio.textContent = "Elige tu estado";
        celdaTotal.textContent = pesos(subtotal) + " MXN";
        return;
      }
      c = parseFloat(c);
      celdaEnvio.textContent = c === 0 ? "Gratis" : pesos(c);
      celdaTotal.textContent = pesos(subtotal + c) + " MXN";
    };
    selEstado.addEventListener("change", actualizar);
    actualizar();
  }
})();
