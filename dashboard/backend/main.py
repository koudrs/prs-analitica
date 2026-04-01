"""
Premium Rush Analytics API
Dashboard de análisis de comportamiento y retención de clientes
"""
from fastapi import FastAPI, Query, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from typing import Optional
from datetime import datetime, timedelta
from contextlib import contextmanager
import mysql.connector
from mysql.connector import pooling
import time
import os

# ============================================
# CONFIGURACIÓN
# ============================================

app = FastAPI(
    title="Premium Rush Analytics API",
    description="API para análisis de retención y comportamiento de clientes",
    version="2.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Configuración de BD (usar variables de entorno en producción)
DB_CONFIG = {
    "host": os.getenv("DB_HOST", "82.25.86.215"),
    "database": os.getenv("DB_NAME", "logistics"),
    "user": os.getenv("DB_USER", "campaign_user"),
    "password": os.getenv("DB_PASS", "R!$*8z6yF8H7"),
    "pool_name": "analytics_pool",
    "pool_size": 20,
    "pool_reset_session": True,
    "connect_timeout": 30
}

# Pool de conexiones (más eficiente que conexiones individuales)
try:
    connection_pool = pooling.MySQLConnectionPool(**DB_CONFIG)
except Exception as e:
    print(f"Error creando pool de conexiones: {e}")
    connection_pool = None

# ============================================
# CACHÉ EN MEMORIA
# ============================================

CACHE = {}
CACHE_TTL = 300  # 5 minutos

def get_cached(key: str):
    if key in CACHE:
        data, timestamp = CACHE[key]
        if time.time() - timestamp < CACHE_TTL:
            return data
        del CACHE[key]
    return None

def set_cached(key: str, data):
    CACHE[key] = (data, time.time())

# ============================================
# HELPERS
# ============================================

@contextmanager
def get_db():
    """Context manager para conexiones de BD con auto-cleanup y retry"""
    conn = None
    max_retries = 3
    for attempt in range(max_retries):
        try:
            if connection_pool:
                conn = connection_pool.get_connection()
            else:
                conn = mysql.connector.connect(**{k: v for k, v in DB_CONFIG.items() if not k.startswith('pool')})
            break
        except Exception as e:
            if attempt < max_retries - 1:
                time.sleep(1)  # Esperar 1 segundo antes de reintentar
            else:
                raise e
    try:
        yield conn
    finally:
        if conn and conn.is_connected():
            conn.close()

def get_fechas():
    """Retorna fechas de referencia para queries"""
    hoy = datetime.now()
    return {
        "hoy": hoy,
        "hace_3m": hoy - timedelta(days=90),
        "hace_6m": hoy - timedelta(days=180),
        "hace_12m": hoy - timedelta(days=365),
        "hace_16m": hoy - timedelta(days=480),
    }

def format_fecha(dt):
    """Formatea datetime a string"""
    return dt.strftime("%Y-%m-%d") if dt else None

def format_fecha_hora(dt):
    """Formatea datetime con hora"""
    return dt.strftime("%Y-%m-%d %H:%M") if dt else None

def paginar(total: int, limite: int, offset: int):
    """Calcula datos de paginación"""
    paginas = (total // limite) + (1 if total % limite else 0)
    return {
        "pagina": (offset // limite) + 1,
        "paginas": paginas if paginas > 0 else 1
    }

# Filtro base para excluir sucursales CARGO
FILTRO_SUCURSAL = "c.sucursal LIKE 'PREMIUM RUSH%%' AND c.sucursal NOT LIKE '%%CARGO%%'"
FILTRO_CASILLERO = "c.casillero LIKE 'PR%%' AND c.estado = 'A'"

# ============================================
# ENDPOINTS
# ============================================

@app.get("/")
def root():
    """Health check y lista de endpoints"""
    return {
        "status": "ok",
        "api": "Premium Rush Analytics",
        "version": "2.0.0",
        "endpoints": [
            "/api/stats",
            "/api/comparativa",
            "/api/tendencia",
            "/api/clientes",
            "/api/cliente/{casillero}",
            "/api/recuperacion",
            "/api/sucursales",
            "/api/migraciones",
            "/api/clear-cache"
        ]
    }


@app.get("/api/clear-cache")
def clear_cache():
    """Limpiar caché manualmente"""
    CACHE.clear()
    return {"status": "ok", "message": "Cache limpiado"}


@app.get("/api/comparativa")
def get_comparativa(
    meses: int = Query(3, ge=1, le=12, description="Periodo en meses a comparar")
):
    """
    Comparativa de periodos: Últimos N meses vs N meses anteriores.
    Ejemplo: meses=3 compara ultimos 3 meses vs los 3 meses antes de esos.
    """
    cache_key = f"comparativa_{meses}"
    cached = get_cached(cache_key)
    if cached:
        return cached

    hoy = datetime.now()
    # Periodo actual: hoy - N meses
    fecha_actual_inicio = hoy - timedelta(days=meses * 30)
    fecha_actual_fin = hoy
    # Periodo anterior: N meses antes del periodo actual
    fecha_anterior_inicio = hoy - timedelta(days=meses * 30 * 2)
    fecha_anterior_fin = fecha_actual_inicio

    with get_db() as conn:
        cur = conn.cursor(dictionary=True)

        # Clientes activos en cada periodo
        cur.execute(f"""
            SELECT
                COUNT(DISTINCT CASE WHEN c.ultima_factura >= %s AND c.ultima_factura < %s THEN c.client_id END) as clientes_actual,
                COUNT(DISTINCT CASE WHEN c.ultima_factura >= %s AND c.ultima_factura < %s THEN c.client_id END) as clientes_anterior
            FROM vista_clientes c
            WHERE {FILTRO_CASILLERO}
        """, (fecha_actual_inicio, fecha_actual_fin, fecha_anterior_inicio, fecha_anterior_fin))
        clientes = cur.fetchone()

        # Facturas en cada periodo
        cur.execute("""
            SELECT
                COUNT(DISTINCT CASE WHEN fecha_factura >= %s AND fecha_factura < %s THEN factura_id END) as facturas_actual,
                COUNT(DISTINCT CASE WHEN fecha_factura >= %s AND fecha_factura < %s THEN factura_id END) as facturas_anterior,
                SUM(CASE WHEN fecha_factura >= %s AND fecha_factura < %s THEN total ELSE 0 END) as ingresos_actual,
                SUM(CASE WHEN fecha_factura >= %s AND fecha_factura < %s THEN total ELSE 0 END) as ingresos_anterior
            FROM vista_ultimas_facturas_clientes
        """, (fecha_actual_inicio, fecha_actual_fin, fecha_anterior_inicio, fecha_anterior_fin,
              fecha_actual_inicio, fecha_actual_fin, fecha_anterior_inicio, fecha_anterior_fin))
        facturas = cur.fetchone()

        # Por sucursal comparativo
        cur.execute(f"""
            SELECT
                REPLACE(c.sucursal, 'PREMIUM RUSH ', '') as sucursal,
                SUM(CASE WHEN f.fecha_factura >= %s AND f.fecha_factura < %s THEN 1 ELSE 0 END) as facturas_actual,
                SUM(CASE WHEN f.fecha_factura >= %s AND f.fecha_factura < %s THEN 1 ELSE 0 END) as facturas_anterior,
                COUNT(DISTINCT CASE WHEN f.fecha_factura >= %s AND f.fecha_factura < %s THEN c.client_id END) as clientes_actual,
                COUNT(DISTINCT CASE WHEN f.fecha_factura >= %s AND f.fecha_factura < %s THEN c.client_id END) as clientes_anterior
            FROM vista_clientes c
            JOIN vista_ultimas_facturas_clientes f ON c.client_id = f.client_id
            WHERE {FILTRO_CASILLERO} AND {FILTRO_SUCURSAL}
            AND f.fecha_factura >= %s
            GROUP BY c.sucursal
            ORDER BY facturas_actual DESC
        """, (fecha_actual_inicio, fecha_actual_fin, fecha_anterior_inicio, fecha_anterior_fin,
              fecha_actual_inicio, fecha_actual_fin, fecha_anterior_inicio, fecha_anterior_fin,
              fecha_anterior_inicio))

        por_sucursal = []
        for row in cur.fetchall():
            fact_ant = row["facturas_anterior"] or 1
            cli_ant = row["clientes_anterior"] or 1
            row["var_facturas_pct"] = round(((row["facturas_actual"] or 0) - fact_ant) / fact_ant * 100, 1)
            row["var_clientes_pct"] = round(((row["clientes_actual"] or 0) - cli_ant) / cli_ant * 100, 1)
            por_sucursal.append(dict(row))

    # Calcular variaciones
    cli_ant = clientes["clientes_anterior"] or 1
    fact_ant = facturas["facturas_anterior"] or 1
    ing_ant = float(facturas["ingresos_anterior"] or 1)

    result = {
        "periodo_actual": {
            "desde": format_fecha(fecha_actual_inicio),
            "hasta": format_fecha(fecha_actual_fin),
            "clientes": clientes["clientes_actual"] or 0,
            "facturas": facturas["facturas_actual"] or 0,
            "ingresos": float(facturas["ingresos_actual"] or 0)
        },
        "periodo_anterior": {
            "desde": format_fecha(fecha_anterior_inicio),
            "hasta": format_fecha(fecha_anterior_fin),
            "clientes": clientes["clientes_anterior"] or 0,
            "facturas": facturas["facturas_anterior"] or 0,
            "ingresos": float(facturas["ingresos_anterior"] or 0)
        },
        "variacion": {
            "clientes_pct": round(((clientes["clientes_actual"] or 0) - cli_ant) / cli_ant * 100, 1),
            "facturas_pct": round(((facturas["facturas_actual"] or 0) - fact_ant) / fact_ant * 100, 1),
            "ingresos_pct": round((float(facturas["ingresos_actual"] or 0) - ing_ant) / ing_ant * 100, 1)
        },
        "por_sucursal": por_sucursal,
        "meses": meses
    }

    set_cached(cache_key, result)
    return result


@app.get("/api/tendencia")
def get_tendencia(
    meses: int = Query(6, ge=1, le=12, description="Ultimos N meses")
):
    """
    Tendencia mensual de clientes activos (facturando) por mes.
    Respeta los segmentos: activos (<3m), enfriando (3-6m), frios (6-12m).
    """
    cache_key = f"tendencia_{meses}"
    cached = get_cached(cache_key)
    if cached:
        return cached

    hoy = datetime.now()
    fecha_inicio = hoy - timedelta(days=meses * 30)

    with get_db() as conn:
        cur = conn.cursor(dictionary=True)

        # Clientes unicos facturando por mes
        cur.execute(f"""
            SELECT
                CONCAT(YEAR(f.fecha_factura), '-', LPAD(MONTH(f.fecha_factura), 2, '0')) as mes_orden,
                MONTH(f.fecha_factura) as mes_num,
                YEAR(f.fecha_factura) as anio,
                COUNT(DISTINCT f.client_id) as clientes_activos,
                COUNT(DISTINCT f.factura_id) as facturas,
                SUM(f.total) as ingresos,
                SUM(CASE WHEN f.concepto LIKE '%%COMPRA%%' THEN 1 ELSE 0 END) as facturas_compras,
                SUM(CASE WHEN f.concepto NOT LIKE '%%COMPRA%%' THEN 1 ELSE 0 END) as facturas_flete
            FROM vista_ultimas_facturas_clientes f
            JOIN vista_clientes c ON f.client_id = c.client_id
            WHERE f.fecha_factura >= %s
            AND {FILTRO_CASILLERO}
            GROUP BY mes_orden, mes_num, anio
            ORDER BY mes_orden ASC
        """, (fecha_inicio,))

        # Nombres de meses en espanol
        meses_es = ["", "Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]

        tendencia = []
        for row in cur.fetchall():
            mes_nombre = meses_es[row["mes_num"]]
            row["mes"] = f"{mes_nombre}-{row['anio']}"
            row["ingresos"] = float(row["ingresos"] or 0)
            tendencia.append(dict(row))

        # Ordenar por mes_orden (YYYY-MM) para asegurar orden cronologico
        tendencia.sort(key=lambda x: x["mes_orden"])

        # Por sucursal mensual
        cur.execute(f"""
            SELECT
                DATE_FORMAT(f.fecha_factura, '%%Y-%%m') as mes,
                REPLACE(c.sucursal, 'PREMIUM RUSH ', '') as sucursal,
                COUNT(DISTINCT f.client_id) as clientes
            FROM vista_ultimas_facturas_clientes f
            JOIN vista_clientes c ON f.client_id = c.client_id
            WHERE f.fecha_factura >= %s
            AND {FILTRO_CASILLERO} AND {FILTRO_SUCURSAL}
            GROUP BY mes, c.sucursal
            ORDER BY mes, clientes DESC
        """, (fecha_inicio,))

        por_sucursal_mes = {}
        for row in cur.fetchall():
            mes = row["mes"]
            if mes not in por_sucursal_mes:
                por_sucursal_mes[mes] = []
            por_sucursal_mes[mes].append({"sucursal": row["sucursal"], "clientes": row["clientes"]})

    result = {
        "tendencia": tendencia,
        "por_sucursal_mes": por_sucursal_mes,
        "meses": meses
    }

    set_cached(cache_key, result)
    return result


@app.get("/api/stats")
def get_stats():
    """
    Estadísticas generales de los últimos 3 meses.
    Incluye: clientes activos, facturas, servicios, tendencia y top clientes.
    """
    cached = get_cached("stats")
    if cached:
        return cached

    fechas = get_fechas()

    with get_db() as conn:
        cur = conn.cursor(dictionary=True)

        # Query consolidada para métricas principales
        cur.execute(f"""
            SELECT
                SUM(CASE WHEN c.ultima_factura >= %s THEN 1 ELSE 0 END) as clientes_activos,
                SUM(CASE WHEN c.ultima_factura >= %s AND c.ultima_factura < %s THEN 1 ELSE 0 END) as clientes_anterior
            FROM vista_clientes c
            WHERE {FILTRO_CASILLERO}
        """, (fechas["hace_3m"], fechas["hace_6m"], fechas["hace_3m"]))
        metricas = cur.fetchone()
        clientes_activos = metricas["clientes_activos"] or 0
        clientes_anterior = metricas["clientes_anterior"] or 0

        # Facturas y servicios (3m) - query consolidada
        cur.execute("""
            SELECT
                COUNT(DISTINCT factura_id) as total_facturas,
                SUM(CASE WHEN concepto LIKE '%%COMPRA%%' THEN 1 ELSE 0 END) as fact_compras,
                COUNT(DISTINCT CASE WHEN concepto LIKE '%%COMPRA%%' THEN client_id END) as cli_compras,
                SUM(CASE WHEN concepto NOT LIKE '%%COMPRA%%' THEN 1 ELSE 0 END) as fact_flete,
                COUNT(DISTINCT CASE WHEN concepto NOT LIKE '%%COMPRA%%' THEN client_id END) as cli_flete
            FROM vista_ultimas_facturas_clientes
            WHERE fecha_factura >= %s
        """, (fechas["hace_3m"],))
        fact = cur.fetchone()

        # Por sucursal (3m)
        cur.execute(f"""
            SELECT
                REPLACE(c.sucursal, 'PREMIUM RUSH ', '') as sucursal,
                COUNT(DISTINCT c.client_id) as clientes,
                COUNT(DISTINCT f.factura_id) as facturas
            FROM vista_clientes c
            JOIN vista_ultimas_facturas_clientes f ON c.client_id = f.client_id
            WHERE {FILTRO_CASILLERO} AND {FILTRO_SUCURSAL}
            AND f.fecha_factura >= %s
            GROUP BY c.sucursal
            ORDER BY facturas DESC
        """, (fechas["hace_3m"],))
        por_sucursal = [dict(row) for row in cur.fetchall()]

        # Tendencia mensual (6m)
        cur.execute("""
            SELECT
                DATE_FORMAT(fecha_factura, '%%Y-%%m') as mes,
                COUNT(DISTINCT factura_id) as facturas,
                COUNT(DISTINCT client_id) as clientes
            FROM vista_ultimas_facturas_clientes
            WHERE fecha_factura >= %s
            GROUP BY mes
            ORDER BY mes
        """, (fechas["hace_6m"],))
        tendencia = [dict(row) for row in cur.fetchall()]

        # Top 5 clientes (3m)
        cur.execute(f"""
            SELECT
                c.casillero,
                c.primer_nombre as nombre,
                c.segundo_nombre as apellido,
                c.telefonos as telefono,
                REPLACE(c.sucursal, 'PREMIUM RUSH ', '') as sucursal,
                COUNT(DISTINCT f.factura_id) as facturas
            FROM vista_clientes c
            JOIN vista_ultimas_facturas_clientes f ON c.client_id = f.client_id
            WHERE {FILTRO_CASILLERO}
            AND f.fecha_factura >= %s
            GROUP BY c.client_id, c.casillero, c.primer_nombre, c.segundo_nombre, c.telefonos, c.sucursal
            ORDER BY facturas DESC
            LIMIT 5
        """, (fechas["hace_3m"],))
        top_clientes = [dict(row) for row in cur.fetchall()]

    # Calcular variación
    variacion = round(((clientes_activos - clientes_anterior) / clientes_anterior) * 100, 1) if clientes_anterior > 0 else 0

    result = {
        "clientes_activos": clientes_activos,
        "clientes_anterior": clientes_anterior,
        "variacion_pct": variacion,
        "total_facturas": fact["total_facturas"] or 0,
        "por_servicio": {
            "FLETE": {"facturas": fact["fact_flete"] or 0, "clientes": fact["cli_flete"] or 0},
            "COMPRAS": {"facturas": fact["fact_compras"] or 0, "clientes": fact["cli_compras"] or 0}
        },
        "por_sucursal": por_sucursal,
        "tendencia": tendencia,
        "top_clientes": top_clientes,
        "periodo": "3 meses",
        "fecha_consulta": fechas["hoy"].isoformat()
    }

    set_cached("stats", result)
    return result


@app.get("/api/clientes")
def get_clientes(
    sucursal: Optional[str] = Query(None, description="Filtrar por sucursal"),
    buscar: Optional[str] = Query(None, description="Buscar por casillero, nombre o teléfono"),
    limite: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0)
):
    """
    Lista de clientes ACTIVOS (última factura < 3 meses).
    Soporta búsqueda y paginación.
    """
    fechas = get_fechas()

    with get_db() as conn:
        cur = conn.cursor(dictionary=True)

        # Construir query
        where = [FILTRO_CASILLERO, "c.ultima_factura >= %s"]
        params = [fechas["hace_3m"]]

        if sucursal:
            where.append("c.sucursal LIKE %s")
            params.append(f"%{sucursal}%")

        if buscar:
            where.append("(c.casillero LIKE %s OR c.primer_nombre LIKE %s OR c.telefonos LIKE %s)")
            params.extend([f"%{buscar}%"] * 3)

        where_sql = " AND ".join(where)

        # Contar total
        cur.execute(f"SELECT COUNT(*) as total FROM vista_clientes c WHERE {where_sql}", params)
        total = cur.fetchone()["total"]

        # Obtener clientes
        cur.execute(f"""
            SELECT
                c.client_id, c.casillero,
                c.primer_nombre as nombre, c.segundo_nombre as apellido,
                c.email, c.telefonos as telefono, c.sucursal, c.ultima_factura,
                DATEDIFF(CURDATE(), c.ultima_factura) as dias_sin_actividad
            FROM vista_clientes c
            WHERE {where_sql}
            ORDER BY c.ultima_factura DESC
            LIMIT %s OFFSET %s
        """, params + [limite, offset])

        clientes = []
        for row in cur.fetchall():
            row["ultima_factura"] = format_fecha(row["ultima_factura"])
            clientes.append(dict(row))

    return {"clientes": clientes, "total": total, **paginar(total, limite, offset)}


@app.get("/api/cliente/{casillero}")
def get_cliente_detalle(casillero: str):
    """
    Detalle completo de un cliente con historial de facturas y métricas.
    """
    fechas = get_fechas()

    with get_db() as conn:
        cur = conn.cursor(dictionary=True)

        # Info del cliente
        cur.execute("""
            SELECT client_id, casillero, primer_nombre as nombre, segundo_nombre as apellido,
                   email, telefonos as telefono, pid, sucursal, ultima_factura
            FROM vista_clientes WHERE casillero = %s
        """, (casillero,))
        cliente = cur.fetchone()

        if not cliente:
            raise HTTPException(status_code=404, detail="Cliente no encontrado")

        cliente["ultima_factura"] = format_fecha(cliente["ultima_factura"])

        # Métricas y facturas en una query
        cur.execute("""
            SELECT
                COUNT(DISTINCT factura_id) as total_facturas,
                SUM(CASE WHEN fecha_factura >= %s THEN 1 ELSE 0 END) as facturas_3m,
                SUM(CASE WHEN fecha_factura >= %s THEN 1 ELSE 0 END) as facturas_6m,
                SUM(CASE WHEN fecha_factura >= %s THEN 1 ELSE 0 END) as facturas_12m,
                MIN(fecha_factura) as primera_factura,
                MAX(fecha_factura) as ultima_factura,
                SUM(CASE WHEN concepto LIKE '%%COMPRA%%' THEN 1 ELSE 0 END) as facturas_compras,
                SUM(CASE WHEN concepto NOT LIKE '%%COMPRA%%' THEN 1 ELSE 0 END) as facturas_flete
            FROM vista_ultimas_facturas_clientes WHERE client_id = %s
        """, (fechas["hace_3m"], fechas["hace_6m"], fechas["hace_12m"], cliente["client_id"]))
        metricas = cur.fetchone()
        metricas["primera_factura"] = format_fecha(metricas["primera_factura"])
        metricas["ultima_factura"] = format_fecha(metricas["ultima_factura"])

        # Historial de facturas
        cur.execute("""
            SELECT factura_id, fecha_factura, concepto, descripcion, cantidad, peso, total
            FROM vista_ultimas_facturas_clientes
            WHERE client_id = %s ORDER BY fecha_factura DESC LIMIT 100
        """, (cliente["client_id"],))
        facturas = []
        for f in cur.fetchall():
            f["fecha_factura"] = format_fecha_hora(f["fecha_factura"])
            facturas.append(dict(f))

    return {"cliente": cliente, "metricas": metricas, "facturas": facturas}


@app.get("/api/recuperacion")
def get_clientes_recuperacion(
    periodo: str = Query("3-6", description="Periodo: 3-6, 6-12, 12-16"),
    sucursal: Optional[str] = Query(None),
    buscar: Optional[str] = Query(None),
    limite: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0)
):
    """
    Clientes para recuperación segmentados por periodo de inactividad.
    - 3-6 meses: Enfriando
    - 6-12 meses: Fríos
    - 12-16 meses: Muy fríos (>16 meses = perdidos, no se muestran)
    """
    fechas = get_fechas()

    # Determinar rango según periodo
    periodos = {
        "3-6": (fechas["hace_6m"], fechas["hace_3m"], "ENFRIANDO"),
        "6-12": (fechas["hace_12m"], fechas["hace_6m"], "FRIO"),
        "12-16": (fechas["hace_16m"], fechas["hace_12m"], "MUY FRIO")
    }
    fecha_desde, fecha_hasta, categoria = periodos.get(periodo, periodos["3-6"])

    with get_db() as conn:
        cur = conn.cursor(dictionary=True)

        # Construir query
        where = [FILTRO_CASILLERO, "c.ultima_factura >= %s", "c.ultima_factura < %s"]
        params = [fecha_desde, fecha_hasta]

        if sucursal:
            where.append("c.sucursal LIKE %s")
            params.append(f"%{sucursal}%")

        if buscar:
            where.append("(c.casillero LIKE %s OR c.primer_nombre LIKE %s OR c.telefonos LIKE %s)")
            params.extend([f"%{buscar}%"] * 3)

        where_sql = " AND ".join(where)

        # Contar total
        cur.execute(f"SELECT COUNT(*) as total FROM vista_clientes c WHERE {where_sql}", params)
        total = cur.fetchone()["total"]

        # Obtener clientes
        cur.execute(f"""
            SELECT
                c.client_id, c.casillero,
                c.primer_nombre as nombre, c.segundo_nombre as apellido,
                c.email, c.telefonos as telefono, c.sucursal, c.ultima_factura,
                DATEDIFF(CURDATE(), c.ultima_factura) as dias_sin_actividad,
                %s as categoria
            FROM vista_clientes c
            WHERE {where_sql}
            ORDER BY c.ultima_factura ASC
            LIMIT %s OFFSET %s
        """, [categoria] + params + [limite, offset])

        clientes = []
        for row in cur.fetchall():
            row["ultima_factura"] = format_fecha(row["ultima_factura"])
            clientes.append(dict(row))

    return {
        "clientes": clientes,
        "total": total,
        "periodo": periodo,
        "categoria": categoria,
        **paginar(total, limite, offset)
    }


@app.get("/api/sucursales")
def get_stats_sucursales():
    """
    Estadísticas de clientes por sucursal.
    Muestra distribución de estados: activos, enfriando, fríos, perdidos.
    """
    cached = get_cached("sucursales")
    if cached:
        return cached

    fechas = get_fechas()

    with get_db() as conn:
        cur = conn.cursor(dictionary=True)

        cur.execute(f"""
            SELECT
                c.sucursal,
                COUNT(*) as total_clientes,
                SUM(CASE WHEN c.ultima_factura >= %s THEN 1 ELSE 0 END) as activos,
                SUM(CASE WHEN c.ultima_factura >= %s AND c.ultima_factura < %s THEN 1 ELSE 0 END) as enfriando,
                SUM(CASE WHEN c.ultima_factura >= %s AND c.ultima_factura < %s THEN 1 ELSE 0 END) as frios,
                SUM(CASE WHEN c.ultima_factura < %s THEN 1 ELSE 0 END) as perdidos
            FROM vista_clientes c
            WHERE {FILTRO_CASILLERO} AND {FILTRO_SUCURSAL}
            GROUP BY c.sucursal
            ORDER BY total_clientes DESC
        """, (fechas["hace_3m"], fechas["hace_6m"], fechas["hace_3m"],
              fechas["hace_12m"], fechas["hace_6m"], fechas["hace_12m"]))

        sucursales = []
        for s in cur.fetchall():
            total = s["total_clientes"] or 1
            s["pct_activos"] = round((s["activos"] or 0) * 100 / total, 1)
            s["a_recuperar"] = (s["enfriando"] or 0) + (s["frios"] or 0)
            s["pct_recuperar"] = round(s["a_recuperar"] * 100 / total, 1)
            sucursales.append(dict(s))

    result = {"sucursales": sucursales}
    set_cached("sucursales", result)
    return result


@app.get("/api/migraciones")
def get_migraciones(
    sucursal_origen: Optional[str] = Query(None, description="Filtrar por sucursal de origen"),
    sucursal_destino: Optional[str] = Query(None, description="Filtrar por sucursal de destino"),
    buscar: Optional[str] = Query(None, description="Buscar por casillero, nombre o teléfono"),
    solo_recientes: bool = Query(False, description="Solo mostrar migrados con actividad en ultimos 3 meses"),
    limite: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0)
):
    """
    Clientes que migraron de sucursal.
    Match por teléfono: detecta clientes con mismo teléfono en diferentes sucursales.
    Ordenados por ultima factura (mas reciente primero).
    """
    fechas = get_fechas()

    with get_db() as conn:
        cur = conn.cursor(dictionary=True)

        # Construir query - mostrar todos los migrados, ordenados por recientes
        where = [
            "c_old.casillero LIKE 'PR%%'",
            "c_new.casillero LIKE 'PR%%'",
            "c_old.telefonos IS NOT NULL",
            "LENGTH(c_old.telefonos) > 5",
            "c_old.sucursal != c_new.sucursal",
            "c_new.ultima_factura > c_old.ultima_factura"  # El nuevo casillero tiene actividad mas reciente
        ]
        params = []

        # Filtro opcional: solo con actividad en ultimos 3 meses
        if solo_recientes:
            where.append("c_new.ultima_factura >= %s")
            params.append(fechas["hace_3m"])

        if sucursal_origen:
            where.append("c_old.sucursal LIKE %s")
            params.append(f"%{sucursal_origen}%")

        if sucursal_destino:
            where.append("c_new.sucursal LIKE %s")
            params.append(f"%{sucursal_destino}%")

        if buscar:
            where.append("(c_new.casillero LIKE %s OR c_old.casillero LIKE %s OR c_new.primer_nombre LIKE %s OR c_old.telefonos LIKE %s)")
            params.extend([f"%{buscar}%"] * 4)

        where_sql = " AND ".join(where)

        # Contar total
        cur.execute(f"""
            SELECT COUNT(DISTINCT c_new.client_id) as total
            FROM vista_clientes c_old
            JOIN vista_clientes c_new ON c_old.telefonos = c_new.telefonos
                AND c_old.client_id != c_new.client_id
            WHERE {where_sql}
        """, params)
        total = cur.fetchone()["total"]

        # Obtener migraciones - ordenar por recientes primero, con indicador de activo
        cur.execute(f"""
            SELECT
                c_new.client_id,
                c_old.telefonos as telefono,
                c_new.primer_nombre as nombre,
                c_new.segundo_nombre as apellido,
                c_old.casillero as casillero_anterior,
                c_old.sucursal as sucursal_anterior,
                c_old.ultima_factura as ultima_anterior,
                c_new.casillero as casillero_actual,
                c_new.sucursal as sucursal_actual,
                c_new.ultima_factura as ultima_actual,
                DATEDIFF(c_new.ultima_factura, c_old.ultima_factura) as dias_entre_migracion,
                CASE WHEN c_new.ultima_factura >= %s THEN 1 ELSE 0 END as activo_reciente
            FROM vista_clientes c_old
            JOIN vista_clientes c_new ON c_old.telefonos = c_new.telefonos
                AND c_old.client_id != c_new.client_id
            WHERE {where_sql}
            ORDER BY activo_reciente DESC, c_new.ultima_factura DESC
            LIMIT %s OFFSET %s
        """, [fechas["hace_3m"]] + params + [limite, offset])

        migraciones = []
        for m in cur.fetchall():
            m["ultima_anterior"] = format_fecha(m["ultima_anterior"])
            m["ultima_actual"] = format_fecha(m["ultima_actual"])
            m["activo_reciente"] = bool(m["activo_reciente"])
            migraciones.append(dict(m))

        # Resumen por destino (solo activos recientes)
        cur.execute(f"""
            SELECT REPLACE(c_new.sucursal, 'PREMIUM RUSH ', '') as destino,
                   COUNT(DISTINCT c_new.client_id) as cantidad
            FROM vista_clientes c_old
            JOIN vista_clientes c_new ON c_old.telefonos = c_new.telefonos
                AND c_old.client_id != c_new.client_id
            WHERE c_old.casillero LIKE 'PR%%' AND c_new.casillero LIKE 'PR%%'
                AND c_old.telefonos IS NOT NULL AND LENGTH(c_old.telefonos) > 5
                AND c_old.sucursal != c_new.sucursal
                AND c_new.ultima_factura > c_old.ultima_factura
                AND c_new.ultima_factura >= %s
            GROUP BY c_new.sucursal ORDER BY cantidad DESC
        """, (fechas["hace_3m"],))
        por_destino = [dict(row) for row in cur.fetchall()]

    return {
        "migraciones": migraciones,
        "total": total,
        "por_destino": por_destino,
        **paginar(total, limite, offset)
    }


# ============================================
# MAIN
# ============================================

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000, reload=True)
