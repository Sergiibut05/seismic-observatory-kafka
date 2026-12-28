"""Aprovisiona Metabase por su API REST: el cuadro de mando como código.

1. Crea el administrador (primer arranque) o inicia sesión con él.
2. Crea en cada base de datos un rol de solo lectura (`metabase_lectura`) con contraseña nueva.
3. Registra cada base de datos en Metabase: Supabase y, si hay LOCAL_POSTGRES_*, el PostgreSQL local.
4. Por cada una, rehace una colección con las preguntas (SQL nativo) y el dashboard.
5. Activa los enlaces públicos de solo lectura e imprime las URL.

Idempotente: se conserva el dashboard (misma URL y enlace público) y se rehacen sus preguntas.
Variables: METABASE_URL, METABASE_ADMIN_EMAIL, METABASE_ADMIN_PASSWORD, SUPABASE_DB_URL y,
opcionales, LOCAL_POSTGRES_HOST/PORT/DB/USER/PASSWORD y METABASE_SITE_URL (URL pública, p. ej.
la de Tailscale Funnel: con ella los enlaces públicos que genera Metabase apuntan fuera).
"""

import hashlib
import hmac
import json
import os
import sys
import time
import urllib.error
import urllib.request
from urllib.parse import unquote, urlparse

import psycopg
from psycopg import sql

MB = os.environ.get("METABASE_URL", "http://metabase:3000").rstrip("/")
ADMIN_EMAIL = os.environ.get("METABASE_ADMIN_EMAIL", "admin@observatorio.local")
ADMIN_PASSWORD = os.environ["METABASE_ADMIN_PASSWORD"]
SITE_URL = os.environ.get("METABASE_SITE_URL", "").strip().rstrip("/")
ROL = "metabase_lectura"
ESQUEMAS = ["live", "ingesta", "fusion", "historico"]
COLECCION_RAIZ = "Observatorio sísmico"

AZUL, NARANJA, GRIS = "#257de0", "#f47230", "#c2c2c2"


# ── API ─────────────────────────────────────────────────────────────
class Api:
    def __init__(self):
        self.sesion = None

    def __call__(self, metodo, ruta, cuerpo=None, permitir=()):
        datos = json.dumps(cuerpo).encode() if cuerpo is not None else None
        req = urllib.request.Request(MB + ruta, data=datos, method=metodo)
        req.add_header("Content-Type", "application/json")
        if self.sesion:
            req.add_header("X-Metabase-Session", self.sesion)
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                txt = r.read().decode()
        except urllib.error.HTTPError as e:
            if e.code in permitir:
                return None
            sys.exit(f"ERROR {metodo} {ruta}: HTTP {e.code} {e.read().decode()[:500]}")
        return json.loads(txt) if txt.strip() else None


api = Api()


def esperar_metabase():
    for _ in range(90):
        try:
            with urllib.request.urlopen(MB + "/api/health", timeout=5) as r:
                if json.loads(r.read()).get("status") == "ok":
                    return
        except (urllib.error.URLError, OSError, ValueError):
            pass
        time.sleep(2)
    sys.exit("Metabase no responde en /api/health")


def iniciar_sesion():
    props = api("GET", "/api/session/properties")
    if not props.get("has-user-setup"):
        r = api("POST", "/api/setup", {
            "token": props["setup-token"],
            "user": {"first_name": "Admin", "last_name": "Observatorio", "email": ADMIN_EMAIL,
                     "password": ADMIN_PASSWORD, "site_name": "Observatorio sísmico"},
            "prefs": {"site_name": "Observatorio sísmico", "site_locale": "es", "allow_tracking": False},
        })
        print(f"Administrador creado: {ADMIN_EMAIL}")
    else:
        r = api("POST", "/api/session", {"username": ADMIN_EMAIL, "password": ADMIN_PASSWORD})
    api.sesion = r["id"]
    # Formato español (1.234,5) y enlaces públicos de solo lectura.
    api("PUT", "/api/setting/custom-formatting",
        {"value": {"type/Number": {"number_separators": ",."},
                   "type/Temporal": {"date_style": "D MMMM, YYYY", "time_style": "HH:mm"}}})
    api("PUT", "/api/setting/enable-public-sharing", {"value": True})
    if SITE_URL:
        api("PUT", "/api/setting/site-url", {"value": SITE_URL})


