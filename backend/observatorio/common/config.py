"""Configuración por variables de entorno (contracts/variables-entorno.md).

Cada servicio declara qué variables lee. Los mensajes de error nombran la variable y
nunca incluyen valores; la contraseña no aparece en `repr()` ni `str()`.
"""

import logging
import os
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

from observatorio.common.logging import configurar_logging, registrar
from observatorio.common.retry import Backoff

_NIVELES_LOG = ("DEBUG", "INFO", "WARNING", "ERROR")
FUENTES = ("usgs", "emsc")
EMSC_URL_BASE = "https://www.seismicportal.eu/fdsnws/event/1"


class ConfigError(Exception):
    """Configuración ausente o inválida. El mensaje nombra la variable, nunca su valor."""


def _texto(env: Mapping[str, str], nombre: str, defecto: str) -> str:
    # Una variable vacía equivale a ausente: Compose pasa `${VAR:-valor}` y puede quedar vacía.
    return env.get(nombre) or defecto


def _obligatoria(env: Mapping[str, str], nombre: str) -> str:
    valor = env.get(nombre)
    if not valor:
        raise ConfigError(f"falta la variable de entorno obligatoria {nombre}")
    return valor


def _entero(env: Mapping[str, str], nombre: str, defecto: int, minimo: int = 1, maximo: int | None = None) -> int:
    bruto = env.get(nombre) or str(defecto)
    try:
        valor = int(bruto)
    except ValueError:
        raise ConfigError(f"valor inválido en la variable {nombre}: debe ser un entero") from None
    if valor < minimo or (maximo is not None and valor > maximo):
        limite = f">= {minimo}" if maximo is None else f"entre {minimo} y {maximo}"
        raise ConfigError(f"valor inválido en la variable {nombre}: debe ser un entero {limite}")
    return valor


def _numero_positivo(env: Mapping[str, str], nombre: str, defecto: float) -> float:
    bruto = env.get(nombre) or str(defecto)
    try:
        valor = float(bruto)
    except ValueError:
        raise ConfigError(f"valor inválido en la variable {nombre}: debe ser un número") from None
    if not valor > 0 or valor == float("inf"):
        raise ConfigError(f"valor inválido en la variable {nombre}: debe ser un número > 0")
    return int(valor) if valor == int(valor) else valor


@dataclass(frozen=True)
class AjustesPostgres:
    host: str
    port: int
    user: str
    db: str
    password: str = field(repr=False)


@dataclass(frozen=True)
class AjustesComunes:
    log_level: str
    retry_initial_seconds: float
    retry_factor: float
    retry_max_seconds: float
    health_probe_interval_seconds: int
    probe_fallos_reinicio: int
    health_port: int

    @property
    def backoff(self) -> Backoff:
        return Backoff(self.retry_initial_seconds, self.retry_factor, self.retry_max_seconds)


@dataclass(frozen=True)
class AjustesProductor(AjustesComunes):
    kafka_bootstrap_servers: str
    topic_live: str
    topic_partitions: int
    topic_retention_ms: int
    smoke_timeout_seconds: int
    postgres: AjustesPostgres
    usgs_feed_url: str
    poll_interval_seconds: int
    http_timeout_seconds: int
    feed_dir: str
    feed_retention_hours: float
    topic_replay: str
    # 013: un productor por fuente, cada uno a su topic.
    fuente: str = "usgs"
    topic_fuente: str = "eventos.usgs"
    emsc_url_base: str = EMSC_URL_BASE

    def secretos(self) -> tuple[str, ...]:
        return (self.postgres.password,)


@dataclass(frozen=True)
class AjustesConsumidor(AjustesComunes):
    kafka_bootstrap_servers: str
    topic_live: str
    consumer_group: str
    catalogo_path: str
    postgres: AjustesPostgres
    topic_replay: str

    def secretos(self) -> tuple[str, ...]:
        return (self.postgres.password,)


@dataclass(frozen=True)
class AjustesFusion(AjustesComunes):
    """Servicio de fusión (013): PySpark lee los topics por fuente y escribe `eventos.live`."""

    kafka_bootstrap_servers: str
    topic_live: str
    patron_fuentes: str
    postgres: AjustesPostgres
    checkpoint_dir: str
    max_por_lote: int
    trigger_segundos: int
    spark_master: str
    jars_dir: str

    def secretos(self) -> tuple[str, ...]:
        return (self.postgres.password,)


