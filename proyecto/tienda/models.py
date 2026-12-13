from django.conf import settings
from django.db import models
from django.db.models import Sum
from django.urls import reverse
from django.utils.text import slugify


# Tallas de cinturón que se ofrecen (pedido de Alfonso, 11 dic 2026).
TALLAS_CINTURON = ["32", "34", "36", "38", "40", "42", "44"]
SEPARADOR_TALLA = " · "  # variante «Negro · 34» = color + talla


def largo_cinturon_cm(talla):
    """Largo total del cinturón según Citadino: 32 = 105 cm y +5 cm por talla (34 = 110…)."""
    return 105 + (int(talla) - 32) // 2 * 5


def es_talla(texto):
    return texto.strip().isdigit() or texto.strip().upper() in {"XS", "S", "M", "L", "XL", "XXL", "CH", "G", "EG", "UNITALLA"}


def partir_variante(nombre):
    """«Negro · 34» -> ("Negro", "34"); «34» -> ("", "34"); «Negro» -> ("Negro", "")."""
    if SEPARADOR_TALLA in nombre:
        color, talla = nombre.rsplit(SEPARADOR_TALLA, 1)
        return color.strip(), talla.strip()
    if es_talla(nombre):
        return "", nombre.strip()
    return nombre.strip(), ""


class CategoriaQuerySet(models.QuerySet):
    def en_tienda(self):
        """Visibles y con al menos un producto activo (las vacías no salen en el menú)."""
        return self.filter(visible=True, productos__activo=True).distinct()


class Categoria(models.Model):
    nombre = models.CharField(max_length=80, unique=True)
    slug = models.SlugField(max_length=90, unique=True, blank=True)
    visible = models.BooleanField(
        default=True,
        help_text="Desmárcala para ocultar la categoría y sus productos de la tienda (por ejemplo, las que aún no lanzas).",
    )
    orden = models.PositiveSmallIntegerField(default=0, help_text="Orden en el menú (menor = primero).")
    objects = CategoriaQuerySet.as_manager()
    imagen = models.ImageField(
        upload_to="categorias/", blank=True,
        help_text="Foto para el bloque «Compra por categoría» del inicio (vertical, 4:5).",
    )

    class Meta:
        ordering = ["orden", "nombre"]
        verbose_name = "categoría"

    def __str__(self):
        return self.nombre

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.nombre)
        super().save(*args, **kwargs)


class ProductoQuerySet(models.QuerySet):
    def publicados(self):
        """Activos y de una categoría visible (o sin categoría)."""
        return self.filter(activo=True).filter(
            models.Q(categoria__isnull=True) | models.Q(categoria__visible=True)
        )

    def con_stock(self):
        """Agrega ``stock_total`` (suma de todos sus colores/tallas) en una sola consulta."""
        return self.annotate(stock_total=Sum("variantes__stock"))


