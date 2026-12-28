"""Servicio de réplicas (014): predice cada M >= 5,0 nuevo y comprueba solo las predicciones vencidas.

No consume de Kafka: lee el estado actual de PostgreSQL cada `REPLICAS_INTERVALO_SEGUNDOS`. Así una
revisión que sube un sismo de 4,9 a 5,1 también cuenta, y una parada del servicio no pierde nada.
"""

import asyncio
import logging
import math
from collections import Counter
from collections.abc import Callable
from datetime import date, datetime, time, timedelta, timezone

import psycopg

from observatorio.common.config import AjustesReplicas
from observatorio.common.db import Database, SinConexion
from observatorio.common.health import EstadoSalud, servidor_salud
from observatorio.common.logging import registrar
from observatorio.common.parada import esperar, evento_de_parada, hasta_parada
from observatorio.common.retry import esperas, motivo_de
from observatorio.common.supervisor import supervisar
from observatorio.replicas import persistencia as bd
from observatorio.replicas.modelo import Modelo
from observatorio.replicas.variables import RADIO_KM, calcular, distancia_km, es_principal, hubo_replica

_log = logging.getLogger("observatorio.replicas")

# Lo que el ciclo mira hacia atrás: lo que llegue más tarde solo lo recoge `--retro`.
VENTANA_DIRECTO = timedelta(hours=24)
RETRASO_DIRECTO = timedelta(hours=1)
VERIFICAR_TRAS = timedelta(hours=30)
# Tras un corte, lo recién descargado tarda en pasar por Kafka y la fusión: la ingesta posterior a
# `vence_en` solo cuenta cuando ya ha pasado este margen.
MARGEN_INGESTA = timedelta(hours=1)
# USGS + EMSC publican ~25 terremotos por hora y el mayor silencio real medido es de 34 minutos. Un hueco
# así dentro de la ventana significa que faltan datos (un corte de más de 24 h que el feed ya no cubre):
# decir «no hubo réplica» sería inventarlo. Se verifica cuando el relleno complete el catálogo.
HUECO_MAXIMO = timedelta(hours=3)


def ahora_utc() -> datetime:
    return datetime.now(timezone.utc)


def _es_del_sismo(exc: Exception) -> bool:
    """Error de un sismo concreto (se registra y se sigue) frente a uno de la base (se reintenta todo)."""
    if isinstance(exc, psycopg.Error):
        return isinstance(exc, (psycopg.DataError, psycopg.IntegrityError))
    return not isinstance(exc, (SinConexion, TimeoutError, OSError))


def _parar(parada: asyncio.Event | None) -> bool:
    return parada is not None and parada.is_set()


async def _es_duplicado(db: Database, candidato: bd.Candidato) -> bool:
    """Ya hay predicción de otro informe del mismo terremoto (<= 30 s y <= 100 km)."""
    sismo = candidato.sismo
    return any(
        distancia_km(sismo.latitud, sismo.longitud, latitud, longitud) <= RADIO_KM
        for latitud, longitud in await bd.posiciones_predichas(db, candidato.ocurrencia)
    )


async def predecir_uno(
    db: Database, modelo: Modelo, candidato: bd.Candidato, reloj: Callable[[], datetime], retro: bool, logger: logging.Logger
) -> str:
    """Predice un sismo con lo ocurrido antes de él. Devuelve `persistido` u `omitido`."""
    if await _es_duplicado(db, candidato):
        registrar(logger, "omitido", nivel="DEBUG", event_id=candidato.event_id, reason="duplicado")
        return "omitido"
    sismo = candidato.sismo
    historial = await bd.leer_historial(db, candidato.ocurrencia, sismo.latitud)
    valores = calcular(sismo, historial, modelo.fondo)
    probabilidad = float(modelo.probabilidad(valores))
    if not math.isfinite(probabilidad):
        raise ValueError("probabilidad no finita")
    lugar = await bd.leer_lugar(db, candidato.event_id, candidato.updated)
    emitida_en = reloj()
    directo = not retro and emitida_en - candidato.ocurrencia <= RETRASO_DIRECTO
    prediccion = bd.Prediccion(
        modelo_version=modelo.version,
        origen="directo" if directo else "retrospectiva",
        emitida_en=emitida_en,
        lugar=lugar,
        principal=bool(es_principal(sismo, historial)),
        probabilidad=probabilidad,
        variables=valores,
        factores=modelo.factores(valores),
    )
    if not await bd.guardar_prediccion(db, candidato, prediccion):
        return "omitido"
    registrar(
        logger,
        "persistido",
        nivel="DEBUG" if retro else "INFO",
        component="prediccion",
        event_id=candidato.event_id,
        magnitud=sismo.magnitud,
        probabilidad=round(probabilidad, 4),
        origen=prediccion.origen,
        principal=prediccion.principal,
        modelo=modelo.version,
    )
    return "persistido"


