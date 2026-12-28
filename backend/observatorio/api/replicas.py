"""`GET /replicas` y `GET /replicas/resumen` (feature 014): predicciones de réplica y su balance.

Solo lectura de `ml.prediccion`. Si la tabla aún no existe (servicio sin arrancar) la respuesta es
vacía; si la base no responde, 503, como el resto de la API.
"""

import logging
from collections.abc import Callable
from datetime import datetime

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from observatorio.api.filtros import FiltroInvalido, valores_unicos
from observatorio.api.rutas import ahora_utc, ejecutar
from observatorio.common.db import Database
from observatorio.common.logging import registrar
from observatorio.common.retry import motivo_de
from observatorio.common.tiempo import iso_utc
from observatorio.replicas.modelo import Modelo
from observatorio.replicas.variables import MAG_EVALUADA, MAG_REPLICA, RADIO_KM, VENTANA_S

_log = logging.getLogger("observatorio.api")

LIMITE_DEFECTO = 20
LIMITE_MAXIMO = 100
TRAMOS = 5
ORIGENES = ("directo", "retrospectiva")
AVISO = "Estimación estadística experimental. No es una alerta ni predice terremotos."
DEFINICION = {
    "magnitud_sismo": MAG_EVALUADA,
    "magnitud_replica": MAG_REPLICA,
    "radio_km": int(RADIO_KM),
    "horas": VENTANA_S // 3600,
}

# Primero `to_regclass`: consultar una tabla inexistente cerraría la conexión compartida.
SQL_EXISTE = "SELECT to_regclass('ml.prediccion') IS NOT NULL"
SQL_TOTAL = "SELECT count(*) FROM ml.prediccion"
SQL_LISTA = (
    "SELECT event_id, ocurrencia, emitida_en, vence_en, origen, magnitud, profundidad, latitud, longitud, lugar, "
    "pais_nombre, principal, probabilidad, factores, hubo_replica, magnitud_replica "
    "FROM ml.prediccion ORDER BY ocurrencia DESC, event_id ASC LIMIT %s"
)
SQL_BALANCE = (
    "SELECT origen, count(*) FILTER (WHERE hubo_replica IS NOT NULL), count(*) FILTER (WHERE hubo_replica IS NULL), "
    "coalesce(sum(probabilidad) FILTER (WHERE hubo_replica IS NOT NULL), 0), "
    "count(*) FILTER (WHERE hubo_replica), "
    "avg(power(probabilidad - hubo_replica::int, 2)) "
    "FROM ml.prediccion GROUP BY origen"
)
# Tramos [0, 0,2) … [0,8, 1]: `least` mete en el último la probabilidad 1 exacta.
SQL_CALIBRACION = (
    f"SELECT least(width_bucket(probabilidad, 0, 1, {TRAMOS}), {TRAMOS}), count(*), avg(probabilidad), "
    "avg(hubo_replica::int) FROM ml.prediccion WHERE hubo_replica IS NOT NULL GROUP BY 1"
)


def _limite(peticion: Request) -> int:
    texto = valores_unicos(peticion.query_params.multi_items(), frozenset({"limite"})).get("limite")
    if texto is None:
        return LIMITE_DEFECTO
    if not (texto.isascii() and texto.isdigit() and len(texto) <= 3 and 1 <= int(texto) <= LIMITE_MAXIMO):
        raise FiltroInvalido("limite")
    return int(texto)


def _decimal(valor, cifras: int = 4) -> float | None:
    return None if valor is None else round(float(valor), cifras)


def estado_de(hubo_replica: bool | None) -> str:
    if hubo_replica is None:
        return "pendiente"
    return "cumplida" if hubo_replica else "no_cumplida"


def datos_modelo(modelo: Modelo | None) -> dict | None:
    if modelo is None:
        return None
    metricas = modelo.metricas
    return {
        "version": modelo.version,
        "entrenado_hasta": modelo.entrenado_hasta,
        "brier": metricas.get("brier"),
        "auc": metricas.get("auc"),
        "auc_principales": metricas.get("auc_principales"),
    }


