"""Entrena, compara y exporta el modelo de réplicas (specs/014-replicas-ml).

    python ml/entrenar.py               # prepara, ajusta y elige con 2021-2022; escribe modelo.json
    python ml/entrenar.py --prueba      # además mira la prueba final 2023-2025
    python ml/entrenar.py --produccion  # además lo prueba con los datos que ha recogido el observatorio

Con Docker, desde la raíz del repositorio (hace falta haber descargado antes el catálogo):

    docker build -t observatorio-ml:local ml
    docker run --rm -u "$(id -u):$(id -g)" -v "$PWD:/repo" observatorio-ml:local python ml/entrenar.py --prueba

--produccion necesita además la red de Compose, las variables POSTGRES_HOST, POSTGRES_DB, POSTGRES_USER y
POSTGRES_PASSWORD, y el catálogo USGS de 2026 para comparar:

    python ml/descargar_catalogo.py --desde 2026 --hasta 2026 --destino ml/data/2026 --sin-completitud

La prueba final va detrás de una opción para no mirarla mientras se decide el modelo.
Todo lo lento (variables, tasa de fondo) se guarda en ml/data/ y se recalcula solo si cambia el código o el catálogo.
"""

import argparse
import csv
import hashlib
import json
import math
import os
import random
import sys
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

import numpy as np
from scipy.optimize import minimize
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parent
sys.path.insert(0, str(RAIZ / "backend"))

from observatorio.replicas import variables as V  # noqa: E402
from observatorio.replicas.modelo import TRANSFORMACIONES, Modelo  # noqa: E402

DATOS = AQUI / "data"
RUTA_MODELO = RAIZ / "backend" / "observatorio" / "replicas" / "modelo.json"
RUTA_METRICAS = AQUI / "metricas.json"
SEMILLA = 14
DIA = 86400.0

FONDO = (2001, 2010)
PARTES = {"entrenamiento": (2011, 2020), "validacion": (2021, 2022), "prueba": (2023, 2025)}

COLUMNAS = ["magnitud", "profundidad", "n_1d", "n_7d", "n_30d", "mag_max_7d", "tasa_fondo"]
TERMINOS = [  # (variable, transformación) de la logística
    ("magnitud", "identidad"),
    ("profundidad", "log10_35_100"),
    ("n_1d", "log1p"),
    ("n_7d", "log1p"),
    ("n_30d", "log1p"),
    ("mag_max_7d", "exceso"),
    ("tasa_fondo", "log10_fondo"),
]


def epoca(anio: int) -> float:
    return datetime(anio, 1, 1, tzinfo=timezone.utc).timestamp()


# ── Datos ───────────────────────────────────────────────────────────────────


def leer_catalogo(ruta: Path) -> list[V.Sismo]:
    with open(ruta, encoding="utf-8") as f:
        sismos = [V.Sismo(float(x["t"]), float(x["latitud"]), float(x["longitud"]), float(x["magnitud"]),
                          float(x["profundidad"]) if x["profundidad"] else None) for x in csv.DictReader(f)]
    return sorted(sismos, key=lambda s: s.t)


