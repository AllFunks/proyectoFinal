from decimal import Decimal, InvalidOperation

from django import template

register = template.Library()


@register.filter
def pesos(valor, decimales=2):
    """1250 -> "1,250.00" (sin el signo $). Con |pesos:0 -> "1,250"."""
    try:
        return f"{Decimal(valor):,.{int(decimales)}f}"
    except (InvalidOperation, TypeError, ValueError):
        return valor
