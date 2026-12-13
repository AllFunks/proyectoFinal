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
  var fotoDeColor = function (r) {
    var color = r.dataset.color;
    var m = Array.prototype.find.call(miniaturas, function (x) { return x.dataset.color && color.indexOf(x.dataset.color) === 0; });
    if (m) { verFoto(m); }
  };
  document.querySelectorAll('input[name="variante"][data-color]').forEach(function (r) {
    r.addEventListener("change", function () { fotoDeColor(r); });
  });
  // Al abrir la página, la foto principal es la del color que ya viene elegido.
  var yaElegido = document.querySelector('input[name="variante"][data-color]:checked');
  if (principal && yaElegido) { fotoDeColor(yaElegido); }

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

// Carga: quita la bienvenida, muestra las fotos al terminar de cargar y una barra dorada al cambiar de página.
(function () {
  var raiz = document.documentElement;
  if (raiz.classList.contains("ct-con-intro")) {
    var inicio = Date.now();
    var listo = function () {
      // Deja ver el trazo del logo al menos 1.2 s, aunque la página cargue antes.
      setTimeout(function () { raiz.classList.add("ct-listo"); }, Math.max(0, 1200 - (Date.now() - inicio)));
    };
    if (document.readyState === "complete") listo(); else window.addEventListener("load", listo);
  }

  document.querySelectorAll(".ct-foto > img:not(.ct-foto-alt)").forEach(function (img) {
    if (img.complete && img.naturalWidth) return;
    var foto = img.parentElement;
    foto.classList.add("ct-cargando");
    var fin = function () { foto.classList.remove("ct-cargando"); };
    img.addEventListener("load", fin);
    img.addEventListener("error", fin);
  });

  document.addEventListener("click", function (e) {
    var a = e.target.closest("a[href]");
    if (!a || e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    if (a.target === "_blank" || a.hasAttribute("download")) return;
    var url = new URL(a.href, location.href);
    if (url.origin !== location.origin || (url.pathname === location.pathname && url.search === location.search)) return;
    document.body.classList.add("ct-navegando");
  });
  document.addEventListener("submit", function (e) {
    if (!e.defaultPrevented && e.target.target !== "_blank") document.body.classList.add("ct-navegando");
  });
  // Al volver con «Atrás» el navegador puede restaurar la página con la barra puesta.
  window.addEventListener("pageshow", function () { document.body.classList.remove("ct-navegando"); });
})();

// Encabezado: en el inicio queda transparente sobre el video; en todas las páginas se esconde al bajar y vuelve al subir.
(function () {
  var cuerpo = document.body;
  var aviso = document.querySelector(".ct-aviso");
  var franja = document.getElementById("ct-busqueda");
  var ultimo = window.scrollY;
  var pendiente = false;
  var actualizar = function () {
    pendiente = false;
    var y = window.scrollY;
    if (cuerpo.classList.contains("ct-inicio") && aviso) {
      cuerpo.style.setProperty("--ct-alto-aviso", Math.max(0, aviso.offsetHeight - y) + "px");
    }
    var abierto = (franja && !franja.hidden) || document.querySelector(".ct-menu-desplegable.abierto");
    if (abierto || y < 160) cuerpo.classList.remove("ct-header-oculto");
    else if (y > ultimo + 6) cuerpo.classList.add("ct-header-oculto");
    else if (y < ultimo - 6) cuerpo.classList.remove("ct-header-oculto");
    if (Math.abs(y - ultimo) > 6) ultimo = y;
  };
  window.addEventListener("scroll", function () {
    if (!pendiente) { pendiente = true; requestAnimationFrame(actualizar); }
  }, { passive: true });
  actualizar();
})();

// Inicio editorial: las fotos de cada colección se mueven un poco más lento que la página.
(function () {
  var fotos = document.querySelectorAll("[data-paralaje]");
  if (!fotos.length || (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches)) return;
  var mover = function () {
    var alto = window.innerHeight;
    fotos.forEach(function (img) {
      var caja = img.parentElement.getBoundingClientRect();
      if (caja.bottom < 0 || caja.top > alto) return;
      var avance = (caja.top + caja.height / 2 - alto / 2) / alto; // -1 … 1
      img.style.transform = "translate3d(0," + (avance * -6).toFixed(2) + "%,0)";
    });
  };
  var pendiente = false;
  window.addEventListener("scroll", function () {
    if (!pendiente) { pendiente = true; requestAnimationFrame(function () { pendiente = false; mover(); }); }
  }, { passive: true });
  window.addEventListener("resize", mover);
  mover();
})();

// Detalle: zoom al pasar el cursor y visor a pantalla completa.
(function () {
  var marco = document.querySelector(".ct-galeria .ct-foto[data-zoom]");
  var datos = document.getElementById("galeria-fotos");
  if (!marco || !datos) return;
  var principal = marco.querySelector("[data-foto-principal]");
  var fotos = JSON.parse(datos.textContent).map(function (f) { return f.url; });
  var fino = window.matchMedia("(hover: hover) and (pointer: fine)");

  marco.addEventListener("mousemove", function (e) {
    if (!fino.matches || e.target.closest("[data-ampliar]")) { marco.classList.remove("ct-zoom"); return; }
    var r = marco.getBoundingClientRect();
    principal.style.transformOrigin = ((e.clientX - r.left) / r.width * 100) + "% " + ((e.clientY - r.top) / r.height * 100) + "%";
    marco.classList.add("ct-zoom");
  });
  marco.addEventListener("mouseleave", function () { marco.classList.remove("ct-zoom"); });

  var visor = document.querySelector("[data-visor]");
  var img = visor.querySelector("img");
  var cuenta = visor.querySelector("[data-visor-cuenta]");
  var actual = 0, regreso = null;
  var ver = function (i) {
    actual = (i + fotos.length) % fotos.length;
    img.src = fotos[actual];
    cuenta.textContent = fotos.length > 1 ? (actual + 1) + " / " + fotos.length : "";
  };
  var abrir = function () {
    var i = fotos.indexOf(new URL(principal.src, location.href).pathname);
    ver(i < 0 ? 0 : i);
    regreso = document.activeElement;
    visor.hidden = false;
    void visor.offsetWidth;
    visor.classList.add("abierto");
    document.documentElement.style.overflow = "hidden";
    visor.querySelector("[data-visor-cerrar]").focus();
  };
  var cerrar = function () {
    visor.classList.remove("abierto");
    document.documentElement.style.overflow = "";
    setTimeout(function () { visor.hidden = true; }, 350);
    if (regreso) regreso.focus();
  };
  marco.addEventListener("click", abrir);
  visor.querySelector("[data-visor-cerrar]").addEventListener("click", cerrar);
  visor.addEventListener("click", function (e) { if (e.target === visor) cerrar(); });
  visor.querySelectorAll("[data-visor-paso]").forEach(function (b) {
    b.addEventListener("click", function () { ver(actual + parseInt(b.dataset.visorPaso, 10)); });
  });
  document.addEventListener("keydown", function (e) {
    if (visor.hidden) return;
    if (e.key === "Escape") cerrar();
    else if (e.key === "ArrowLeft") ver(actual - 1);
    else if (e.key === "ArrowRight") ver(actual + 1);
  });
  // Deslizar con el dedo en el celular.
  var x0 = null;
  visor.addEventListener("touchstart", function (e) { x0 = e.touches[0].clientX; }, { passive: true });
  visor.addEventListener("touchend", function (e) {
    if (x0 === null) return;
    var dx = e.changedTouches[0].clientX - x0;
    if (Math.abs(dx) > 50) ver(actual + (dx < 0 ? 1 : -1));
    x0 = null;
  });
})();

// Cesta lateral: «Añadir a la cesta» agrega sin salir de la página y abre el panel.
(function () {
  var panel = document.querySelector("[data-panel-cesta]");
  if (!panel || !window.fetch) return;
  var icono = document.querySelector("[data-icono-cesta]");
  var regreso = null;
  var $ = function (s) { return panel.querySelector(s); };

  var abrir = function () {
    regreso = document.activeElement;
    panel.classList.add("abierto");
    panel.setAttribute("aria-hidden", "false");
    document.documentElement.style.overflow = "hidden";
    setTimeout(function () { $(".ct-panel-cesta-cab [data-cerrar-panel]").focus(); }, 50);
  };
  var cerrar = function () {
    panel.classList.remove("abierto");
    panel.setAttribute("aria-hidden", "true");
    document.documentElement.style.overflow = "";
    if (regreso) regreso.focus();
  };
  panel.querySelectorAll("[data-cerrar-panel]").forEach(function (b) { b.addEventListener("click", cerrar); });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape" && panel.classList.contains("abierto")) cerrar(); });

  var palomita = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>';
  var pintar = function (d) {
    var aviso = $("[data-panel-aviso]");
    aviso.classList.toggle("error", !d.ok);
    aviso.innerHTML = (d.ok ? palomita : "") + "<span></span>";
    aviso.querySelector("span").textContent = d.ok ? "Agregado a tu cesta" : d.mensaje;
    var a = d.articulo;
    var foto = $("[data-panel-foto]");
    foto.src = a.imagen || ""; foto.hidden = !a.imagen; foto.alt = a.nombre;
    $("[data-panel-nombre]").textContent = a.nombre;
    $("[data-panel-opcion]").textContent = [a.opcion, a.cantidad ? "Cantidad en tu cesta: " + a.cantidad : ""].filter(Boolean).join(" · ");
    $("[data-panel-precio]").textContent = a.precio;
    $("[data-panel-subtotal]").textContent = d.subtotal;
    $("[data-panel-piezas]").textContent = d.piezas;
    if (icono) {
      var b = icono.querySelector(".ct-badge");
      if (!b && d.piezas) { b = document.createElement("span"); b.className = "ct-badge"; b.setAttribute("aria-hidden", "true"); icono.appendChild(b); }
      if (b) { b.textContent = d.piezas; b.classList.remove("ct-late"); void b.offsetWidth; b.classList.add("ct-late"); }
      icono.setAttribute("aria-label", "Cesta, " + d.piezas + (d.piezas === 1 ? " pieza" : " piezas"));
    }
  };

  document.querySelectorAll('form[action$="/cesta/agregar/"]').forEach(function (form) {
    form.addEventListener("submit", function (e) {
      e.preventDefault();
      var boton = form.querySelector('[type="submit"]');
      if (boton) boton.disabled = true;
      fetch(form.action, { method: "POST", body: new FormData(form), headers: { "X-Requested-With": "fetch" }, credentials: "same-origin" })
        .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
        .then(function (d) {
          pintar(d); abrir();
          // Ajusta el máximo de piezas que aún se pueden agregar de este color.
          var elegido = form.querySelector('input[name="variante"]:checked');
          var cantidad = form.querySelector('input[name="cantidad"]');
          if (elegido && cantidad && elegido.dataset.max) {
            var resta = Math.max(0, parseInt(elegido.dataset.max, 10) - parseInt(cantidad.value, 10));
            elegido.dataset.max = resta; cantidad.max = Math.max(1, resta); cantidad.value = 1;
            cantidad.dispatchEvent(new Event("change"));
          }
        })
        .catch(function () { form.submit(); })
        .then(function () { if (boton) boton.disabled = false; });
    });
  });
})();
