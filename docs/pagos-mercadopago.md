# Pagos con tarjeta (y más) con Mercado Pago · Guía paso a paso

Esta guía explica **qué pasarela elegimos, por qué**, y cómo dejar funcionando el
cobro en Citadino, primero **en modo prueba** (sin dinero real) y después en
producción.

---

## 1. ¿Por qué Mercado Pago Checkout Pro?

Comparamos las opciones más usadas en México (tarifas publicadas, dic 2026,
todas **+ IVA**):

| Pasarela | Tarjeta (crédito/débito) | Otros medios | Requisitos para abrir cuenta |
|---|---|---|---|
| **Mercado Pago Checkout Pro** | 3.49% + $4 (dinero al instante) · 3.19% a 14 días · 2.95% a 30 días | OXXO y otras tiendas (3.79%), SPEI (3.49%), meses sin intereses, saldo MP, Mercado Crédito, Apple/Google Pay | Cuenta de Mercado Pago (persona física sirve) |
| Stripe México | 3.6% + $3 | OXXO, SPEI, MSI (desde 5% extra a 3 meses) | RFC y datos fiscales del negocio |
| Openpay (BBVA) | 2.9% + $2.50 | Efectivo en 32 mil tiendas (Paynet), SPEI $8, MSI 7.7% a 3 meses | Persona física con actividad empresarial o moral **y cuenta de cheques BBVA de negocio** |
| Conekta | desde 3.4% + $3 | OXXO/efectivo, SPEI, MSI, Apple/Google Pay | Alta comercial con datos fiscales |
| Clip | (enfocado en terminal física y links) | Links de pago | Cuenta Clip |

**Recomendación: Mercado Pago Checkout Pro**, porque:

1. **Un solo botón trae todo**: tarjeta de crédito y débito, meses sin intereses,
   OXXO, SPEI, saldo de Mercado Pago y Mercado Crédito. No hay que programar cada
   medio por separado; se prenden o apagan desde la configuración.
2. **No tocamos datos de tarjeta**: el cliente paga en la página de Mercado Pago,
   así que la tienda no necesita certificación PCI. Es lo más seguro para empezar.
3. **Te puedes dar de alta sin empresa** (persona física), y la gente en México ya
   confía en Mercado Pago.
4. **Puedes crecer después**: si más adelante quieres que el formulario de tarjeta
   aparezca *dentro* de la página de Citadino, Mercado Pago tiene *Checkout
   Bricks / Checkout API* con las mismas llaves. Solo cambiaría
   `pagos/mercadopago_service.py`.

¿Cuándo elegir otra? Si ya tienes cuenta de negocio en BBVA y vendes mucho,
Openpay sale más barato por transacción. Si vas a vender al extranjero, Stripe.

> Las tarifas cambian; confírmalas en tu panel antes de lanzar.

---

## 2. Cómo funciona (en palabras simples)

```
Cliente → "Pagar con Mercado Pago"
        → nuestra tienda crea una "order" (el ticket con lo que se cobra)
        → el cliente paga en la página de Mercado Pago
        → Mercado Pago lo regresa a /pagos/pedido/<ref>/resultado/
        → además, Mercado Pago nos avisa por detrás (webhook) cuando el pago cambia
```

**Regla de oro:** nunca damos un pedido por pagado por lo que diga la URL.
Siempre volvemos a preguntarle a Mercado Pago por el pago, con nuestra llave.
Eso ya lo hace el código.

### Qué se agregó al proyecto

| Archivo | Para qué sirve |
|---|---|
| `proyecto/pagos/models.py` | Modelos `Pedido` y `PedidoItem` (qué se compró y su estado de pago) |
| `proyecto/pagos/mercadopago_service.py` | Única parte que habla con Mercado Pago |
| `proyecto/pagos/views.py` | Resumen, botón de pagar, página de resultado y webhook |
| `proyecto/pagos/templates/pagos/` | Las pantallas |
| `proyecto/pagos/tests.py` | Pruebas automáticas (simulan a Mercado Pago) |
| `proyecto/proyecto/settings.py` | Configuración `MERCADOPAGO_*` leída de variables de entorno |
| `requirements.txt` | Django y el SDK oficial `mercadopago` |