async def predecir(
    db: Database,
    modelo: Modelo,
    desde: datetime,
    hasta: datetime,
    *,
    reloj: Callable[[], datetime] = ahora_utc,
    retro: bool = False,
    parada: asyncio.Event | None = None,
    logger: logging.Logger = _log,
) -> Counter:
    """Predice los sismos evaluables de `[desde, hasta)` que faltan, por lotes y del más antiguo al último."""
    cuenta: Counter = Counter()
    cursor = None
    while not _parar(parada):
        candidatos = await bd.leer_candidatos(db, desde, hasta, cursor)
        for candidato in candidatos:
            if _parar(parada):
                return cuenta
            try:
                cuenta[await predecir_uno(db, modelo, candidato, reloj, retro, logger)] += 1
            except Exception as exc:
                if not _es_del_sismo(exc):
                    raise
                cuenta["error"] += 1
                registrar(
                    logger, "error", nivel="ERROR", component="prediccion", event_id=candidato.event_id,
                    reason=motivo_de(exc),
                )
        if len(candidatos) < bd.LOTE:
            break
        cursor = (candidatos[-1].ocurrencia, candidatos[-1].event_id)
        if retro:
            registrar(logger, "info", component="retro", hasta=cursor[0].isoformat(), predichas=cuenta["persistido"])
    return cuenta


async def verificar(
    db: Database,
    *,
    reloj: Callable[[], datetime] = ahora_utc,
    parada: asyncio.Event | None = None,
    logger: logging.Logger = _log,
    detallar: bool = True,
) -> Counter:
    """Comprueba las predicciones de hace 30 h o más, si el catálogo de su ventana está completo."""
    cuenta: Counter = Counter()
    ahora = reloj()
    ingesta = await bd.ingesta_correcta_hasta(db, ahora - MARGEN_INGESTA)
    cursor = None
    while not _parar(parada):
        vencidas = await bd.leer_vencidas(db, ahora - VERIFICAR_TRAS, cursor)
        for vencida in vencidas:
            if _parar(parada):
                return cuenta
            if ingesta is None or ingesta <= vencida.vence_en:
                cuenta["sin_ingesta"] += 1
                continue
            if await bd.mayor_hueco(db, vencida.ocurrencia, vencida.vence_en) > HUECO_MAXIMO:
                cuenta["sin_cobertura"] += 1
                continue
            posteriores = await bd.leer_posteriores(db, vencida.ocurrencia, vencida.sismo.latitud)
            hubo, magnitud = hubo_replica(vencida.sismo, posteriores)
            if not await bd.guardar_verificacion(db, vencida.event_id, reloj(), hubo, magnitud):
                continue
            cuenta["verificada"] += 1
            registrar(
                logger,
                "persistido",
                nivel="INFO" if detallar else "DEBUG",
                component="verificacion",
                event_id=vencida.event_id,
                hubo_replica=hubo,
                magnitud_replica=magnitud,
            )
        if len(vencidas) < bd.LOTE:
            break
        cursor = (vencidas[-1].ocurrencia, vencidas[-1].event_id)
    return cuenta


async def ciclo(
    db: Database,
    modelo: Modelo,
    *,
    reloj: Callable[[], datetime] = ahora_utc,
    parada: asyncio.Event | None = None,
    logger: logging.Logger = _log,
) -> tuple[Counter, Counter]:
    ahora = reloj()
    predichas = await predecir(db, modelo, ahora - VENTANA_DIRECTO, ahora, reloj=reloj, parada=parada, logger=logger)
    return predichas, await verificar(db, reloj=reloj, parada=parada, logger=logger)


async def _bucle(
    ajustes: AjustesReplicas,
    db: Database,
    modelo: Modelo,
    estado: EstadoSalud,
    parada: asyncio.Event,
    logger: logging.Logger = _log,
) -> None:
    config = ajustes.backoff
    secuencia, intento = esperas(config.inicial, config.factor, config.tope), 0
    esquema_listo = False
    en_espera = None
    while not parada.is_set():
        if not db.conectada:  # el supervisor reconecta con backoff
            await esperar(parada, 0.5)
            continue
        try:
            if not esquema_listo:
                await bd.asegurar_modelo(db)
                esquema_listo = True
                registrar(logger, "listo", component="esquema")
            _, verificadas = await ciclo(db, modelo, parada=parada, logger=logger)
        except Exception as exc:
            intento += 1
            espera = next(secuencia)
            estado.marcar("ciclo", False)
            registrar(
                logger, "reintento", nivel="WARNING", component="ciclo", attempt=intento, wait_s=espera,
                reason=motivo_de(exc),
            )
            await esperar(parada, espera)
            continue
        estado.marcar("ciclo", True)
        secuencia, intento = esperas(config.inicial, config.factor, config.tope), 0
        # Un aviso por cambio, no uno por minuto.
        pendientes = (verificadas["sin_ingesta"], verificadas["sin_cobertura"])
        if pendientes != en_espera and (any(pendientes) or en_espera is not None):
            registrar(
                logger, "info", nivel="WARNING" if any(pendientes) else "INFO", component="verificacion",
                action="en_espera", sin_ingesta=pendientes[0], sin_cobertura=pendientes[1],
            )
        en_espera = pendientes
        await esperar(parada, ajustes.intervalo_segundos)