def calcular_fondo(sismos: list[V.Sismo]) -> V.Fondo:
    """Días al año con algún M ≥ 4,5 a ≤ 100 km del centro de cada celda, solo con 2001-2010."""
    ini, fin = epoca(FONDO[0]), epoca(FONDO[1] + 1)
    dias = defaultdict(set)
    for s in sismos:
        if not (ini <= s.t < fin and s.magnitud >= V.MAG_REPLICA):
            continue
        fila0, _ = V.celda(s.latitud, s.longitud)
        for fila in range(max(0, fila0 - 1), min(179, fila0 + 1) + 1):
            n = V.columnas_de(fila)
            col = V.celda(fila - 89.5, s.longitud)[1]
            vecinas = range(n) if n <= 7 else {(col + d) % n for d in range(-3, 4)}  # da la vuelta en ±180°
            for c in vecinas:
                if V.distancia_km(s.latitud, s.longitud, *V.centro(fila, c)) <= V.RADIO_KM:
                    dias[fila, c].add(int(s.t // DIA))
    anios = FONDO[1] - FONDO[0] + 1
    return V.Fondo({k: round(len(d) / anios, 1) for k, d in sorted(dias.items())})


def preparar(sismos: list[V.Sismo], fondo: V.Fondo, desde: float, hasta: float) -> dict:
    """Una fila por sismo evaluado. Las variables salen de variables.calcular, el mismo código que el servicio."""
    tiempos = [s.t for s in sismos]
    evaluados = [s for s in V.quitar_duplicados([s for s in sismos if s.magnitud >= V.MAG_EVALUADA])
                 if desde <= s.t < hasta]
    filas, y, mag_replica, principal = [], [], [], []
    previos_dt, previos_mag, previos_n = [], [], []
    for s in evaluados:
        historial = sismos[bisect_left(tiempos, s.t - V.HISTORIAL_DIAS * DIA):bisect_left(tiempos, s.t)]
        posteriores = sismos[bisect_right(tiempos, s.t):bisect_right(tiempos, s.t + V.VENTANA_S)]
        valores = V.calcular(s, historial, fondo)
        filas.append([valores[c] for c in COLUMNAS])
        hubo, mag = V.hubo_replica(s, posteriores)
        y.append(hubo)
        mag_replica.append(mag or np.nan)
        principal.append(V.es_principal(s, historial))
        previos = V.historial_de(s, historial)
        previos_n.append(len(previos))
        previos_dt += [(s.t - p.t) / DIA for p in previos]
        previos_mag += [p.magnitud for p in previos]
    return {
        "t": np.array([s.t for s in evaluados]), "lat": np.array([s.latitud for s in evaluados]),
        "lon": np.array([s.longitud for s in evaluados]), "X": np.array(filas), "y": np.array(y, dtype=float),
        "mag_replica": np.array(mag_replica), "principal": np.array(principal),
        "previos_dt": np.array(previos_dt), "previos_mag": np.array(previos_mag), "previos_n": np.array(previos_n),
    }


def con_cache(sismos: list[V.Sismo], ruta_catalogo: Path) -> tuple[dict, V.Fondo]:
    constantes = "".join(map(str, (FONDO, PARTES, COLUMNAS))).encode()
    huella = hashlib.sha256(Path(V.__file__).read_bytes() + constantes + ruta_catalogo.read_bytes())
    ruta = DATOS / f"variables_{huella.hexdigest()[:12]}.npz"
    if not ruta.exists():
        print("calculando variables…", flush=True)
        fondo = calcular_fondo(sismos)
        d = preparar(sismos, fondo, epoca(PARTES["entrenamiento"][0]), epoca(PARTES["prueba"][1] + 1))
        claves = np.array(list(fondo.celdas))
        np.savez_compressed(ruta, fondo_celda=claves, fondo_tasa=np.array(list(fondo.celdas.values())), **d)
    z = np.load(ruta)
    fondo = V.Fondo({(int(f), int(c)): float(v) for (f, c), v in zip(z["fondo_celda"], z["fondo_tasa"])})
    return {k: z[k] for k in z.files if not k.startswith("fondo_")}, fondo


def recortar(d: dict, mascara: np.ndarray) -> dict:
    por_previo = np.repeat(mascara, d["previos_n"])
    return {k: v[por_previo] if k in ("previos_dt", "previos_mag") else v[mascara] for k, v in d.items()}


def partir(d: dict) -> dict[str, dict]:
    """Por fecha. Se quitan las últimas 24 h de cada parte: su resultado cae ya en la parte siguiente."""
    return {nombre: recortar(d, (d["t"] >= epoca(a)) & (d["t"] < epoca(b + 1) - V.VENTANA_S))
            for nombre, (a, b) in PARTES.items()}


def comprobar_fuga(sismos: list[V.Sismo], fondo: V.Fondo, d: dict, n: int = 400) -> dict:
    """Recalcula una muestra de filas de dos formas: sin nada posterior a t − 30 s, y con el futuro delante."""
    tiempos = [s.t for s in sismos]
    por_t = {(s.t, s.latitud, s.longitud): s for s in sismos}
    muestra = random.Random(SEMILLA).sample(range(len(d["t"])), n)
    for i in muestra:
        s = por_t[d["t"][i], d["lat"][i], d["lon"][i]]
        corte = bisect_left(tiempos, s.t - V.SEPARACION_S)
        desde = bisect_left(tiempos, s.t - V.HISTORIAL_DIAS * DIA)
        futuro = bisect_right(tiempos, s.t + 3 * DIA)
        solo_pasado = V.calcular(s, sismos[desde:corte], fondo)
        con_futuro = V.calcular(s, sismos[desde:futuro], fondo)
        assert solo_pasado == con_futuro, "el futuro cambia las variables: hay fuga"
        assert [solo_pasado[c] for c in COLUMNAS] == list(d["X"][i]), "la fila guardada no coincide"
    ultimo_fondo = max(s.t for s in sismos if s.t < epoca(FONDO[1] + 1))
    primero = float(d["t"].min())
    assert ultimo_fondo < primero
    assert (d["previos_dt"] * DIA > V.SEPARACION_S - 1e-3).all()
    for nombre, parte in partir(d).items():
        assert parte["t"].max() + V.VENTANA_S < epoca(PARTES[nombre][1] + 1), "un resultado cae en la parte siguiente"
    return {"filas_recalculadas": n, "diferencias": 0,
            "previo_mas_reciente_s": round(float(d["previos_dt"].min() * DIA), 1),
            "fin_tasa_fondo": iso(ultimo_fondo), "primer_sismo_entrenamiento": iso(primero)}


def iso(t: float) -> str:
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def secuencias(d: dict) -> np.ndarray:
    """Agrupa los sismos evaluados encadenados a ≤ 100 km y ≤ 30 días: son las unidades del bootstrap."""
    n = len(d["t"])
    padre = list(range(n))

    def raiz(i):
        while padre[i] != i:
            padre[i] = padre[padre[i]]
            i = padre[i]
        return i

    for i in range(n):
        j = i - 1
        while j >= 0 and d["t"][i] - d["t"][j] <= V.HISTORIAL_DIAS * DIA:
            if abs(d["lat"][i] - d["lat"][j]) < 1 and \
                    V.distancia_km(d["lat"][i], d["lon"][i], d["lat"][j], d["lon"][j]) <= V.RADIO_KM:
                padre[raiz(j)] = raiz(i)
            j -= 1
    return np.unique([raiz(i) for i in range(n)], return_inverse=True)[1]


# ── Modelos ─────────────────────────────────────────────────────────────────


def sigmoide(z):
    return 1 / (1 + np.exp(-np.clip(z, -35, 35)))


def logit(p):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p))


