from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils.text import slugify


class Categoria(models.Model):
    nombre = models.CharField(max_length=80, unique=True)
    slug = models.SlugField(max_length=90, unique=True, blank=True)

    class Meta:
        ordering = ["nombre"]
        verbose_name = "categoría"

    def __str__(self):
        return self.nombre

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.nombre)
        super().save(*args, **kwargs)


class Producto(models.Model):
    """Un artículo de la tienda.

    ``stock`` son las piezas que se pueden vender AHORA. Las piezas que
    alguien ya apartó en un pedido (mientras paga) ya no cuentan aquí:
    se restan al crear el pedido y regresan si el pago no se completa.

    No cambies ``stock`` a mano desde el código: usa las funciones de
    ``tienda/inventario.py``, que dejan registro en MovimientoInventario y
    nunca dejan que dos clientes compren la misma última pieza.
    """

    sku = models.CharField(
        "SKU / clave",
        max_length=40,
        unique=True,
        help_text="La clave con la que identificas el producto en tu inventario (Excel).",
    )
    nombre = models.CharField(max_length=150)
    slug = models.SlugField(max_length=170, unique=True, blank=True)
    categoria = models.ForeignKey(
        Categoria, null=True, blank=True, on_delete=models.SET_NULL, related_name="productos"
    )
    descripcion = models.TextField("descripción", blank=True)
    precio = models.DecimalField(max_digits=10, decimal_places=2)
    stock = models.PositiveIntegerField(
        "existencias",
        default=0,
        help_text="Piezas disponibles para vender. Si lo cambias aquí se guarda como ajuste en el historial.",
    )
    imagen = models.ImageField(upload_to="productos/", blank=True)
    activo = models.BooleanField(
        default=True, help_text="Desmárcalo para ocultar el producto sin borrarlo."
    )
    creado = models.DateTimeField(auto_now_add=True)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["nombre"]
        constraints = [
            # Última defensa: la base de datos nunca acepta existencias negativas.
            models.CheckConstraint(
                condition=models.Q(stock__gte=0), name="producto_stock_no_negativo"
            ),
        ]

    def __str__(self):
        return f"{self.nombre} ({self.sku})"

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.nombre) or slugify(self.sku)
            slug, n = base, 2
            while Producto.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug, n = f"{base}-{n}", n + 1
            self.slug = slug
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("tienda:detalle", kwargs={"slug": self.slug})

    @property
    def agotado(self):
        return self.stock <= 0

    @property
    def pocas_piezas(self):
        return 0 < self.stock <= settings.TIENDA_AVISO_POCAS_PIEZAS


class MovimientoInventario(models.Model):
    """Historial de cada entrada y salida de piezas (como un kardex)."""

    class Tipo(models.TextChoices):
        ENTRADA = "entrada", "Entrada (llegó mercancía)"
        AJUSTE = "ajuste", "Ajuste manual"
        IMPORTACION = "importacion", "Importación desde Excel/CSV"
        RESERVA = "reserva", "Apartado por un pedido"
        LIBERACION = "liberacion", "Regresó al inventario (pedido no pagado)"

    producto = models.ForeignKey(Producto, on_delete=models.CASCADE, related_name="movimientos")
    tipo = models.CharField(max_length=20, choices=Tipo.choices)
    cantidad = models.IntegerField(help_text="Positivo entra, negativo sale.")
    stock_resultante = models.PositiveIntegerField()
    nota = models.CharField(max_length=200, blank=True)
    pedido = models.CharField("pedido", max_length=40, blank=True)
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL
    )
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-creado", "-id"]
        verbose_name = "movimiento de inventario"
        verbose_name_plural = "movimientos de inventario"

    def __str__(self):
        signo = "+" if self.cantidad > 0 else ""
        return f"{self.producto.sku} {signo}{self.cantidad} ({self.get_tipo_display()})"