Cuando exista la **cesta**, solo tiene que crear un `Pedido` con sus
`PedidoItem` y mandar al cliente a `pagos:resumen`. La página `/pagos/prueba/`
existe solo para probar mientras tanto.

---

## 3. Paso a paso en modo prueba (tu computadora)

### Paso 1. Instalar dependencias
Desde la carpeta del repo, con tu entorno virtual activado:

```bash
pip install -r requirements.txt
```

### Paso 2. Crear tu aplicación en Mercado Pago
1. Entra a <https://www.mercadopago.com.mx/developers/panel/app> con tu cuenta.
2. **Crear aplicación** → solución **Checkout Pro** → en *Otros datos*, tipo de
   API **API de Orders** (la API de Preferences es la versión vieja, "legacy").
3. En la aplicación, abre **Cuentas de prueba** y crea dos:
   **Vendedor** y **Comprador** (país México). Guarda usuario y contraseña.

### Paso 3. Copiar las credenciales de prueba
En tu aplicación → **Credenciales de prueba**. Copia el **Access Token**
(empieza con `TEST-` o `APP_USR-`) y la **Public Key**.

Nunca las pegues en el código ni las subas a GitHub. Ponlas como variables
de entorno en la terminal antes de arrancar Django:

**Mac / Linux**
```bash
export MERCADOPAGO_ACCESS_TOKEN="pega-aqui-tu-access-token"
export MERCADOPAGO_PUBLIC_KEY="pega-aqui-tu-public-key"
```

**Windows (PowerShell)**
```powershell
$env:MERCADOPAGO_ACCESS_TOKEN="pega-aqui-tu-access-token"
$env:MERCADOPAGO_PUBLIC_KEY="pega-aqui-tu-public-key"
```

> Si al pagar Mercado Pago dice *"Una de las partes con la que intentas hacer el
> pago es de prueba"*, entra (en ventana de incógnito) con tu **vendedor de
> prueba**, crea ahí la aplicación y usa sus **credenciales de producción**.
> Como la cuenta es de prueba, no se mueve dinero real.

### Paso 4. Crear las tablas y arrancar
```bash
cd proyecto
python manage.py migrate
python manage.py runserver
```

### Paso 5. Hacer un pago de prueba
1. Abre una **ventana de incógnito** e inicia sesión en mercadopago.com.mx con
   tu **comprador de prueba**. (Si pide código por correo, búscalo en
   *Tus integraciones → tu aplicación → Cuentas de prueba*.)
2. En esa misma ventana entra a <http://127.0.0.1:8000/pagos/prueba/>, escribe
   nombre y correo → **Continuar** → **Pagar con Mercado Pago**.
3. Paga con una tarjeta de prueba (CVV 123, vencimiento 11/30):

   | Tarjeta | Número |
   |---|---|
   | Mastercard crédito | 5474 9254 3267 0366 |
   | Visa crédito | 4075 5957 1648 3764 |
   | Mastercard débito | 5579 0534 6148 2647 |
   | Visa débito | 4189 1412 2126 7633 |

   En **nombre del titular** escribe el resultado que quieres simular:
   `APRO` = aprobado, `CONT` = pendiente, `OTHE` = rechazado, `FUND` = fondos
   insuficientes.
4. Al terminar, pulsa **Volver al sitio**. Verás "¡Gracias por tu compra!" (o el
   mensaje que toque) y en `/admin/` → **Pedidos** el estado actualizado.

Pagos con OXXO o SPEI en prueba siempre se quedan **pendientes**: es lo normal.