def matriz(X: np.ndarray, terminos) -> np.ndarray:
    return np.column_stack([[TRANSFORMACIONES[tr](x) for x in X[:, COLUMNAS.index(v)]] for v, tr in terminos])


class Logistica:
    def __init__(self, terminos):
        self.terminos = terminos

    def ajustar(self, d):
        Z = matriz(d["X"], self.terminos)
        self.media, self.escala = Z.mean(0), Z.std(0)
        lr = LogisticRegression(C=1.0, max_iter=1000).fit((Z - self.media) / self.escala, d["y"])
        self.coef, self.intercepto = lr.coef_[0], float(lr.intercept_[0])
        return self

    def predecir(self, d):
        return sigmoide(self.intercepto + (matriz(d["X"], self.terminos) - self.media) / self.escala @ self.coef)


class Omori:
    """Modelo sismológico: número esperado de réplicas en 24 h y P = 1 − e^(−esperadas).

    esperadas = mu · fondo + K · Σ 10^(alfa·(M − 5)) · ∫ (t + c)^(−p) dt
    La suma incluye el propio sismo (Reasenberg-Jones) y los de los 30 días anteriores, cada uno con su
    decaimiento de Omori. Los parámetros salen de máxima verosimilitud con el entrenamiento.
    La versión clásica no mira la profundidad. Con `profundidad=True` todo se multiplica por (z/35)^(−delta).
    """

    LIMITES = [(-12, 3), (-15, 8), (0, 2), (math.log(1e-4), math.log(60)), (0.3, 6), (0, 5)]
    INICIOS = [[0, -3, 0.6, -3, 1.1, 1.0], [0, -1, 0.5, 0, 1.5, 1.0]]

    def __init__(self, profundidad=False):
        self.n = 6 if profundidad else 5

    def _esperadas(self, q, d):
        mu, K, alfa, c, p = math.exp(q[0]), math.exp(q[1]), q[2], math.exp(q[3]), q[4]

        def integral(dt):
            if abs(1 - p) < 1e-6:
                return np.log((dt + 1 + c) / (dt + c))
            return ((dt + 1 + c) ** (1 - p) - (dt + c) ** (1 - p)) / (1 - p)

        n = len(d["y"])
        propio = 10 ** (alfa * (d["X"][:, 0] - 5)) * integral(0.0)
        previos = 10 ** (alfa * (d["previos_mag"] - 5)) * integral(d["previos_dt"])
        fila = np.repeat(np.arange(n), d["previos_n"])
        fondo = (d["X"][:, COLUMNAS.index("tasa_fondo")] + 0.1) / 365.25
        esperadas = mu * fondo + K * (propio + np.bincount(fila, previos, minlength=n))
        if self.n == 6:
            esperadas *= (np.clip(d["X"][:, COLUMNAS.index("profundidad")], 35, 100) / 35) ** -q[5]
        return esperadas

    def ajustar(self, d):
        def coste(q):
            e = self._esperadas(q, d)
            return -np.mean(np.where(d["y"] == 1, np.log(-np.expm1(-e) + 1e-12), -e))

        intentos = [minimize(coste, x0[:self.n], method="L-BFGS-B", bounds=self.LIMITES[:self.n])
                    for x0 in self.INICIOS]
        self.q = min(intentos, key=lambda r: r.fun).x
        return self

    def parametros(self):
        return {"mu": math.exp(self.q[0]), "K": math.exp(self.q[1]), "alfa": self.q[2],
                "c_dias": math.exp(self.q[3]), "p": self.q[4], **({"delta": self.q[5]} if self.n == 6 else {})}

    def predecir(self, d):
        return -np.expm1(-self._esperadas(self.q, d))


