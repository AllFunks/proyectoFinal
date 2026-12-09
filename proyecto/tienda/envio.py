"""Costo de envío por zona (ver TarifaEnvio en el admin).

El estado viene del código postal (catálogo SEPOMEX), por eso los nombres
de ESTADOS son los de SEPOMEX.
"""
import unicodedata
from decimal import Decimal

from .models import Producto, TarifaEnvio

ESTADOS = [
    "Aguascalientes", "Baja California", "Baja California Sur", "Campeche",
    "Chiapas", "Chihuahua", "Ciudad de México", "Coahuila de Zaragoza", "Colima",
    "Durango", "Guanajuato", "Guerrero", "Hidalgo", "Jalisco", "México",
    "Michoacán de Ocampo", "Morelos", "Nayarit", "Nuevo León", "Oaxaca", "Puebla",
    "Querétaro", "Quintana Roo", "San Luis Potosí", "Sinaloa", "Sonora", "Tabasco",
    "Tamaulipas", "Tlaxcala", "Veracruz de Ignacio de la Llave", "Yucatán", "Zacatecas",
]


def _normal(texto):
    texto = unicodedata.normalize("NFKD", texto or "")
    return " ".join("".join(c for c in texto if not unicodedata.combining(c)).lower().split())


def tarifa_para(estado, tarifas=None):
    """La tarifa de la zona del estado. Si el estado no está en ninguna zona,
    se usa la más cara (para no perder dinero). None si no hay tarifas."""
    tarifas = list(tarifas if tarifas is not None else TarifaEnvio.objects.all())
    if not tarifas:
        return None
    buscado = _normal(estado)
    if buscado:
        # Primero exacto; luego "Coahuila" ~ "Coahuila de Zaragoza".
        for t in tarifas:
            if buscado in {_normal(e) for e in t.lista_estados()}:
                return t
        for t in tarifas:
            for e in map(_normal, t.lista_estados()):
                if buscado.startswith(e + " ") or e.startswith(buscado + " "):
                    return t
    return max(tarifas, key=lambda t: t.base)


def bolsos_en(lineas):
    return sum(
        l.cantidad for l in lineas if l.producto.tamano_envio == Producto.TamanoEnvio.BOLSO
    )


def costo(tarifa, subtotal, bolsos):
    if tarifa is None:
        return Decimal("0")
    if tarifa.gratis_desde is not None and subtotal >= tarifa.gratis_desde:
        return Decimal("0")
    return tarifa.base + tarifa.extra_por_bolso * max(0, bolsos - 1)


def calcular(estado, lineas, subtotal):
    return costo(tarifa_para(estado), subtotal, bolsos_en(lineas))


def costos_por_estado(lineas, subtotal):
    """{estado: costo} para que la página muestre el envío al elegir el estado."""
    tarifas = list(TarifaEnvio.objects.all())
    bolsos = bolsos_en(lineas)
    return {e: str(costo(tarifa_para(e, tarifas), subtotal, bolsos)) for e in ESTADOS}


def gratis_desde():
    """El monto más bajo para envío gratis (para el aviso en la cesta)."""
    montos = TarifaEnvio.objects.exclude(gratis_desde=None).values_list("gratis_desde", flat=True)
    return min(montos, default=None)
