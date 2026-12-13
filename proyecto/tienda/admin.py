import base64

from django import forms
from django.contrib import admin, messages
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.urls import path
from django.utils import timezone
from django.utils.html import format_html

from . import inventario, reportes
from .importar import aplicar, analizar, exportar_excel
from .models import (
    SEPARADOR_TALLA, TALLAS_CINTURON, Categoria, CodigoPostal, FotoProducto, MovimientoInventario, Producto, Sucursal,
    TarifaEnvio, Variante, partir_variante,
)

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _descarga(contenido, nombre):
    respuesta = HttpResponse(contenido, content_type=XLSX)
    respuesta["Content-Disposition"] = f'attachment; filename="{nombre}"'
    return respuesta


@admin.register(Categoria)
class CategoriaAdmin(admin.ModelAdmin):
    list_display = ("nombre", "visible", "orden", "slug")
    fields = ("nombre", "slug", "visible", "orden", "imagen")
    list_editable = ("visible", "orden")
    prepopulated_fields = {"slug": ("nombre",)}


class FotoInline(admin.TabularInline):
    model = FotoProducto
    extra = 1
    fields = ("imagen", "color", "orden")


class VarianteInline(admin.TabularInline):
    model = Variante
    extra = 1
    fields = ("nombre", "stock", "sku", "orden")
    verbose_name_plural = "Colores / tallas y sus existencias"

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        campo = super().formfield_for_dbfield(db_field, request, **kwargs)
        if db_field.name == "stock":
            # Manda oculto el número que veías al abrir la página, para
            # calcular cuántas piezas sumaste o quitaste tú.
            campo.show_hidden_initial = True
        return campo


class ImportarForm(forms.Form):
    archivo = forms.FileField(
        label="Archivo de Excel (.xlsx) o CSV",
        help_text="Se lee la primera hoja. Desde Google Sheets: Archivo › Descargar › Excel.",
    )


class PeriodoForm(forms.Form):
    desde = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
    hasta = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))


