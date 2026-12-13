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
  var miniaturas = document.querySelectorAll("[data-miniatura]");
  var verFoto = function (m) {
    principal.src = m.dataset.miniatura;
    miniaturas.forEach(function (o) { o.setAttribute("aria-pressed", o === m ? "true" : "false"); });
  };
  miniaturas.forEach(function (m) { m.addEventListener("click", function () { verFoto(m); }); });
  // Al elegir un color, se muestra su foto (si tiene una marcada con ese color).
  document.querySelectorAll('input[name="variante"][data-color]').forEach(function (r) {
    r.addEventListener("change", function () {
      var color = r.dataset.color;
      var m = Array.prototype.find.call(miniaturas, function (x) { return x.dataset.color && color.indexOf(x.dataset.color) === 0; });
      if (m) { verFoto(m); }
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
    var radiosEntrega = document.querySelectorAll('[name="entrega"]');
    var enSucursal = function () {
      var r = document.querySelector('[name="entrega"]:checked');
      return r && r.value === "sucursal";
    };
    var actualizar = function () {
      if (enSucursal()) {
        celdaEnvio.textContent = "Gratis · en sucursal";
        celdaTotal.textContent = pesos(subtotal) + " MXN";
        return;
      }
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
    // Envío a domicilio o recoger en sucursal: muestra solo los campos que aplican.
    var mostrarEntrega = function () {
      var sucursal = enSucursal();
      document.querySelectorAll("[data-solo-sucursal]").forEach(function (b) { b.hidden = !sucursal; });
      document.querySelectorAll("[data-solo-domicilio]").forEach(function (b) { b.hidden = sucursal; });
      actualizar();
    };
    radiosEntrega.forEach(function (r) { r.addEventListener("change", mostrarEntrega); });
    mostrarEntrega();
  }

  // ---------- Franja de anuncios: rota cada 4 s ----------
  var anuncios = document.querySelector("[data-anuncios]");
  if (anuncios) {
    var frases = anuncios.querySelectorAll("span");
    var actual = 0;
    anuncios.classList.add("js");
    if (frases.length) { frases[0].classList.add("activo"); }
    var quieto = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (frases.length > 1 && !quieto) {
      setInterval(function () {
        frases[actual].classList.remove("activo");
        actual = (actual + 1) % frases.length;
        frases[actual].classList.add("activo");
      }, 4000);
    }
  }

  // ---------- Encabezado compacto al bajar ----------
  var marcarScroll = function () { document.body.classList.toggle("ct-scroll", window.scrollY > 40); };
  window.addEventListener("scroll", marcarScroll, { passive: true });
  marcarScroll();

  // ---------- Secciones y tarjetas que aparecen al hacer scroll ----------
  if ("IntersectionObserver" in window) {
    document.documentElement.classList.add("js-revelar");
    var observador = new IntersectionObserver(function (entradas) {
      entradas.forEach(function (e) {
        if (e.isIntersecting) { e.target.classList.add("visible"); observador.unobserve(e.target); }
      });
    }, { threshold: 0.12, rootMargin: "0px 0px -40px 0px" });
    document.querySelectorAll(".ct-revelar").forEach(function (el) { observador.observe(el); });
    document.querySelectorAll(".ct-rejilla .ct-tarjeta").forEach(function (el, i) {
      el.style.transitionDelay = (i % 4) * 80 + "ms";
      observador.observe(el);
    });
  }
})();

// Menú «Productos»: en pantallas táctiles el primer toque abre las categorías.
(function () {
  document.querySelectorAll("[data-desplegable]").forEach(function (li) {
    var boton = li.querySelector(".ct-menu-boton");
    var tactil = window.matchMedia("(hover: none)");
    function fijar(abierto) {
      li.classList.toggle("abierto", abierto);
      boton.setAttribute("aria-expanded", abierto ? "true" : "false");
    }
    boton.addEventListener("click", function (e) {
      if (tactil.matches && !li.classList.contains("abierto")) { e.preventDefault(); fijar(true); }
    });
    li.addEventListener("mouseenter", function () { boton.setAttribute("aria-expanded", "true"); });
    li.addEventListener("mouseleave", function () { fijar(false); });
    document.addEventListener("click", function (e) { if (!li.contains(e.target)) fijar(false); });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape") { fijar(false); } });
  });
})();

// «Lo más buscado»: filtrar por categoría sin recargar.
(function () {
  var grupo = document.querySelector("[data-filtros]");
  var rejilla = document.querySelector("[data-filtrable]");
  if (!grupo || !rejilla) return;
  grupo.addEventListener("click", function (e) {
    var boton = e.target.closest("[data-filtro]");
    if (!boton) return;
    var filtro = boton.getAttribute("data-filtro");
    grupo.querySelectorAll("[data-filtro]").forEach(function (b) { b.setAttribute("aria-pressed", b === boton ? "true" : "false"); });
    rejilla.querySelectorAll(".ct-tarjeta").forEach(function (t) {
      var ver = !filtro || t.getAttribute("data-categoria") === filtro;
      t.classList.toggle("ct-oculta", !ver);
      t.classList.remove("ct-entra");
      if (ver) { void t.offsetWidth; t.classList.add("ct-entra"); }
    });
  });
})();
