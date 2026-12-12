# Correos y datos de la tienda (`proyecto/.env`)

La tienda manda dos correos al cliente:

1. **Confirmación de compra**: sale sola cuando Mercado Pago aprueba el pago (una sola vez por pedido).
2. **Tu pedido va en camino**: en el admin, abre *Pedidos*, captura **paquetería** y **guía**, selecciona el pedido y elige la acción **"Marcar como enviado y avisar al cliente"**.

Si un cliente no recibió la confirmación, usa la acción **"Reenviar correo de confirmación"**.

Sin `EMAIL_HOST` los correos no salen: se imprimen en la terminal de `runserver` (útil para probar).

## Enviar con Gmail

1. En la cuenta de Google de la tienda activa la **verificación en 2 pasos**.
2. Entra a <https://myaccount.google.com/apppasswords>, crea una contraseña de aplicación llamada "Citadino" y copia las 16 letras.
3. Agrega a `proyecto/.env`:

```
EMAIL_HOST=smtp.gmail.com
EMAIL_PUERTO=587
EMAIL_USUARIO=tucorreo@gmail.com
EMAIL_CLAVE=las16letrassinespacios
EMAIL_REMITENTE=Citadino <tucorreo@gmail.com>
# Copia de cada venta para ti (opcional)
TIENDA_EMAIL_AVISOS=tucorreo@gmail.com
```

Gmail permite unos 500 correos al día; para más volumen usa un servicio como Brevo o Amazon SES (mismas variables).

## Datos que aparecen en la tienda

```
# WhatsApp: 10 dígitos, sin espacios. Activa el botón flotante.
TIENDA_WHATSAPP=5512345678
TIENDA_EMAIL_CONTACTO=citadino.cholula@hotmail.com
# Aviso de privacidad y términos (mientras estén vacíos se ven en amarillo)
TIENDA_RESPONSABLE=Nombre completo o razón social
TIENDA_DOMICILIO=Calle, número, colonia, CP, ciudad, estado
# Ya viene por defecto:
# TIENDA_INSTAGRAM=https://www.instagram.com/citadino_mexico/
```

## Al publicar (PythonAnywhere u otro hosting)

```
DJANGO_DEBUG=False
DJANGO_SECRET_KEY=una-clave-larga-y-aleatoria
SITE_URL=https://tu-dominio
```

Genera la clave con:
`python -c "from django.core.management.utils import get_random_secret_key as g; print(g())"`

Reinicia el servidor después de cambiar `.env`.
