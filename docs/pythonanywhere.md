# Publicar Citadino en PythonAnywhere (prototipo gratis)

Sitio: https://allfunks.pythonanywhere.com

En esta guía, `USUARIO` es tu usuario de PythonAnywhere tal como aparece arriba a
la derecha (por ejemplo `AllFunks`). Respeta mayúsculas y minúsculas.

Todo lo que dice **consola** se hace en PythonAnywhere › **Consoles** › **Bash**.

---

## 0. Antes de empezar (en tu Mac)

Ten a la mano la carpeta `~/Desktop/citadino-para-pythonanywhere/` con estos archivos:

- `catalogo.json`: categorías, productos, colores, existencias, sucursales y tarifas.
- `media.zip`: las fotos de los productos.
- `CPdescarga.txt`: los códigos postales de Correos de México.

## 1. Traer el código nuevo

En la consola:

```bash
cd ~/proyectoFinal          # la carpeta donde clonaste el repositorio
git checkout main
git pull
```

Si la carpeta tiene otro nombre, usa `ls ~` para verla.

## 2. Rehacer el entorno virtual con Python 3.12

El entorno anterior usaba Python 3.9, y Django 5.2 necesita 3.10 o más nuevo.

```bash
rm -rf ~/.virtualenvs/citadino
mkvirtualenv citadino --python=/usr/bin/python3.12
pip install -r ~/proyectoFinal/requirements.txt
```

Si `python3.12` no existe, ve a **Account** › **System image** y elige la más
nueva (*innit*). Si no puedes cambiarla, usa `python3.10`.

## 3. Crear la base de datos MySQL

1. Pestaña **Databases** › **MySQL**.
2. Pon una contraseña de MySQL. Es distinta a la de tu cuenta; guárdala en tu gestor de contraseñas.
3. En **Create a database** escribe `citadino`. PythonAnywhere la nombra `USUARIO$citadino`.

## 4. Crear el archivo de configuración `.env`

Ve a **Files**, entra a `proyectoFinal/proyecto/` y crea un archivo nuevo llamado `.env`
con este contenido (cambia lo que está en MAYÚSCULAS):

```
DJANGO_DEBUG=False
DJANGO_SECRET_KEY=PEGA_AQUI_UNA_CLAVE_LARGA
SITE_URL=https://allfunks.pythonanywhere.com

DB_MOTOR=mysql
DB_NOMBRE=USUARIO$citadino
DB_USUARIO=USUARIO
DB_CLAVE=LA_CONTRASEÑA_DE_MYSQL
DB_SERVIDOR=USUARIO.mysql.pythonanywhere-services.com

MERCADOPAGO_ACCESS_TOKEN=EL_MISMO_TOKEN_DE_PRUEBA_DE_TU_MAC
MERCADOPAGO_MODO_PRUEBA=True

TIENDA_WHATSAPP=5582331515
TIENDA_EMAIL_CONTACTO=citadino.cholula@hotmail.com
TIENDA_DOMICILIO=EL_MISMO_DE_TU_MAC
```

- Para `DJANGO_SECRET_KEY` corre esto en la consola y copia el resultado:
  `python -c "import secrets; print(secrets.token_urlsafe(50))"`
- Copia el token de Mercado Pago y el domicilio de tu archivo `proyecto/.env` de la Mac.
  Ese archivo nunca se sube a GitHub.
- **Correos:** la cuenta gratis solo deja enviar con Gmail (`smtp.gmail.com`), no con
  Hotmail. Por ahora déjalo sin correo: la tienda funciona igual y solo no manda avisos.
  Si quieres correos, usa un Gmail de la marca con contraseña de aplicación (ver
  `docs/correos.md`).

## 5. Preparar la base y los archivos

En la consola:

```bash
workon citadino
cd ~/proyectoFinal/proyecto
python manage.py migrate
python manage.py collectstatic --noinput
python manage.py createsuperuser
```

## 6. Subir tu catálogo, fotos y códigos postales

1. En **Files**, entra a `proyectoFinal/proyecto/` y sube `catalogo.json`, `media.zip`
   y `CPdescarga.txt` con **Upload a file**.
2. En la consola:

```bash
cd ~/proyectoFinal/proyecto
unzip -o media.zip                 # crea media/productos/...
python manage.py loaddata catalogo.json
python manage.py importar_cp CPdescarga.txt
rm catalogo.json media.zip CPdescarga.txt
```

## 7. Configurar la app web

Pestaña **Web**:

1. Si no hay app, **Add a new web app** › *Manual configuration* › Python 3.12.
   Si ya hay una, cambia su versión de Python a la misma que usaste en el paso 2.
2. **Virtualenv**: `/home/USUARIO/.virtualenvs/citadino`
3. **Source code** y **Working directory**: `/home/USUARIO/proyectoFinal/proyecto`
4. Abre el **WSGI configuration file**, borra todo y deja solo esto:

   ```python
   import os, sys
   path = "/home/USUARIO/proyectoFinal/proyecto"
   if path not in sys.path:
       sys.path.insert(0, path)
   os.environ["DJANGO_SETTINGS_MODULE"] = "proyecto.settings"
   from django.core.wsgi import get_wsgi_application
   application = get_wsgi_application()
   ```

5. En **Static files** agrega dos renglones:

   | URL | Directory |
   |---|---|
   | `/static/` | `/home/USUARIO/proyectoFinal/proyecto/staticfiles` |
   | `/media/` | `/home/USUARIO/proyectoFinal/proyecto/media` |

6. Activa **Force HTTPS**.
7. Pulsa **Reload** (botón verde).

## 8. Avisos de Mercado Pago (webhook)

En tu aplicación de Mercado Pago › **Webhooks** › modo **Prueba**:

- URL: `https://allfunks.pythonanywhere.com/pagos/webhook/mercadopago/`
- Evento: **Order (Mercado Pago)**
- **Guardar** y luego **Simular**. Debe responder 200.

## 9. Probar

1. Abre https://allfunks.pythonanywhere.com. Deben verse tus 4 productos con fotos.
2. Entra a `/admin/` con el usuario del paso 5.
3. Haz una compra de prueba en Safari o Chrome (no en Brave) con la cuenta de
   **comprador de prueba** de Mercado Pago y la tarjeta de prueba.

Si algo falla, en **Web** › **Log files** abre el *error log*. Las últimas líneas
dicen qué pasó.

## Para actualizar después

Cada vez que haya cambios en GitHub:

```bash
workon citadino
cd ~/proyectoFinal && git pull
cd proyecto && python manage.py migrate && python manage.py collectstatic --noinput
```

Luego pulsa **Reload** en la pestaña **Web**.

> En la cuenta gratis la app se apaga si no la renuevas: en **Web** pulsa el botón
> *Run until …* al menos una vez al mes.
