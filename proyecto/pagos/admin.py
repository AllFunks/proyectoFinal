from django.contrib import admin

from .models import Pedido, PedidoItem


class PedidoItemInline(admin.TabularInline):
    model = PedidoItem
    extra = 0


@admin.register(Pedido)
class PedidoAdmin(admin.ModelAdmin):
    list_display = ("referencia", "nombre", "email", "estado", "mp_metodo", "total", "creado")
    list_filter = ("estado", "mp_metodo", "creado")
    search_fields = ("nombre", "email", "referencia", "mp_order_id", "mp_payment_id")
    readonly_fields = (
        "referencia",
        "mp_order_id",
        "mp_payment_id",
        "mp_status",
        "mp_status_detail",
        "mp_metodo",
        "creado",
        "actualizado",
    )
    inlines = [PedidoItemInline]