class Producto(models.Model):
    """Un modelo de la tienda (p. ej. «BI-103 AL»).

    Las piezas NO se guardan aquí sino en sus variantes (cada color o
    talla), porque así las cuentas en tu inventario físico.
    """

    clave = models.CharField(
        "clave / modelo",
        max_length=40,
        unique=True,
        help_text="La clave del modelo como la usas en tu inventario (ej. BI-103 AL).",
    )
    nombre = models.CharField(max_length=150)
    slug = models.SlugField(max_length=170, unique=True, blank=True)
    categoria = models.ForeignKey(
        Categoria, null=True, blank=True, on_delete=models.SET_NULL, related_name="productos"
    )
    descripcion = models.TextField("descripción", blank=True)
    material = models.CharField(
        max_length=120, blank=True, help_text="Ej. Piel de res engrasada, costura reforzada."
    )
    medidas = models.CharField(max_length=80, blank=True, help_text="Ej. 11 × 9 × 1.5 cm.")
    capacidad = models.CharField(
        "capacidad o tallas", max_length=120, blank=True, help_text="Ej. 6 tarjetas y 2 billeteros; tallas 30 a 40."
    )
    cuidados = models.TextField(
        blank=True, help_text="Si lo dejas vacío se muestra el texto general de cuidados de la piel."
    )
    precio = models.DecimalField("precio de venta", max_digits=10, decimal_places=2)
    imagen = models.ImageField(upload_to="productos/", blank=True)
    imagen_2 = models.ImageField(
        "segunda foto",
        upload_to="productos/",
        blank=True,
        help_text="Se muestra al pasar el cursor sobre el producto: otro ángulo, el interior o la textura de la piel.",
    )
    class TamanoEnvio(models.TextChoices):
        ACCESORIO = "accesorio", "Accesorio (cartera, cinturón, tarjetero…)"
        BOLSO = "bolso", "Bolso o mochila"

    tamano_envio = models.CharField(
        "tamaño para envío",
        max_length=12,
        choices=TamanoEnvio.choices,
        default=TamanoEnvio.ACCESORIO,
        help_text="Los accesorios caben juntos en una caja; cada bolso o mochila adicional suma al envío.",
    )
    activo = models.BooleanField(
        default=True, help_text="Desmárcalo para ocultar el producto sin borrarlo."
    )
    creado = models.DateTimeField(auto_now_add=True)
    actualizado = models.DateTimeField(auto_now=True)

    objects = ProductoQuerySet.as_manager()

    class Meta:
        ordering = ["nombre"]

    def __str__(self):
        return self.nombre if self.nombre == self.clave else f"{self.nombre} ({self.clave})"

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.nombre) or slugify(self.clave)
            slug, n = base, 2
            while Producto.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug, n = f"{base}-{n}", n + 1
            self.slug = slug
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("tienda:detalle", kwargs={"slug": self.slug})

    @property
    def stock(self):
        if hasattr(self, "stock_total"):
            return self.stock_total or 0
        return self.variantes.aggregate(t=Sum("stock"))["t"] or 0

    @property
    def agotado(self):
        return self.stock <= 0

    @property
    def pocas_piezas(self):
        return 0 < self.stock <= settings.TIENDA_AVISO_POCAS_PIEZAS

    @property
    def resumen_opciones(self):
        """«3 colores», «7 tallas» o «2 colores · 7 tallas» para las tarjetas."""
        colores, tallas = set(), set()
        for v in self.variantes.all():
            color, talla = partir_variante(v.nombre)
            if color and color != "Único":
                colores.add(color)
            if talla:
                tallas.add(talla)
        partes = []
        if len(colores) > 1:
            partes.append(f"{len(colores)} colores")
        if len(tallas) > 1:
            partes.append(f"{len(tallas)} tallas")
        return " · ".join(partes)


