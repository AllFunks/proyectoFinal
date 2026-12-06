from django.urls import path

from . import views

app_name = "pagos"

urlpatterns = [
    path("prueba/", views.demo, name="demo"),
    path("pedido/<uuid:referencia>/", views.resumen, name="resumen"),
    path("pedido/<uuid:referencia>/pagar/", views.pagar, name="pagar"),
    path("pedido/<uuid:referencia>/resultado/", views.resultado, name="resultado"),
    path("webhook/mercadopago/", views.webhook, name="webhook"),
]
