from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from tienda.models import Producto, Variante

from . import stock
from .models import Pedido, PedidoItem
from .tests import respuesta_pago


@override_settings(MERCADOPAGO_ACCESS_TOKEN="TEST-token", SITE_URL="https://citadino.example")
class StockPagosTests(TestCase):
    def setUp(self):
        producto = Producto.objects.create(clave="BI-103 AL", nombre="Billetera", precio=Decimal("850"))
        self.p = Variante.objects.create(producto=producto, nombre="Negro", stock=3)
        self.pedido = Pedido.objects.create(nombre="Ana", email="ana@example.com")
        PedidoItem.objects.create(
            pedido=self.pedido, variante=self.p, titulo="Cartera", precio_unitario=Decimal("850"), cantidad=2
        )
        stock.reservar(self.pedido, minutos=30)

    def stock_actual(self):
        self.p.refresh_from_db()
        return self.p.stock

    def webhook(self, SDK, status, pago_id=123):
        SDK.return_value.payment.return_value.get.return_value = respuesta_pago(self.pedido, status, pago_id)
        self.client.post(reverse("pagos:webhook") + f"?type=payment&data.id={pago_id}")
        self.pedido.refresh_from_db()

    def vencer(self):
        Pedido.objects.filter(pk=self.pedido.pk).update(reserva_vence=timezone.now() - timedelta(minutes=1))

    def test_reservar_dos_veces_no_descuenta_doble(self):
        stock.reservar(self.pedido, minutos=30)
        self.assertEqual(self.stock_actual(), 1)

    @mock.patch("pagos.mercadopago_service.mercadopago.SDK")
    def test_pagado_confirma_apartado(self, SDK):
        self.webhook(SDK, "approved")
        self.assertEqual(self.pedido.estado, Pedido.Estado.PAGADO)
        self.assertIsNone(self.pedido.reserva_vence)
        self.vencer()
        stock.liberar_vencidas()
        self.assertEqual(self.stock_actual(), 1)  # pagado: nunca regresa

    def test_apartado_vencido_regresa(self):
        self.vencer()
        self.client.get(reverse("tienda:catalogo"))
        self.assertEqual(self.stock_actual(), 3)
        self.pedido.refresh_from_db()
        self.assertFalse(self.pedido.stock_reservado)

    @mock.patch("pagos.mercadopago_service.mercadopago.SDK")
    def test_ficha_oxxo_alarga_apartado(self, SDK):
        self.webhook(SDK, "pending")
        self.assertGreater(self.pedido.reserva_vence, timezone.now() + timedelta(hours=70))

    @mock.patch("pagos.mercadopago_service.mercadopago.SDK")
    def test_cancelado_regresa(self, SDK):
        self.webhook(SDK, "cancelled")
        self.assertEqual(self.stock_actual(), 3)

    @mock.patch("pagos.mercadopago_service.mercadopago.SDK")
    def test_paga_tarde_y_aun_hay(self, SDK):
        self.vencer()
        stock.liberar_vencidas()
        self.webhook(SDK, "approved")
        self.assertTrue(self.pedido.stock_reservado)
        self.assertFalse(self.pedido.conflicto_stock)
        self.assertEqual(self.stock_actual(), 1)

    @mock.patch("pagos.mercadopago_service.mercadopago.SDK")
    def test_paga_tarde_y_ya_no_hay(self, SDK):
        self.vencer()
        stock.liberar_vencidas()
        Variante.objects.filter(pk=self.p.pk).update(stock=1)  # se vendieron 2
        self.webhook(SDK, "approved")
        self.assertTrue(self.pedido.conflicto_stock)
        self.assertEqual(self.stock_actual(), 1)

    @mock.patch("pagos.mercadopago_service.mercadopago.SDK")
    def test_pagar_con_apartado_vencido_reaparta_y_caduca_link(self, SDK):
        self.vencer()
        stock.liberar_vencidas()
        SDK.return_value.preference.return_value.create.return_value = {
            "status": 201, "response": {"id": "pref-1", "init_point": "https://mp/real"},
        }
        self.client.post(reverse("pagos:pagar", args=[self.pedido.referencia]))
        self.assertEqual(self.stock_actual(), 1)
        datos = SDK.return_value.preference.return_value.create.call_args.args[0]
        self.assertTrue(datos["expires"])
        self.assertIn("expiration_date_to", datos)
        self.assertIn("date_of_expiration", datos)

    def test_pagar_sin_stock_no_va_a_mercado_pago(self):
        self.vencer()
        stock.liberar_vencidas()
        Variante.objects.filter(pk=self.p.pk).update(stock=1)
        r = self.client.post(reverse("pagos:pagar", args=[self.pedido.referencia]))
        self.assertRedirects(r, reverse("pagos:resumen", args=[self.pedido.referencia]))
        self.assertEqual(self.stock_actual(), 1)