class Variante(models.Model):
    """Un color o talla de un producto, con sus propias piezas.

    ``stock`` son las piezas que se pueden vender AHORA. Las que alguien
    apartó en un pedido (mientras paga) ya no cuentan aquí.

    No cambies ``stock`` a mano desde el código: usa ``tienda/inventario.py``,
    que deja registro en MovimientoInventario y nunca deja que dos clientes
    compren la misma última pieza.
    """

    producto = models.ForeignKey(Producto, on_delete=models.CASCADE, related_name="variantes")
    nombre = models.CharField(
        "color / talla", max_length=40, default="Único",
        help_text="Ej. Negro, Café, M. Usa «Único» si el modelo no tiene opciones.",
    )
    sku = models.CharField(
        "SKU", max_length=60, unique=True, blank=True,
        help_text="Se llena solo (clave + color) si lo dejas vacío.",
    )
    stock = models.PositiveIntegerField("existencias", default=0)
    orden = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["producto__nombre", "orden", "nombre"]
        verbose_name = "color / talla"
        verbose_name_plural = "colores / tallas"
        constraints = [
            models.UniqueConstraint(fields=["producto", "nombre"], name="variante_unica_por_producto"),
            # Última defensa: la base de datos nunca acepta existencias negativas.
            models.CheckConstraint(condition=models.Q(stock__gte=0), name="variante_stock_no_negativo"),
        ]

    def __str__(self):
        if self.nombre.lower() == "único":
            return self.producto.nombre
        return f"{self.producto.nombre} · {self.nombre}"

    def save(self, *args, **kwargs):
        self.nombre = self.nombre.strip().capitalize() or "Único"
        if not self.sku:
            self.sku = f"{self.producto.clave}-{self.nombre}".upper().replace(" ", "")[:60]
        super().save(*args, **kwargs)

    @property
    def agotado(self):
        return self.stock <= 0

    @property
    def pocas_piezas(self):
        return 0 < self.stock <= settings.TIENDA_AVISO_POCAS_PIEZAS

    @property
    def resumen_opciones(self):
        """«3 colores», «7 tallas» o «2 colores · 7 tallas» para las tarjetas."""
        colores, tallas = set(), set()
        for v in self.variantes.all():
            color, talla = partir_variante(v.nombre)
            if color and color != "Único":
                colores.add(color)
            if talla:
                tallas.add(talla)
        partes = []
        if len(colores) > 1:
            partes.append(f"{len(colores)} colores")
        if len(tallas) > 1:
            partes.append(f"{len(tallas)} tallas")
        return " · ".join(partes)


class MovimientoInventario(models.Model):
    """Historial de cada entrada y salida de piezas (como un kardex)."""

    class Tipo(models.TextChoices):
        ENTRADA = "entrada", "Entrada (llegó mercancía)"
        SALIDA = "salida", "Salida (merma, muestra, traspaso…)"
        CONTEO = "conteo", "Ajuste por inventario físico"
        AJUSTE = "ajuste", "Ajuste manual"
        IMPORTACION = "importacion", "Carga inicial"
        RESERVA = "reserva", "Venta en línea (apartado)"
        LIBERACION = "liberacion", "Regresó: pedido no pagado"

    variante = models.ForeignKey(Variante, on_delete=models.CASCADE, related_name="movimientos")
    tipo = models.CharField(max_length=20, choices=Tipo.choices)
    cantidad = models.IntegerField(help_text="Positivo entra, negativo sale.")
    stock_resultante = models.PositiveIntegerField()
    nota = models.CharField(max_length=200, blank=True)
    pedido = models.CharField("pedido", max_length=40, blank=True)
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL
    )
    creado = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-creado", "-id"]
        verbose_name = "movimiento de inventario"
        verbose_name_plural = "movimientos de inventario"

    def __str__(self):
        signo = "+" if self.cantidad > 0 else ""
        return f"{self.variante} {signo}{self.cantidad} ({self.get_tipo_display()})"


class CodigoPostal(models.Model):
    """Catálogo de códigos postales de México (SEPOMEX).

    Se llena con ``python manage.py importar_cp CPdescarga.txt``. Sirve para
    que en el formulario de envío la colonia, la ciudad y el estado se
    llenen solos al escribir el código postal.
    """

    cp = models.CharField("código postal", max_length=5, db_index=True)
    colonia = models.CharField(max_length=120)
    municipio = models.CharField("municipio / alcaldía", max_length=120)
    ciudad = models.CharField(max_length=120, blank=True)
    estado = models.CharField(max_length=60)

    class Meta:
        ordering = ["cp", "colonia"]
        verbose_name = "código postal"
        verbose_name_plural = "códigos postales"
        constraints = [
            models.UniqueConstraint(fields=["cp", "colonia", "municipio"], name="cp_colonia_unica"),
        ]

    def __str__(self):
        return f"{self.cp} · {self.colonia}, {self.municipio}"