def _cargar_modelo(logger: logging.Logger = _log) -> Modelo | None:
    try:
        modelo = Modelo.cargar()
    except Exception as exc:
        registrar(logger, "error", nivel="ERROR", component="modelo", reason=motivo_de(exc))
        return None
    registrar(logger, "listo", component="modelo", version=modelo.version)
    return modelo


async def ejecutar(ajustes: AjustesReplicas) -> None:
    estado = EstadoSalud(["modelo", "postgres", "ciclo"])
    parada = evento_de_parada()
    registrar(_log, "iniciado", component="replicas")
    servidor = await servidor_salud(estado, ajustes.health_port)
    db = Database.desde_ajustes(ajustes.postgres, ajustes.backoff, estado=estado)
    try:
        modelo = _cargar_modelo()
        if modelo is None:
            # Reiniciar no arregla un fichero roto: el contenedor queda vivo y «no sano».
            await parada.wait()
            return
        estado.marcar("modelo", True)

        async def abrir_db() -> Database:
            await db.conectar()
            return db

        async def sondear_db(base: Database) -> bool:
            return await base.sonda()

        tareas = {
            asyncio.create_task(
                supervisar(
                    abrir_db,
                    sondear_db,
                    "postgres",
                    estado,
                    ajustes,
                    cerrar=Database.cerrar,
                    logger=_log,
                    registrar_listo=False,  # Database.conectar ya escribe su `result=listo`
                )
            ),
            asyncio.create_task(_bucle(ajustes, db, modelo, estado, parada)),
        }
        espera_parada = asyncio.create_task(parada.wait())
        try:
            await asyncio.wait(tareas | {espera_parada}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for tarea in tareas | {espera_parada}:
                tarea.cancel()
            resultados = await asyncio.gather(*tareas, espera_parada, return_exceptions=True)
        for resultado in resultados:
            if isinstance(resultado, Exception):
                raise resultado
    finally:
        registrar(_log, "detenido", component="replicas")
        servidor.close()
        await db.cerrar()


async def rellenar(
    db: Database,
    modelo: Modelo,
    fecha: date,
    *,
    reloj: Callable[[], datetime] = ahora_utc,
    parada: asyncio.Event | None = None,
    logger: logging.Logger = _log,
) -> Counter:
    """Predicciones retrospectivas desde `fecha` hasta hace 24 h (lo posterior es del ciclo) y su verificación."""
    desde = datetime.combine(fecha, time(), timezone.utc)
    hasta = reloj() - VENTANA_DIRECTO
    primera = await bd.primera_ocurrencia(db)
    if primera is None:
        return Counter()
    if desde < primera + bd.HISTORIAL:
        # Con menos de 30 días de catálogo detrás, los recuentos de sismos previos serían falsos.
        desde = primera + bd.HISTORIAL
        registrar(
            logger, "info", nivel="WARNING", component="retro", action="inicio_ajustado",
            reason="historial_incompleto", desde=desde.isoformat(),
        )
    cuenta = await predecir(db, modelo, desde, hasta, reloj=reloj, retro=True, parada=parada, logger=logger)
    return cuenta + await verificar(db, reloj=reloj, parada=parada, logger=logger, detallar=False)


async def ejecutar_retro(ajustes: AjustesReplicas, fecha: date) -> int:
    """`--retro`: repetible (lo ya predicho se salta). Código de salida 0, o 1 si algo quedó sin hacer."""
    parada = evento_de_parada()
    registrar(_log, "iniciado", component="retro", desde=fecha.isoformat())
    modelo = _cargar_modelo()
    if modelo is None:
        return 1
    db = Database.desde_ajustes(ajustes.postgres, ajustes.backoff)
    config = ajustes.backoff
    secuencia, intento = esperas(config.inicial, config.factor, config.tope), 0
    try:
        while True:
            _, parado = await hasta_parada(db.conectar(), parada)
            if parado:
                return 1
            try:
                await bd.asegurar_modelo(db)
                cuenta = await rellenar(db, modelo, fecha, parada=parada)
                break
            except Exception as exc:
                intento += 1
                espera = next(secuencia)
                registrar(
                    _log, "reintento", nivel="WARNING", component="retro", attempt=intento, wait_s=espera,
                    reason=motivo_de(exc),
                )
                if await esperar(parada, espera):
                    return 1
        registrar(
            _log, "info", component="retro", action="terminado", completo=not parada.is_set(),
            predichas=cuenta["persistido"], omitidas=cuenta["omitido"], errores=cuenta["error"],
            verificadas=cuenta["verificada"], sin_ingesta=cuenta["sin_ingesta"], sin_cobertura=cuenta["sin_cobertura"],
        )
        return 1 if parada.is_set() or cuenta["error"] else 0
    finally:
        registrar(_log, "detenido", component="retro")
        await db.cerrar()
