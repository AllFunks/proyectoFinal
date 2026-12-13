import io
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.db import DataError, IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from openpyxl import Workbook, load_workbook

from . import inventario, reportes
from .importar import aplicar, analizar
from .models import Categoria, MovimientoInventario, Producto, Variante

T = MovimientoInventario.Tipo


def producto(clave="BI-103 AL", precio="500", **colores):
    """producto(Negro=6, Cafe=1) -> Producto con esas variantes."""
    p = Producto.objects.create(clave=clave, nombre=clave, precio=Decimal(precio))
    for nombre, stock in (colores or {"Único": 5}).items():
        Variante.objects.create(producto=p, nombre=nombre, stock=stock)
    return p


def excel(*filas, titulos=("clave", "nombre", "color", "precio", "existencias")):
    libro = Workbook()
    hoja = libro.active
    hoja.append(list(titulos))
    for f in filas:
        hoja.append(list(f))
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()


class InventarioTests(TestCase):
    def setUp(self):
        self.v = producto(Negro=3).variantes.get()

    def test_descontar_y_registrar(self):
        inventario.descontar(self.v, 2, pedido="abc")
        self.v.refresh_from_db()
        self.assertEqual(self.v.stock, 1)
        mov = self.v.movimientos.get()
        self.assertEqual((mov.cantidad, mov.stock_resultante, mov.pedido), (-2, 1, "abc"))

    def test_no_vende_mas_de_lo_que_hay(self):
        inventario.descontar(self.v, 3)
        with self.assertRaises(inventario.StockInsuficiente) as ctx:
            inventario.descontar(self.v, 1)
        self.assertEqual(ctx.exception.disponibles, 0)

    def test_ajuste_negativo_no_baja_de_cero(self):
        inventario.ajustar(self.v, -5)
        self.v.refresh_from_db()
        self.assertEqual(self.v.stock, 0)

    def test_base_de_datos_rechaza_stock_negativo(self):
        with self.assertRaises((IntegrityError, DataError)), transaction.atomic():
            Variante.objects.filter(pk=self.v.pk).update(stock=-1)

    def test_stock_del_producto_es_la_suma_de_colores(self):
        p = producto("BI-55 E", Negro=3, Café=2)
        self.assertEqual(p.stock, 5)
        self.assertEqual(Producto.objects.con_stock().get(pk=p.pk).stock, 5)
        self.assertEqual(Variante.objects.get(producto=p, nombre="Negro").sku, "BI-55E-NEGRO")


class ImportarTests(TestCase):
    def test_carga_inicial_con_colores(self):
        datos = excel(
            ["BI-103 AL", "Billetera BI-103 AL", "Negro", 500, 6],
            ["BI-103 AL", "", "café", "", 1],
            ["H6-100 REV", "", "", "$100.00", 4],
        )
        plan, _ = analizar(datos)
        self.assertTrue(plan.ok, plan.errores)
        self.assertEqual(plan.productos_nuevos, 2)
        self.assertFalse(Producto.objects.exists())  # analizar no guarda
        aplicar(datos)
        p = Producto.objects.get(clave="BI-103 AL")
        self.assertEqual((p.nombre, p.precio, p.stock), ("Billetera BI-103 AL", Decimal("500"), 7))
        self.assertEqual(p.variantes.get(nombre="Café").stock, 1)
        self.assertEqual(Producto.objects.get(clave="H6-100 REV").variantes.get().nombre, "Único")
        self.assertTrue(MovimientoInventario.objects.filter(tipo=T.IMPORTACION).exists())

    def test_conteo_mensual_muestra_diferencias(self):
        producto("BI-55 E", Negro=3, Café=2)
        plan, _ = analizar(excel(["BI-55 E", "", "Negro", "", 2], ["BI-55 E", "", "Café", "", 2]))
        self.assertEqual([(c.color, c.diferencia) for c in plan.con_diferencia], [("Negro", -1)])
        aplicar(excel(["BI-55 E", "", "Negro", "", 2], ["BI-55 E", "", "Café", "", 2]))
        negro = Variante.objects.get(nombre="Negro")
        self.assertEqual(negro.stock, 2)
        self.assertEqual(negro.movimientos.get().tipo, T.CONTEO)

    def test_una_fila_mala_no_aplica_nada(self):
        plan = aplicar(excel(["A", "Bolsa", "", 100, 2], ["B", "Mochila", "", "", 3]))
        self.assertFalse(plan.ok)
        self.assertFalse(Producto.objects.exists())

    def test_repetidos_es_error(self):
        plan, _ = analizar(excel(["A", "", "Negro", 1, 1], ["A", "", "negro", 1, 1]))
        self.assertFalse(plan.ok)

    def test_descuenta_piezas_apartadas(self):
        from pagos import stock
        from pagos.models import Pedido, PedidoItem

        v = producto(Negro=5).variantes.get()
        pedido = Pedido.objects.create(nombre="Ana", email="a@e.com")
        PedidoItem.objects.create(pedido=pedido, variante=v, titulo=str(v), precio_unitario=500, cantidad=2)
        stock.reservar(pedido, minutos=30)
        aplicar(excel(["BI-103 AL", "", "Negro", "", 10]))
        v.refresh_from_db()
        self.assertEqual(v.stock, 8)  # 10 contadas - 2 apartadas

    def test_csv_tambien_funciona(self):
        plan = aplicar("clave;color;precio;existencias\nA;Negro;$1,250.00;4\n".encode("utf-8-sig"))
        self.assertTrue(plan.ok, plan.errores)
        self.assertEqual(Producto.objects.get().precio, Decimal("1250"))

    def test_archivo_roto(self):
        plan, _ = analizar(b"PK\x03\x04basura")
        self.assertIn("No pudimos leer", plan.errores[0])