# ── Rol de solo lectura en cada base de datos ───────────────────────
def clave_lectura(base):
    """Contraseña estable del rol de lectura, derivada de la del administrador.

    No se rota en cada ejecución: el pooler de Supabase (Supavisor) guarda en caché las
    credenciales un rato y una contraseña recién cambiada se rechaza.
    """
    return hmac.new(ADMIN_PASSWORD.encode(), f"{ROL}@{base}".encode(), hashlib.sha256).hexdigest()[:32]


def preparar_rol(conectar, base):
    """Crea o actualiza `metabase_lectura` con SELECT en los esquemas del observatorio."""
    clave = clave_lectura(base)
    with conectar() as c:
        c.autocommit = True
        existe = c.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (ROL,)).fetchone()
        orden = "ALTER ROLE {} WITH LOGIN PASSWORD {}" if existe else "CREATE ROLE {} WITH LOGIN PASSWORD {}"
        c.execute(sql.SQL(orden).format(sql.Identifier(ROL), sql.Literal(clave)))
        for esq in ESQUEMAS:
            if not c.execute("SELECT 1 FROM pg_namespace WHERE nspname = %s", (esq,)).fetchone():
                continue
            e, r = sql.Identifier(esq), sql.Identifier(ROL)
            c.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(e, r))
            c.execute(sql.SQL("GRANT SELECT ON ALL TABLES IN SCHEMA {} TO {}").format(e, r))
            c.execute(sql.SQL("ALTER DEFAULT PRIVILEGES IN SCHEMA {} GRANT SELECT ON TABLES TO {}").format(e, r))
    return clave


def fuentes():
    """Bases de datos a publicar: (nombre, detalles de conexión para Metabase)."""
    lista = []
    url = os.environ.get("SUPABASE_DB_URL")
    if url:
        u = urlparse(url)
        usuario = unquote(u.username)
        # En el pooler de Supabase el usuario lleva el proyecto: postgres.<ref> → metabase_lectura.<ref>
        sufijo = usuario.split(".", 1)[1] if "." in usuario else None
        clave = preparar_rol(lambda: psycopg.connect(url, sslmode="require", connect_timeout=15), "supabase")
        lista.append(("Supabase", {
            "host": u.hostname, "port": u.port or 5432, "dbname": (u.path or "/postgres").lstrip("/"),
            "user": f"{ROL}.{sufijo}" if sufijo else ROL, "password": clave,
            "ssl": True, "ssl-mode": "require",
        }))
    if os.environ.get("LOCAL_POSTGRES_HOST"):
        kw = {"host": os.environ["LOCAL_POSTGRES_HOST"], "port": int(os.environ.get("LOCAL_POSTGRES_PORT", 5432)),
              "dbname": os.environ["LOCAL_POSTGRES_DB"]}
        clave = preparar_rol(lambda: psycopg.connect(
            **kw, user=os.environ["LOCAL_POSTGRES_USER"], password=os.environ["LOCAL_POSTGRES_PASSWORD"],
            connect_timeout=15), "local")
        lista.append(("PostgreSQL local", {**kw, "user": ROL, "password": clave, "ssl": False}))
    if not lista:
        sys.exit("No hay ninguna base de datos: define SUPABASE_DB_URL o LOCAL_POSTGRES_*")
    return lista


