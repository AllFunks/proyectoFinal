from decimal import Decimal
from unittest import mock

from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Pedido, PedidoItem


def crear_pedido():
    pedido = Pedido.objects.create(nombre="Ana", email="ana@example.com")
    PedidoItem.objects.create(
        pedido=pedido, titulo="Cartera", precio_unitario=Decimal("850.00"), cantidad=2
    )
    return pedido


def respuesta_pago(pedido, status="approved", pago_id=123):
    return {
        "status": 200,
        "response": {
            "id": pago_id,
            "status": status,
            "status_detail": "accredited",
            "payment_type_id": "credit_card",
            "external_reference": str(pedido.referencia),
        },
    }


@override_settings(
    MERCADOPAGO_ACCESS_TOKEN="TEST-token",
    MERCADOPAGO_MODO_PRUEBA=True,
    SITE_URL="https://citadino.example",
)
class PagosTests(TestCase):
    def test_total(self):
        self.assertEqual(crear_pedido().total, Decimal("1700.00"))

    @mock.patch("pagos.mercadopago_service.mercadopago.SDK")
    def test_pagar_crea_preferencia_y_redirige(self, SDK):
        pedido = crear_pedido()
        SDK.return_value.preference.return_value.create.return_value = {
            "status": 201,
            "response": {
                "id": "pref-1",
                "init_point": "https://mp/real",
                "sandbox_init_point": "https://mp/sandbox",
            },
        }
        r = self.client.post(reverse("pagos:pagar", args=[pedido.referencia]))
        self.assertRedirects(r, "https://mp/sandbox", fetch_redirect_response=False)

        datos = SDK.return_value.preference.return_value.create.call_args.args[0]
        self.assertEqual(datos["external_reference"], str(pedido.referencia))
        self.assertEqual(datos["items"][0]["unit_price"], 850.0)
        self.assertEqual(datos["items"][0]["quantity"], 2)
        self.assertEqual(datos["items"][0]["currency_id"], "MXN")
        self.assertEqual(datos["auto_return"], "approved")
        self.assertTrue(datos["notification_url"].endswith("/pagos/webhook/mercadopago/"))
        pedido.refresh_from_db()
        self.assertEqual(pedido.mp_preference_id, "pref-1")

    @override_settings(SITE_URL="http://127.0.0.1:8000")
    @mock.patch("pagos.mercadopago_service.mercadopago.SDK")
    def test_en_localhost_no_manda_auto_return(self, SDK):
        pedido = crear_pedido()
        SDK.return_value.preference.return_value.create.return_value = {
            "status": 201,
            "response": {"id": "p", "init_point": "https://mp/real"},
        }
        self.client.post(reverse("pagos:pagar", args=[pedido.referencia]))
        datos = SDK.return_value.preference.return_value.create.call_args.args[0]
        self.assertNotIn("auto_return", datos)
        self.assertNotIn("notification_url", datos)

    @mock.patch("pagos.mercadopago_service.mercadopago.SDK")
    def test_error_de_mercadopago_regresa_al_resumen(self, SDK):
        pedido = crear_pedido()
        SDK.return_value.preference.return_value.create.return_value = {
            "status": 401,
            "response": {"message": "invalid token"},
        }
        r = self.client.post(reverse("pagos:pagar", args=[pedido.referencia]))
        self.assertRedirects(r, reverse("pagos:resumen", args=[pedido.referencia]))

    @mock.patch("pagos.mercadopago_service.mercadopago.SDK")
    def test_resultado_consulta_el_pago_real(self, SDK):
        pedido = crear_pedido()
        SDK.return_value.payment.return_value.get.return_value = respuesta_pago(pedido)
        url = reverse("pagos:resultado", args=[pedido.referencia]) + "?payment_id=123&status=approved"
        r = self.client.get(url)
        self.assertContains(r, "Gracias por tu compra")
        pedido.refresh_from_db()
        self.assertEqual(pedido.estado, Pedido.Estado.PAGADO)
        self.assertEqual(pedido.mp_metodo, "credit_card")

    @mock.patch("pagos.mercadopago_service.mercadopago.SDK")
    def test_url_falsa_no_marca_pagado(self, SDK):
        """Alguien pone ?status=approved a mano, pero Mercado Pago dice rechazado."""
        pedido = crear_pedido()
        SDK.return_value.payment.return_value.get.return_value = respuesta_pago(pedido, "rejected")
        url = reverse("pagos:resultado", args=[pedido.referencia]) + "?payment_id=123&status=approved"
        self.client.get(url)
        pedido.refresh_from_db()
        self.assertEqual(pedido.estado, Pedido.Estado.RECHAZADO)

    @mock.patch("pagos.mercadopago_service.mercadopago.SDK")
    def test_webhook_formato_json(self, SDK):
        pedido = crear_pedido()
        SDK.return_value.payment.return_value.get.return_value = respuesta_pago(pedido, "pending")
        r = self.client.post(
            reverse("pagos:webhook"),
            data={"type": "payment", "data": {"id": "123"}},
            content_type="application/json",
        )
        self.assertEqual(r.status_code, 200)
        SDK.return_value.payment.return_value.get.assert_called_with("123")
        pedido.refresh_from_db()
        self.assertEqual(pedido.estado, Pedido.Estado.PENDIENTE)
        self.assertEqual(pedido.mp_payment_id, "123")

    @mock.patch("pagos.mercadopago_service.mercadopago.SDK")
    def test_webhook_formato_query(self, SDK):
        pedido = crear_pedido()
        SDK.return_value.payment.return_value.get.return_value = respuesta_pago(pedido)
        r = self.client.post(reverse("pagos:webhook") + "?type=payment&data.id=123")
        self.assertEqual(r.status_code, 200)
        pedido.refresh_from_db()
        self.assertEqual(pedido.estado, Pedido.Estado.PAGADO)

    @mock.patch("pagos.mercadopago_service.mercadopago.SDK")
    def test_aviso_viejo_no_despaga(self, SDK):
        pedido = crear_pedido()
        SDK.return_value.payment.return_value.get.return_value = respuesta_pago(pedido, "approved", 2)
        self.client.post(reverse("pagos:webhook") + "?type=payment&data.id=2")
        SDK.return_value.payment.return_value.get.return_value = respuesta_pago(pedido, "rejected", 1)
        self.client.post(reverse("pagos:webhook") + "?type=payment&data.id=1")
        pedido.refresh_from_db()
        self.assertEqual(pedido.estado, Pedido.Estado.PAGADO)
        self.assertEqual(pedido.mp_payment_id, "2")

    def test_webhook_ignora_otros_avisos(self):
        r = self.client.post(reverse("pagos:webhook") + "?type=merchant_order&data.id=9")
        self.assertEqual(r.status_code, 200)

    def test_demo_crea_pedido(self):
        r = self.client.post(reverse("pagos:demo"), {"nombre": "Ana", "email": "ana@example.com"})
        pedido = Pedido.objects.get()
        self.assertRedirects(r, reverse("pagos:resumen", args=[pedido.referencia]))
        self.assertContains(self.client.get(r.url), "Pagar con Mercado Pago")

    @override_settings(MERCADOPAGO_MODO_PRUEBA=False)
    def test_demo_apagada_en_produccion(self):
        self.assertEqual(self.client.get(reverse("pagos:demo")).status_code, 404)
