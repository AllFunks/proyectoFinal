from decimal import Decimal, InvalidOperation

from django import template

register = template.Library()


@register.filter
def pesos(valor):
    """1250 -> "1,250.00" (sin el signo $)."""
    try:
        return f"{Decimal(valor):,.2f}"
    except (InvalidOperation, TypeError, ValueError):
        return valor