def registrar_bd(nombre, detalles):
    detalles = {**detalles, "schema-filters-type": "inclusion",
                "schema-filters-patterns": ",".join(ESQUEMAS)}
    nombre_mb = f"Observatorio · {nombre}"
    existentes = api("GET", "/api/database")
    existentes = existentes.get("data", existentes) if isinstance(existentes, dict) else existentes
    previa = next((d for d in existentes if d["name"] == nombre_mb), None)
    if previa:
        bd = previa["id"]
        # Metabase prueba la conexión antes de guardar; tras cambiar la contraseña el pooler
        # puede tardar en aceptarla, así que se reintenta unos minutos.
        for intento in range(30):
            if api("PUT", f"/api/database/{bd}", {"details": detalles}, permitir=(400,)) is not None:
                break
            print(f"  la conexión aún no acepta la contraseña, reintento {intento + 1}/30…", flush=True)
            time.sleep(10)
        else:
            sys.exit(f"No se pudo actualizar la conexión '{nombre_mb}'")
    else:
        bd = api("POST", "/api/database", {"engine": "postgres", "name": nombre_mb, "details": detalles,
                                           "is_full_sync": True})["id"]
    for intento in range(30):
        if api("POST", f"/api/database/{bd}/sync_schema", permitir=(400, 422)) is not None:
            break
        print(f"  el pooler aún está actualizando el esquema, reintento {intento + 1}/30…", flush=True)
        time.sleep(10)
    else:
        sys.exit(f"No se pudo sincronizar el esquema de '{nombre_mb}'")
    return bd


def campos_filtro_evento(bd):
    for _ in range(30):
        metadata = api("GET", f"/api/database/{bd}/metadata")
        tabla = next((t for t in metadata["tables"]
                      if t.get("schema") == "live" and t["name"] == "evento_actual"), None)
        if tabla:
            campos = {c["name"]: c["id"] for c in tabla["fields"]}
            if {"ocurrencia", "pais_nombre"}.issubset(campos):
                return campos
        time.sleep(2)
    sys.exit("No se pudieron cargar los campos de live.evento_actual en Metabase")


# ── Preguntas (SQL nativo) ──────────────────────────────────────────
# `ev` = eventos reales con sus variables derivadas (zona, país o «En el mar», rango de profundidad,
# periodo) y los filtros opcionales del dashboard. El LEFT JOIN con la tabla de países no pierde los
# terremotos en el mar; las coordenadas y el lugar salen del GeoJSON original de la versión vigente.
BASE = """
WITH corte AS (
    SELECT max(ocurrencia) AS t
    FROM live.evento_actual
    WHERE NOT sintetico [[AND {{fecha}}]]
),
ev AS (
    SELECT * FROM (
        SELECT live.evento_actual.event_id, live.evento_actual.ocurrencia, live.evento_actual.magnitud,
               live.evento_actual.profundidad, live.evento_actual.fuentes,
               (v.original #>> '{event,geometry,coordinates,1}')::float AS latitud,
               (v.original #>> '{event,geometry,coordinates,0}')::float AS longitud,
               v.original #>> '{event,properties,place}' AS lugar,
               CASE WHEN p.codigo IS NULL THEN 'En el mar' ELSE live.evento_actual.pais_nombre END AS pais,
               CASE p.continente WHEN 'Africa' THEN 'África' WHEN 'Asia' THEN 'Asia' WHEN 'Europe' THEN 'Europa'
                    WHEN 'North America' THEN 'América del Norte' WHEN 'South America' THEN 'América del Sur'
                    WHEN 'Oceania' THEN 'Oceanía' WHEN 'Antarctica' THEN 'Antártida'
                    WHEN 'Seven seas (open ocean)' THEN 'Islas oceánicas' ELSE 'En el mar' END AS zona,
               CASE WHEN live.evento_actual.profundidad < 70 THEN 'Superficial'
                    WHEN live.evento_actual.profundidad < 300 THEN 'Intermedio' ELSE 'Profundo' END AS rango_prof,
               CASE WHEN ocurrencia > c.t - make_interval(days => {{dias}}) THEN 'actual'
                    WHEN ocurrencia > c.t - make_interval(days => 2 * {{dias}}) THEN 'anterior' END AS periodo,
               c.t AS corte
        FROM live.evento_actual
        CROSS JOIN corte c
        LEFT JOIN live.versiones_evento v
               ON v.event_id = live.evento_actual.event_id AND v.updated = live.evento_actual.updated
        LEFT JOIN ingesta.pais p ON p.codigo = live.evento_actual.pais_codigo
        WHERE NOT live.evento_actual.sintetico /*RANGO*/
          -- Posibles duplicados (USGS publica a veces el mismo terremoto con ids de redes distintas): se
          -- descarta el evento si hay otro a <= 30 s y ~100 km con más fuentes o, a igualdad, con id menor.
          AND NOT EXISTS (
              SELECT 1 FROM live.evento_actual o
              WHERE o.event_id <> live.evento_actual.event_id AND NOT o.sintetico
                AND o.ocurrencia BETWEEN live.evento_actual.ocurrencia - interval '30 seconds'
                                     AND live.evento_actual.ocurrencia + interval '30 seconds'
                AND abs(o.latitud - live.evento_actual.latitud) <= 0.9
                AND abs(o.longitud - live.evento_actual.longitud)
                    * cos(radians(least(abs(o.latitud), abs(live.evento_actual.latitud)))) <= 0.9
                AND (cardinality(o.fuentes) > cardinality(live.evento_actual.fuentes)
                     OR (cardinality(o.fuentes) = cardinality(live.evento_actual.fuentes)
                         AND o.event_id < live.evento_actual.event_id)))
          [[AND {{fecha}}]]
          [[AND lower({{fuente}}) = ANY(live.evento_actual.fuentes)]]
          [[AND live.evento_actual.magnitud >= {{magnitud_min}}]]
    ) x
    WHERE true
      [[AND pais = {{pais}}]]
      [[AND (zona = {{zona}} OR ({{zona}} = 'En tierra' AND zona <> 'En el mar'))]]
      [[AND rango_prof = {{profundidad}}]]
)
"""