class Arboles:
    """Gradient boosting. Se ajusta una vez con todos los árboles y luego se elige cuántos usar."""

    MAX_ARBOLES = 400

    def __init__(self, hojas, minimo):
        self.opciones = {"learning_rate": 0.05, "max_leaf_nodes": hojas, "min_samples_leaf": minimo}

    def ajustar(self, d):
        self.m = HistGradientBoostingClassifier(early_stopping=False, random_state=SEMILLA,
                                                max_iter=self.MAX_ARBOLES, **self.opciones)
        self.m.fit(d["X"], d["y"])
        return self

    def elegir_cuantos(self, d) -> float:
        costes = {n + 1: float(perdidas(p[:, 1], d["y"])[1].mean())
                  for n, p in enumerate(self.m.staged_predict_proba(d["X"])) if (n + 1) % 20 == 0}
        self.opciones["arboles"] = min(costes, key=costes.get)
        return costes[self.opciones["arboles"]]

    def predecir(self, d):
        for n, p in enumerate(self.m.staged_predict_proba(d["X"])):
            if n + 1 == self.opciones["arboles"]:
                return p[:, 1]


def platt(p: np.ndarray, y: np.ndarray) -> tuple[float, float]:
    """Calibración: p' = sigmoide(a · logit(p) + b). Con a = 1 y b = 0 no hace falta corregir nada."""
    z = logit(p)

    def coste(q):
        s = q[0] * z + q[1]
        return np.mean(np.logaddexp(0, s) - y * s)

    a, b = minimize(coste, [1.0, 0.0], method="BFGS").x
    return float(a), float(b)


# ── Métricas ────────────────────────────────────────────────────────────────


def auc(p, y, w=None):
    """Probabilidad de que un caso con réplica reciba más puntuación que uno sin ella (empates = medio)."""
    w = np.ones(len(p)) if w is None else w
    _, grupo = np.unique(p, return_inverse=True)
    pos, neg = np.bincount(grupo, w * y), np.bincount(grupo, w * (1 - y))
    if pos.sum() == 0 or neg.sum() == 0:
        return float("nan")
    return float((pos * (np.cumsum(neg) - neg / 2)).sum() / (pos.sum() * neg.sum()))


def perdidas(p, y):
    q = np.clip(p, 1e-6, 1 - 1e-6)
    return (p - y) ** 2, -(y * np.log(q) + (1 - y) * np.log(1 - q))


