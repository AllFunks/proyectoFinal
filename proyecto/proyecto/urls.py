"""
URL configuration for proyecto project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import path, include

from tienda import views as tienda_views

urlpatterns = [
    path('admin/', admin.site.urls),
    path('accounts/', include('django.contrib.auth.urls')),
    path("pagos/", include("pagos.urls")),
    path("tienda/", include("tienda.urls")),
    path("cesta/", include("cesta.urls")),
    path("tareas/", include("todo.urls")),
    path("", tienda_views.inicio, name="inicio"),
    path("contacto/", tienda_views.pagina, {"plantilla": "contacto"}, name="contacto"),
    path("nuestra-historia/", tienda_views.pagina, {"plantilla": "historia"}, name="historia"),
    path("preguntas-frecuentes/", tienda_views.pagina, {"plantilla": "preguntas"}, name="preguntas"),
    path("envios/", tienda_views.pagina, {"plantilla": "envios"}, name="envios"),
    path("cambios-y-devoluciones/", tienda_views.pagina, {"plantilla": "cambios"}, name="cambios"),
    path("terminos/", tienda_views.pagina, {"plantilla": "terminos"}, name="terminos"),
    path("aviso-de-privacidad/", tienda_views.pagina, {"plantilla": "privacidad"}, name="privacidad"),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

handler404 = "tienda.views.no_encontrada"
