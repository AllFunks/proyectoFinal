from django import forms

from tienda.envio import ESTADOS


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

    field_order = ["email", "nombre", "telefono", "calle", "interior", "cp", "colonia", "ciudad", "estado_envio", "referencias"]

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