class ReporteTests(TestCase):
    def test_columnas_como_tu_excel(self):
        v = producto(Negro=0).variantes.get()
        inventario.reponer(v, 10, tipo=T.IMPORTACION)
        MovimientoInventario.objects.update(creado=timezone.now() - timedelta(days=40))  # mes pasado
        inventario.reponer(v, 5, tipo=T.ENTRADA)
        inventario.descontar(v, 3, tipo=T.RESERVA)  # venta
        inventario.descontar(v, 1, tipo=T.RESERVA)
        inventario.reponer(v, 1, tipo=T.LIBERACION)  # esa no se pagó
        inventario.descontar(v, 1, tipo=T.SALIDA)  # merma
        hoy = timezone.localdate()
        (r,) = reportes.reporte(hoy - timedelta(days=5), hoy)
        self.assertEqual((r.inicial, r.entradas, r.ventas, r.otros, r.final), (10, 5, 3, -1, 11))
        self.assertEqual(r.venta_pesos, Decimal("1500"))


class AdminTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("alfonso", "a@e.com", "x")
        self.client.force_login(self.admin)

    def test_cambio_de_stock_guarda_diferencia(self):
        p = producto(Negro=5)
        v = p.variantes.get()
        inventario.descontar(v, 1)  # se vendió 1 mientras editaba (veía 5)
        datos = {
            "clave": p.clave, "nombre": p.nombre, "slug": p.slug, "categoria": "", "descripcion": "",
            "precio": "500.00", "activo": "on", "tamano_envio": "accesorio",
            "variantes-TOTAL_FORMS": "1", "variantes-INITIAL_FORMS": "1",
            "fotos-TOTAL_FORMS": "0", "fotos-INITIAL_FORMS": "0",
            "variantes-MIN_NUM_FORMS": "0", "variantes-MAX_NUM_FORMS": "1000",
            "variantes-0-id": v.pk, "variantes-0-producto": p.pk, "variantes-0-nombre": "Negro",
            "variantes-0-sku": v.sku, "variantes-0-orden": "0",
            "variantes-0-stock": "8", "initial-variantes-0-stock": "5",
        }
        r = self.client.post(reverse("admin:tienda_producto_change", args=[p.pk]), datos)
        self.assertEqual(r.status_code, 302, getattr(r, "context", None) and r.context["errors"])
        v.refresh_from_db()
        self.assertEqual(v.stock, 7)  # 4 + 3: no se pierde la venta
        self.assertEqual(v.movimientos.first().usuario, self.admin)

    def test_registrar_entrada_y_salida(self):
        v = producto(Negro=2).variantes.get()
        url = reverse("admin:tienda_movimientoinventario_add")
        self.client.post(url, {"variante": v.pk, "tipo": "entrada", "cantidad": 5, "nota": "Proveedor"})
        self.client.post(url, {"variante": v.pk, "tipo": "salida", "cantidad": 1, "nota": "Merma"})
        v.refresh_from_db()
        self.assertEqual(v.stock, 6)
        r = self.client.post(url, {"variante": v.pk, "tipo": "salida", "cantidad": 50})
        v.refresh_from_db()
        self.assertEqual(v.stock, 6)
        self.assertEqual(v.movimientos.count(), 2)

    def test_listas_del_admin_abren(self):
        """Sin depender de las tablas de zonas horarias de MySQL."""
        v = producto(Negro=2).variantes.get()
        inventario.reponer(v, 1, usuario=self.admin)
        for nombre in ("movimientoinventario", "producto", "variante", "categoria"):
            r = self.client.get(reverse(f"admin:tienda_{nombre}_changelist"))
            self.assertEqual(r.status_code, 200, nombre)

    def test_conteo_con_vista_previa(self):
        producto("BI-55 E", Negro=3)
        archivo = io.BytesIO(excel(["BI-55 E", "", "Negro", "", 1]))
        archivo.name = "conteo.xlsx"
        url = reverse("admin:tienda_producto_importar")
        r = self.client.post(url, {"archivo": archivo})
        self.assertContains(r, "Revisa los cambios")
        self.assertEqual(Variante.objects.get().stock, 3)  # aún no cambia
        r = self.client.post(url, {"confirmar": "1"})
        self.assertRedirects(r, reverse("admin:tienda_producto_changelist"))
        self.assertEqual(Variante.objects.get().stock, 1)

    def test_exportar_y_reporte(self):
        producto("BI-55 E", Negro=3, Café=2)
        r = self.client.get(reverse("admin:tienda_producto_exportar"))
        filas = [[c.value for c in f][:5] for f in load_workbook(io.BytesIO(r.content)).active.iter_rows(min_row=2)]
        self.assertIn(["BI-55 E", "BI-55 E", "Negro", 500, 3], filas)
        r = self.client.get(reverse("admin:tienda_producto_reporte"))
        self.assertEqual(r.status_code, 200)
        r = self.client.get(reverse("admin:tienda_producto_reporte") + "?desde=2026-12-01&hasta=2026-12-31&excel=1")
        self.assertEqual(r["Content-Type"].split(";")[0], "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


class CatalogoTests(TestCase):
    def test_muestra_existencias(self):
        producto("A", Único=12)
        producto("B", Negro=1, Café=1)
        producto("C", Negro=0)
        r = self.client.get(reverse("tienda:catalogo"))
        self.assertContains(r, ">A<")
        self.assertContains(r, "¡Últimas 2 piezas!")
        self.assertContains(r, "Agotado")
        r = self.client.get(reverse("tienda:catalogo") + "?disponibles=1")
        self.assertNotContains(r, ">C<")

    def test_detalle_colores_y_agotado(self):
        p = producto("BI-109 E", Negro=0, Café=2)
        r = self.client.get(p.get_absolute_url())
        self.assertContains(r, "Café")
        self.assertContains(r, "agotado")
        p2 = producto("X", Negro=0)
        r = self.client.get(p2.get_absolute_url())
        self.assertNotContains(r, "Añadir a la cesta")


class DisenoTiendaTests(TestCase):
    def test_inicio_muestra_lo_mas_buscado(self):
        producto("Cartera Miel", Único=2)
        producto("Agotada", Único=0)
        r = self.client.get(reverse("inicio"))
        self.assertContains(r, "Lo más buscado")
        self.assertContains(r, "Cartera Miel")
        contenido = r.content.decode()
        self.assertLess(contenido.index("Cartera Miel"), contenido.index("Agotada"))

    def test_detalle_tiene_boton_de_cesta(self):
        p = producto("Tarjetero", Único=3)
        self.assertContains(self.client.get(p.get_absolute_url()), "Añadir a la cesta")


class TiendaProfesionalTests(TestCase):
    def test_categorias_futuras_ocultas(self):
        visibles = list(Categoria.objects.filter(visible=True).values_list("nombre", flat=True))
        self.assertEqual(visibles, ["Carteras", "Tarjeteros", "Maletas", "Cinturones"])
        self.assertTrue(Categoria.objects.filter(nombre="Bolsos", visible=False).exists())
        bolsos = Categoria.objects.get(nombre="Bolsos")
        oculto = Producto.objects.create(clave="BO-1", nombre="Bolso oculto", precio=900, categoria=bolsos)
        Variante.objects.create(producto=oculto, nombre="Negro", stock=2)
        r = self.client.get(reverse("tienda:catalogo"))
        self.assertNotContains(r, "Bolso oculto")
        self.assertNotContains(r, "?categoria=cinturones")  # sin productos no sale en el menú
        cint = Producto.objects.create(clave="CI-1", nombre="Cinturón", precio=700, categoria=Categoria.objects.get(nombre="Cinturones"))
        Variante.objects.create(producto=cint, nombre="32", stock=1)
        self.assertContains(self.client.get(reverse("tienda:catalogo")), "?categoria=cinturones")
        self.assertEqual(self.client.get(oculto.get_absolute_url()).status_code, 404)

    def test_paginas_informativas(self):
        for nombre, texto in [
            ("contacto", "Plaza San Marcos"),
            ("contacto", "Av. Morelos 203"),
            ("contacto", "instagram.com/citadino_mexico"),
            ("privacidad", "derechos ARCO"),
            ("cambios", "5 días hábiles"),
            ("terminos", "pesos mexicanos"),
            ("preguntas", "¿Cómo puedo pagar?"),
            ("envios", "$100.00"),
            ("historia", "Nuestra historia"),
        ]:
            self.assertContains(self.client.get(reverse(nombre)), texto, msg_prefix=nombre)

    def test_ficha_tecnica_y_etiqueta_talla(self):
        cint = Categoria.objects.get(nombre="Cinturones")
        p = Producto.objects.create(
            clave="CI-1", nombre="Cinturón clásico", precio=650, categoria=cint,
            material="Piel de res", medidas="3.5 cm de ancho", capacidad="Tallas 30 a 40",
        )
        for talla in ("32", "34"):
            Variante.objects.create(producto=p, nombre=talla, stock=1)
        r = self.client.get(p.get_absolute_url())
        self.assertContains(r, "Piel de res")
        self.assertContains(r, "<legend>Talla</legend>", html=False)
        self.assertContains(r, 'property="og:title"')

    def test_404_con_diseno(self):
        with self.settings(DEBUG=False):
            r = self.client.get("/no-existe/")
        self.assertEqual(r.status_code, 404)
        self.assertContains(r, "No encontramos esta página", status_code=404)

    def test_aviso_de_envio_gratis(self):
        self.assertContains(self.client.get(reverse("inicio")), "Envío gratis en compras desde $1,499")


class AjustesDiciembreTests(TestCase):
    """Menú «Productos», tallas de cinturón, ajuste en sucursal y correo de contacto."""

    def setUp(self):
        self.cint = Categoria.objects.get(nombre="Cinturones")
        self.p = Producto.objects.create(clave="CI-2", nombre="Cinturón vaquero", precio=700, categoria=self.cint)
        Variante.objects.create(producto=self.p, nombre="Negro", stock=0)
        Variante.objects.create(producto=self.p, nombre="Café", stock=0)

    def test_menu_productos_desplegable(self):
        r = self.client.get(reverse("inicio"))
        self.assertContains(r, 'class="ct-menu-boton"')
        self.assertContains(r, ">Productos<")
        self.assertContains(r, "?categoria=cinturones")
        self.assertContains(r, "Nuestra historia")
        self.assertContains(r, "Compra por categoría")
        self.assertContains(r, 'data-filtro="cinturones"', count=0)  # sin piezas no hay filtro de una sola categoría

    def test_accion_tallas_y_detalle_por_color(self):
        from django.contrib.auth.models import User

        admin_user = User.objects.create_superuser("admin", "a@example.com", "x")
        self.client.force_login(admin_user)
        self.client.post(
            reverse("admin:tienda_producto_changelist"),
            {"action": "agregar_tallas_cinturon", "_selected_action": [self.p.pk]},
        )
        nombres = set(self.p.variantes.values_list("nombre", flat=True))
        self.assertIn("Negro · 32", nombres)
        self.assertIn("Café · 44", nombres)
        self.assertEqual(len(nombres), 2 + 14)
        Variante.objects.filter(producto=self.p, nombre="Negro · 34").update(stock=3)

        r = self.client.get(self.p.get_absolute_url())
        self.assertContains(r, "<legend>Color y talla</legend>", html=True)
        self.assertContains(r, 'aria-label="Negro, talla 34"')
        self.assertContains(r, "¿Qué talla soy?")
        self.assertContains(r, "¿Te queda grande?")
        self.assertContains(r, "<td>105</td>", html=True)
        self.assertContains(r, "<td>135</td>", html=True)
        self.assertContains(r, "Cholula")
        # Los colores sueltos en 0 ya no aparecen como opción.
        self.assertNotContains(r, "<span>Negro<small>")

    def test_contacto_servicio_y_correo(self):
        r = self.client.get(reverse("contacto"))
        self.assertContains(r, "Ajuste de talla de cinturones")
        self.assertContains(r, "citadino.cholula@hotmail.com")
        self.assertContains(self.client.get(reverse("privacidad")), "Citadino, con domicilio")


class FotosYCategoriasTests(TestCase):
    def test_galeria_con_foto_por_color(self):
        import tempfile

        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.test import override_settings

        from .models import FotoProducto

        gif = b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x00\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"
        with tempfile.TemporaryDirectory() as tmp, override_settings(MEDIA_ROOT=tmp):
            cart = Categoria.objects.get(nombre="Carteras")
            p = Producto.objects.create(clave="BI-25A", nombre="Cartera", precio=500, categoria=cart,
                                        imagen=SimpleUploadedFile("a.gif", gif))
            Variante.objects.create(producto=p, nombre="Negro", stock=5)
            Variante.objects.create(producto=p, nombre="Café", stock=5)
            FotoProducto.objects.create(producto=p, imagen=SimpleUploadedFile("cafe.gif", gif), color="Café")
            FotoProducto.objects.create(producto=p, imagen=SimpleUploadedFile("negro.gif", gif), color="Negro")
            r = self.client.get(p.get_absolute_url())
            self.assertContains(r, "data-miniatura=", count=3)
            self.assertContains(r, 'data-color="café"', count=2)  # miniatura + opción
            self.assertContains(r, "?categoria=carteras")
            self.assertNotContains(r, "?categoria=billeteras")
            # El inicio usa la foto del producto como portada de la colección y se puede ampliar en el detalle.
            r = self.client.get("/")
            self.assertContains(r, f'src="{p.imagen.url}" alt="" loading="lazy" data-paralaje')
            self.assertContains(r, "Lo esencial, en piel de ternera")
            r = self.client.get(p.get_absolute_url())
            self.assertContains(r, "data-ampliar")
            self.assertContains(r, 'id="galeria-fotos"')


class CestaLateralTests(TestCase):
    def test_agregar_sin_cambiar_de_pagina(self):
        p = Producto.objects.create(clave="TA-1", nombre="Tarjetero", precio=395)
        v = Variante.objects.create(producto=p, nombre="Negro", stock=2)
        r = self.client.post("/cesta/agregar/", {"variante": v.pk, "cantidad": 1}, HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(r.status_code, 200)
        d = r.json()
        self.assertTrue(d["ok"])
        self.assertEqual(d["piezas"], 1)
        self.assertEqual(d["subtotal"], "$395.00 MXN")
        self.assertEqual(d["articulo"]["opcion"], "Negro")
        # Pedir más de las que hay avisa y no deja mensajes pendientes para la siguiente página.
        d = self.client.post("/cesta/agregar/", {"variante": v.pk, "cantidad": 5}, HTTP_X_REQUESTED_WITH="fetch").json()
        self.assertFalse(d["ok"])
        self.assertIn("Solo hay 2", d["mensaje"])
        self.assertNotContains(self.client.get("/cesta/"), "Solo hay 2")
        # Sin JavaScript sigue funcionando como antes (redirige).
        r = self.client.post("/cesta/agregar/", {"variante": v.pk, "cantidad": 1})
        self.assertEqual(r.status_code, 302)