> En tu computadora Mercado Pago **no puede** mandar el aviso automático (webhook)
> porque `127.0.0.1` no existe en internet. Por eso el estado se actualiza al
> regresar a la tienda. En el servidor sí llegan los avisos.

### Paso 6. Correr las pruebas automáticas
```bash
python manage.py test pagos
```

---

## 4. Subirlo al servidor (PythonAnywhere)

1. `git pull` en la consola de PythonAnywhere y
   `pip install -r requirements.txt` dentro de tu virtualenv.
2. `python manage.py migrate`
3. En la pestaña **Web** → archivo **WSGI**, antes de la línea
   `from django.core.wsgi import get_wsgi_application`, agrega:
   ```python
   import os
   os.environ["MERCADOPAGO_ACCESS_TOKEN"] = "tu-access-token"
   os.environ["MERCADOPAGO_PUBLIC_KEY"] = "tu-public-key"
   os.environ["SITE_URL"] = "https://allfunks.pythonanywhere.com"
   os.environ["MERCADOPAGO_MODO_PRUEBA"] = "True"
   ```
   (Ese archivo no está en GitHub, así que las llaves quedan privadas.)
4. **Reload**. Con `SITE_URL` en `https://`, Mercado Pago ya regresa solo al
   cliente a la tienda al aprobarse el pago.
5. **Activa los avisos automáticos (webhooks).** Con la API de Orders se
   configuran en el panel, no en el código: en tu aplicación de Mercado Pago →
   **Webhooks** → modo **Prueba** → URL
   `https://allfunks.pythonanywhere.com/pagos/webhook/mercadopago/` → evento
   **Order (Mercado Pago)** → **Guardar**. Pulsa *Simular* para ver que responde 200.
   Sin esto, un pago en OXXO que se haga días después no actualizaría el pedido.

> Las cuentas gratis de PythonAnywhere solo pueden salir a sitios de una lista.
> `api.mercadopago.com` está en esa lista (revisado en dic 2026), así que el plan
> gratis funciona. Si al pagar aparece "No pudimos conectar con Mercado Pago",
> revisa el log de errores.

---

## 5. Pasar a producción (cobrar de verdad)

1. En tu cuenta real de Mercado Pago, completa la verificación de identidad y
   agrega tu cuenta bancaria.
2. En tu aplicación → **Credenciales de producción** → actívalas (pide giro y
   sitio web).
3. Cambia en el WSGI el Access Token y Public Key por los de producción, y
   `MERCADOPAGO_MODO_PRUEBA = "False"` (esto también apaga `/pagos/prueba/`).
4. Pon `DEBUG = False`, `SECRET_KEY` en variable de entorno y usa tu dominio
   con https.
5. Haz una compra real pequeña y reembólsala desde Mercado Pago.

---

## 6. Ajustes rápidos (sin tocar código)

| Variable | Qué hace | Ejemplo |
|---|---|---|
| `MERCADOPAGO_MAX_MENSUALIDADES` | Máximo de meses que se ofrecen | `12` (default), `1` para quitar mensualidades |
| `MERCADOPAGO_EXCLUIR_TIPOS` | Medios a ocultar, separados por coma | `ticket` (quita efectivo/OXXO), `bank_transfer` (quita SPEI) |

Los **meses sin intereses** los absorbe la tienda (Mercado Pago cobra una
comisión extra por plazo). Se configuran en tu cuenta de Mercado Pago →
*Tu negocio → Costos → Meses sin intereses*.

---

## 7. Siguientes pasos

- Conectar la **cesta** para que cree el `Pedido` real (con stock y envío).
- Enviar correo de confirmación cuando el pedido pase a **Pagado**.
- Validar la firma `x-signature` del webhook con la *clave secreta* de la
  aplicación (capa extra; hoy ya re-consultamos cada pago a Mercado Pago).
- (Opcional) Pago dentro de la página con **Checkout Bricks**.