@admin.register(Producto)
class ProductoAdmin(admin.ModelAdmin):
    list_display = ("clave", "nombre", "categoria", "precio", "tamano_envio", "existencias", "colores", "estado_stock", "activo")
    list_editable = ("precio", "activo")
    list_filter = ("activo", "categoria", "tamano_envio")
    search_fields = ("clave", "nombre", "variantes__sku")
    prepopulated_fields = {"slug": ("nombre",)}
    inlines = [VarianteInline, FotoInline]
    fieldsets = (
        (None, {"fields": ("clave", "nombre", "slug", "categoria", "precio", "activo")}),
        ("Fotos", {"fields": ("imagen", "imagen_2")}),
        ("Ficha del producto", {"fields": ("descripcion", "material", "medidas", "capacidad", "cuidados")}),
        ("Envío", {"fields": ("tamano_envio",)}),
    )
    change_list_template = "admin/tienda/producto/change_list.html"
    actions = ["agregar_tallas_cinturon"]

    def get_queryset(self, request):
        return super().get_queryset(request).con_stock().prefetch_related("variantes")

    @admin.action(description="Agregar tallas de cinturón (32 a 44) a cada color")
    def agregar_tallas_cinturon(self, request, queryset):
        creadas = 0
        for producto in queryset:
            colores = []
            for v in producto.variantes.all():
                color, talla = partir_variante(v.nombre)
                if color and color != "Único" and color not in colores:
                    colores.append(color)
            nombres = [f"{c}{SEPARADOR_TALLA}{t}" for c in colores for t in TALLAS_CINTURON] or TALLAS_CINTURON
            existentes = set(producto.variantes.values_list("nombre", flat=True))
            for orden, nombre in enumerate(nombres):
                if nombre not in existentes:
                    Variante.objects.create(producto=producto, nombre=nombre, stock=0, orden=orden)
                    creadas += 1
        self.message_user(
            request,
            f"Se crearon {creadas} tallas con 0 piezas. Captura sus existencias con una entrada de inventario. "
            "Los colores sin talla que se queden en 0 ya no se muestran en la tienda.",
            messages.SUCCESS,
        )

    @admin.display(description="Existencias", ordering="stock_total")
    def existencias(self, obj):
        return obj.stock

    @admin.display(description="Colores / tallas")
    def colores(self, obj):
        return ", ".join(f"{v.nombre} ({v.stock})" for v in obj.variantes.all())

    @admin.display(description="Estado")
    def estado_stock(self, obj):
        if obj.agotado:
            return format_html('<b style="color:#b94040">{}</b>', "Agotado")
        if obj.pocas_piezas:
            return format_html('<b style="color:#8a5a00">{}</b>', "Pocas piezas")
        return "Disponible"

    def save_formset(self, request, form, formset, change):
        """Si cambias las existencias de un color se guarda la DIFERENCIA.

        Así, si alguien compró mientras tenías abierta la página, no se
        pierde esa venta (no se sobrescribe el número), y todo queda en el
        historial con tu usuario.
        """
        if formset.model is not Variante:
            return super().save_formset(request, form, formset, change)
        # El admin usa estas listas para el historial de cambios.
        formset.new_objects, formset.changed_objects, formset.deleted_objects = [], [], []
        for f in formset.deleted_forms:
            if f.instance.pk:
                formset.deleted_objects.append(f.instance)
                f.instance.delete()
        for f in formset.forms:
            if f in formset.deleted_forms or not f.has_changed() or not f.cleaned_data:
                continue
            variante = f.save(commit=False)
            nuevo = variante.stock
            if variante.pk is None:
                variante.stock = 0
                variante.save()
                if nuevo:
                    inventario.reponer(variante, nuevo, nota="Alta desde el admin", usuario=request.user)
                formset.new_objects.append(variante)
                continue
            formset.changed_objects.append((variante, f.changed_data))
            campos = ["nombre", "sku", "orden"]
            variante.save(update_fields=campos)
            if "stock" in f.changed_data:
                try:
                    veias = int(f.data.get(f.add_initial_prefix("stock")))
                except (TypeError, ValueError):
                    veias = f.initial.get("stock", nuevo)
                inventario.ajustar(
                    variante, nuevo - veias, nota="Cambio desde el admin", usuario=request.user
                )

    # ---------------------------------------------------- vistas propias
    def get_urls(self):
        vista = self.admin_site.admin_view
        propias = [
            path("importar/", vista(self.importar), name="tienda_producto_importar"),
            path("exportar/", vista(self.exportar), name="tienda_producto_exportar"),
            path("reporte/", vista(self.reporte), name="tienda_producto_reporte"),
        ]
        return propias + super().get_urls()

    def _contexto(self, request, titulo, **extra):
        return {**self.admin_site.each_context(request), "opts": self.model._meta, "title": titulo, **extra}

    def importar(self, request):
        """Carga inicial o inventario físico: 1) subes, 2) revisas, 3) confirmas."""
        if not self.has_change_permission(request):
            return redirect("admin:index")
        if request.method == "POST" and "confirmar" in request.POST:
            datos = request.session.pop("inventario_pendiente", None)
            if not datos:
                messages.error(request, "Se perdió el archivo; súbelo otra vez.")
                return redirect("admin:tienda_producto_importar")
            plan = aplicar(base64.b64decode(datos), usuario=request.user)
            if plan.ok:
                messages.success(
                    request,
                    f"Inventario aplicado: {len(plan.cambios)} colores/tallas revisados, "
                    f"{len(plan.con_diferencia)} con cambios.",
                )
                return redirect("admin:tienda_producto_changelist")
            for error in plan.errores[:20]:
                messages.error(request, error)
            return redirect("admin:tienda_producto_importar")

        form = ImportarForm(request.POST or None, request.FILES or None)
        plan = None
        if request.method == "POST" and form.is_valid():
            datos = form.cleaned_data["archivo"].read()
            plan, _ = analizar(datos)
            if plan.ok:
                request.session["inventario_pendiente"] = base64.b64encode(datos).decode()
            else:
                for error in plan.errores[:20]:
                    messages.error(request, error)
                messages.warning(request, "No se aplicó nada. Corrige el archivo y vuelve a subirlo.")
                plan = None
        return render(
            request,
            "admin/tienda/producto/importar.html",
            self._contexto(request, "Inventario físico / carga desde Excel", form=form, plan=plan),
        )

    def exportar(self, request):
        return _descarga(exportar_excel(), f"inventario-citadino-{timezone.localdate():%Y-%m-%d}.xlsx")

    def reporte(self, request):
        hoy = timezone.localdate()
        form = PeriodoForm(request.GET or {"desde": hoy.replace(day=1), "hasta": hoy})
        if form.is_valid():
            desde, hasta = form.cleaned_data["desde"], form.cleaned_data["hasta"]
        else:
            desde, hasta = hoy.replace(day=1), hoy
        if request.GET.get("excel"):
            return _descarga(reportes.reporte_excel(desde, hasta), f"reporte-inventario-{desde}-{hasta}.xlsx")
        renglones = reportes.reporte(desde, hasta)
        return render(
            request,
            "admin/tienda/producto/reporte.html",
            self._contexto(
                request, "Reporte de inventario", form=form, renglones=renglones,
                totales=reportes.totales(renglones), desde=desde, hasta=hasta,
            ),
        )


