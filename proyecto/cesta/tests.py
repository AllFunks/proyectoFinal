from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from pagos.models import Pedido
from tienda import inventario
from tienda.models import Producto


class CestaTests(TestCase):
    def setUp(self):
        self.p = Producto.objects.create(sku="CAR-01", nombre="Cartera", precio=Decimal("850"), stock=3)

    def agregar(self, cantidad=1):
        return self.client.post(reverse("cesta:agregar", args=[self.p.pk]), {"cantidad": cantidad})

    def accion(self, accion):
        return self.client.post(reverse("cesta:actualizar", args=[self.p.pk]), {"accion": accion})

    def en_cesta(self):
        return self.client.session.get("cesta", {}).get(str(self.p.pk), 0)

    def test_agregar_una_y_varias(self):
        self.agregar()
        self.agregar(2)
        self.assertEqual(self.en_cesta(), 3)

    def test_no_pasa_del_stock(self):
        r = self.agregar(10)
        self.assertEqual(self.en_cesta(), 3)
        r = self.client.get(reverse("cesta:ver"))
        self.assertContains(r, "Máximo disponible (3)")
        self.accion("sumar")
        self.assertEqual(self.en_cesta(), 3)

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
        inventario.descontar(self.p, 2)
        r = self.client.get(reverse("cesta:ver"))
        self.assertContains(r, "solo quedan 1")
        self.assertEqual(self.en_cesta(), 1)

    def test_agotado_no_se_agrega(self):
        Producto.objects.filter(pk=self.p.pk).update(stock=0)
        self.agregar()
        self.assertEqual(self.en_cesta(), 0)

    def test_confirmar_crea_pedido_y_aparta(self):
        self.agregar(2)
        r = self.client.post(reverse("cesta:confirmar"), {"nombre": "Ana", "email": "ana@example.com"})
        pedido = Pedido.objects.get()
        self.assertRedirects(r, reverse("pagos:resumen", args=[pedido.referencia]))
        self.assertTrue(pedido.stock_reservado)
        self.assertIsNotNone(pedido.reserva_vence)
        self.assertEqual(pedido.total, Decimal("1700"))
        self.p.refresh_from_db()
        self.assertEqual(self.p.stock, 1)
        self.assertEqual(self.en_cesta(), 0)

    def test_confirmar_sin_stock_no_crea_pedido(self):
        self.agregar(2)
        # Otro cliente compra justo entre que revisamos y confirmamos:
        # simulamos que la reserva falla.
        from unittest import mock
        from tienda.inventario import StockInsuficiente

        with mock.patch("cesta.views.stock.reservar", side_effect=StockInsuficiente(self.p, 2, 1)):
            r = self.client.post(reverse("cesta:confirmar"), {"nombre": "Ana", "email": "ana@example.com"})
        self.assertRedirects(r, reverse("cesta:ver"))
        self.assertFalse(Pedido.objects.exists())
