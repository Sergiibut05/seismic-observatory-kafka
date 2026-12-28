"""Variables del modelo de réplicas (014).

Es la única implementación: la usan el entrenamiento, el servicio y los tests. Así lo que ve el modelo en
producción se calcula igual que lo que vio al entrenarse. Solo biblioteca estándar.
"""

import math
from bisect import bisect_left, bisect_right
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

MAG_EVALUADA = 5.0
MAG_REPLICA = 4.5
RADIO_KM = 100.0
VENTANA_S = 86400
SEPARACION_S = 30
HISTORIAL_DIAS = 30

# Sin profundidad publicada se usan 10 km, el valor fijo que asigna USGS cuando no puede calcularla.
PROFUNDIDAD_DESCONOCIDA = 10.0

DIA_S = 86400
RADIO_TIERRA_KM = 6371.0088
KM_POR_GRADO = math.pi * RADIO_TIERRA_KM / 180


@dataclass(frozen=True)
class Sismo:
    t: float  # epoch en segundos (UTC)
    latitud: float
    longitud: float
    magnitud: float
    profundidad: float | None


def distancia_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distancia de círculo máximo (haversine). Vale también a los dos lados de ±180° y en los polos."""
    fi1, fi2 = math.radians(lat1), math.radians(lat2)
    a = (
        math.sin((fi2 - fi1) / 2) ** 2
        + math.cos(fi1) * math.cos(fi2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    )
    return 2 * RADIO_TIERRA_KM * math.asin(math.sqrt(min(1.0, a)))


def _cerca(a: Sismo, b: Sismo) -> bool:
    # La diferencia de latitud ya es una cota inferior de la distancia: evita casi todos los haversine.
    if abs(a.latitud - b.latitud) * KM_POR_GRADO > RADIO_KM + 1:
        return False
    return distancia_km(a.latitud, a.longitud, b.latitud, b.longitud) <= RADIO_KM


# ── Tasa de fondo ───────────────────────────────────────────────────────────


def celda(latitud: float, longitud: float) -> tuple[int, int]:
    """Celda de ~1° x ~1° con área parecida en todo el planeta: cerca de los polos hay menos celdas por fila."""
    fila = min(179, max(0, math.floor(latitud + 90)))
    columnas = columnas_de(fila)
    columna = math.floor(((longitud + 180) % 360) / 360 * columnas)
    return fila, min(columnas - 1, columna)


def columnas_de(fila: int) -> int:
    return max(1, round(360 * math.cos(math.radians(fila - 89.5))))


def centro(fila: int, columna: int) -> tuple[float, float]:
    return fila - 89.5, (columna + 0.5) * 360 / columnas_de(fila) - 180


@dataclass(frozen=True)
class Fondo:
    """Actividad habitual de cada zona: días al año con algún M ≥ 4,5 a ≤ 100 km del centro de la celda.

    Se cuentan días y no terremotos para que una sola secuencia enorme no convierta la zona en muy activa.
    """

    celdas: Mapping[tuple[int, int], float] = field(default_factory=dict)

    def tasa(self, latitud: float, longitud: float) -> float:
        return float(self.celdas.get(celda(latitud, longitud), 0.0))


# ── Historial y resultado ───────────────────────────────────────────────────


def quitar_duplicados(sismos: Iterable[Sismo]) -> list[Sismo]:
    """Deja un solo informe por terremoto (≤ 30 s y ≤ 100 km). Se queda el de mayor magnitud. Orden por tiempo."""
    orden = sorted(sismos, key=lambda s: (s.t, s.latitud, s.longitud, s.magnitud))
    tiempos = [s.t for s in orden]
    elegido = [False] * len(orden)
    for i in sorted(range(len(orden)), key=lambda i: (-orden[i].magnitud, i)):
        desde = bisect_left(tiempos, tiempos[i] - SEPARACION_S)
        hasta = bisect_right(tiempos, tiempos[i] + SEPARACION_S)
        elegido[i] = not any(elegido[j] and _cerca(orden[i], orden[j]) for j in range(desde, hasta))
    return [s for s, vale in zip(orden, elegido) if vale]


def historial_de(sismo: Sismo, historial: Iterable[Sismo]) -> list[Sismo]:
    """Terremotos de M ≥ 4,5 a ≤ 100 km en los 30 días anteriores, sin duplicados.

    Todo lo que no sea estrictamente anterior a t − 30 s se descarta aquí, aunque lo pasen por error.
    """
    desde, hasta = sismo.t - HISTORIAL_DIAS * DIA_S, sismo.t - SEPARACION_S
    return quitar_duplicados(
        [s for s in historial if desde <= s.t < hasta and s.magnitud >= MAG_REPLICA and _cerca(sismo, s)]
    )


def calcular(sismo: Sismo, historial: Iterable[Sismo], fondo: Fondo) -> dict[str, float]:
    previos = historial_de(sismo, historial)
    semana = [s for s in previos if s.t >= sismo.t - 7 * DIA_S]
    return {
        "magnitud": float(sismo.magnitud),
        "profundidad": float(PROFUNDIDAD_DESCONOCIDA if sismo.profundidad is None else sismo.profundidad),
        "n_1d": float(sum(s.t >= sismo.t - DIA_S for s in semana)),
        "n_7d": float(len(semana)),
        "n_30d": float(len(previos)),
        "mag_max_7d": float(max((s.magnitud for s in semana), default=0.0)),  # 0 = ninguno
        "tasa_fondo": fondo.tasa(sismo.latitud, sismo.longitud),
    }


def hubo_replica(sismo: Sismo, posteriores: Iterable[Sismo]) -> tuple[bool, float | None]:
    """(hubo réplica, magnitud máxima) con lo ocurrido en (t + 30 s, t + 24 h]."""
    desde, hasta = sismo.t + SEPARACION_S, sismo.t + VENTANA_S
    magnitudes = [
        s.magnitud for s in posteriores if desde < s.t <= hasta and s.magnitud >= MAG_REPLICA and _cerca(sismo, s)
    ]
    return bool(magnitudes), max(magnitudes, default=None)


def es_principal(sismo: Sismo, historial: Iterable[Sismo]) -> bool:
    """Sin otro de magnitud igual o mayor en los 30 días anteriores a ≤ 100 km."""
    return all(s.magnitud < sismo.magnitud for s in historial_de(sismo, historial))
