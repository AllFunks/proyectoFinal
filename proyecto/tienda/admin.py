import io

from django import forms
from django.contrib import admin, messages
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.urls import path, reverse
from django.utils import timezone
from django.utils.html import format_html

from . import inventario
from .importar import exportar_csv, importar_csv
from .models import Categoria, MovimientoInventario, Producto


@admin.register(Categoria)
class CategoriaAdmin(admin.ModelAdmin):
    list_display = ("nombre", "slug")
    prepopulated_fields = {"slug": ("nombre",)}


class MovimientoInline(admin.TabularInline):
    model = MovimientoInventario
    extra = 0
    can_delete = False
    max_num = 0
    fields = ("creado", "tipo", "cantidad", "stock_resultante", "pedido", "nota", "usuario")
    readonly_fields = fields
    ordering = ("-creado", "-id")
    verbose_name_plural = "Historial de existencias"


class ImportarForm(forms.Form):
    archivo = forms.FileField(
        label="Archivo CSV",
        help_text="En Excel: Archivo › Guardar como › «CSV UTF-8». En Google Sheets: Archivo › Descargar › CSV.",
    )


@admin.register(Producto)
class ProductoAdmin(admin.ModelAdmin):
    list_display = ("sku", "nombre", "categoria", "precio", "stock", "estado_stock", "activo")
    list_editable = ("precio", "stock", "activo")
    list_filter = ("activo", "categoria")
    search_fields = ("sku", "nombre")
    prepopulated_fields = {"slug": ("nombre",)}
    inlines = [MovimientoInline]
    change_list_template = "admin/tienda/producto/change_list.html"

    @admin.display(description="Estado")
    def estado_stock(self, obj):
        if obj.agotado:
            return format_html('<b style="color:#b94040">{}</b>', "Agotado")
        if obj.pocas_piezas:
            return format_html('<b style="color:#8a5a00">{}</b>', "Pocas piezas")
        return "Disponible"

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        campo = super().formfield_for_dbfield(db_field, request, **kwargs)
        if db_field.name == "stock":
            # Manda oculto el número que veías al abrir la página, para
            # calcular cuántas piezas sumaste o quitaste tú.
            campo.show_hidden_initial = True
        return campo

    @staticmethod
    def _stock_que_veias(form, defecto):
        crudo = form.data.get(form.add_initial_prefix("stock"))
        try:
            return int(crudo)
        except (TypeError, ValueError):
            return defecto

    def save_model(self, request, obj, form, change):
        """Si cambias las existencias, se guarda la DIFERENCIA como ajuste.

        Así, si alguien compró mientras tenías abierta la página, no se
        pierde esa venta (no se sobrescribe el número).
        """
        nuevo_stock = obj.stock
        if not change:
            obj.stock = 0
            obj.save()
            if nuevo_stock:
                inventario.reponer(
                    obj, nuevo_stock, nota="Alta del producto", usuario=request.user
                )
        else:
            campos = [
                f.name for f in obj._meta.concrete_fields
                if f.name not in ("id", "stock", "creado")
            ]
            obj.save(update_fields=campos)
            if "stock" in form.changed_data:
                veias = self._stock_que_veias(form, form.initial.get("stock", nuevo_stock))
                diferencia = nuevo_stock - veias
                inventario.ajustar(
                    obj, diferencia, nota="Cambio desde el admin", usuario=request.user
                )
        obj.refresh_from_db(fields=["stock"])

    def get_urls(self):
        propias = [
            path("importar/", self.admin_site.admin_view(self.importar), name="tienda_producto_importar"),
            path("exportar/", self.admin_site.admin_view(self.exportar), name="tienda_producto_exportar"),
        ]
        return propias + super().get_urls()

    def importar(self, request):
        if not self.has_change_permission(request):
            return redirect("admin:index")
        form = ImportarForm(request.POST or None, request.FILES or None)
        if request.method == "POST" and form.is_valid():
            resultado = importar_csv(form.cleaned_data["archivo"], usuario=request.user)
            if resultado.ok:
                messages.success(
                    request,
                    f"Inventario cargado: {resultado.creados} productos nuevos y "
                    f"{resultado.actualizados} actualizados.",
                )
                return redirect("admin:tienda_producto_changelist")
            for error in resultado.errores[:20]:
                messages.error(request, error)
            messages.warning(request, "No se aplicó ningún cambio. Corrige el archivo y vuelve a subirlo.")
        contexto = {
            **self.admin_site.each_context(request),
            "opts": self.model._meta,
            "form": form,
            "title": "Importar inventario desde Excel (CSV)",
        }
        return render(request, "admin/tienda/producto/importar.html", contexto)

    def exportar(self, request):
        salida = io.StringIO()
        salida.write("﻿")  # para que Excel respete los acentos
        exportar_csv(salida)
        respuesta = HttpResponse(salida.getvalue(), content_type="text/csv; charset=utf-8")
        nombre = f"inventario-citadino-{timezone.localdate():%Y-%m-%d}.csv"
        respuesta["Content-Disposition"] = f'attachment; filename="{nombre}"'
        return respuesta


@admin.register(MovimientoInventario)
class MovimientoInventarioAdmin(admin.ModelAdmin):
    list_display = ("creado", "producto", "tipo", "cantidad", "stock_resultante", "pedido", "usuario")
    list_filter = ("tipo", "creado")
    search_fields = ("producto__sku", "producto__nombre", "pedido", "nota")
    date_hierarchy = "creado"

    # El historial no se edita a mano: es el registro de lo que pasó.
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
