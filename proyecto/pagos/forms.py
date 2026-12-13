from django import forms

from tienda.envio import ESTADOS
from tienda.models import Sucursal

from .models import Pedido


class DatosClienteForm(forms.Form):
    nombre = forms.CharField(
        label="Nombre completo",
        max_length=120,
        widget=forms.TextInput(attrs={"class": "form-control", "autocomplete": "name"}),
    )
    email = forms.EmailField(
        label="Correo electrónico",
        widget=forms.EmailInput(attrs={"class": "form-control", "autocomplete": "email"}),
    )


def _campo(label, autocomplete, max_length, requerido=True, **attrs):
    attrs = {"class": "form-control", "autocomplete": autocomplete, **attrs}
    return forms.CharField(
        label=label, max_length=max_length, required=requerido, widget=forms.TextInput(attrs=attrs)
    )


class DatosEnvioForm(DatosClienteForm):
    """Datos del cliente + dirección de envío (pantalla «Datos de envío» de la cesta).

    Los ``autocomplete`` le dicen al navegador qué es cada campo, para que
    ofrezca llenar todo con los datos que el cliente tiene guardados.
    """

    field_order = [
        "email", "nombre", "telefono", "entrega", "sucursal",
        "calle", "interior", "cp", "colonia", "ciudad", "estado_envio", "referencias",
    ]
    CAMPOS_DOMICILIO = ["calle", "cp", "colonia", "ciudad", "estado_envio"]

    entrega = forms.ChoiceField(
        label="¿Cómo lo quieres recibir?",
        choices=Pedido.Entrega.choices,
        initial=Pedido.Entrega.DOMICILIO,
        required=False,
        widget=forms.RadioSelect,
    )
    sucursal = forms.ModelChoiceField(
        label="Sucursal",
        queryset=Sucursal.objects.all(),
        required=False,
        empty_label="Elige la sucursal",
        widget=forms.Select(attrs={"class": "form-select"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.is_bound and not self.data.get("entrega"):
            self.data = self.data.copy()
            self.data["entrega"] = Pedido.Entrega.DOMICILIO
        # Los datos de domicilio se exigen solo si es envío a domicilio (ver clean).
        for nombre in self.CAMPOS_DOMICILIO:
            self.fields[nombre].required = False
        if not Sucursal.objects.exists():
            self.fields["entrega"].choices = [c for c in Pedido.Entrega.choices if c[0] == Pedido.Entrega.DOMICILIO]

    def clean_entrega(self):
        return self.cleaned_data.get("entrega") or Pedido.Entrega.DOMICILIO

    def clean(self):
        datos = super().clean()
        if datos.get("entrega") == Pedido.Entrega.SUCURSAL:
            if not datos.get("sucursal"):
                self.add_error("sucursal", "Elige en qué sucursal lo recoges.")
            for nombre in ["calle", "interior", "cp", "colonia", "ciudad", "estado_envio", "referencias"]:
                datos[nombre] = ""
        else:
            datos["sucursal"] = None
            for nombre in self.CAMPOS_DOMICILIO:
                if not datos.get(nombre) and nombre not in self.errors:
                    self.add_error(nombre, "Este campo es obligatorio.")
        return datos

    telefono = forms.CharField(
        label="Teléfono",
        max_length=20,
        widget=forms.TextInput(attrs={"class": "form-control", "autocomplete": "tel", "type": "tel", "inputmode": "tel"}),
    )
    calle = _campo("Calle y número", "address-line1", 200)
    interior = _campo("Interior / depto. (opcional)", "address-line2", 60, requerido=False)
    cp = forms.RegexField(
        label="Código postal",
        regex=r"^\d{5}$",
        error_messages={"invalid": "Escribe los 5 números de tu código postal."},
        widget=forms.TextInput(
            attrs={"class": "form-control", "autocomplete": "postal-code", "inputmode": "numeric", "maxlength": "5", "data-cp": "1"}
        ),
    )
    colonia = _campo("Colonia", "address-level3", 120, list="colonias-cp")
    ciudad = _campo("Ciudad o municipio", "address-level2", 120)
    estado_envio = forms.ChoiceField(
        label="Estado",
        choices=[("", "Elige tu estado")] + [(e, e) for e in ESTADOS],
        widget=forms.Select(attrs={"class": "form-select", "autocomplete": "address-level1"}),
    )
    referencias = _campo("Referencias para el repartidor (opcional)", "off", 200, requerido=False)
