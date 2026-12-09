from decimal import Decimal
from unittest import mock

from django.test import TestCase
from django.urls import reverse

from pagos.models import Pedido
from tienda import inventario
from tienda.inventario import StockInsuficiente
from tienda.models import Producto, Variante


class CestaTests(TestCase):
    def setUp(self):
        p = Producto.objects.create(clave="BI-103 AL", nombre="Billetera", precio=Decimal("500"))
        self.v = Variante.objects.create(producto=p, nombre="Negro", stock=3)
        self.cafe = Variante.objects.create(producto=p, nombre="Café", stock=1)

    def agregar(self, cantidad=1, variante=None):
        variante = variante or self.v
        return self.client.post(reverse("cesta:agregar"), {"variante": variante.pk, "cantidad": cantidad})

    def accion(self, accion):
        return self.client.post(reverse("cesta:actualizar", args=[self.v.pk]), {"accion": accion})

    def en_cesta(self, variante=None):
        return self.client.session.get("cesta", {}).get(str((variante or self.v).pk), 0)

    def test_agregar_una_y_varias_por_color(self):
        self.agregar()
        self.agregar(2)
        self.agregar(1, self.cafe)
        self.assertEqual((self.en_cesta(), self.en_cesta(self.cafe)), (3, 1))
        r = self.client.get(reverse("cesta:ver"))
        self.assertContains(r, "Café")

    def test_no_pasa_del_stock_de_ese_color(self):
        self.agregar(10)
        self.assertEqual(self.en_cesta(), 3)
        r = self.client.get(reverse("cesta:ver"))
        self.assertContains(r, "Máximo disponible (3)")
        self.accion("sumar")
        self.assertEqual(self.en_cesta(), 3)
        self.agregar(5, self.cafe)
        self.assertEqual(self.en_cesta(self.cafe), 1)

    def test_menos_en_uno_quita_y_eliminar(self):
        self.agregar(2)
        self.accion("restar")
        self.assertEqual(self.en_cesta(), 1)
        self.accion("restar")
        self.assertEqual(self.en_cesta(), 0)
        self.agregar(2)
        self.accion("eliminar")
        self.assertEqual(self.en_cesta(), 0)

    def test_si_alguien_compra_antes_se_ajusta(self):
        self.agregar(3)
        inventario.descontar(self.v, 2)
        r = self.client.get(reverse("cesta:ver"))
        self.assertContains(r, "solo quedan 1")
        self.assertEqual(self.en_cesta(), 1)

    def test_agotado_no_se_agrega(self):
        Variante.objects.filter(pk=self.v.pk).update(stock=0)
        self.agregar()
        self.assertEqual(self.en_cesta(), 0)

    def test_sin_color_elegido(self):
        r = self.client.post(reverse("cesta:agregar"), {"cantidad": 1})
        self.assertEqual(r.status_code, 302)

    def test_confirmar_crea_pedido_y_aparta(self):
        self.agregar(2)
        self.agregar(1, self.cafe)
        r = self.client.post(reverse("cesta:confirmar"), {"nombre": "Ana", "email": "ana@example.com"})
        pedido = Pedido.objects.get()
        self.assertRedirects(r, reverse("pagos:resumen", args=[pedido.referencia]))
        self.assertTrue(pedido.stock_reservado)
        self.assertEqual(pedido.total, Decimal("1500"))
        self.assertIn("Billetera · Café", [i.titulo for i in pedido.items.all()])
        self.v.refresh_from_db()
        self.cafe.refresh_from_db()
        self.assertEqual((self.v.stock, self.cafe.stock), (1, 0))
        self.assertEqual(self.en_cesta(), 0)

    def test_confirmar_sin_stock_no_crea_pedido(self):
        self.agregar(2)
        with mock.patch("cesta.views.stock.reservar", side_effect=StockInsuficiente(self.v, 2, 1)):
            r = self.client.post(reverse("cesta:confirmar"), {"nombre": "Ana", "email": "ana@example.com"})
        self.assertRedirects(r, reverse("cesta:ver"))
        self.assertFalse(Pedido.objects.exists())