@admin.register(Variante)
class VarianteAdmin(admin.ModelAdmin):
    """Lista rápida de existencias por color/talla. Para cambiarlas usa
    «Registrar entrada o salida» o el inventario físico."""

    list_display = ("sku", "producto", "nombre", "stock")
    list_filter = ("producto__categoria",)
    search_fields = ("sku", "nombre", "producto__clave", "producto__nombre")
    readonly_fields = ("stock",)

    def has_add_permission(self, request):
        return False


class MovimientoForm(forms.ModelForm):
    tipo = forms.ChoiceField(
        choices=[
            (MovimientoInventario.Tipo.ENTRADA, "Entrada: llegó mercancía (+)"),
            (MovimientoInventario.Tipo.SALIDA, "Salida: merma, muestra, traspaso… (−)"),
        ]
    )
    cantidad = forms.IntegerField(min_value=1, label="Piezas")

    class Meta:
        model = MovimientoInventario
        fields = ("variante", "tipo", "cantidad", "nota")


@admin.register(MovimientoInventario)
class MovimientoInventarioAdmin(admin.ModelAdmin):
    list_display = ("creado", "variante", "tipo", "cantidad", "stock_resultante", "pedido", "nota", "usuario")
    list_filter = ("tipo", "creado")
    search_fields = ("variante__sku", "variante__producto__clave", "variante__producto__nombre", "pedido", "nota")
    # Sin date_hierarchy: en MySQL necesita las tablas de zonas horarias, que
    # no vienen instaladas en Mac ni en PythonAnywhere. El filtro de fecha de
    # la derecha (Hoy / Últimos 7 días / Este mes) funciona sin ellas.
    autocomplete_fields = ("variante",)
    form = MovimientoForm

    def save_model(self, request, obj, form, change):
        """Registrar entrada/salida pasa por inventario.py (nunca deja negativo)."""
        variante = form.cleaned_data["variante"]
        cantidad = form.cleaned_data["cantidad"]
        tipo = form.cleaned_data["tipo"]
        nota = form.cleaned_data.get("nota", "")
        if tipo == MovimientoInventario.Tipo.ENTRADA:
            mov = inventario.reponer(variante, cantidad, tipo=tipo, nota=nota, usuario=request.user)
        else:
            try:
                mov = inventario.descontar(variante, cantidad, tipo=tipo, nota=nota, usuario=request.user)
            except inventario.StockInsuficiente as error:
                messages.error(request, str(error))
                mov = None
        if mov is not None:
            obj.pk = mov.pk
            obj.__dict__.update({k: v for k, v in mov.__dict__.items() if not k.startswith("_")})

    def response_add(self, request, obj, post_url_continue=None):
        if obj.pk is None:
            return redirect("admin:tienda_movimientoinventario_add")
        return super().response_add(request, obj, post_url_continue)

    # El historial no se edita ni se borra: es el registro de lo que pasó.
    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(CodigoPostal)
class CodigoPostalAdmin(admin.ModelAdmin):
    list_display = ("cp", "colonia", "municipio", "estado")
    search_fields = ("cp", "colonia", "municipio")
    list_filter = ("estado",)


@admin.register(TarifaEnvio)
class TarifaEnvioAdmin(admin.ModelAdmin):
    list_display = ("zona", "nombre", "base", "extra_por_bolso", "gratis_desde")
    list_editable = ("base", "extra_por_bolso", "gratis_desde")


@admin.register(Sucursal)
class SucursalAdmin(admin.ModelAdmin):
    list_display = ("nombre", "direccion", "horario", "telefono", "servicios", "orden")
    list_editable = ("orden",)
