import io
from decimal import Decimal

from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from openpyxl import load_workbook

from . import inventario
from .importar import importar_csv
from .models import MovimientoInventario, Producto


def producto(stock=5, sku="CAR-01", **extra):
    datos = {"nombre": "Cartera Citadino", "precio": Decimal("850.00"), "stock": stock, "sku": sku}
    datos.update(extra)
    return Producto.objects.create(**datos)


class InventarioTests(TestCase):
    def test_descontar_y_registrar(self):
        p = producto(stock=3)
        inventario.descontar(p, 2, pedido="abc")
        p.refresh_from_db()
        self.assertEqual(p.stock, 1)
        mov = p.movimientos.get()
        self.assertEqual((mov.cantidad, mov.stock_resultante, mov.pedido), (-2, 1, "abc"))

    def test_no_vende_mas_de_lo_que_hay(self):
        p = producto(stock=1)
        inventario.descontar(p, 1)
        with self.assertRaises(inventario.StockInsuficiente) as ctx:
            inventario.descontar(p, 1)
        self.assertEqual(ctx.exception.disponibles, 0)
        p.refresh_from_db()
        self.assertEqual(p.stock, 0)

    def test_ajuste_negativo_no_baja_de_cero(self):
        p = producto(stock=2)
        inventario.ajustar(p, -5)
        p.refresh_from_db()
        self.assertEqual(p.stock, 0)

    def test_base_de_datos_rechaza_stock_negativo(self):
        p = producto(stock=0)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Producto.objects.filter(pk=p.pk).update(stock=-1)

    def test_slug_unico(self):
        a = producto(sku="A")
        b = producto(sku="B")
        self.assertNotEqual(a.slug, b.slug)


class ImportarTests(TestCase):
    def test_crea_y_actualiza(self):
        producto(stock=1, sku="CAR-01")
        csv = (
            "SKU;Nombre;Precio;Existencias;Categoría\n"
            "CAR-01;;;7;\n"
            "CIN-02;Cinturón café;$1,250.00;4;Cinturones\n"
        ).encode("utf-8-sig")
        r = importar_csv(io.BytesIO(csv))
        self.assertTrue(r.ok, r.errores)
        self.assertEqual((r.creados, r.actualizados), (1, 1))
        self.assertEqual(Producto.objects.get(sku="CAR-01").stock, 7)
        cin = Producto.objects.get(sku="CIN-02")
        self.assertEqual((cin.stock, cin.precio, cin.categoria.nombre), (4, Decimal("1250.00"), "Cinturones"))
        self.assertTrue(cin.movimientos.filter(tipo=MovimientoInventario.Tipo.IMPORTACION).exists())

    def test_una_fila_mala_no_aplica_nada(self):
        csv = b"sku,nombre,precio,existencias\nA,Bolsa,100,2\nB,Mochila,,3\n"
        r = importar_csv(io.BytesIO(csv))
        self.assertFalse(r.ok)
        self.assertFalse(Producto.objects.exists())

    def test_descuenta_piezas_apartadas(self):
        from pagos.models import Pedido, PedidoItem
        from pagos import stock

        p = producto(stock=5)
        pedido = Pedido.objects.create(nombre="Ana", email="a@e.com")
        PedidoItem.objects.create(pedido=pedido, producto=p, titulo=p.nombre, precio_unitario=p.precio, cantidad=2)
        stock.reservar(pedido, minutos=30)
        importar_csv(io.BytesIO(b"sku,existencias\nCAR-01,10\n"))
        p.refresh_from_db()
        self.assertEqual(p.stock, 8)  # 10 en bodega - 2 apartadas


class AdminTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("alfonso", "a@e.com", "x")
        self.client.force_login(self.admin)

    def _post(self, p, stock, initial):
        url = reverse("admin:tienda_producto_change", args=[p.pk])
        datos = {
            "sku": p.sku, "nombre": p.nombre, "slug": p.slug, "categoria": "",
            "descripcion": "", "precio": "850.00", "stock": stock,
            "initial-stock": initial, "activo": "on",
            "movimientos-TOTAL_FORMS": "0", "movimientos-INITIAL_FORMS": "0",
            "movimientos-MIN_NUM_FORMS": "0", "movimientos-MAX_NUM_FORMS": "0",
        }
        return self.client.post(url, datos)

    def test_cambio_de_stock_guarda_diferencia(self):
        p = producto(stock=5)
        # Mientras Alfonso editaba (veía 5), se vendió 1 pieza.
        inventario.descontar(p, 1)
        r = self._post(p, 8, 5)  # quiere sumar 3 piezas que llegaron
        self.assertEqual(r.status_code, 302)
        p.refresh_from_db()
        self.assertEqual(p.stock, 7)  # 4 + 3, no se pierde la venta
        self.assertEqual(p.movimientos.first().usuario, self.admin)

    def test_importar_y_exportar(self):
        archivo = io.BytesIO(b"sku,nombre,precio,existencias\nA,Bolsa,100,2\n")
        archivo.name = "inv.csv"
        r = self.client.post(reverse("admin:tienda_producto_importar"), {"archivo": archivo})
        self.assertRedirects(r, reverse("admin:tienda_producto_changelist"))
        r = self.client.get(reverse("admin:tienda_producto_exportar"))
        hoja = load_workbook(io.BytesIO(r.content)).active
        self.assertEqual([c.value for c in hoja[2]][:4], ["A", "Bolsa", 100, 2])

    def test_ida_y_vuelta_con_excel(self):
        """Descarga el Excel, cambia existencias y lo vuelve a subir."""
        producto(stock=3, sku="CAR-01")
        r = self.client.get(reverse("admin:tienda_producto_exportar"))
        libro = load_workbook(io.BytesIO(r.content))
        hoja = libro.active
        hoja["D2"] = 9
        hoja.append(["CIN-02", "Cinturón", 1250, 4, "Cinturones", ""])
        archivo = io.BytesIO()
        libro.save(archivo)
        archivo.seek(0)
        archivo.name = "inventario.xlsx"
        r = self.client.post(reverse("admin:tienda_producto_importar"), {"archivo": archivo})
        self.assertRedirects(r, reverse("admin:tienda_producto_changelist"))
        self.assertEqual(Producto.objects.get(sku="CAR-01").stock, 9)
        self.assertEqual(Producto.objects.get(sku="CIN-02").stock, 4)

    def test_archivo_que_no_es_excel(self):
        archivo = io.BytesIO(b"PK\x03\x04basura")
        archivo.name = "roto.xlsx"
        r = self.client.post(reverse("admin:tienda_producto_importar"), {"archivo": archivo})
        self.assertContains(r, "No pudimos leer el archivo")


class CatalogoTests(TestCase):
    def test_muestra_existencias(self):
        producto(stock=12, sku="A", nombre="Bolsa")
        producto(stock=2, sku="B", nombre="Mochila")
        producto(stock=0, sku="C", nombre="Cartera")
        r = self.client.get(reverse("tienda:catalogo"))
        self.assertContains(r, "12 disponibles")
        self.assertContains(r, "¡Últimas 2 piezas!")
        self.assertContains(r, "Agotado")
        r = self.client.get(reverse("tienda:catalogo") + "?disponibles=1")
        self.assertNotContains(r, "Cartera")

    def test_detalle_agotado_sin_boton(self):
        p = producto(stock=0)
        r = self.client.get(p.get_absolute_url())
        self.assertNotContains(r, "Agregar a la cesta")
        self.assertContains(r, "Agotado")
