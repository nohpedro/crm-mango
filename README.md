# CRM IDESEM

Sistema CRM desarrollado para la gestión comercial de IDESEM.

## Estructura del proyecto

```text
crm-idesem/
├── backend/
├── frontend/
├── .gitignore
└── README.md
```

## Backend

El backend está desarrollado con:

- Python
- Django
- Django REST Framework
- PostgreSQL
- Docker
- JWT
- Swagger/OpenAPI

Para ejecutar el backend:

```bash
cd backend
docker compose up -d --build
```

Swagger:

```text
http://localhost:8000/api/docs/
```

Django Admin:

```text
http://localhost:8000/admin/
```

### Datos semilla

En producción, el iniciador de Windows ejecuta `seed_system_data` después de
las migraciones. También se puede ejecutar manualmente para inicializar los
roles, niveles de precio, almacén principal y plantilla de cotización faltantes:

```bash
cd backend
python manage.py seed_system_data
```

Las configuraciones existentes se respetan, incluidas las personalizaciones de
roles y permisos. El comando emite avisos si detecta conflictos con identidades
de demostración y conserva las cuentas existentes.

En una instalación nueva, crea el primer administrador con tus propias
credenciales mediante el comando interactivo:

```bash
python manage.py createsuperuser
```

Para crear las cuatro cuentas de demostración (`cajero`, `jefe`,
`configuraciones` y `superadmin`) en una base de datos exclusiva de pruebas:

```bash
python manage.py seed_demo_users --password "<contraseña elegida para pruebas>"
```

Se requiere una contraseña explícita para las cuentas nuevas. Las cuentas
existentes se conservan aunque hayan cambiado de nombre de usuario, correo,
rol o contraseña. La opción automática `--reset-passwords` se retiró.
Usa `python manage.py changepassword <usuario>` para un cambio individual autorizado.

### Datos masivos para pruebas manuales

El comando de carga completa la base activa hasta alcanzar:

- 50 productos.
- 50 existencias y 50 movimientos de inventario.
- 50 cotizaciones emitidas, con entre 1 y 8 productos.
- 10 almacenes.

Las cotizaciones se distribuyen en los últimos 120 días y los productos de
carga incluyen precios especiales desde 3 unidades. Los registros nuevos se
identifican con el prefijo `CARGA-QA`.

```bash
cd backend
python manage.py seed_load_test_data
```

El comando es idempotente: puede ejecutarse nuevamente sin duplicar los datos.
Para probar un volumen mayor:

```bash
python manage.py seed_load_test_data --products 100 --quotations 100
```

## Frontend

El frontend se encuentra en la carpeta:

```text
frontend/
```

## Instalación local sin Docker

Para instalar el sistema en una computadora Windows y compartirlo mediante una
URL estable dentro de la red local, consulta
[`DESPLIEGUE_SIN_DOCKER.md`](DESPLIEGUE_SIN_DOCKER.md).
