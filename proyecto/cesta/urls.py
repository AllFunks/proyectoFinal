from django.urls import path

from . import views

app_name = "cesta"

urlpatterns = [
    path("", views.ver, name="ver"),
    path("agregar/<int:producto_id>/", views.agregar, name="agregar"),
    path("actualizar/<int:producto_id>/", views.actualizar, name="actualizar"),
    path("confirmar/", views.confirmar, name="confirmar"),
]
