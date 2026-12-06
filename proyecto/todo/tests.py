from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .forms import TareaForm
from .models import Tarea


class ProductoTestBase(TestCase):
    def setUp(self):
        self.producto = Tarea.objects.create(tarea="Cartera de piel")
        self.usuario = get_user_model().objects.create_user(
            username="admin", password="clave-segura-123"
        )

    def entrar(self):
        self.client.login(username="admin", password="clave-segura-123")


class AccesoPublicoTests(ProductoTestBase):
    def test_home_es_publico(self):
        resp = self.client.get(reverse("home"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Cartera de piel")
        self.assertNotContains(resp, reverse("eliminar", args=[self.producto.id]))

    def test_busqueda_filtra_productos(self):
        Tarea.objects.create(tarea="Cinturón")
        resp = self.client.get(reverse("home"), {"q": "cinturón"})
        self.assertContains(resp, "Cinturón")
        self.assertNotContains(resp, "Cartera de piel")

    def test_agregar_editar_eliminar_piden_login(self):
        urls = [
            reverse("agregar"),
            reverse("editar", args=[self.producto.id]),
            reverse("eliminar", args=[self.producto.id]),
        ]
        for url in urls:
            with self.subTest(url=url):
                resp = self.client.get(url)
                self.assertEqual(resp.status_code, 302)
                self.assertIn(reverse("login"), resp["Location"])

    def test_anonimo_no_puede_borrar_por_post(self):
        self.client.post(reverse("eliminar", args=[self.producto.id]))
        self.assertTrue(Tarea.objects.filter(id=self.producto.id).exists())

    def test_anonimo_no_puede_agregar(self):
        self.client.post(reverse("agregar"), {"tarea": "Intruso"})
        self.assertFalse(Tarea.objects.filter(tarea="Intruso").exists())


class AccesoConLoginTests(ProductoTestBase):
    def setUp(self):
        super().setUp()
        self.entrar()

    def test_agregar_producto(self):
        resp = self.client.post(reverse("agregar"), {"tarea": "Mochila"})
        self.assertRedirects(resp, reverse("home"))
        self.assertTrue(Tarea.objects.filter(tarea="Mochila").exists())

    def test_editar_producto(self):
        url = reverse("editar", args=[self.producto.id])
        resp = self.client.post(url, {"tarea": "Cartera negra"})
        self.assertRedirects(resp, reverse("home"))
        self.producto.refresh_from_db()
        self.assertEqual(self.producto.tarea, "Cartera negra")

    def test_get_en_eliminar_solo_confirma(self):
        url = reverse("eliminar", args=[self.producto.id])
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "¿Seguro que quieres eliminar")
        self.assertTrue(Tarea.objects.filter(id=self.producto.id).exists())

    def test_post_en_eliminar_borra(self):
        url = reverse("eliminar", args=[self.producto.id])
        resp = self.client.post(url)
        self.assertRedirects(resp, reverse("home"))
        self.assertFalse(Tarea.objects.filter(id=self.producto.id).exists())

    def test_producto_inexistente_da_404(self):
        for nombre in ("editar", "eliminar"):
            with self.subTest(vista=nombre):
                resp = self.client.get(reverse(nombre, args=[9999]))
                self.assertEqual(resp.status_code, 404)

    def test_home_muestra_botones_de_admin(self):
        resp = self.client.get(reverse("home"))
        self.assertContains(resp, reverse("agregar"))
        self.assertContains(resp, reverse("eliminar", args=[self.producto.id]))


class LoginTests(TestCase):
    def test_pagina_de_login_carga(self):
        resp = self.client.get(reverse("login"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Iniciar sesión")


class TareaFormTests(TestCase):
    def test_widget_tiene_clase_y_placeholder(self):
        attrs = TareaForm().fields["tarea"].widget.attrs
        self.assertEqual(attrs["class"], "form-control")
        self.assertEqual(attrs["placeholder"], "Escribe el nombre del producto")

    def test_nombre_vacio_no_es_valido(self):
        self.assertFalse(TareaForm(data={"tarea": ""}).is_valid())
