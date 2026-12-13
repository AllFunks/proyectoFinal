from decimal import Decimal
from unittest import mock

from django.test import TestCase
from django.urls import reverse

from pagos.models import Pedido
from tienda import inventario
from tienda.inventario import StockInsuficiente
from tienda.models import CodigoPostal, Producto, Variante



DATOS_ENVIO = {
    "nombre": "Ana",
    "email": "ana@example.com",
    "telefono": "5512345678",
    "calle": "Av. Siempre Viva 123",
    "cp": "06700",
    "colonia": "Roma Norte",
    "ciudad": "Cuauhtémoc",
    "estado_envio": "Ciudad de México",
}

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
        r = self.client.post(reverse("cesta:confirmar"), DATOS_ENVIO)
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
            r = self.client.post(reverse("cesta:confirmar"), DATOS_ENVIO)
        self.assertRedirects(r, reverse("cesta:ver"))
        self.assertFalse(Pedido.objects.exists())


class DireccionYCodigoPostalTests(TestCase):
    def setUp(self):
        self.p = Producto.objects.create(clave="CP-1", nombre="Tarjetero", precio=Decimal("300"))
        self.v = Variante.objects.create(producto=self.p, nombre="Único", stock=3)
        self.client.post(reverse("cesta:agregar"), {"variante": self.v.pk, "cantidad": 1})

    def test_confirmar_guarda_direccion(self):
        self.client.post(reverse("cesta:confirmar"), {**DATOS_ENVIO, "interior": "4B"})
        pedido = Pedido.objects.get()
        self.assertEqual((pedido.cp, pedido.colonia, pedido.estado_envio, pedido.interior), ("06700", "Roma Norte", "Ciudad de México", "4B"))

    def test_confirmar_exige_direccion(self):
        r = self.client.post(reverse("cesta:confirmar"), {"nombre": "Ana", "email": "ana@example.com"})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Pedido.objects.exists())
        self.assertContains(r, "Datos de entrega")

    def test_cp_invalido(self):
        r = self.client.post(reverse("cesta:confirmar"), {**DATOS_ENVIO, "cp": "123"})
        self.assertContains(r, "5 números")
        self.assertFalse(Pedido.objects.exists())

    def test_consulta_cp(self):
        CodigoPostal.objects.create(cp="64000", colonia="Centro", municipio="Monterrey", ciudad="Monterrey", estado="Nuevo León")
        CodigoPostal.objects.create(cp="64000", colonia="Obispado", municipio="Monterrey", ciudad="Monterrey", estado="Nuevo León")
        datos = self.client.get(reverse("cesta:codigo_postal", args=["64000"])).json()
        self.assertEqual(datos, {"encontrado": True, "colonias": ["Centro", "Obispado"], "ciudad": "Monterrey", "estado": "Nuevo León"})
        self.assertEqual(self.client.get(reverse("cesta:codigo_postal", args=["99999"])).json(), {"encontrado": False})

    def test_importar_cp(self):
        import tempfile, os
        from django.core.management import call_command
        contenido = (
            "El Catálogo Nacional de Códigos Postales...\n"
            "d_codigo|d_asenta|d_tipo_asenta|D_mnpio|d_estado|d_ciudad|d_CP|c_estado|c_oficina|c_CP|c_tipo_asenta|c_mnpio|id_asenta_cpcons|d_zona|c_cve_ciudad\n"
            "06700|Roma Norte|Colonia|Cuauhtémoc|Ciudad de México|Ciudad de México|06001|09|06001||09|015|0001|Urbano|01\n"
            "06700|Roma Norte|Colonia|Cuauhtémoc|Ciudad de México|Ciudad de México|06001|09|06001||09|015|0001|Urbano|01\n"
        )
        with tempfile.NamedTemporaryFile("w", encoding="latin-1", suffix=".txt", delete=False) as f:
            f.write(contenido)
        try:
            call_command("importar_cp", f.name, stdout=open(os.devnull, "w"))
        finally:
            os.remove(f.name)
        self.assertEqual(list(CodigoPostal.objects.values_list("cp", "colonia", "estado")), [("06700", "Roma Norte", "Ciudad de México")])


class EnvioPorZonaTests(TestCase):
    """Tarifas acordadas (sembradas por la migración tienda 0004)."""

    def setUp(self):
        self.cartera = Producto.objects.create(clave="C1", nombre="Cartera", precio=Decimal("400"))
        self.bolso = Producto.objects.create(
            clave="B1", nombre="Bolso", precio=Decimal("500"), tamano_envio=Producto.TamanoEnvio.BOLSO
        )
        self.vc = Variante.objects.create(producto=self.cartera, nombre="Negro", stock=10)
        self.vb = Variante.objects.create(producto=self.bolso, nombre="Café", stock=10)

    def comprar(self, estado, **cantidades):
        for v, n in ((self.vc, cantidades.get("carteras", 0)), (self.vb, cantidades.get("bolsos", 0))):
            if n:
                self.client.post(reverse("cesta:agregar"), {"variante": v.pk, "cantidad": n})
        self.client.post(reverse("cesta:confirmar"), {**DATOS_ENVIO, "estado_envio": estado})
        return Pedido.objects.latest("creado")

    def test_base_de_la_zona(self):
        self.assertEqual(self.comprar("Ciudad de México", carteras=1).costo_envio, Decimal("100"))

    def test_bolsos_extra_y_accesorios_no_suman(self):
        # 2 bolsos y una cartera a Monterrey = base 160 + 70 por el segundo bolso.
        pedido = self.comprar("Nuevo León", carteras=1, bolsos=2)
        self.assertEqual(pedido.costo_envio, Decimal("230"))
        self.assertEqual(pedido.total, Decimal("1400") + Decimal("230"))

    def test_gratis_desde_1499(self):
        self.assertEqual(self.comprar("Yucatán", bolsos=3).costo_envio, Decimal("0"))

    def test_envio_va_a_mercado_pago(self):
        from pagos import mercadopago_service

        pedido = self.comprar("Puebla", carteras=1)
        sdk = mock.MagicMock()
        sdk.order.return_value.create.return_value = {
            "status": 201, "response": {"id": "ORD1", "checkout_url": "https://mp/x"}
        }
        with mock.patch.object(mercadopago_service, "_sdk", return_value=sdk):
            mercadopago_service.crear_order(pedido)
        datos = sdk.order.return_value.create.call_args[0][0]
        self.assertEqual(datos["total_amount"], "540.00")
        self.assertIn({"external_code": "envio", "title": "Envío", "quantity": 1, "unit_price": "140.00"}, datos["items"])

    def test_estado_desconocido_usa_zona_mas_cara(self):
        from tienda import envio

        self.assertEqual(envio.tarifa_para("Atlantis").zona, 4)
        self.assertEqual(envio.tarifa_para("coahuila").zona, 3)

    def test_cesta_avisa_cuanto_falta_para_gratis(self):
        self.client.post(reverse("cesta:agregar"), {"variante": self.vc.pk, "cantidad": 1})
        self.assertContains(self.client.get(reverse("cesta:ver")), "Te faltan $1,099.00 para el envío gratis")