def evaluar(probs: dict[str, np.ndarray], y, grupo, referencia: str, modelo: str, repeticiones=2000) -> dict:
    """Métricas con intervalo al 95 % remuestreando secuencias enteras, y diferencia de Brier contra `modelo`."""
    _, g = np.unique(grupo, return_inverse=True)
    n_g = g.max() + 1
    rng = np.random.default_rng(SEMILLA)
    pesos = rng.multinomial(n_g, np.full(n_g, 1 / n_g), size=repeticiones).astype(float)
    tam = pesos @ np.bincount(g, minlength=n_g)
    ref = np.bincount(g, perdidas(probs[referencia], y)[0], minlength=n_g)

    def ic(v):
        return [round(float(x), 4) for x in np.nanpercentile(v, [2.5, 97.5])]

    salida = {}
    brier_boot = {}
    for nombre, p in probs.items():
        b, l = perdidas(p, y)
        bg, lg = (np.bincount(g, v, minlength=n_g) for v in (b, l))
        brier_boot[nombre] = pesos @ bg / tam
        fila = {"brier": round(float(b.mean()), 4), "brier_ic95": ic(brier_boot[nombre]),
                "brier_skill": round(float(1 - bg.sum() / ref.sum()), 4),
                "brier_skill_ic95": ic(1 - (pesos @ bg) / (pesos @ ref)),
                "log_loss": round(float(l.mean()), 4), "log_loss_ic95": ic(pesos @ lg / tam),
                "auc": round(auc(p, y), 4), "media_prevista": round(float(p.mean()), 4)}
        fila["auc_ic95"] = ic([auc(p, y, w[g]) for w in pesos[:500]])
        salida[nombre] = fila
    for nombre in probs:
        dif = brier_boot[nombre] - brier_boot[modelo]
        salida[nombre]["brier_menos_" + modelo] = round(salida[nombre]["brier"] - salida[modelo]["brier"], 4)
        salida[nombre]["brier_menos_" + modelo + "_ic95"] = ic(dif)
    return {"n": len(y), "secuencias": int(n_g), "positivos": int(y.sum()), "tasa_observada": round(float(y.mean()), 4),
            "modelos": salida}


def curva(p, y, cortes=(0, .05, .1, .15, .2, .3, .4, .5, .6, .8, 1.0001)) -> list[dict]:
    tramo = np.digitize(p, cortes) - 1
    return [{"desde": cortes[k], "hasta": min(1.0, cortes[k + 1]), "n": int((tramo == k).sum()),
             "esperada": round(float(p[tramo == k].mean()), 4), "observada": round(float(y[tramo == k].mean()), 4)}
            for k in range(len(cortes) - 1) if (tramo == k).any()]


def completitud(ruta: Path) -> dict:
    """Compara los terremotos registrados de cada magnitud con los que predice la recta de Gutenberg-Richter.

    La recta se ajusta (máxima verosimilitud de Aki) con M ≥ 5,0, donde el catálogo sí es completo.
    """
    conteo = Counter()
    with open(ruta, encoding="utf-8") as f:
        for x in csv.DictReader(f):
            conteo[int(x["anio"]), round(float(x["magnitud"]) * 10)] += int(x["n"])
    salida = {}
    for a, b in ((2001, 2010), (2011, 2020), (2021, 2025), (2016, 2025)):
        n = Counter()
        for (anio, m), c in conteo.items():
            if a <= anio <= b:
                n[m] += c
        fuertes = {m: c for m, c in n.items() if m >= 50}
        total = sum(fuertes.values())
        b_valor = math.log10(math.e) / (sum(m / 10 * c for m, c in fuertes.items()) / total - 4.95)
        fila = {}
        for m in range(40, 53):
            esperados = total * (10 ** (-b_valor * (m / 10 - 5.0)) - 10 ** (-b_valor * (m / 10 - 4.9)))
            fila[f"{m / 10:.1f}"] = {"registrados": n[m], "esperados": round(esperados),
                                     "proporcion": round(n[m] / esperados, 2)}
        salida[f"{a}-{b}"] = {"valor_b": round(b_valor, 3), "por_magnitud": fila}
    return salida


# ── Datos de producción ─────────────────────────────────────────────────────


CONSULTA_PRODUCCION = """
    SELECT event_id, extract(epoch FROM ocurrencia)::float8, latitud, longitud, magnitud, profundidad
    FROM live.evento_actual
    WHERE NOT sintetico AND magnitud >= 4.5
      AND ocurrencia >= timestamptz '2026-07-01 00:00Z' AND ocurrencia < timestamptz '2027-01-01 00:00Z'
    ORDER BY ocurrencia
"""


def leer_produccion(ruta: Path) -> list[V.Sismo]:
    """live.evento_actual del observatorio (USGS + EMSC fusionados), en una transacción de solo lectura."""
    if not ruta.exists():
        import psycopg

        with psycopg.connect(host=os.environ["POSTGRES_HOST"], port=os.environ.get("POSTGRES_PORT", "5432"),
                             dbname=os.environ["POSTGRES_DB"], user=os.environ["POSTGRES_USER"],
                             password=os.environ["POSTGRES_PASSWORD"],
                             options="-c default_transaction_read_only=on") as con:
            filas = con.execute(CONSULTA_PRODUCCION).fetchall()
        with open(ruta, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["id", "t", "latitud", "longitud", "magnitud", "profundidad"])
            w.writerows(filas)
    return leer_catalogo(ruta)


