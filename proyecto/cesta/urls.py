from django.urls import path

from . import views

app_name = "cesta"

urlpatterns = [
    path("", views.ver, name="ver"),
    path("agregar/", views.agregar, name="agregar"),
    path("actualizar/<int:variante_id>/", views.actualizar, name="actualizar"),
    path("confirmar/", views.confirmar, name="confirmar"),
    path("cp/<str:cp>/", views.codigo_postal, name="codigo_postal"),
]