ORIGEN_LOCAL = "http://localhost:4200"
# `https://host[:puerto]`: sin ruta, sin `/` final y sin comodín.
_ORIGEN_HTTPS = re.compile(r"https://[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?(:[0-9]{1,5})?")


@dataclass(frozen=True)
class AjustesApi(AjustesComunes):
    postgres: AjustesPostgres
    # Origen exacto del panel en Netlify; vacío = solo `http://localhost:4200`.
    cors_origen_netlify: str = ""
    datos_desactualizados_segundos: int = 300

    @property
    def origenes_cors(self) -> list[str]:
        return [ORIGEN_LOCAL] + ([self.cors_origen_netlify] if self.cors_origen_netlify else [])

    def secretos(self) -> tuple[str, ...]:
        return (self.postgres.password,)


@dataclass(frozen=True)
class AjustesReplicas(AjustesComunes):
    """Servicio de réplicas (014): solo habla con PostgreSQL."""

    postgres: AjustesPostgres
    intervalo_segundos: int

    def secretos(self) -> tuple[str, ...]:
        return (self.postgres.password,)


def _comunes(env: Mapping[str, str]) -> dict:
    nivel = _texto(env, "LOG_LEVEL", "INFO").upper()
    if nivel not in _NIVELES_LOG:
        raise ConfigError("valor inválido en la variable LOG_LEVEL: debe ser DEBUG, INFO, WARNING o ERROR")
    inicial = _numero_positivo(env, "RETRY_INITIAL_SECONDS", 1)
    factor = _numero_positivo(env, "RETRY_FACTOR", 2)
    tope = _numero_positivo(env, "RETRY_MAX_SECONDS", 30)
    if tope < inicial:
        raise ConfigError("valor inválido en la variable RETRY_MAX_SECONDS: no puede ser menor que RETRY_INITIAL_SECONDS")
    return {
        "log_level": nivel,
        "retry_initial_seconds": inicial,
        "retry_factor": factor,
        "retry_max_seconds": tope,
        "health_probe_interval_seconds": _entero(env, "HEALTH_PROBE_INTERVAL_SECONDS", 5),
        "probe_fallos_reinicio": _entero(env, "PROBE_FALLOS_REINICIO", 3),
        "health_port": _entero(env, "HEALTH_PORT", 8081, 1, 65535),
    }


def _postgres(env: Mapping[str, str]) -> AjustesPostgres:
    return AjustesPostgres(
        host=_texto(env, "POSTGRES_HOST", "postgres"),
        port=_entero(env, "POSTGRES_PORT", 5432, 1, 65535),
        user=_texto(env, "POSTGRES_USER", "observatorio"),
        db=_texto(env, "POSTGRES_DB", "observatorio"),
        password=_obligatoria(env, "POSTGRES_PASSWORD"),
    )


def _fuente(env: Mapping[str, str]) -> str:
    fuente = _texto(env, "FUENTE", "usgs")
    if fuente not in FUENTES:
        raise ConfigError("valor inválido en la variable FUENTE: debe ser usgs o emsc")
    return fuente


def ajustes_productor(env: Mapping[str, str] | None = None) -> AjustesProductor:
    env = os.environ if env is None else env
    fuente = _fuente(env)
    return AjustesProductor(
        **_comunes(env),
        kafka_bootstrap_servers=_texto(env, "KAFKA_BOOTSTRAP_SERVERS", "kafka:19092"),
        topic_live=_texto(env, "TOPIC_LIVE", "eventos.live"),
        topic_partitions=_entero(env, "TOPIC_PARTITIONS", 3),
        topic_retention_ms=_entero(env, "TOPIC_RETENTION_MS", 604_800_000),
        smoke_timeout_seconds=_entero(env, "SMOKE_TIMEOUT_SECONDS", 30),
        postgres=_postgres(env),
        usgs_feed_url=_texto(
            env,
            "USGS_FEED_URL",
            "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/all_day.geojson",
        ),
        poll_interval_seconds=_entero(env, "POLL_INTERVAL_SECONDS", 60),
        http_timeout_seconds=_entero(env, "HTTP_TIMEOUT_SECONDS", 30),
        feed_dir=_texto(env, "FEED_DIR", f"/data/{fuente}"),
        feed_retention_hours=_numero_positivo(env, "FEED_RETENTION_HOURS", 48),
        topic_replay=_texto(env, "TOPIC_REPLAY", "eventos.replay"),
        fuente=fuente,
        topic_fuente=_texto(env, "TOPIC_FUENTE", f"eventos.{fuente}"),
        emsc_url_base=_texto(env, "EMSC_URL_BASE", EMSC_URL_BASE),
    )


