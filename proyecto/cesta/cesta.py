"""La cesta vive en la sesión del navegador: {id_variante: cantidad}.

Cada renglón es un color/talla concreto, porque así se cuentan las piezas.

La cesta NO aparta piezas (si no, alguien podría llenar su cesta y dejar la
tienda "agotada" sin comprar). Las piezas se apartan hasta que el cliente
confirma su pedido. Por eso, cada vez que se ve la cesta, se revisa contra
el stock real y se ajusta si alguien más compró antes.
"""

from decimal import Decimal

from tienda.models import Variante

CLAVE = "cesta"


class Linea:
    def __init__(self, variante, cantidad):
        self.variante = variante
        self.producto = variante.producto
        self.cantidad = cantidad

    @property
    def subtotal(self):
        return self.producto.precio * self.cantidad

    @property
    def en_maximo(self):
        return self.cantidad >= self.variante.stock


class Cesta:
    def __init__(self, request):
        self.session = request.session
        datos = self.session.get(CLAVE)
        self.datos = datos if isinstance(datos, dict) else {}

    def _guardar(self):
        self.session[CLAVE] = self.datos
        self.session.modified = True

    def __len__(self):
        return sum(self.datos.values())

    def cantidad_de(self, variante):
        return self.datos.get(str(variante.pk), 0)

    def fijar(self, variante, cantidad):
        """Deja ``cantidad`` piezas (0 la quita). Nunca más de las que hay.

        Devuelve la cantidad que realmente quedó en la cesta.
        """
        cantidad = max(0, min(int(cantidad), variante.stock))
        if not variante.producto.activo:
            cantidad = 0
        if cantidad:
            self.datos[str(variante.pk)] = cantidad
        else:
            self.datos.pop(str(variante.pk), None)
        self._guardar()
        return cantidad

    def agregar(self, variante, cantidad=1):
        return self.fijar(variante, self.cantidad_de(variante) + int(cantidad))

    def quitar(self, variante):
        return self.fijar(variante, 0)

    def vaciar(self):
        self.datos = {}
        self._guardar()

    def revisar(self):
        """Compara con el stock actual. Devuelve (lineas, avisos)."""
        ids = [int(i) for i in self.datos if str(i).isdigit()]
        variantes = Variante.objects.select_related("producto").in_bulk(ids)
        lineas, avisos = [], []
        for clave, cantidad in list(self.datos.items()):
            variante = variantes.get(int(clave)) if str(clave).isdigit() else None
            if variante is None or not variante.producto.activo:
                self.datos.pop(clave, None)
                avisos.append("Quitamos de tu cesta un producto que ya no está disponible.")
                continue
            if variante.stock <= 0:
                self.datos.pop(clave, None)
                avisos.append(f"«{variante}» se agotó y lo quitamos de tu cesta.")
                continue
            if cantidad > variante.stock:
                cantidad = variante.stock
                self.datos[clave] = cantidad
                avisos.append(f"De «{variante}» solo quedan {variante.stock}; ajustamos tu cesta.")
            lineas.append(Linea(variante, cantidad))
        if avisos:
            self._guardar()
        lineas.sort(key=lambda l: str(l.variante))
        return lineas, avisos

    @staticmethod
    def total(lineas):
        return sum((l.subtotal for l in lineas), Decimal("0"))