def probar_produccion(prod: list[V.Sismo], usgs: list[V.Sismo], modelo: Modelo) -> dict:
    """¿Se parecen las variables que ve el servicio a las del catálogo con el que se entrenó?

    Los mismos terremotos (≤ 30 s y ≤ 100 km) se calculan dos veces: con la base del observatorio y con USGS.
    """
    prod = V.quitar_duplicados(prod)
    desde = max(prod[0].t, usgs[0].t) + V.HISTORIAL_DIAS * DIA  # antes de eso el historial estaría cortado
    hasta = min(prod[-1].t, usgs[-1].t) - V.VENTANA_S
    a, b = (preparar(x, modelo.fondo, desde, hasta) for x in (prod, usgs))
    pa, pb = (np.array([modelo.probabilidad(dict(zip(COLUMNAS, fila))) for fila in d["X"]]) for d in (a, b))

    parejas, libres = [], set(range(len(b["t"])))
    for i in range(len(a["t"])):
        cerca = [j for j in libres if abs(a["t"][i] - b["t"][j]) <= V.SEPARACION_S
                 and V.distancia_km(a["lat"][i], a["lon"][i], b["lat"][j], b["lon"][j]) <= V.RADIO_KM]
        if cerca:
            j = min(cerca, key=lambda j: abs(a["t"][i] - b["t"][j]))
            libres.discard(j)
            parejas.append((i, j))
    ia, ib = (np.array(x) for x in zip(*parejas))
    salida = {
        "desde": iso(desde), "hasta": iso(hasta),
        "sismos_m45": {"produccion": sum(desde <= s.t < hasta for s in prod),
                       "usgs": sum(desde <= s.t < hasta for s in V.quitar_duplicados(usgs))},
        "evaluados": {"produccion": len(a["t"]), "usgs": len(b["t"]), "en_los_dos": len(parejas)},
        "variables": {
            c: {"media_produccion": round(float(a["X"][:, k].mean()), 3),
                "media_usgs": round(float(b["X"][:, k].mean()), 3),
                "iguales_en_los_dos": round(float(np.mean(np.abs(a["X"][ia, k] - b["X"][ib, k]) < 0.051)), 3),
                "diferencia_media": round(float((a["X"][ia, k] - b["X"][ib, k]).mean()), 3)}
            for k, c in enumerate(COLUMNAS)},
        "probabilidad": {
            "diferencia_media": round(float((pa[ia] - pb[ib]).mean()), 4),
            "diferencia_absoluta_media": round(float(np.abs(pa[ia] - pb[ib]).mean()), 4),
            "diferencia_absoluta_p95": round(float(np.percentile(np.abs(pa[ia] - pb[ib]), 95)), 4)},
        "mismo_resultado": round(float(np.mean(a["y"][ia] == b["y"][ib])), 4),
    }
    for nombre, d, p in (("produccion", a, pa), ("usgs", b, pb)):
        for parte, m in (("todos", np.ones(len(p), bool)), ("principales", d["principal"])):
            base = modelo.metricas["tasa_base" if parte == "todos" else "tasa_base_principales"]
            probs = {"tasa_base": np.full(m.sum(), base), "logistica": p[m]}
            salida[f"metricas_{nombre}_{parte}"] = evaluar(
                probs, d["y"][m], secuencias(recortar(d, m)), "tasa_base", "logistica")
    return salida


# ── Entrenamiento ───────────────────────────────────────────────────────────


def ajustar_todos(partes: dict) -> tuple[dict, dict]:
    """Ajusta con 2011-2020; elige los árboles y calibra todos con 2021-2022."""
    ent, val = partes["entrenamiento"], partes["validacion"]
    modelos = {
        "solo_magnitud": Logistica([("magnitud", "identidad")]).ajustar(ent),
        "omori": Omori().ajustar(ent),
        "omori_profundidad": Omori(profundidad=True).ajustar(ent),
        "logistica": Logistica(TERMINOS).ajustar(ent),
    }
    candidatos = [Arboles(hojas, minimo).ajustar(ent) for hojas in (4, 8) for minimo in (50, 200)]
    modelos["arboles"] = min(candidatos, key=lambda m: m.elegir_cuantos(val))
    return modelos, {n: platt(m.predecir(val), val["y"]) for n, m in modelos.items()}