# Casi todas las preguntas solo miran la ventana actual y la anterior: se recorta antes de leer el JSON.
BASE_VENTANAS = BASE.replace("/*RANGO*/", "AND ocurrencia > c.t - make_interval(days => 2 * {{dias}})")
BASE = BASE.replace(" /*RANGO*/", "")


def kpi(expr):
    """Dos filas (ventana anterior, ventana actual) para que Metabase muestre la variación."""
    return BASE_VENTANAS + f"""
SELECT p.fin AS "Fin de la ventana", (SELECT {expr} FROM ev WHERE ev.periodo = p.periodo) AS valor
FROM (SELECT 'anterior' AS periodo, max(corte) - make_interval(days => {{{{dias}}}}) AS fin FROM ev
      UNION ALL SELECT 'actual', max(corte) FROM ev) p
ORDER BY 1
"""


PREGUNTAS = {
    "eventos": dict(
        nombre="Eventos", display="smartscalar", sql=kpi("count(*)"),
        descripcion="Terremotos distintos en la ventana, frente a la ventana anterior de la misma duración."),
    "mag_max": dict(
        nombre="Magnitud máxima", display="smartscalar", sql=kpi("round(max(magnitud)::numeric, 1)"),
        descripcion="Mayor magnitud registrada en la ventana, frente a la ventana anterior.", decimales=1),
    "fuertes": dict(
        nombre="Eventos fuertes (≥ umbral)", display="smartscalar",
        sql=kpi("count(*) FILTER (WHERE magnitud >= {{umbral}})"),
        descripcion="Eventos con magnitud igual o superior al umbral del filtro (4,5 por defecto)."),
    "multifuente": dict(
        nombre="Cobertura multifuente", display="smartscalar",
        sql=kpi("round(100.0 * avg((cardinality(fuentes) > 1)::int), 1)"),
        descripcion="% de eventos que informan a la vez USGS y EMSC.", sufijo=" %", decimales=1),
    "disponibilidad": dict(
        nombre="Disponibilidad del feed", display="smartscalar",
        sql="""
WITH corte AS (SELECT max(acabada_en) AS t FROM ingesta.consultas),
ventanas AS (
    SELECT 'anterior' AS periodo,
           t - make_interval(days => 2 * {{dias}}) AS inicio,
           t - make_interval(days => {{dias}}) AS fin
    FROM corte
    UNION ALL
    SELECT 'actual', t - make_interval(days => {{dias}}), t FROM corte
)
SELECT ventanas.fin AS "Fin de la ventana",
       (SELECT round(100.0 * avg((error IS NULL)::int), 2)
        FROM ingesta.consultas
        WHERE acabada_en > ventanas.inicio AND acabada_en <= ventanas.fin) AS valor
FROM ventanas ORDER BY ventanas.fin
""",
        descripcion="% de consultas a los feeds (USGS y EMSC) sin error, frente al objetivo del 99 %.",
        sufijo=" %", decimales=2,
        comparaciones=[{"id": "c1", "type": "staticNumber", "label": "objetivo", "value": 99}]),
    "mapa": dict(
        nombre="Dónde ocurrieron · M ≥ 2,5 (pulsa un punto para ver el detalle)", display="map",
        sql=BASE_VENTANAS + """
SELECT latitud AS "Latitud", longitud AS "Longitud", coalesce(lugar, pais) AS "Lugar",
       ocurrencia AS "Fecha (UTC)", round(magnitud::numeric, 1) AS "Magnitud",
       round(profundidad::numeric) AS "Prof. (km)", rango_prof AS "Profundidad", zona AS "Zona"
FROM ev WHERE periodo = 'actual' AND latitud IS NOT NULL AND magnitud >= 2.5
ORDER BY magnitud DESC LIMIT 1000
""",
        descripcion="Terremotos de M ≥ 2,5 de la ventana actual (como mucho los 1.000 más fuertes); los "
                    "micro saturarían el mapa. Coordenadas extraídas del GeoJSON original.",
        ajustes={"map.type": "pin", "map.pin_type": "markers",
                 "map.latitude_column": "Latitud", "map.longitude_column": "Longitud"}),
    "por_dia": dict(
        nombre="Eventos por día completo (pulsa un día para filtrar)", display="line",
        sql=BASE + """
SELECT date_trunc('day', ocurrencia)::date AS "Día", count(*) AS "Eventos"
FROM ev WHERE ocurrencia < date_trunc('day', corte)   -- el día del corte aún no ha terminado
GROUP BY 1 ORDER BY 1
""",
        descripcion="La línea se corta los días sin recogida de datos (el equipo estaba apagado).",
        ajustes={"graph.dimensions": ["Día"], "graph.metrics": ["Eventos"],
                 "graph.x_axis.title_text": "", "graph.y_axis.title_text": "Eventos",
                 "graph.show_values": False, "line.missing": "none",
                 "series_settings": {"Eventos": {"color": AZUL, "line.missing": "none",
                                                 "line.marker_enabled": True}},
                 "column_settings": {json.dumps(["name", "Día"]): {"date_style": "D/M/YYYY"}}}),
    "magnitudes": dict(
        nombre="Distribución de magnitudes", display="bar",
        sql=BASE_VENTANAS + """
SELECT floor(magnitud * 2) / 2 AS "Magnitud",
       CASE WHEN magnitud >= {{umbral}} THEN 'Sobre el umbral' ELSE 'Bajo el umbral' END AS "Clase",
       count(*) AS "Eventos"
FROM ev WHERE periodo = 'actual' AND magnitud IS NOT NULL GROUP BY 1, 2 ORDER BY 1
""",
        descripcion="Histograma en tramos de 0,5. En naranja, los que superan el umbral. "
                    "Pulsa una barra para ver solo los eventos de esa magnitud o más.",
        ajustes={"graph.dimensions": ["Magnitud", "Clase"], "graph.metrics": ["Eventos"],
                 "stackable.stack_type": "stacked", "graph.x_axis.scale": "ordinal",
                 "graph.x_axis.title_text": "Magnitud (tramos de 0,5)", "graph.y_axis.title_text": "",
                 "series_settings": {"Bajo el umbral": {"color": AZUL}, "Sobre el umbral": {"color": NARANJA}}}),
    "paises": dict(
        nombre="Países y mar (pulsa una barra para filtrar)", display="row",
        sql=BASE_VENTANAS + """
SELECT pais AS "País", CASE WHEN pais = 'En el mar' THEN 'En el mar' ELSE 'País' END AS "Tipo",
       count(*) AS "Eventos"
FROM ev WHERE periodo = 'actual'
GROUP BY 1, 2 ORDER BY 3 DESC LIMIT 8
""",
        descripcion="Ordenado por número de eventos. «En el mar»: terremotos fuera de cualquier país.",
        ajustes={"graph.dimensions": ["País", "Tipo"], "graph.metrics": ["Eventos"], "graph.show_values": True,
                 "stackable.stack_type": "stacked", "graph.x_axis.title_text": "", "graph.y_axis.title_text": "",
                 "series_settings": {"País": {"color": AZUL}, "En el mar": {"color": GRIS}}}),
    "top": dict(
        nombre="Los 10 eventos más fuertes", display="table",
        sql=BASE_VENTANAS + """
SELECT ocurrencia AS "Fecha (UTC)", round(magnitud::numeric, 1) AS "Mag.",
       round(profundidad::numeric) AS "Prof. km", coalesce(lugar, pais) AS "Lugar",
       upper(array_to_string(fuentes, ' + ')) AS "Fuentes"
FROM ev
WHERE periodo = 'actual' AND magnitud IS NOT NULL
ORDER BY magnitud DESC LIMIT 10
""",
        ajustes={"column_settings": {json.dumps(["name", "Mag."]): {"decimals": 1},
                                     json.dumps(["name", "Fecha (UTC)"]): {"date_style": "D/M/YYYY",
                                                                            "time_enabled": "minutes"}}}),
    # Pregunta auxiliar (no va en el dashboard): da los valores del desplegable «País».
    "lista_paises": dict(
        nombre="Lista de países (auxiliar del filtro)", display="table", auxiliar=True,
        sql="""
SELECT DISTINCT CASE WHEN p.codigo IS NULL THEN 'En el mar' ELSE e.pais_nombre END AS "País"
FROM live.evento_actual e LEFT JOIN ingesta.pais p ON p.codigo = e.pais_codigo
WHERE NOT e.sintetico ORDER BY 1
"""),
}

