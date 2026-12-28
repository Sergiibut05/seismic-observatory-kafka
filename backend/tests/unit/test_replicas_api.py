"""`GET /replicas` y `GET /replicas/resumen` sobre la aplicación ASGI con una base falsa (feature 014)."""

from datetime import datetime, timedelta, timezone

import pytest
from test_api_rutas import BdFalsa, app_con, llamar, obtener

from observatorio.api import replicas as api
from observatorio.common.db import SinConexion

T = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)
FACTORES = [{"variable": "n_7d", "valor": 3.0, "efecto": 0.8}]


def fila(event_id="us1", hubo=None, magnitud_replica=None, profundidad=10.0, lugar="Prueba"):
    return (
        event_id, T, T + timedelta(minutes=5), T + timedelta(hours=24), "directo", 5.6, profundidad, 1.0, 2.0, lugar,
        "Chile", True, 0.312345, FACTORES, hubo, magnitud_replica,
    )


def bd(lista=(), balance=(), calibracion=(), existe=True):
    def responder(sql, params):
        if "to_regclass" in sql:
            return [(existe,)]
        assert existe, "no se consulta una tabla que no existe"
        return {
            api.SQL_TOTAL: [(len(lista),)], api.SQL_LISTA: list(lista),
            api.SQL_BALANCE: list(balance), api.SQL_CALIBRACION: list(calibracion),
        }[sql]

    return BdFalsa(responder)


def test_lista_con_la_forma_del_contrato():
    estado, cuerpo = obtener(app_con(bd([fila(), fila("us2", True, 4.8), fila("us3", False, None, None, None)])), "/replicas")
    assert estado == 200
    assert set(cuerpo) == {"modelo", "definicion", "aviso", "predicciones", "total", "generated_at"}
    assert set(cuerpo["modelo"]) == {"version", "entrenado_hasta", "brier", "auc", "auc_principales"}
    assert cuerpo["definicion"] == {"magnitud_sismo": 5.0, "magnitud_replica": 4.5, "radio_km": 100, "horas": 24}
    assert "No es una alerta" in cuerpo["aviso"] and cuerpo["total"] == 3
    primera = cuerpo["predicciones"][0]
    assert primera == {
        "event_id": "us1", "ocurrencia": "2026-12-20T12:00:00.000Z", "emitida_en": "2026-12-20T12:05:00.000Z",
        "vence_en": "2026-12-21T12:00:00.000Z", "origen": "directo", "magnitud": 5.6, "profundidad": 10.0,
        "latitud": 1.0, "longitud": 2.0, "lugar": "Prueba", "pais_nombre": "Chile", "principal": True,
        "probabilidad": 0.3123, "factores": FACTORES, "estado": "pendiente", "magnitud_replica": None,
    }
    assert [p["estado"] for p in cuerpo["predicciones"]] == ["pendiente", "cumplida", "no_cumplida"]


@pytest.mark.parametrize("query, limite", [("", 20), ("limite=1", 1), ("limite=100", 100)])
def test_limite(query, limite):
    base = bd()
    assert obtener(app_con(base), "/replicas", query)[0] == 200
    assert base.llamadas[-1] == (api.SQL_LISTA, [limite])


@pytest.mark.parametrize("query", ["limite=0", "limite=101", "limite=-1", "limite=", "limite=2.5", "limite=%C2%B2", "limite=5&limite=6"])
def test_limite_invalido(query):
    assert obtener(app_con(bd()), "/replicas", query) == (400, {"error": "parametro_invalido", "parametro": "limite"})


@pytest.mark.parametrize("ruta", ["/replicas", "/replicas/resumen"])
def test_parametro_desconocido_metodo_y_base_caida(ruta):
    assert obtener(app_con(bd()), ruta, "orden=1") == (400, {"error": "parametro_invalido", "parametro": "orden"})
    assert llamar(app_con(bd()), "POST", ruta)[0] == 405
    assert obtener(app_con(BdFalsa(error=SinConexion("host=secreto"))), ruta) == (503, {"error": "servicio_no_disponible"})


def test_resumen():
    base = bd(balance=[("directo", 4, 1, 1.2, 1, 0.15)], calibracion=[(1, 3, 0.1, 0.0), (5, 1, 0.9, 1.0)])
    _, cuerpo = obtener(app_con(base), "/replicas/resumen")
    assert cuerpo["directo"] == {
        "verificadas": 4, "pendientes": 1, "esperadas": 1.2, "observadas": 1, "tasa_esperada": 0.3,
        "tasa_observada": 0.25, "brier": 0.15,
    }
    assert cuerpo["retrospectiva"]["verificadas"] == 0 and cuerpo["retrospectiva"]["brier"] is None
    assert [(t["desde"], t["hasta"], t["n"]) for t in cuerpo["calibracion"]] == [
        (0.0, 0.2, 3), (0.2, 0.4, 0), (0.4, 0.6, 0), (0.6, 0.8, 0), (0.8, 1.0, 1),
    ]
    assert cuerpo["calibracion"][1]["esperada"] is None


@pytest.mark.parametrize("existe", [True, False])
def test_sin_tabla_o_sin_datos_no_es_un_error(existe):
    app = app_con(bd(existe=existe))
    _, lista = obtener(app, "/replicas")
    assert (lista["predicciones"], lista["total"]) == ([], 0)
    estado, resumen = obtener(app, "/replicas/resumen")
    assert estado == 200 and resumen["calibracion"] == []
    assert resumen["directo"] == {
        "verificadas": 0, "pendientes": 0, "esperadas": 0.0, "observadas": 0, "tasa_esperada": None,
        "tasa_observada": None, "brier": None,
    }


def test_un_modelo_ilegible_no_tumba_la_api(monkeypatch):
    def romper(ruta=None):
        raise ValueError("ruta interna")

    monkeypatch.setattr(api.Modelo, "cargar", romper)
    estado, cuerpo = obtener(app_con(bd([fila()])), "/replicas")
    assert estado == 200 and cuerpo["modelo"] is None and cuerpo["total"] == 1
    assert obtener(app_con(bd()), "/health")[0] in (200, 503)


def test_el_sql_solo_lee():
    for consulta in (api.SQL_EXISTE, api.SQL_TOTAL, api.SQL_LISTA, api.SQL_BALANCE, api.SQL_CALIBRACION):
        assert consulta.startswith("SELECT ") and ";" not in consulta
