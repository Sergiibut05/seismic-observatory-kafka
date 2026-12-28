"""SQL de las predicciones de réplica (feature 014).

Todas las lecturas están acotadas: historial y resultado por fecha, banda de latitud y M >= 4,5, y
los candidatos por páginas. Nunca se carga `live.evento_actual` entera. Las magnitudes de las
consultas son constantes del código (así el planificador puede usar el índice parcial); los demás
valores van siempre como parámetros.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from psycopg.types.json import Jsonb

from observatorio.common.db import Database
from observatorio.replicas.variables import (
    HISTORIAL_DIAS,
    MAG_EVALUADA,
    MAG_REPLICA,
    RADIO_KM,
    SEPARACION_S,
    VENTANA_S,
    Sismo,
)

LOTE = 200
TIEMPO_CONSULTA = 15.0
VENTANA = timedelta(seconds=VENTANA_S)
SEPARACION = timedelta(seconds=SEPARACION_S)
HISTORIAL = timedelta(days=HISTORIAL_DIAS)
# Un grado de latitud mide al menos 110,5 km en cualquier punto. La banda de latitud no necesita tratar
# el meridiano 180 ni los polos, donde una caja de longitud perdería vecinos; la distancia exacta la
# calcula `variables`. Con el margen, la banda siempre contiene el círculo entero.
BANDA_LATITUD = RADIO_KM / 110.0 + 0.05

_MAG_EVALUADA = f"{float(MAG_EVALUADA)!r}"
_MAG_REPLICA = f"{float(MAG_REPLICA)!r}"

_DDL = (
    "CREATE SCHEMA IF NOT EXISTS ml",
    """
    CREATE TABLE IF NOT EXISTS ml.prediccion (
        event_id          text              PRIMARY KEY CHECK (event_id <> ''),
        modelo_version    text              NOT NULL,
        origen            text              NOT NULL CHECK (origen IN ('directo', 'retrospectiva')),
        ocurrencia        timestamptz       NOT NULL,
        emitida_en        timestamptz       NOT NULL,
        magnitud          double precision  NOT NULL,
        profundidad       double precision,
        latitud           double precision  NOT NULL,
        longitud          double precision  NOT NULL,
        lugar             text,
        pais_nombre       text              NOT NULL,
        principal         boolean           NOT NULL,
        probabilidad      double precision  NOT NULL CHECK (probabilidad >= 0 AND probabilidad <= 1),
        variables         jsonb             NOT NULL,
        factores          jsonb             NOT NULL,
        vence_en          timestamptz       NOT NULL,
        verificada_en     timestamptz,
        hubo_replica      boolean,
        magnitud_replica  double precision,
        CONSTRAINT prediccion_verificacion_coherente CHECK (
            (verificada_en IS NULL) = (hubo_replica IS NULL)
            AND (magnitud_replica IS NULL OR hubo_replica IS TRUE))
    )
    """,
    "CREATE INDEX IF NOT EXISTS prediccion_ocurrencia_idx ON ml.prediccion (ocurrencia DESC, event_id)",
    "CREATE INDEX IF NOT EXISTS prediccion_pendiente_idx ON ml.prediccion (ocurrencia) WHERE verificada_en IS NULL",
    "CREATE INDEX IF NOT EXISTS evento_actual_fuertes_idx "
    "ON live.evento_actual (ocurrencia, latitud) WHERE magnitud >= 4.5 AND NOT sintetico",
    "INSERT INTO ingesta.version_esquema (version, nombre) VALUES (7, 'replicas') ON CONFLICT (version) DO NOTHING",
)

SQL_PRIMERA_OCURRENCIA = "SELECT min(ocurrencia) FROM live.evento_actual WHERE NOT sintetico"

SQL_CANDIDATOS = (
    "SELECT e.event_id, e.updated, e.ocurrencia, e.magnitud, e.profundidad, e.latitud, e.longitud, e.pais_nombre "
    "FROM live.evento_actual e "
    f"WHERE e.magnitud >= {_MAG_EVALUADA} AND NOT e.sintetico "
    "AND e.ocurrencia >= %s AND e.ocurrencia < %s "
    "AND (e.ocurrencia, e.event_id) > (%s, %s) "
    "AND NOT EXISTS (SELECT 1 FROM ml.prediccion p WHERE p.event_id = e.event_id) "
    "ORDER BY e.ocurrencia, e.event_id LIMIT %s"
)

SQL_SISMOS = (
    "SELECT ocurrencia, latitud, longitud, magnitud, profundidad FROM live.evento_actual "
    f"WHERE magnitud >= {_MAG_REPLICA} AND NOT sintetico "
    "AND ocurrencia >= %s AND ocurrencia <= %s AND latitud >= %s AND latitud <= %s "
    "ORDER BY ocurrencia"
)

SQL_PREDICCIONES_CERCANAS = (
    "SELECT latitud, longitud FROM ml.prediccion WHERE ocurrencia >= %s AND ocurrencia <= %s"
)

# La versión con la que se predice: la vigente en `evento_actual`, nunca una posterior.
SQL_LUGAR = (
    "SELECT original #>> '{event,properties,place}' FROM live.versiones_evento "
    "WHERE event_id = %s AND updated <= %s ORDER BY updated DESC LIMIT 1"
)

SQL_INSERTAR = (
    "INSERT INTO ml.prediccion (event_id, modelo_version, origen, ocurrencia, emitida_en, magnitud, profundidad, "
    "latitud, longitud, lugar, pais_nombre, principal, probabilidad, variables, factores, vence_en) "
    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
    "ON CONFLICT (event_id) DO NOTHING"
)

# La misma definición de ingesta correcta que `api/consultas.py` (SQL_ULTIMA_INGESTA), hasta un instante.
SQL_INGESTA_HASTA = (
    "SELECT acabada_en FROM ingesta.consultas "
    "WHERE http_status IN (200, 204) AND error IS NULL AND acabada_en <= %s ORDER BY id DESC LIMIT 1"
)

SQL_VENCIDAS = (
    "SELECT event_id, ocurrencia, vence_en, magnitud, profundidad, latitud, longitud FROM ml.prediccion "
    "WHERE verificada_en IS NULL AND ocurrencia <= %s AND (ocurrencia, event_id) > (%s, %s) "
    "ORDER BY ocurrencia, event_id LIMIT %s"
)

# El mayor silencio del catálogo dentro de la ventana, contando sus dos extremos.
SQL_MAYOR_HUECO = (
    "SELECT max(siguiente - instante) FROM ("
    "SELECT instante, lead(instante) OVER (ORDER BY instante) AS siguiente FROM ("
    "SELECT ocurrencia AS instante FROM live.evento_actual "
    "WHERE NOT sintetico AND ocurrencia > %s AND ocurrencia < %s "
    "UNION ALL SELECT %s::timestamptz UNION ALL SELECT %s::timestamptz) i) h"
)

SQL_VERIFICAR = (
    "UPDATE ml.prediccion SET verificada_en = %s, hubo_replica = %s, magnitud_replica = %s "
    "WHERE event_id = %s AND verificada_en IS NULL"
)


@dataclass(frozen=True)
class Candidato:
    event_id: str
    updated: datetime
    ocurrencia: datetime
    sismo: Sismo
    pais_nombre: str


@dataclass(frozen=True)
class Vencida:
    event_id: str
    ocurrencia: datetime
    vence_en: datetime
    sismo: Sismo


@dataclass(frozen=True)
class Prediccion:
    modelo_version: str
    origen: str
    emitida_en: datetime
    lugar: str | None
    principal: bool
    probabilidad: float
    variables: dict[str, float]
    factores: list[dict]


def _sismo(ocurrencia: datetime, latitud: float, longitud: float, magnitud: float, profundidad: float | None) -> Sismo:
    return Sismo(
        t=ocurrencia.timestamp(), latitud=latitud, longitud=longitud, magnitud=magnitud, profundidad=profundidad
    )


async def asegurar_modelo(db: Database) -> None:
    """Crea la tabla y los índices que un volumen antiguo no tiene (db/init solo corre en uno nuevo)."""
    async with db.transaccion(timeout=60) as conn:
        for sentencia in _DDL:
            await conn.execute(sentencia)


async def primera_ocurrencia(db: Database) -> datetime | None:
    filas = await db.consultar(SQL_PRIMERA_OCURRENCIA, timeout=TIEMPO_CONSULTA)
    return filas[0][0] if filas else None


async def leer_candidatos(
    db: Database, desde: datetime, hasta: datetime, cursor: tuple[datetime, str] | None = None, lote: int = LOTE
) -> list[Candidato]:
    """Sismos evaluables de `[desde, hasta)` sin predicción, del más antiguo al más reciente."""
    instante, event_id = cursor or (desde, "")
    filas = await db.consultar(SQL_CANDIDATOS, (desde, hasta, instante, event_id, lote), timeout=TIEMPO_CONSULTA)
    return [
        Candidato(event_id, updated, ocurrencia, _sismo(ocurrencia, lat, lon, magnitud, profundidad), pais)
        for event_id, updated, ocurrencia, magnitud, profundidad, lat, lon, pais in filas
    ]


async def _leer_sismos(db: Database, desde: datetime, hasta: datetime, latitud: float) -> list[Sismo]:
    filas = await db.consultar(
        SQL_SISMOS, (desde, hasta, latitud - BANDA_LATITUD, latitud + BANDA_LATITUD), timeout=TIEMPO_CONSULTA
    )
    return [_sismo(*fila) for fila in filas]


async def leer_historial(db: Database, ocurrencia: datetime, latitud: float) -> list[Sismo]:
    """M >= 4,5 de los 30 días previos: nada posterior a `ocurrencia` - 30 s puede entrar."""
    return await _leer_sismos(db, ocurrencia - HISTORIAL, ocurrencia - SEPARACION, latitud)


async def leer_posteriores(db: Database, ocurrencia: datetime, latitud: float) -> list[Sismo]:
    """M >= 4,5 de las 24 h siguientes, para comprobar el resultado."""
    return await _leer_sismos(db, ocurrencia, ocurrencia + VENTANA, latitud)


async def posiciones_predichas(db: Database, ocurrencia: datetime) -> list[tuple[float, float]]:
    """Coordenadas de las predicciones a <= 30 s: posibles informes del mismo terremoto."""
    return await db.consultar(
        SQL_PREDICCIONES_CERCANAS, (ocurrencia - SEPARACION, ocurrencia + SEPARACION), timeout=TIEMPO_CONSULTA
    )


async def leer_lugar(db: Database, event_id: str, updated: datetime) -> str | None:
    filas = await db.consultar(SQL_LUGAR, (event_id, updated), timeout=TIEMPO_CONSULTA)
    return (filas[0][0] or None) if filas else None


async def guardar_prediccion(db: Database, candidato: Candidato, prediccion: Prediccion) -> bool:
    """Inserta la predicción; `False` si ya existía. Una predicción no se reescribe jamás."""
    sismo = candidato.sismo
    async with db.transaccion() as conn:
        cursor = await conn.execute(
            SQL_INSERTAR,
            (
                candidato.event_id,
                prediccion.modelo_version,
                prediccion.origen,
                candidato.ocurrencia,
                prediccion.emitida_en,
                sismo.magnitud,
                sismo.profundidad,
                sismo.latitud,
                sismo.longitud,
                prediccion.lugar,
                candidato.pais_nombre,
                prediccion.principal,
                prediccion.probabilidad,
                Jsonb(prediccion.variables),
                Jsonb(prediccion.factores),
                candidato.ocurrencia + VENTANA,
            ),
        )
        return cursor.rowcount == 1


async def ingesta_correcta_hasta(db: Database, instante: datetime) -> datetime | None:
    """Última consulta correcta a una fuente que acabó en `instante` o antes."""
    filas = await db.consultar(SQL_INGESTA_HASTA, (instante,), timeout=TIEMPO_CONSULTA)
    return filas[0][0] if filas else None


async def leer_vencidas(
    db: Database, hasta: datetime, cursor: tuple[datetime, str] | None = None, lote: int = LOTE
) -> list[Vencida]:
    """Predicciones sin verificar de sismos ocurridos en `hasta` o antes."""
    instante, event_id = cursor or (datetime(1970, 1, 1, tzinfo=timezone.utc), "")
    filas = await db.consultar(SQL_VENCIDAS, (hasta, instante, event_id, lote), timeout=TIEMPO_CONSULTA)
    return [
        Vencida(event_id, ocurrencia, vence_en, _sismo(ocurrencia, lat, lon, magnitud, profundidad))
        for event_id, ocurrencia, vence_en, magnitud, profundidad, lat, lon in filas
    ]


async def mayor_hueco(db: Database, desde: datetime, hasta: datetime) -> timedelta:
    filas = await db.consultar(SQL_MAYOR_HUECO, (desde, hasta, desde, hasta), timeout=TIEMPO_CONSULTA)
    return filas[0][0] if filas and filas[0][0] is not None else hasta - desde


async def guardar_verificacion(
    db: Database, event_id: str, verificada_en: datetime, hubo: bool, magnitud: float | None
) -> bool:
    """Cierra una predicción pendiente; `False` si otro proceso ya la cerró."""
    async with db.transaccion() as conn:
        cursor = await conn.execute(SQL_VERIFICAR, (verificada_en, hubo, magnitud if hubo else None, event_id))
        return cursor.rowcount == 1