class TarifaEnvio(models.Model):
    """Costo de envío por zona. Se edita en el admin sin tocar código.

    Cobro: ``base`` por pedido (incluye accesorios y 1 bolso) + ``extra_por_bolso``
    por cada bolso o mochila adicional. Gratis desde ``gratis_desde``.
    """

    zona = models.PositiveSmallIntegerField(unique=True)
    nombre = models.CharField(max_length=60)
    estados = models.TextField(
        help_text="Un estado por renglón, escrito como en el código postal (ej. Ciudad de México, México, Nuevo León)."
    )
    base = models.DecimalField("base por pedido", max_digits=8, decimal_places=2)
    extra_por_bolso = models.DecimalField("cada bolso o mochila extra", max_digits=8, decimal_places=2)
    gratis_desde = models.DecimalField(
        "envío gratis desde", max_digits=10, decimal_places=2, null=True, blank=True,
        help_text="Compra mínima (sin envío) para no cobrarlo. Vacío = nunca gratis.",
    )

    class Meta:
        ordering = ["zona"]
        verbose_name = "tarifa de envío"
        verbose_name_plural = "tarifas de envío"

    def __str__(self):
        return f"Zona {self.zona} · {self.nombre}"

    def lista_estados(self):
        return [e.strip() for e in self.estados.splitlines() if e.strip()]


class Sucursal(models.Model):
    """Puntos de venta físicos (se muestran en Contacto)."""

    nombre = models.CharField(max_length=80, help_text="Ej. Aguascalientes · Plaza San Marcos.")
    direccion = models.CharField("dirección", max_length=250)
    horario = models.CharField(max_length=120, blank=True)
    telefono = models.CharField("teléfono", max_length=30, blank=True)
    mapa = models.URLField("enlace a Google Maps", blank=True)
    servicios = models.TextField(
        blank=True, help_text="Uno por renglón. Ej. Ajuste de talla de cinturones.",
    )
    orden = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["orden", "nombre"]
        verbose_name_plural = "sucursales"

    @property
    def lista_servicios(self):
        return [s.strip() for s in self.servicios.splitlines() if s.strip()]

    def __str__(self):
        return self.nombre

    @property
    def mapa_url(self):
        if self.mapa:
            return self.mapa
        from urllib.parse import quote_plus

        return "https://www.google.com/maps/search/?api=1&query=" + quote_plus(self.direccion)


class VisitaDiaria(models.Model):
    """Conteo anónimo por día para los indicadores (sin cookies de terceros).

    ``visitas``: navegadores distintos que vieron la tienda ese día.
    ``cestas``: de ellos, cuántos agregaron algo a la cesta.
    """

    fecha = models.DateField(unique=True)
    visitas = models.PositiveIntegerField(default=0)
    cestas = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-fecha"]
        verbose_name = "visitas del día"
        verbose_name_plural = "visitas por día"

    def __str__(self):
        return f"{self.fecha}: {self.visitas} visitas"

    @classmethod
    def sumar(cls, campo):
        from django.db.models import F
        from django.utils import timezone

        hoy = timezone.localdate()
        if not cls.objects.filter(fecha=hoy).update(**{campo: F(campo) + 1}):
            try:
                cls.objects.create(fecha=hoy, **{campo: 1})
            except Exception:  # otro proceso la creó al mismo tiempo
                cls.objects.filter(fecha=hoy).update(**{campo: F(campo) + 1})


class FotoProducto(models.Model):
    """Fotos extra de un producto (además de la principal y la del cursor).

    Si se indica ``color``, al elegir ese color en la página del producto se
    muestra su foto.
    """

    producto = models.ForeignKey(Producto, on_delete=models.CASCADE, related_name="fotos")
    imagen = models.ImageField(upload_to="productos/")
    color = models.CharField(
        max_length=40, blank=True,
        help_text="Opcional. Escribe el color tal cual (ej. Negro) para mostrar esta foto al elegirlo.",
    )
    orden = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["orden", "pk"]
        verbose_name = "foto"
        verbose_name_plural = "más fotos"

    def __str__(self):
        return f"Foto de {self.producto}" + (f" ({self.color})" if self.color else "")
