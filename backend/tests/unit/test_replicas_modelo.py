"""Inferencia del modelo de réplicas (014): la cuenta, los factores y el artefacto que se sirve."""

import json
import math

import pytest

from observatorio.replicas.modelo import RUTA, TRANSFORMACIONES, Modelo, sigmoide
from observatorio.replicas.variables import Sismo, calcular

VARIABLES = {"magnitud", "profundidad", "n_1d", "n_7d", "n_30d", "mag_max_7d", "tasa_fondo"}
JUGUETE = {
    "version": "prueba",
    "entrenado_hasta": "2022-12-31",
    "metricas": {},
    "intercepto": -1.0,
    "calibracion": {"a": 0.5, "b": 0.25},
    "terminos": [
        {"variable": "magnitud", "transformacion": "identidad", "media": 5.0, "escala": 0.5, "coeficiente": 1.0},
        {"variable": "n_7d", "transformacion": "log1p", "media": 0.0, "escala": 1.0, "coeficiente": 2.0},
    ],
    "fondo": {"filas": {"100": [200, 3.5, 201, 0.4]}},
}


@pytest.fixture(scope="module")
def modelo():
    return Modelo.cargar()


def test_probabilidad_a_mano():
    m = Modelo(JUGUETE)
    z = 0.5 * (-1.0 + 1.0 * (6.0 - 5.0) / 0.5 + 2.0 * math.log(4)) + 0.25
    assert m.probabilidad({"magnitud": 6.0, "n_7d": 3}) == pytest.approx(1 / (1 + math.exp(-z)))


def test_factores_ordenados_y_suman_el_logit():
    m = Modelo(JUGUETE)
    valores = {"magnitud": 5.5, "n_7d": 3}
    f = m.factores(valores)
    assert [x["variable"] for x in f] == ["n_7d", "magnitud"]
    p = m.probabilidad(valores)
    assert 0.5 * -1.0 + 0.25 + sum(x["efecto"] for x in f) == pytest.approx(math.log(p / (1 - p)))


def test_fondo_compacto():
    fondo = Modelo(JUGUETE).fondo
    assert fondo.celdas == {(100, 200): 3.5, (100, 201): 0.4}


def test_sigmoide_no_desborda():
    assert sigmoide(-2000) == 0.0 and sigmoide(2000) == 1.0


def test_artefacto_carga_y_es_pequeno(modelo):
    assert set(modelo.variables) == VARIABLES
    assert {"brier", "auc", "auc_principales"} <= set(modelo.metricas)
    assert RUTA.stat().st_size < 500_000
    datos = json.loads(RUTA.read_text(encoding="utf-8"))
    assert all(t["transformacion"] in TRANSFORMACIONES and t["escala"] > 0 for t in datos["terminos"])


def test_artefacto_da_probabilidades_razonables(modelo):
    def p(magnitud, historial=()):
        s = Sismo(1_700_000_000.0, 38.0, 142.5, magnitud, 20.0)
        return modelo.probabilidad(calcular(s, historial, modelo.fondo))

    assert 0 < p(5.0) < p(6.0) < p(7.5) < 1
    activa = [Sismo(1_700_000_000.0 - 3600 * h, 38.0, 142.5, 4.8, 20.0) for h in range(1, 15)]
    assert p(5.5, activa) > p(5.5)


def test_artefacto_reproduce_los_ejemplos_del_entrenamiento(modelo):
    """ml/entrenar.py guarda unos casos con la probabilidad que dio scikit-learn: aquí tienen que salir iguales."""
    ejemplos = json.loads(RUTA.read_text(encoding="utf-8")).get("ejemplos", [])
    assert ejemplos
    for e in ejemplos:
        assert modelo.probabilidad(e["valores"]) == pytest.approx(e["probabilidad"], abs=1e-6)
