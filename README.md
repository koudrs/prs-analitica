# Premium Rush Analytics

Dashboard de análisis de comportamiento y retención de clientes para Premium Rush (servicio de courier/POBOX en Panamá).

## Características

- **Vista Resumen**: Métricas clave de los últimos 3 meses
- **Recuperación**: Clientes segmentados por inactividad (3-6m, 6-12m, 12-16m)
- **Clientes Activos**: Lista con búsqueda y filtros
- **Sucursales**: Comparativa de rendimiento por ubicación
- **Clientes Leales**: Detección de migraciones entre sucursales

## Arquitectura

```
┌─────────────────┐     ┌─────────────────┐     ┌─────────────────┐
│                 │     │                 │     │                 │
│  React Frontend │────▶│  FastAPI Backend│────▶│  MySQL Database │
│    (Vite)       │     │   (Python)      │     │   (logistics)   │
│    :5173        │     │    :8000        │     │                 │
│                 │     │                 │     │                 │
└─────────────────┘     └─────────────────┘     └─────────────────┘
```

## Estructura del proyecto

```
analytics/
├── dashboard/
│   ├── backend/          # API FastAPI
│   │   ├── main.py       # Endpoints y lógica
│   │   ├── requirements.txt
│   │   ├── .env.example
│   │   └── README.md
│   │
│   └── frontend/         # React + Vite
│       ├── src/
│       │   ├── App.tsx   # Componente principal
│       │   └── components/
│       ├── package.json
│       └── README.md
│
└── README.md             # Este archivo
```

## Instalación rápida

### Backend

```bash
cd dashboard/backend
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Editar .env con credenciales de BD
uvicorn main:app --reload
```

### Frontend

```bash
cd dashboard/frontend
pnpm install
pnpm dev
```

## Requisitos de Base de Datos

El sistema requiere acceso a una base de datos MySQL con las siguientes vistas:

### `vista_clientes`
| Campo | Tipo | Descripción |
|-------|------|-------------|
| client_id | INT | ID único |
| casillero | VARCHAR | Código cliente (PRXX####) |
| primer_nombre | VARCHAR | Nombre |
| segundo_nombre | VARCHAR | Apellido |
| email | VARCHAR | Correo electrónico |
| telefonos | VARCHAR | Teléfono(s) |
| pid | VARCHAR | Cédula/RUC |
| sucursal | VARCHAR | Sucursal asignada |
| estado | CHAR(1) | Estado (A=Activo) |
| ultima_factura | DATETIME | Última factura |

### `vista_ultimas_facturas_clientes`
| Campo | Tipo | Descripción |
|-------|------|-------------|
| client_id | INT | ID cliente |
| factura_id | INT | ID factura |
| fecha_factura | DATETIME | Fecha de factura |
| concepto | VARCHAR | Tipo de servicio |
| descripcion | VARCHAR | Descripción |
| cantidad | INT | Cantidad |
| peso | DECIMAL | Peso en libras |
| total | DECIMAL | Monto total |

## Reglas de negocio

### Estados de cliente
| Estado | Inactividad | Acción |
|--------|-------------|--------|
| ACTIVO | < 3 meses | Mantener |
| ENFRIANDO | 3-6 meses | Contactar |
| FRIO | 6-12 meses | Campaña urgente |
| MUY FRIO | 12-16 meses | Última oportunidad |
| PERDIDO | > 16 meses | No mostrar |

### Tipos de servicio
- **FLETE**: Envío de paquetes (SOBRE, CAJA, BULTO, etc.)
- **COMPRAS**: Compras por internet

### Sucursales activas
- MILLA 8 (principal)
- LOS ANDES
- VIA TOCUMEN
- TUMBAMUERTO
- VILLA LUCRE
- UNIVERSIDAD DE PANAMA

*Excluidas: CARGO PTY, CARGO MGA*

## API Endpoints

| Endpoint | Descripción |
|----------|-------------|
| `GET /api/stats` | Estadísticas generales (3m) |
| `GET /api/clientes` | Clientes activos |
| `GET /api/cliente/{casillero}` | Detalle de cliente |
| `GET /api/recuperacion` | Clientes para recuperar |
| `GET /api/sucursales` | Stats por sucursal |
| `GET /api/migraciones` | Clientes que migraron |
| `GET /api/clear-cache` | Limpiar caché |

Ver documentación completa en `dashboard/backend/README.md`.

## Desarrollo

```bash
# Backend (en una terminal)
cd dashboard/backend
source venv/bin/activate
uvicorn main:app --reload

# Frontend (en otra terminal)
cd dashboard/frontend
pnpm dev
```

Abrir http://localhost:5173 en el navegador.

## Producción

### Backend
```bash
uvicorn main:app --host 0.0.0.0 --port 8000 --workers 4
```

### Frontend
```bash
pnpm build
# Servir contenido de dist/ con nginx o similar
```

## Licencia

Privado - Premium Rush Panamá