# Rejilla de 24 columnas: (clave, columna, fila, ancho, alto). Lectura en Z: KPIs arriba, mapa y
# evolución en el centro, detalle abajo. 11 filas en total: cabe sin scroll en 1920×1080 a pantalla completa.
DISENO = [
    ("eventos", 0, 0, 5, 2), ("mag_max", 5, 0, 5, 2), ("fuertes", 10, 0, 5, 2),
    ("multifuente", 15, 0, 5, 2), ("disponibilidad", 20, 0, 4, 2),
    ("mapa", 0, 2, 13, 5), ("por_dia", 13, 2, 11, 5),
    ("magnitudes", 0, 7, 7, 4), ("paises", 7, 7, 7, 4), ("top", 14, 7, 10, 4),
]
# Filtrado cruzado: al pulsar un elemento del gráfico se rellena un filtro del dashboard.
CLICS = {"paises": {"p_pais": "País"}, "por_dia": {"p_fecha": "Día"}, "magnitudes": {"p_magnitud_min": "Magnitud"}}

ZONAS = ["En tierra", "En el mar", "América del Norte", "América del Sur", "Asia", "Europa", "Oceanía",
         "África", "Islas oceánicas", "Antártida"]


def lista(valores):
    return {"values_query_type": "list", "values_source_type": "static-list",
            "values_source_config": {"values": valores}}


