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
# Los filtros opcionales permiten cruzar ventanas temporales con país, fuente y características.
BASE = """
WITH corte AS (
    SELECT max(ocurrencia) AS t
    FROM live.evento_actual
    WHERE NOT sintetico [[AND {{fecha}}]]
),
ev AS (
    SELECT live.evento_actual.*,
           CASE WHEN ocurrencia > c.t - make_interval(days => {{dias}}) THEN 'actual'
                WHEN ocurrencia > c.t - make_interval(days => 2 * {{dias}}) THEN 'anterior' END AS periodo,
           c.t AS corte
    FROM live.evento_actual CROSS JOIN corte c
    WHERE NOT sintetico
      [[AND {{fecha}}]]
      [[AND {{pais}}]]
      [[AND lower({{fuente}}) = ANY(fuentes)]]
      [[AND magnitud >= {{magnitud_min}}]]
      [[AND profundidad <= {{profundidad_max}}]]
)
"""


def kpi(expr):
    """Dos filas (ventana anterior, ventana actual) para que Metabase muestre la variación."""
    return BASE + f"""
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
        nombre="Mág. máx.", display="smartscalar", sql=kpi("round(max(magnitud)::numeric, 1)"),
        descripcion="Mayor magnitud registrada en la ventana.", decimales=1),
    "fuertes": dict(
        nombre="Fuertes", display="smartscalar",
        sql=kpi("count(*) FILTER (WHERE magnitud >= {{umbral}})"),
        descripcion="Eventos con magnitud igual o superior al umbral del filtro."),
    "multifuente": dict(
        nombre="Multifuente", display="smartscalar",
        sql=kpi("round(100.0 * avg((cardinality(fuentes) > 1)::int), 1)"),
        descripcion="% de eventos que informan a la vez USGS y EMSC.", sufijo=" %", decimales=1),
    "disponibilidad": dict(
        nombre="Disp.", display="smartscalar",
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
        descripcion="% de consultas a los feeds (USGS y EMSC) sin error; objetivo: 99 %.",
        sufijo=" %", decimales=2),
    "por_dia": dict(
        nombre="Eventos por día", display="bar",
        sql=BASE + """
SELECT to_char(date_trunc('day', ocurrencia), 'DD/MM') AS "Día",
       CASE WHEN periodo = 'actual' THEN 'Ventana actual' ELSE 'Antes' END AS "Periodo",
       count(*) AS "Eventos"
FROM ev GROUP BY date_trunc('day', ocurrencia), 2 ORDER BY date_trunc('day', ocurrencia)
""",
        descripcion="Solo aparecen los días con recogida de datos.",
        ajustes={"graph.dimensions": ["Día", "Periodo"], "graph.metrics": ["Eventos"],
                 "stackable.stack_type": "stacked", "graph.x_axis.scale": "ordinal",
                 "graph.x_axis.title_text": "", "graph.y_axis.title_text": "Eventos",
                 "graph.show_values": True,
                 "series_settings": {"Ventana actual": {"color": AZUL}, "Antes": {"color": GRIS}}}),
    "magnitudes": dict(
        nombre="Magnitudes por tramo", display="bar",
        sql=BASE + """
SELECT floor(magnitud * 2) / 2 AS "Magnitud",
       CASE WHEN magnitud >= {{umbral}} THEN 'Sobre el umbral' ELSE 'Bajo el umbral' END AS "Clase",
       count(*) AS "Eventos"
FROM ev WHERE periodo = 'actual' AND magnitud IS NOT NULL GROUP BY 1, 2 ORDER BY 1
""",
        descripcion="Eventos por tramos de 0,5 de magnitud. En naranja, los que superan el umbral.",
        ajustes={"graph.dimensions": ["Magnitud", "Clase"], "graph.metrics": ["Eventos"],
                 "stackable.stack_type": "stacked", "graph.x_axis.scale": "ordinal",
                 "graph.x_axis.title_text": "Magnitud (tramos de 0,5)", "graph.y_axis.title_text": "Eventos",
                 "series_settings": {"Bajo el umbral": {"color": AZUL}, "Sobre el umbral": {"color": NARANJA}}}),
    "paises": dict(
        nombre="Eventos por país", display="row",
        sql=BASE + """
SELECT pais_nombre AS "País", count(*) AS "Eventos"
FROM ev WHERE periodo = 'actual' AND pais_nombre <> 'Sin país asignado'
GROUP BY 1 ORDER BY 2 DESC LIMIT 10
""",
        descripcion="Los eventos en el mar u océano ('Sin país asignado') quedan fuera del ranking.",
        ajustes={"graph.dimensions": ["País"], "graph.metrics": ["Eventos"], "graph.show_values": True,
                 "series_settings": {"Eventos": {"color": AZUL}}}),
    "top": dict(
        nombre="Eventos más fuertes", display="table",
        sql=BASE + """
SELECT ev.ocurrencia AS "Fecha (UTC)", round(ev.magnitud::numeric, 1) AS "Magnitud",
       round(ev.profundidad::numeric) AS "Prof. (km)", coalesce(l.lugar, ev.pais_nombre) AS "Lugar",
       upper(array_to_string(ev.fuentes, ' + ')) AS "Fuentes"
