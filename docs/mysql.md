# Usar MySQL con la tienda

La tienda funciona con SQLite (un archivo, sin instalar nada) o con MySQL.
Se elige con variables de entorno; el código es el mismo.

## En tu Mac con MySQL Workbench

### 1. Revisa que el servidor de MySQL esté encendido
Abre MySQL Workbench y da clic en **Local instance 3306**. Si te pide la
contraseña de `root` y entra, el servidor está funcionando.
Si no conecta, falta el servidor (Workbench solo es el programa para verlo):
instala **MySQL Community Server** desde dev.mysql.com/downloads/mysql/ y
enciéndelo en Preferencias del Sistema › MySQL.

### 2. Crea la base de datos y un usuario para la tienda
En Workbench abre una pestaña de consulta (ícono SQL+), pega esto, cambia
`TuClaveSegura` por una contraseña tuya y da clic en el rayo ⚡:

```sql
CREATE DATABASE citadino CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE USER 'citadino'@'localhost' IDENTIFIED BY 'TuClaveSegura';
CREATE USER 'citadino'@'127.0.0.1' IDENTIFIED BY 'TuClaveSegura';

GRANT ALL PRIVILEGES ON citadino.*      TO 'citadino'@'localhost', 'citadino'@'127.0.0.1';
-- Para que puedan correr las pruebas automáticas:
GRANT ALL PRIVILEGES ON test_citadino.* TO 'citadino'@'localhost', 'citadino'@'127.0.0.1';
```

### 3. Dile a la tienda que use MySQL
Dentro de la carpeta `proyecto/` (donde está `manage.py`) crea un archivo
llamado `.env` con esto (usa la misma contraseña del paso 2):

```
DB_MOTOR=mysql
DB_NOMBRE=citadino
DB_USUARIO=citadino
DB_CLAVE=TuClaveSegura
```

El archivo `.env` no se sube a GitHub (está en `.gitignore`), así tu
contraseña no queda publicada. Si borras el `.env`, la tienda regresa a SQLite.

### 4. Crea las tablas y carga el prototipo
En la Terminal, desde la carpeta del repositorio:

```bash
pip install -r requirements.txt
cd proyecto
python manage.py migrate
python manage.py createsuperuser
python manage.py importar_inventario ../docs/inventario-prototipo-CI.xlsx
python manage.py runserver
```

Abre http://127.0.0.1:8000/tienda/ para ver la tienda y
http://127.0.0.1:8000/admin/ para administrarla.

### 5. Ver tus datos en Workbench
En Workbench, en el panel **Schemas**, da clic en ↻ y abre `citadino`.
Las tablas importantes son:

| Tabla | Qué guarda |
|---|---|
| `tienda_producto` | Modelos (clave, nombre, precio) |
| `tienda_variante` | Colores/tallas y sus **existencias** |
| `tienda_movimientoinventario` | Historial de entradas, salidas, ventas y ajustes |
| `pagos_pedido`, `pagos_pedidoitem` | Pedidos y lo que se compró |

Usa Workbench para **consultar**. Para cambiar existencias usa el admin de la
tienda: así cada cambio queda en el historial con tu usuario y nunca se
vende una pieza dos veces. Si editas `stock` directo en Workbench, ese cambio
no queda registrado.

## En PythonAnywhere (cuando salgas a producción)
1. Pestaña **Databases** › crea la contraseña de MySQL y una base llamada `citadino`
   (PythonAnywhere la nombra `TUUSUARIO$citadino`).
2. En el archivo WSGI (pestaña **Web**) agrega, antes de cargar Django:
   ```python
   os.environ["DB_MOTOR"] = "mysql"
   os.environ["DB_NOMBRE"] = "TUUSUARIO$citadino"
   os.environ["DB_USUARIO"] = "TUUSUARIO"
   os.environ["DB_CLAVE"] = "la contraseña de MySQL"
   os.environ["DB_SERVIDOR"] = "TUUSUARIO.mysql.pythonanywhere-services.com"
   ```
3. En una consola Bash: `pip install --user -r requirements.txt`, luego `python manage.py migrate`.