def balance(fila: tuple | None) -> dict:
    """`(verificadas, pendientes, esperadas, observadas, brier)` de un origen → bloque del resumen."""
    verificadas, pendientes, esperadas, observadas, brier = fila or (0, 0, 0.0, 0, None)
    return {
        "verificadas": verificadas,
        "pendientes": pendientes,
        "esperadas": _decimal(esperadas, 2),
        "observadas": observadas,
        "tasa_esperada": _decimal(esperadas / verificadas) if verificadas else None,
        "tasa_observada": _decimal(observadas / verificadas) if verificadas else None,
        "brier": _decimal(brier),
    }


def calibracion(filas: list[tuple]) -> list[dict]:
    """Los 5 tramos, también los vacíos; sin ninguna predicción verificada, lista vacía."""
    if not filas:
        return []
    por_tramo = {tramo: (n, esperada, observada) for tramo, n, esperada, observada in filas}
    tramos = []
    for i in range(1, TRAMOS + 1):
        n, esperada, observada = por_tramo.get(i, (0, None, None))
        tramos.append(
            {
                "desde": round((i - 1) / TRAMOS, 2),
                "hasta": round(i / TRAMOS, 2),
                "n": n,
                "esperada": _decimal(esperada),
                "observada": _decimal(observada),
            }
        )
    return tramos


def _cargar_modelo(logger: logging.Logger) -> Modelo | None:
    """La ficha del modelo es informativa: si no se puede leer, el resto de la API sigue funcionando."""
    try:
        return Modelo.cargar()
    except Exception as exc:
        registrar(logger, "error", nivel="ERROR", component="modelo", reason=motivo_de(exc))
        return None


def crear_router_replicas(
    db: Database, reloj: Callable[[], datetime] = ahora_utc, logger: logging.Logger = _log
) -> APIRouter:
    router = APIRouter()
    # Solo se guarda la ficha: la API no predice y no necesita la tasa de fondo en memoria.
    ficha = datos_modelo(_cargar_modelo(logger))

    async def existe() -> bool:
        filas = await ejecutar(db, SQL_EXISTE)
        return bool(filas and filas[0][0])

    @router.get("/replicas")
    async def replicas(peticion: Request) -> JSONResponse:
        limite = _limite(peticion)
        filas, total = [], 0
        if await existe():
            total = (await ejecutar(db, SQL_TOTAL))[0][0]
            filas = await ejecutar(db, SQL_LISTA, [limite])
        return JSONResponse(
            {
                "modelo": ficha,
                "definicion": DEFINICION,
                "aviso": AVISO,
                "predicciones": [
                    {
                        "event_id": event_id,
                        "ocurrencia": iso_utc(ocurrencia),
                        "emitida_en": iso_utc(emitida_en),
                        "vence_en": iso_utc(vence_en),
                        "origen": origen,
                        "magnitud": magnitud,
                        "profundidad": profundidad,
                        "latitud": latitud,
                        "longitud": longitud,
                        "lugar": lugar,
                        "pais_nombre": pais_nombre,
                        "principal": principal,
                        "probabilidad": _decimal(probabilidad),
                        "factores": factores,
                        "estado": estado_de(hubo_replica),
                        "magnitud_replica": magnitud_replica,
                    }
                    for (
                        event_id, ocurrencia, emitida_en, vence_en, origen, magnitud, profundidad, latitud, longitud,
                        lugar, pais_nombre, principal, probabilidad, factores, hubo_replica, magnitud_replica,
                    ) in filas
                ],
                "total": total,
                "generated_at": iso_utc(reloj()),
            }
        )

    @router.get("/replicas/resumen")
    async def resumen(peticion: Request) -> JSONResponse:
        valores_unicos(peticion.query_params.multi_items(), frozenset())
        por_origen, tramos = {}, []
        if await existe():
            por_origen = {origen: tuple(resto) for origen, *resto in await ejecutar(db, SQL_BALANCE)}
            tramos = await ejecutar(db, SQL_CALIBRACION)
        return JSONResponse(
            {
                **{origen: balance(por_origen.get(origen)) for origen in ORIGENES},
                "calibracion": calibracion(tramos),
                "generated_at": iso_utc(reloj()),
            }
        )

    return router