PARAMETROS = [
    {"id": "p_dias", "name": "Días", "slug": "dias", "type": "number/=", "sectionId": "number", "default": [7]},
    {"id": "p_fecha", "name": "Fecha", "slug": "fecha", "type": "date/all-options", "sectionId": "date"},
    {"id": "p_zona", "name": "Zona", "slug": "zona", "type": "string/=", "sectionId": "string", **lista(ZONAS)},
    {"id": "p_pais", "name": "País", "slug": "pais", "type": "string/=", "sectionId": "string",
     "values_query_type": "list"},
    {"id": "p_fuente", "name": "Fuente", "slug": "fuente", "type": "string/=", "sectionId": "string",
     **lista(["usgs", "emsc"])},
    {"id": "p_magnitud_min", "name": "Magnitud mín.", "slug": "magnitud_min", "type": "number/>=",
     "sectionId": "number"},
    {"id": "p_profundidad", "name": "Profundidad", "slug": "profundidad", "type": "string/=", "sectionId": "string",
     **lista(["Superficial", "Intermedio", "Profundo"])},
    {"id": "p_umbral", "name": "Umbral fuerte", "slug": "umbral", "type": "number/=", "sectionId": "number",
     "default": [4.5]},
]
VARIABLES = {
    "dias": {"display-name": "Días", "default": "7", "param": "p_dias"},
    "umbral": {"display-name": "Umbral fuerte", "default": "4.5", "param": "p_umbral"},
    "fecha": {"display-name": "Fecha", "type": "dimension", "field": "ocurrencia", "param": "p_fecha"},
    "zona": {"display-name": "Zona", "type": "text", "required": False, "param": "p_zona"},
    "pais": {"display-name": "País", "type": "text", "required": False, "param": "p_pais"},
    "fuente": {"display-name": "Fuente", "type": "text", "required": False, "param": "p_fuente"},
    "magnitud_min": {"display-name": "Magnitud mín.", "type": "number", "required": False,
                     "param": "p_magnitud_min"},
    "profundidad": {"display-name": "Profundidad", "type": "text", "required": False, "param": "p_profundidad"},
}