def predicciones(modelos: dict, calibracion: dict, d: dict, base: float) -> dict[str, np.ndarray]:
    probs = {"tasa_base": np.full(len(d["y"]), base)}
    for nombre, m in modelos.items():
        a, b = calibracion[nombre]
        probs[nombre] = sigmoide(a * logit(m.predecir(d)) + b)
    return probs


def evaluar_parte(modelos, calibracion, d, tasas: dict) -> dict:
    """Todos los sismos y solo los principales. La tasa base de los principales es la suya, que es más baja."""
    salida = {}
    for nombre, m in (("todos", np.ones(len(d["y"]), bool)), ("principales", d["principal"])):
        r = recortar(d, m)
        probs = predicciones(modelos, calibracion, r, tasas[nombre])
        salida[nombre] = evaluar(probs, r["y"], secuencias(r), "tasa_base", "logistica")
        salida[nombre]["calibracion"] = {k: curva(probs[k], r["y"]) for k in ("logistica", "omori_profundidad", "arboles")}
    return salida


def por_grupos(modelos, calibracion, d, tasas) -> list[dict]:
    """La logística por año y por tamaño del sismo: ¿acierta igual en todos los sitios donde se mira?"""
    p = predicciones(modelos, calibracion, d, tasas["todos"])["logistica"]
    anio = np.array([datetime.fromtimestamp(t, timezone.utc).year for t in d["t"]])
    mag = d["X"][:, 0]
    grupos = {str(a): anio == a for a in np.unique(anio)}
    grupos |= {"M 5,0-5,9": mag < 6, "M 6,0-6,9": (mag >= 6) & (mag < 7), "M >= 7,0": mag >= 7}
    return [{"grupo": g, "n": int(m.sum()), "esperada": round(float(p[m].mean()), 4),
             "observada": round(float(d["y"][m].mean()), 4),
             "brier": round(float(perdidas(p[m], d["y"][m])[0].mean()), 4), "auc": round(auc(p[m], d["y"][m]), 4)}
            for g, m in grupos.items()]


def elegir(validacion: dict) -> tuple[str, str]:
    """La logística, salvo que otro tenga menos Brier en validación con todo el intervalo por debajo de cero."""
    todos = validacion["todos"]["modelos"]
    mejores = [n for n in todos if n != "logistica" and todos[n]["brier_menos_logistica_ic95"][1] < 0]
    if not mejores:
        return "logistica", "ningún otro modelo mejora su Brier con un intervalo que excluya el cero"
    mejor = min(mejores, key=lambda n: todos[n]["brier"])
    return mejor, f"{mejor} mejora el Brier de la logística y el intervalo de la diferencia excluye el cero"


