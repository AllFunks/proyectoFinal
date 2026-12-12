from django.contrib import admin, messages
from django.utils import timezone

from . import correos

from .models import Pedido, PedidoItem


class PedidoItemInline(admin.TabularInline):
    model = PedidoItem
    extra = 0


@admin.register(Pedido)
class PedidoAdmin(admin.ModelAdmin):
    list_display = ("referencia", "nombre", "email", "estado", "mp_metodo", "total", "enviado", "conflicto_stock", "creado")
    list_filter = ("estado", "conflicto_stock", "mp_metodo", "creado")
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
        "enviado",
        "creado",
        "actualizado",
    )
    inlines = [PedidoItemInline]
    actions = ["marcar_enviado", "reenviar_confirmacion"]

    @admin.action(description="Marcar como enviado y avisar al cliente (pon antes paquetería y guía)")
    def marcar_enviado(self, request, queryset):
        listos = 0
        for pedido in queryset:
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
