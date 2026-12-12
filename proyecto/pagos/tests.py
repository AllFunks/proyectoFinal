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


def respuesta_order(pedido, status="processed", order_id="ORDTST1"):
    return {
        "status": 200,
        "response": {
            "id": order_id,
            "status": status,
            "status_detail": "accredited",
            "external_reference": str(pedido.referencia),
            "transactions": {
                "payments": [
                    {"id": "PAY1", "payment_method": {"id": "master", "type": "credit_card"}}
                ]
            },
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
    def test_pagar_crea_order_y_redirige(self, SDK):
        pedido = crear_pedido()
        SDK.return_value.order.return_value.create.return_value = {
            "status": 201,
            "response": {"id": "ORDTST1", "status": "created", "checkout_url": "https://mp/checkout"},
        }
        r = self.client.post(reverse("pagos:pagar", args=[pedido.referencia]))
        self.assertRedirects(r, "https://mp/checkout", fetch_redirect_response=False)

        datos = SDK.return_value.order.return_value.create.call_args.args[0]
        self.assertEqual(datos["type"], "online")
        self.assertEqual(datos["total_amount"], "1700.00")
        self.assertEqual(datos["external_reference"], str(pedido.referencia))
        self.assertEqual(datos["items"][0]["unit_price"], "850.00")
        self.assertEqual(datos["items"][0]["quantity"], 2)
        online = datos["config"]["online"]
        self.assertEqual(online["auto_return"], "approved")
        self.assertTrue(online["success_url"].endswith(f"/pagos/pedido/{pedido.referencia}/resultado/"))
        pedido.refresh_from_db()
        self.assertEqual(pedido.mp_order_id, "ORDTST1")

    @override_settings(SITE_URL="http://127.0.0.1:8000")
    @mock.patch("pagos.mercadopago_service.mercadopago.SDK")
    def test_en_localhost_no_manda_auto_return(self, SDK):
        pedido = crear_pedido()
        SDK.return_value.order.return_value.create.return_value = {
            "status": 201,
            "response": {"id": "ORDTST1", "checkout_url": "https://mp/checkout"},
        }
        self.client.post(reverse("pagos:pagar", args=[pedido.referencia]))
        datos = SDK.return_value.order.return_value.create.call_args.args[0]
        self.assertNotIn("auto_return", datos["config"]["online"])

    @mock.patch("pagos.mercadopago_service.mercadopago.SDK")
    def test_error_de_mercadopago_regresa_al_resumen(self, SDK):
        pedido = crear_pedido()
        SDK.return_value.order.return_value.create.return_value = {
            "status": 401,
            "response": {"message": "invalid token"},
        }
        r = self.client.post(reverse("pagos:pagar", args=[pedido.referencia]))
        self.assertRedirects(r, reverse("pagos:resumen", args=[pedido.referencia]))

    @mock.patch("pagos.mercadopago_service.mercadopago.SDK")
    def test_resultado_consulta_la_order_real(self, SDK):
        pedido = crear_pedido()
        Pedido.objects.filter(pk=pedido.pk).update(mp_order_id="ORDTST1")
        pedido.refresh_from_db()
        SDK.return_value.order.return_value.get.return_value = respuesta_order(pedido)
        url = reverse("pagos:resultado", args=[pedido.referencia]) + "?status=approved"
        r = self.client.get(url)
        SDK.return_value.order.return_value.get.assert_called_with("ORDTST1")
        self.assertContains(r, "Gracias por tu compra")
        pedido.refresh_from_db()
        self.assertEqual(pedido.estado, Pedido.Estado.PAGADO)
        self.assertEqual(pedido.mp_metodo, "credit_card")

    @mock.patch("pagos.mercadopago_service.mercadopago.SDK")
    def test_url_falsa_no_marca_pagado(self, SDK):
        """Alguien pone ?status=approved a mano, pero Mercado Pago dice rechazado."""
        pedido = crear_pedido()
        Pedido.objects.filter(pk=pedido.pk).update(mp_order_id="ORDTST1")
        pedido.refresh_from_db()
        SDK.return_value.order.return_value.get.return_value = respuesta_order(pedido, "failed")
        url = reverse("pagos:resultado", args=[pedido.referencia]) + "?status=approved"
        self.client.get(url)
        pedido.refresh_from_db()
        self.assertEqual(pedido.estado, Pedido.Estado.RECHAZADO)

    @mock.patch("pagos.mercadopago_service.mercadopago.SDK")
    def test_webhook_formato_json(self, SDK):
        pedido = crear_pedido()
        SDK.return_value.order.return_value.get.return_value = respuesta_order(pedido, "action_required")
        r = self.client.post(
            reverse("pagos:webhook"),
            data={"action": "order.action_required", "type": "order", "data": {"id": "ORDTST1"}},
            content_type="application/json",
        )
        self.assertEqual(r.status_code, 200)
        SDK.return_value.order.return_value.get.assert_called_with("ORDTST1")
        pedido.refresh_from_db()
        self.assertEqual(pedido.estado, Pedido.Estado.PENDIENTE)
        self.assertEqual(pedido.mp_order_id, "ORDTST1")
        self.assertEqual(pedido.mp_payment_id, "PAY1")

    @mock.patch("pagos.mercadopago_service.mercadopago.SDK")
    def test_webhook_formato_query(self, SDK):
        pedido = crear_pedido()
        SDK.return_value.order.return_value.get.return_value = respuesta_order(pedido)
        r = self.client.post(reverse("pagos:webhook") + "?type=order&data.id=ORDTST1")
        self.assertEqual(r.status_code, 200)
        pedido.refresh_from_db()
        self.assertEqual(pedido.estado, Pedido.Estado.PAGADO)

    @mock.patch("pagos.mercadopago_service.mercadopago.SDK")
    def test_aviso_viejo_no_despaga(self, SDK):
        pedido = crear_pedido()
        SDK.return_value.order.return_value.get.return_value = respuesta_order(pedido, "processed", "ORD2")
        self.client.post(reverse("pagos:webhook") + "?type=order&data.id=ORD2")
        SDK.return_value.order.return_value.get.return_value = respuesta_order(pedido, "failed", "ORD1")
        self.client.post(reverse("pagos:webhook") + "?type=order&data.id=ORD1")
        pedido.refresh_from_db()
        self.assertEqual(pedido.estado, Pedido.Estado.PAGADO)
        self.assertEqual(pedido.mp_order_id, "ORD2")

    def test_webhook_ignora_otros_avisos(self):
        r = self.client.post(reverse("pagos:webhook") + "?type=payment&data.id=9")
        self.assertEqual(r.status_code, 200)

    def test_demo_crea_pedido(self):
        r = self.client.post(reverse("pagos:demo"), {"nombre": "Ana", "email": "ana@example.com"})
        pedido = Pedido.objects.get()
        self.assertRedirects(r, reverse("pagos:resumen", args=[pedido.referencia]))
        self.assertContains(self.client.get(r.url), "Pagar con Mercado Pago")

    @override_settings(MERCADOPAGO_MODO_PRUEBA=False)
    def test_demo_apagada_en_produccion(self):
        self.assertEqual(self.client.get(reverse("pagos:demo")).status_code, 404)


@override_settings(
    MERCADOPAGO_ACCESS_TOKEN="TEST-token",
    SITE_URL="https://citadino.example",
    TIENDA_EMAIL_AVISOS="tienda@example.com",
)
class CorreosTests(TestCase):
    def pagar(self, SDK, pedido):
        Pedido.objects.filter(pk=pedido.pk).update(mp_order_id="ORDTST1")
        pedido.refresh_from_db()
        SDK.return_value.order.return_value.get.return_value = respuesta_order(pedido)
        return self.client.get(reverse("pagos:resultado", args=[pedido.referencia]))

    @mock.patch("pagos.mercadopago_service.mercadopago.SDK")
    def test_confirmacion_al_pagar_una_sola_vez(self, SDK):
        from django.core import mail

        pedido = crear_pedido()
        self.pagar(SDK, pedido)
        self.pagar(SDK, pedido)  # el cliente recarga la página / llega el webhook
        para = [m.to for m in mail.outbox]
        self.assertEqual(para, [["ana@example.com"], ["tienda@example.com"]])
        self.assertIn("está confirmado", mail.outbox[0].subject)
        self.assertIn("$1,700.00", mail.outbox[0].body)
        pedido.refresh_from_db()
        self.assertIsNotNone(pedido.correo_confirmacion)

    @mock.patch("pagos.mercadopago_service.mercadopago.SDK")
    def test_sin_correo_si_no_se_paga(self, SDK):
        from django.core import mail

        pedido = crear_pedido()
        Pedido.objects.filter(pk=pedido.pk).update(mp_order_id="ORDTST1")
        pedido.refresh_from_db()
        SDK.return_value.order.return_value.get.return_value = respuesta_order(pedido, status="failed")
        self.client.get(reverse("pagos:resultado", args=[pedido.referencia]))
        self.assertEqual(mail.outbox, [])

    def test_accion_marcar_enviado_manda_guia(self):
        from django.contrib.auth.models import User
        from django.core import mail

        User.objects.create_superuser("admin", "a@example.com", "x")
        self.client.login(username="admin", password="x")
        pedido = crear_pedido()
        pedido.estado = Pedido.Estado.PAGADO
        pedido.paqueteria, pedido.guia = "Estafeta", "123456789"
        pedido.save()
        sin_guia = crear_pedido()
        sin_guia.estado = Pedido.Estado.PAGADO
        sin_guia.save()
        self.client.post(
            reverse("admin:pagos_pedido_changelist"),
            {"action": "marcar_enviado", "_selected_action": [pedido.pk, sin_guia.pk]},
        )
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("123456789", mail.outbox[0].body)
        pedido.refresh_from_db()
        sin_guia.refresh_from_db()
        self.assertIsNotNone(pedido.enviado)
        self.assertIsNone(sin_guia.enviado)