def exportar(logistica: Logistica, calibracion, fondo: V.Fondo, metricas: dict, d: dict) -> dict:
    filas = defaultdict(list)
    for (fila, columna), tasa in sorted(fondo.celdas.items()):
        filas[str(fila)] += [columna, int(tasa) if tasa == int(tasa) else tasa]
    a, b = calibracion
    datos = {
        "version": "logistica-1.0", "fecha": date.today().isoformat(), "entrenado_hasta": "2022-12-31",
        "periodo": {"tasa_fondo": "2001-2010", "entrenamiento": "2011-2020", "calibracion": "2021-2022",
                    "prueba": "2023-2025"},
        "terminos": [{"variable": v, "transformacion": tr, "media": float(m), "escala": float(e),
                      "coeficiente": float(c)}
                     for (v, tr), m, e, c in zip(TERMINOS, logistica.media, logistica.escala, logistica.coef)],
        "intercepto": logistica.intercepto, "calibracion": {"tipo": "platt", "a": a, "b": b},
        "metricas": metricas, "ejemplos": [],
        "fondo": {"descripcion": "Días al año con algún M ≥ 4,5 a ≤ 100 km del centro de la celda, 2001-2010. "
                                 "Por fila de latitud: columna, tasa, columna, tasa…",
                  "filas": filas},
    }
    p = sigmoide(a * logit(logistica.predecir(d)) + b)
    # Unos cuantos casos resueltos, para que los tests del backend comprueben que da lo mismo sin scikit-learn.
    for i in np.linspace(0, len(p) - 1, 12).astype(int):
        datos["ejemplos"].append({"valores": dict(zip(COLUMNAS, map(float, d["X"][i]))),
                                  "probabilidad": round(float(p[i]), 9)})
    RUTA_MODELO.write_text(json.dumps(datos, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    servido = Modelo.cargar()
    propio = np.array([servido.probabilidad(dict(zip(COLUMNAS, map(float, x)))) for x in d["X"]])
    assert np.abs(propio - p).max() < 1e-9, "Python puro y scikit-learn no dan lo mismo"
    return {"version": datos["version"], "bytes": RUTA_MODELO.stat().st_size,
            "celdas_fondo": len(fondo.celdas), "diferencia_maxima_con_sklearn": float(np.abs(propio - p).max())}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--prueba", action="store_true", help="evalúa en 2023-2025")
    p.add_argument("--produccion", action="store_true", help="evalúa con la base del observatorio (solo lectura)")
    a = p.parse_args()

    ruta = DATOS / "catalogo.csv"
    sismos = leer_catalogo(ruta)
    d, fondo = con_cache(sismos, ruta)
    m = {"generado": date.today().isoformat(),
         "completitud": completitud(DATOS / "conteos_completitud.csv"),
         "sin_fuga": comprobar_fuga(sismos, fondo, d)}
    partes = partir(d)
    ent = partes["entrenamiento"]
    tasas = {"todos": float(ent["y"].mean()), "principales": float(ent["y"][ent["principal"]].mean())}
    m["datos"] = {"terremotos_m45_2001_2025": len(sismos), **{
        n: {"sismos": len(x["y"]), "positivos": int(x["y"].sum()), "tasa": round(float(x["y"].mean()), 4),
            "principales": int(x["principal"].sum()),
            "tasa_principales": round(float(x["y"][x["principal"]].mean()), 4)} for n, x in partes.items()}}

    modelos, calibracion = ajustar_todos(partes)
    log = modelos["logistica"]
    m["modelos"] = {
        "omori_profundidad": {k: round(float(v), 4) for k, v in modelos["omori_profundidad"].parametros().items()},
        "logistica": {"intercepto": round(log.intercepto, 4),
                      "coeficientes": {v: round(float(c), 4) for (v, _), c in zip(TERMINOS, log.coef)}},
        "omori": {k: round(float(v), 4) for k, v in modelos["omori"].parametros().items()},
        "arboles": modelos["arboles"].opciones,
        "calibracion": {k: {"a": round(x, 4), "b": round(y, 4)} for k, (x, y) in calibracion.items()}}
    m["validacion"] = evaluar_parte(modelos, calibracion, partes["validacion"], tasas)
    elegido, motivo = elegir(m["validacion"])
    m["eleccion"] = {"mejor_en_validacion": elegido, "motivo": motivo, "servido": "logistica"}
    if elegido != "logistica":
        t = m["validacion"]["todos"]["modelos"]
        m["eleccion"]["nota"] = (
            f"{elegido} gana a la logística en validación (Brier {t[elegido]['brier']} frente a "
            f"{t['logistica']['brier']}). Se sirve la logística igualmente: la diferencia es pequeña y a cambio cada "
            "probabilidad se explica sumando siete aportes. Es una decisión de diseño, no un resultado.")

    evaluada = "validacion"
    if a.prueba:
        evaluada = "prueba"
        m["prueba"] = evaluar_parte(modelos, calibracion, partes["prueba"], tasas)
        m["prueba_por_grupos"] = por_grupos(modelos, calibracion, partes["prueba"], tasas)
    todos, princ = m[evaluada]["todos"]["modelos"]["logistica"], m[evaluada]["principales"]["modelos"]["logistica"]
    resumen = {"evaluado_en": "2023-2025" if a.prueba else "2021-2022 (validación)",
               "brier": todos["brier"], "brier_skill": todos["brier_skill"], "log_loss": todos["log_loss"],
               "auc": todos["auc"], "auc_ic95": todos["auc_ic95"], "brier_principales": princ["brier"],
               "brier_skill_principales": princ["brier_skill"], "auc_principales": princ["auc"],
               "auc_principales_ic95": princ["auc_ic95"],
               "tasa_base": round(tasas["todos"], 4), "tasa_base_principales": round(tasas["principales"], 4)}
    m["artefacto"] = exportar(log, calibracion["logistica"], fondo, resumen, d)

    if a.produccion:
        m["produccion"] = probar_produccion(leer_produccion(DATOS / "produccion_2026.csv"),
                                            leer_catalogo(DATOS / "2026" / "catalogo.csv"), Modelo.cargar())
    RUTA_METRICAS.write_text(json.dumps(m, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("escrito", RUTA_METRICAS)


if __name__ == "__main__":
    main()