def etiquetas(consulta, campos):
    tags = {}
    for nombre, v in VARIABLES.items():
        if "{{" + nombre + "}}" in consulta:
            tag = {"id": f"tag-{nombre}", "name": nombre, "display-name": v["display-name"]}
            if v.get("type") == "dimension":
                tag.update({"type": "dimension", "dimension": ["field", campos[v["field"]], None],
                            "widget-type": "date/all-options", "required": False})
            else:
                tag.update({"type": v.get("type", "number"), "required": v.get("required", True)})
                if "default" in v:
                    tag["default"] = v["default"]
            tags[nombre] = tag
    return tags


def coleccion(nombre, padre=None):
    hijos = api("GET", "/api/collection/root/items?models=collection") if padre is None else \
        api("GET", f"/api/collection/{padre}/items?models=collection")
    previa = next((c for c in hijos["data"] if c["name"] == nombre), None)
    if previa:
        return previa["id"]
    return api("POST", "/api/collection", {"name": nombre, "parent_id": padre})["id"]


def items(col, modelo):
    return api("GET", f"/api/collection/{col}/items?models={modelo}")["data"]


def crear_dashboard(nombre_fuente, bd, raiz):
    col = coleccion(nombre_fuente, raiz)
    nombre = f"Observatorio sísmico · {nombre_fuente}"
    campos = campos_filtro_evento(bd)
    # Se conserva el dashboard (y así su URL y su enlace público); las preguntas se rehacen.
    previas = [c["id"] for c in items(col, "card")]
    tarjetas = {}
    for clave, p in PREGUNTAS.items():
        ajustes = dict(p.get("ajustes", {}))
        if p["display"] == "smartscalar":
            ajustes["scalar.field"] = "valor"
            ajustes["scalar.comparisons"] = p.get("comparaciones", [{"id": "c1", "type": "previousValue"}])
            fmt = {}
            if "sufijo" in p:
                fmt["suffix"] = p["sufijo"]
            if "decimales" in p:
                fmt["decimals"] = p["decimales"]
            ajustes["column_settings"] = {json.dumps(["name", "valor"]): fmt,
                                          json.dumps(["name", "Fin de la ventana"]): {"date_style": "D/M/YYYY",
                                                                                      "time_enabled": None}}
        tarjeta = api("POST", "/api/card", {
            "name": p["nombre"], "description": p.get("descripcion"), "display": p["display"],
            "collection_id": col, "visualization_settings": ajustes,
            "dataset_query": {"type": "native", "database": bd,
                              "native": {"query": p["sql"].strip(),
                                         "template-tags": etiquetas(p["sql"], campos)}},
        })
        tarjetas[clave] = tarjeta["id"]

    descripcion = ("Para el responsable del observatorio: cuánta actividad hubo, si pasó algo importante y "
                   "si la recogida de datos funcionó. Los indicadores comparan la ventana con la anterior "
                   "(y la disponibilidad con su objetivo del 99 %). Filtra por periodo, zona, país, fuente, "
                   "magnitud y profundidad, o pulsa en los gráficos.")
    # El desplegable «País» toma sus valores de la pregunta auxiliar.
    parametros = [dict(p) for p in PARAMETROS]
    for p in parametros:
        if p["id"] == "p_pais":
            p.update({"values_source_type": "card",
                      "values_source_config": {"card_id": tarjetas["lista_paises"],
                                               "value_field": ["field", "País", {"base-type": "type/Text"}]}})
    dash = next((d for d in items(col, "dashboard") if d["name"] == nombre), None) or         api("POST", "/api/dashboard", {"name": nombre, "collection_id": col, "parameters": parametros})
    dashcards = []
    for i, (clave, col_, fila, ancho, alto) in enumerate(DISENO, start=1):
        p = PREGUNTAS[clave]
        mapeos = [{"parameter_id": VARIABLES[v]["param"], "card_id": tarjetas[clave],
                   "target": [("dimension" if VARIABLES[v].get("type") == "dimension" else "variable"),
                              ["template-tag", v]]} for v in etiquetas(p["sql"], campos)]
        ajustes = {}
        if clave in CLICS:
            ajustes["click_behavior"] = {"type": "crossfilter", "parameterMapping": {
                par: {"id": par, "source": {"type": "column", "id": columna, "name": columna},
                      "target": {"type": "parameter", "id": par}}
                for par, columna in CLICS[clave].items()}}
        dashcards.append({"id": -i, "card_id": tarjetas[clave], "col": col_, "row": fila,
                          "size_x": ancho, "size_y": alto, "parameter_mappings": mapeos,
                          "visualization_settings": ajustes})
    api("PUT", f"/api/dashboard/{dash['id']}", {"dashcards": dashcards, "parameters": parametros,
                                                 "width": "full", "description": descripcion})
    for card in previas:
        api("PUT", f"/api/card/{card}", {"archived": True})
        api("DELETE", f"/api/card/{card}", permitir=(404, 405))
    publico = api("POST", f"/api/dashboard/{dash['id']}/public_link")
    return dash["id"], publico["uuid"]


def main():
    esperar_metabase()
    iniciar_sesion()
    raiz = coleccion(COLECCION_RAIZ)
    for nombre, detalles in fuentes():
        bd = registrar_bd(nombre, detalles)
        dash, uuid = crear_dashboard(nombre, bd, raiz)
        print(f"[{nombre}] dashboard {dash}: {SITE_URL}/dashboard/{dash}  ·  público: {SITE_URL}/public/dashboard/{uuid}")


if __name__ == "__main__":
    main()
