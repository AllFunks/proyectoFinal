"""La cesta vive en la sesión del navegador: {id_producto: cantidad}.

La cesta NO aparta piezas (si no, alguien podría llenar su cesta y dejar la
tienda "agotada" sin comprar). Las piezas se apartan hasta que el cliente
confirma su pedido. Por eso, cada vez que se ve la cesta, se revisa contra
el stock real y se ajusta si alguien más compró antes.
"""

from decimal import Decimal

from tienda.models import Producto

CLAVE = "cesta"


class Linea:
    def __init__(self, producto, cantidad):
        self.producto = producto
        self.cantidad = cantidad

    @property
    def subtotal(self):
        return self.producto.precio * self.cantidad

    @property
    def en_maximo(self):
        return self.cantidad >= self.producto.stock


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

    def cantidad_de(self, producto):
        return self.datos.get(str(producto.pk), 0)

    def fijar(self, producto, cantidad):
        """Deja ``cantidad`` piezas (0 la quita). Nunca más de las que hay.

        Devuelve la cantidad que realmente quedó en la cesta.
        """
        cantidad = max(0, min(int(cantidad), producto.stock))
        if not producto.activo:
            cantidad = 0
        if cantidad:
            self.datos[str(producto.pk)] = cantidad
        else:
            self.datos.pop(str(producto.pk), None)
        self._guardar()
        return cantidad

    def agregar(self, producto, cantidad=1):
        return self.fijar(producto, self.cantidad_de(producto) + int(cantidad))

    def quitar(self, producto):
        return self.fijar(producto, 0)

    def vaciar(self):
        self.datos = {}
        self._guardar()

    def revisar(self):
        """Compara con el stock actual. Devuelve (lineas, avisos)."""
        ids = [int(i) for i in self.datos if str(i).isdigit()]
        productos = Producto.objects.in_bulk(ids)
        lineas, avisos = [], []
        for clave, cantidad in list(self.datos.items()):
            producto = productos.get(int(clave)) if str(clave).isdigit() else None
            if producto is None or not producto.activo:
                self.datos.pop(clave, None)
                avisos.append("Quitamos de tu cesta un producto que ya no está disponible.")
                continue
            if producto.stock <= 0:
                self.datos.pop(clave, None)
                avisos.append(f"«{producto.nombre}» se agotó y lo quitamos de tu cesta.")
                continue
            if cantidad > producto.stock:
                cantidad = producto.stock
                self.datos[clave] = cantidad
                avisos.append(
                    f"De «{producto.nombre}» solo quedan {producto.stock}; ajustamos tu cesta."
                )
            lineas.append(Linea(producto, cantidad))
        if avisos:
            self._guardar()
        lineas.sort(key=lambda l: l.producto.nombre)
        return lineas, avisos

    @staticmethod
    def total(lineas):
        return sum((l.subtotal for l in lineas), Decimal("0"))