FROM ev
LEFT JOIN LATERAL (
    SELECT i.lugar FROM fusion.informe i
    WHERE i.canonico = ev.event_id AND i.lugar IS NOT NULL
    ORDER BY (i.fuente = 'usgs') DESC LIMIT 1
) l ON true
WHERE ev.periodo = 'actual' AND ev.magnitud IS NOT NULL
ORDER BY ev.magnitud DESC LIMIT 10
""",
        ajustes={"column_settings": {json.dumps(["name", "Magnitud"]): {"decimals": 1}}}),
}

# Rejilla de 24 columnas: (clave, columna, fila, ancho, alto). Lectura en Z: KPIs arriba.
DISENO = [
    ("eventos", 0, 0, 5, 3), ("mag_max", 5, 0, 5, 3), ("fuertes", 10, 0, 5, 3),
    ("multifuente", 15, 0, 5, 3), ("disponibilidad", 20, 0, 4, 3),
    ("por_dia", 0, 3, 14, 7), ("magnitudes", 14, 3, 10, 7),
    ("paises", 0, 10, 10, 8), ("top", 10, 10, 14, 8),
]

PARAMETROS = [
    {"id": "p_dias", "name": "Ventana (días)", "slug": "dias", "type": "number/=",
     "sectionId": "number", "default": [7]},
    {"id": "p_umbral", "name": "Umbral de magnitud", "slug": "umbral", "type": "number/=",
     "sectionId": "number", "default": [4.5]},
    {"id": "p_fecha", "name": "Fecha de ocurrencia", "slug": "fecha", "type": "date/range",
     "sectionId": "date"},
    {"id": "p_pais", "name": "País", "slug": "pais", "type": "category",
     "sectionId": "string"},
    {"id": "p_fuente", "name": "Fuente (usgs/emsc)", "slug": "fuente", "type": "string/=",
     "sectionId": "string"},
    {"id": "p_magnitud_min", "name": "Magnitud mínima", "slug": "magnitud_min",
     "type": "number/>=", "sectionId": "number"},
    {"id": "p_profundidad_max", "name": "Profundidad máxima (km)", "slug": "profundidad_max",
     "type": "number/<=", "sectionId": "number"},
]
VARIABLES = {
    "dias": {"display-name": "Ventana (días)", "default": "7", "param": "p_dias"},
    "umbral": {"display-name": "Umbral de magnitud", "default": "4.5", "param": "p_umbral"},
    "fecha": {"display-name": "Fecha de ocurrencia", "type": "dimension", "field": "ocurrencia",
              "param": "p_fecha"},
    "pais": {"display-name": "País", "type": "dimension", "field": "pais_nombre",
             "param": "p_pais"},
    "fuente": {"display-name": "Fuente (usgs/emsc)", "type": "text", "required": False,
               "param": "p_fuente"},
    "magnitud_min": {"display-name": "Magnitud mínima", "type": "number", "required": False,
                     "param": "p_magnitud_min"},
    "profundidad_max": {"display-name": "Profundidad máxima (km)", "type": "number",
                        "required": False, "param": "p_profundidad_max"},
}


def etiquetas(consulta, campos):
    tags = {}
    for nombre, v in VARIABLES.items():
        if "{{" + nombre + "}}" in consulta:
            tag = {"id": f"tag-{nombre}", "name": nombre, "display-name": v["display-name"]}
            if v.get("type") == "dimension":
                tag.update({"type": "dimension", "dimension": ["field", campos[v["field"]], None],
                            "required": False})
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
            if p.get("comparar", True):
                ajustes["scalar.comparisons"] = [{"id": "c1", "type": "previousValue"}]
            fmt = {}
            if "sufijo" in p:
                fmt["suffix"] = p["sufijo"]
            if "decimales" in p:
                fmt["decimals"] = p["decimales"]
            if fmt:
                ajustes["column_settings"] = {json.dumps(["name", "valor"]): fmt}
        tarjeta = api("POST", "/api/card", {
            "name": p["nombre"], "description": p.get("descripcion"), "display": p["display"],
            "collection_id": col, "visualization_settings": ajustes,
            "dataset_query": {"type": "native", "database": bd,
                              "native": {"query": p["sql"].strip(),
                                         "template-tags": etiquetas(p["sql"], campos)}},
        })
        tarjetas[clave] = tarjeta["id"]

    descripcion = ("Explora la actividad sísmica por fecha, país, fuente, magnitud y profundidad. "
                   "Los indicadores comparan la ventana seleccionada con la anterior.")
    dash = next((d for d in items(col, "dashboard") if d["name"] == nombre), None) or         api("POST", "/api/dashboard", {"name": nombre, "collection_id": col, "parameters": PARAMETROS})
    dashcards = []
    for i, (clave, col_, fila, ancho, alto) in enumerate(DISENO, start=1):
        p = PREGUNTAS[clave]
        mapeos = [{"parameter_id": VARIABLES[v]["param"], "card_id": tarjetas[clave],
                   "target": [("dimension" if VARIABLES[v].get("type") == "dimension" else "variable"),
                              ["template-tag", v]]} for v in etiquetas(p["sql"], campos)]
        dashcards.append({"id": -i, "card_id": tarjetas[clave], "col": col_, "row": fila,
                          "size_x": ancho, "size_y": alto, "parameter_mappings": mapeos,
                          "visualization_settings": {}})
    api("PUT", f"/api/dashboard/{dash['id']}", {"dashcards": dashcards, "parameters": PARAMETROS,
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
