from django.contrib import admin, messages
from django.shortcuts import render
from django.urls import path
from django.utils import timezone

from . import correos, indicadores

from .models import Pedido, PedidoItem


class PedidoItemInline(admin.TabularInline):
    model = PedidoItem
    extra = 0


@admin.register(Pedido)
class PedidoAdmin(admin.ModelAdmin):
    list_display = ("numero", "nombre", "email", "estado", "entrega", "mp_metodo", "total", "entregado", "conflicto_stock", "creado")
    list_filter = ("estado", "entrega", "sucursal", "conflicto_stock", "mp_metodo")
    search_fields = ("nombre", "email", "referencia", "mp_order_id", "mp_payment_id")
    readonly_fields = (
        "referencia",
        "mp_order_id",
        "mp_payment_id",
        "mp_status",
        "mp_status_detail",
        "mp_metodo",
        "stock_reservado",
        "reserva_vence",
        "correo_confirmacion",
        "correo_recordatorio",
        "enviado",
        "listo_recoger",
        "creado",
        "actualizado",
    )
    inlines = [PedidoItemInline]
    actions = ["marcar_enviado", "avisar_listo_recoger", "reenviar_confirmacion"]

    @admin.display(description="pedido", ordering="referencia")
    def numero(self, obj):
        return obj.numero

    @admin.display(description="enviado / avisado", boolean=True)
    def entregado(self, obj):
        return bool(obj.listo_recoger if obj.recoge_en_sucursal else obj.enviado)

    def get_urls(self):
        propias = [
            path("indicadores/", self.admin_site.admin_view(self.ver_indicadores), name="pagos_indicadores"),
        ]
        return propias + super().get_urls()

    def ver_indicadores(self, request):
        try:
            dias = int(request.GET.get("dias", 30))
        except ValueError:
            dias = 30
        dias = dias if dias in (7, 30, 90, 365) else 30
        return render(
            request,
            "admin/pagos/indicadores.html",
            {**self.admin_site.each_context(request), "title": "Indicadores de la tienda",
             "k": indicadores.calcular(dias), "opciones_dias": [7, 30, 90, 365]},
        )

    @admin.action(description="Avisar que está listo para recoger en sucursal")
    def avisar_listo_recoger(self, request, queryset):
        listos = 0
        for pedido in queryset:
            if pedido.estado != pedido.Estado.PAGADO or not pedido.recoge_en_sucursal or not pedido.sucursal:
                self.message_user(request, f"{pedido}: debe estar pagado y ser para recoger en sucursal.", messages.WARNING)
                continue
            if correos.avisar_listo_recoger(pedido):
                pedido.listo_recoger = timezone.now()
                pedido.save(update_fields=["listo_recoger", "actualizado"])
                listos += 1
            else:
                self.message_user(request, f"{pedido}: no se pudo mandar el correo.", messages.ERROR)
        if listos:
            self.message_user(request, f"Avisamos a {listos} cliente(s) que pueden pasar por su pedido.")

    @admin.action(description="Marcar como enviado y avisar al cliente (pon antes paquetería y guía)")
    def marcar_enviado(self, request, queryset):
        listos = 0
        for pedido in queryset:
            if pedido.recoge_en_sucursal:
                self.message_user(request, f"{pedido}: es para recoger en sucursal; usa «Avisar que está listo».", messages.WARNING)
                continue
            if pedido.estado != pedido.Estado.PAGADO or not (pedido.guia and pedido.paqueteria):
                self.message_user(
                    request,
                    f"{pedido}: debe estar pagado y tener paquetería y número de guía.",
                    messages.WARNING,
                )
                continue
            if correos.avisar_envio(pedido):
                pedido.enviado = timezone.now()
                pedido.save(update_fields=["enviado", "actualizado"])
                listos += 1
            else:
                self.message_user(request, f"{pedido}: no se pudo mandar el correo.", messages.ERROR)
        if listos:
            self.message_user(request, f"Avisamos a {listos} cliente(s) que su pedido va en camino.")

    @admin.action(description="Reenviar correo de confirmación de compra")
    def reenviar_confirmacion(self, request, queryset):
        enviados = 0
        for pedido in queryset.filter(estado="pagado"):
            type(pedido).objects.filter(pk=pedido.pk).update(correo_confirmacion=None)
            enviados += correos.confirmar_compra(pedido)
        self.message_user(request, f"Correos de confirmación enviados: {enviados}.")


# En la página de inicio del admin se ven los indicadores de los últimos 30 días.
admin.site.index_template = "admin/citadino_index.html"
_index_original = admin.site.index


def _index_con_indicadores(request, extra_context=None):
    extra_context = {**(extra_context or {}), "k": indicadores.calcular(30)}
    return _index_original(request, extra_context)


admin.site.index = _index_con_indicadores
