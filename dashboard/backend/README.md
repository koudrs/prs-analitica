# Premium Rush Analytics - Backend API

API REST con FastAPI para análisis de comportamiento y retención de clientes.

## Requisitos

- Python 3.11+ (recomendado, 3.14 no soportado por pydantic)
- MySQL 8.0+ (conexión a BD existente con las vistas requeridas)

## Instalación

```bash
cd dashboard/backend

# Crear entorno virtual con Python 3.11
python3.11 -m venv venv
source venv/bin/activate  # Linux/Mac
# o: venv\Scripts\activate  # Windows

# Instalar dependencias
pip install -r requirements.txt
```

## Configuración de Base de Datos

### 1. Crear archivo `.env`

```bash
cp .env.example .env
```

### 2. Editar `.env` con las credenciales

```env
DB_HOST=192.168.1.100      # IP o hostname del servidor MySQL
DB_NAME=logistics          # Nombre de la base de datos
DB_USER=analytics_user     # Usuario con permisos SELECT
DB_PASS=tu_password_seguro # Contraseña del usuario
```

### 3. Permisos requeridos en MySQL

El usuario necesita permisos SELECT sobre:
- `vista_clientes`
- `vista_ultimas_facturas_clientes`

```sql
GRANT SELECT ON logistics.vista_clientes TO 'analytics_user'@'%';
GRANT SELECT ON logistics.vista_ultimas_facturas_clientes TO 'analytics_user'@'%';
FLUSH PRIVILEGES;
```

### 4. Pool de conexiones

El API usa un pool de 20 conexiones MySQL. Si tienes limite de conexiones en tu servidor, ajusta `pool_size` en `main.py`:

```python
DB_CONFIG = {
    ...
    "pool_size": 20,  # Ajustar segun capacidad del servidor
}
```

## Ejecución

```bash
# Desarrollo (con hot-reload)
uvicorn main:app --reload --port 8000

# Producción
uvicorn main:app --host 0.0.0.0 --port 8000 --workers 4
```

## Endpoints

| Método | Endpoint | Descripción |
|--------|----------|-------------|
| GET | `/` | Health check |
| GET | `/api/stats` | Estadísticas generales (3 meses) |
| GET | `/api/comparativa` | Comparativa de periodos (actual vs anterior) |
| GET | `/api/tendencia` | Tendencia mensual (clientes y facturas por mes) |
| GET | `/api/clientes` | Lista de clientes activos |
| GET | `/api/cliente/{casillero}` | Detalle de cliente con historial |
| GET | `/api/recuperacion` | Clientes para recuperar (segmentados) |
| GET | `/api/sucursales` | Estadísticas por sucursal |
| GET | `/api/migraciones` | Clientes que migraron de sucursal |
| GET | `/api/clear-cache` | Limpiar caché manualmente |

### Parámetros comunes

- `sucursal`: Filtrar por sucursal (ej: "MILLA 8")
- `buscar`: Búsqueda por casillero, nombre o teléfono
- `limite`: Registros por página (default: 50, max: 500)
- `offset`: Desplazamiento para paginación
- `meses`: Periodo en meses (para comparativa y tendencia)

### Ejemplos

```bash
# Estadísticas generales (ultimos 3 meses)
curl http://localhost:8000/api/stats

# Comparativa: ultimos 3 meses vs 3 meses anteriores
curl "http://localhost:8000/api/comparativa?meses=3"

# Tendencia mensual (ultimos 6 meses)
curl "http://localhost:8000/api/tendencia?meses=6"

# Clientes activos de Milla 8
curl "http://localhost:8000/api/clientes?sucursal=MILLA%208&limite=25"

# Buscar cliente
curl "http://localhost:8000/api/clientes?buscar=PRMO1234"

# Clientes para recuperar (6-12 meses sin actividad)
curl "http://localhost:8000/api/recuperacion?periodo=6-12"

# Detalle de cliente específico
curl http://localhost:8000/api/cliente/PRMO1234

# Limpiar cache (forzar datos frescos)
curl http://localhost:8000/api/clear-cache
```

## Vistas MySQL requeridas

El API depende de estas vistas en la base de datos:

### `vista_clientes`
Campos requeridos:
- `client_id`, `casillero`, `primer_nombre`, `segundo_nombre`
- `email`, `telefonos`, `pid`, `sucursal`, `estado`, `ultima_factura`

### `vista_ultimas_facturas_clientes`
Campos requeridos:
- `client_id`, `factura_id`, `fecha_factura`, `concepto`
- `descripcion`, `cantidad`, `peso`, `total`

## Caché

- Las respuestas de `/api/stats` y `/api/sucursales` se cachean por 5 minutos
- Usar `/api/clear-cache` para forzar actualización

## Estructura del proyecto

```
backend/
├── main.py           # Aplicación FastAPI
├── requirements.txt  # Dependencias Python
├── .env.example      # Plantilla de configuración
├── .env              # Configuración local (no commitear)
└── README.md         # Esta documentación
```