def ajustes_consumidor(env: Mapping[str, str] | None = None) -> AjustesConsumidor:
    env = os.environ if env is None else env
    return AjustesConsumidor(
        **_comunes(env),
        kafka_bootstrap_servers=_texto(env, "KAFKA_BOOTSTRAP_SERVERS", "kafka:19092"),
        topic_live=_texto(env, "TOPIC_LIVE", "eventos.live"),
        consumer_group=_texto(env, "CONSUMER_GROUP", "consumidor-live"),
        catalogo_path=_texto(env, "CATALOGO_PATH", "/catalogo/paises.geojson"),
        postgres=_postgres(env),
        topic_replay=_texto(env, "TOPIC_REPLAY", "eventos.replay"),
    )


def ajustes_fusion(env: Mapping[str, str] | None = None) -> AjustesFusion:
    env = os.environ if env is None else env
    return AjustesFusion(
        **_comunes(env),
        kafka_bootstrap_servers=_texto(env, "KAFKA_BOOTSTRAP_SERVERS", "kafka:19092"),
        topic_live=_texto(env, "TOPIC_LIVE", "eventos.live"),
        patron_fuentes=_texto(env, "PATRON_FUENTES", r"eventos\.(usgs|emsc)"),
        postgres=_postgres(env),
        checkpoint_dir=_texto(env, "FUSION_CHECKPOINT_DIR", "/data/fusion/checkpoint"),
        max_por_lote=_entero(env, "FUSION_MAX_POR_LOTE", 5000),
        trigger_segundos=_entero(env, "FUSION_TRIGGER_SEGUNDOS", 15),
        spark_master=_texto(env, "SPARK_MASTER", "local[2]"),
        jars_dir=_texto(env, "SPARK_JARS_DIR", "/opt/spark-jars"),
    )


def ajustes_replicas(env: Mapping[str, str] | None = None) -> AjustesReplicas:
    env = os.environ if env is None else env
    return AjustesReplicas(
        **_comunes(env),
        postgres=_postgres(env),
        intervalo_segundos=_entero(env, "REPLICAS_INTERVALO_SEGUNDOS", 60, 10, 3600),
    )


def _origen_netlify(env: Mapping[str, str]) -> str:
    valor = env.get("CORS_ORIGEN_NETLIFY") or ""
    if not valor:
        return ""
    if not _ORIGEN_HTTPS.fullmatch(valor):
        raise ConfigError("valor inválido en la variable CORS_ORIGEN_NETLIFY: debe ser https://host[:puerto], sin ruta, sin / final ni *")
    port = valor.rpartition(":")[2]
    if valor.count(":") == 2 and not 1 <= int(port) <= 65535:
        raise ConfigError("valor inválido en la variable CORS_ORIGEN_NETLIFY: puerto fuera de rango")
    return valor.lower()


def ajustes_api(env: Mapping[str, str] | None = None) -> AjustesApi:
    env = os.environ if env is None else env
    return AjustesApi(
        **_comunes(env),
        postgres=_postgres(env),
        cors_origen_netlify=_origen_netlify(env),
        datos_desactualizados_segundos=_entero(env, "DATOS_DESACTUALIZADOS_SEGUNDOS", 300, 60),
    )


def cargar_o_salir(servicio: str, fabrica: Callable[[], object]):
    """Carga los ajustes; si son inválidos registra el motivo (sin valores) y sale con código 2."""
    try:
        return fabrica()
    except ConfigError as exc:
        configurar_logging(servicio, "INFO")
        registrar(logging.getLogger("observatorio.config"), "error", nivel="ERROR", component="config", reason=str(exc))
        raise SystemExit(2) from None
