"""Servicio de réplicas (014): qué se predice, qué se verifica y cuándo no se decide nada.

La base es una imitación en memoria de `persistencia`: el SQL real, los índices y los tiempos se
comprueban contra PostgreSQL aparte.
"""

import asyncio
import json
import logging
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import psycopg
import pytest

from observatorio.common.config import ConfigError, ajustes_replicas
from observatorio.common.db import SinConexion
from observatorio.common.health import EstadoSalud
from observatorio.replicas import __main__ as principal
from observatorio.replicas import app
from observatorio.replicas import persistencia as bd
from observatorio.replicas.modelo import Modelo
from observatorio.replicas.variables import Sismo, distancia_km

UTC = timezone.utc
AHORA = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
H = timedelta(hours=1)


class ModeloFalso:
    version = "prueba-1"
    fondo = Modelo.cargar().fondo

    def __init__(self, p=0.25):
        self.p = p

    def probabilidad(self, valores):
        return self.p

    def factores(self, valores):
        return [{"variable": "n_7d", "valor": valores["n_7d"], "efecto": 0.5}]


class Catalogo:
    """Eventos y predicciones en memoria con las mismas reglas que el SQL de `persistencia`."""

    def __init__(self):
        self.eventos: dict[str, tuple[datetime, Sismo]] = {}
        self.predicciones: dict[str, dict] = {}
        self.ingesta: datetime | None = AHORA
        self.hueco = timedelta(minutes=20)
        self.historiales_pedidos: list[datetime] = []
        self.conectada = True

    def evento(self, event_id, cuando, mag, lat=10.0, lon=20.0, prof=10.0):
        self.eventos[event_id] = (cuando, Sismo(cuando.timestamp(), lat, lon, mag, prof))


@pytest.fixture
def cat(monkeypatch):
    c = Catalogo()

    async def leer_candidatos(db, desde, hasta, cursor=None, lote=None):
        lote = bd.LOTE  # como el valor por defecto, pero modificable desde el test
        filas = sorted(
            (t, i, s)
            for i, (t, s) in c.eventos.items()
            if s.magnitud >= 5.0 and desde <= t < hasta and i not in c.predicciones and (cursor is None or (t, i) > cursor)
        )
        return [bd.Candidato(i, t, t, s, "País") for t, i, s in filas[:lote]]

    async def sismos(desde, hasta):
        return [s for t, s in c.eventos.values() if s.magnitud >= 4.5 and desde <= t <= hasta]

    async def leer_historial(db, ocurrencia, latitud):
        c.historiales_pedidos.append(ocurrencia)
        return await sismos(ocurrencia - bd.HISTORIAL, ocurrencia - bd.SEPARACION)

    async def leer_posteriores(db, ocurrencia, latitud):
        return await sismos(ocurrencia, ocurrencia + bd.VENTANA)

    async def posiciones(db, ocurrencia):
        return [
            (p["sismo"].latitud, p["sismo"].longitud)
            for p in c.predicciones.values()
            if abs(p["ocurrencia"] - ocurrencia) <= bd.SEPARACION
        ]

    async def lugar(db, event_id, updated):
        return "5 km al N de Prueba"

    async def guardar(db, candidato, prediccion):
        if candidato.event_id in c.predicciones:
            return False
        c.predicciones[candidato.event_id] = {
            "ocurrencia": candidato.ocurrencia, "sismo": candidato.sismo, "prediccion": prediccion, "resultado": None,
        }
        return True

    async def ingesta(db, instante):
        return c.ingesta if c.ingesta is not None and c.ingesta <= instante else None

    async def vencidas(db, hasta, cursor=None, lote=None):
        filas = sorted(
            (p["ocurrencia"], i) for i, p in c.predicciones.items()
            if p["resultado"] is None and p["ocurrencia"] <= hasta and (cursor is None or (p["ocurrencia"], i) > cursor)
        )
        return [bd.Vencida(i, t, t + bd.VENTANA, c.predicciones[i]["sismo"]) for t, i in filas[: bd.LOTE]]

    async def hueco(db, desde, hasta):
        return c.hueco

    async def cerrar(db, event_id, cuando, hubo, magnitud):
        if c.predicciones[event_id]["resultado"] is not None:
            return False
        c.predicciones[event_id]["resultado"] = (hubo, magnitud)
        return True

    async def primera(db):
        return min((t for t, _ in c.eventos.values()), default=None)

    for nombre, funcion in {
        "leer_candidatos": leer_candidatos, "leer_historial": leer_historial, "leer_posteriores": leer_posteriores,
        "posiciones_predichas": posiciones, "leer_lugar": lugar, "guardar_prediccion": guardar,
        "ingesta_correcta_hasta": ingesta, "leer_vencidas": vencidas, "mayor_hueco": hueco,
        "guardar_verificacion": cerrar, "primera_ocurrencia": primera,
    }.items():
        monkeypatch.setattr(bd, nombre, funcion)
    return c


def correr(corrutina):
    return asyncio.run(corrutina)


def ciclo(cat, ahora=AHORA, modelo=None):
    return correr(app.ciclo(None, modelo or ModeloFalso(), reloj=lambda: ahora))


# --- Predicción --------------------------------------------------------------


def test_predice_los_de_5_o_mas_de_las_ultimas_24_h(cat):
    cat.evento("nuevo", AHORA - 0.2 * H, 5.0)
    cat.evento("flojo", AHORA - 2 * H, 4.9, lat=-30)
    cat.evento("viejo", AHORA - 25 * H, 6.0, lat=40)
    predichas, _ = ciclo(cat)
    assert predichas["persistido"] == 1 and set(cat.predicciones) == {"nuevo"}
    p = cat.predicciones["nuevo"]["prediccion"]
    assert (p.modelo_version, p.origen, p.lugar, p.emitida_en) == ("prueba-1", "directo", "5 km al N de Prueba", AHORA)
    assert p.principal is True and p.probabilidad == 0.25 and p.variables["magnitud"] == 5.0


@pytest.mark.parametrize("retraso, origen", [(60, "directo"), (61, "retrospectiva")])
def test_el_origen_depende_del_retraso(cat, retraso, origen):
    cat.evento("a", AHORA - timedelta(minutes=retraso), 5.5)
    ciclo(cat)
    assert cat.predicciones["a"]["prediccion"].origen == origen


def test_una_prediccion_no_se_reescribe_aunque_el_sismo_se_revise(cat):
    cat.evento("a", AHORA - 0.5 * H, 5.0)
    ciclo(cat)
    antes = cat.predicciones["a"]["prediccion"]
    cat.evento("a", AHORA - 0.5 * H, 6.2)
    predichas, _ = ciclo(cat, AHORA + H, ModeloFalso(0.9))
    assert not predichas["persistido"] and cat.predicciones["a"]["prediccion"] is antes


def test_un_4_9_revisado_a_5_1_se_predice_entonces(cat):
    cat.evento("a", AHORA - 2 * H, 4.9)
    ciclo(cat)
    assert not cat.predicciones
    cat.evento("a", AHORA - 2 * H, 5.1)
    ciclo(cat)
    assert cat.predicciones["a"]["prediccion"].origen == "retrospectiva"


def test_otro_informe_del_mismo_terremoto_no_crea_otra_prediccion(cat):
    cat.evento("usgs", AHORA - H, 5.4)
    cat.evento("emsc", AHORA - H + timedelta(seconds=12), 5.3, lat=10.3)
    cat.evento("lejos", AHORA - H + timedelta(seconds=12), 5.3, lat=-40)
    cat.evento("despues", AHORA - H + timedelta(seconds=45), 5.3)
    predichas, _ = ciclo(cat)
    assert set(cat.predicciones) == {"usgs", "lejos", "despues"} and predichas["omitido"] == 1


def test_el_historial_solo_mira_hacia_atras(cat):
    cat.evento("previo", AHORA - 5 * H, 5.8)
    cat.evento("a", AHORA - 3 * H, 5.2)
    cat.evento("posterior", AHORA - 2 * H, 4.8)
    ciclo(cat)
    p = cat.predicciones["a"]["prediccion"]
    assert p.variables["n_1d"] == 1 and p.variables["mag_max_7d"] == 5.8 and p.principal is False
    assert cat.predicciones["previo"]["prediccion"].variables["n_1d"] == 0


def test_sin_profundidad_tambien_se_predice(cat):
    cat.evento("a", AHORA - H, 5.2, prof=None)
    ciclo(cat)
    assert cat.predicciones["a"]["sismo"].profundidad is None
    json.dumps(cat.predicciones["a"]["prediccion"].variables, allow_nan=False)


@pytest.mark.parametrize("valor", [float("nan"), float("inf")])
def test_un_sismo_que_falla_no_bloquea_al_resto(cat, valor):
    class Falla(ModeloFalso):
        def probabilidad(self, valores):
            return valor if valores["magnitud"] == 5.5 else 0.1

    cat.evento("malo", AHORA - 3 * H, 5.5)
    cat.evento("bueno", AHORA - 2 * H, 5.1, lat=50)
    predichas, _ = ciclo(cat, modelo=Falla())
    assert set(cat.predicciones) == {"bueno"} and predichas["error"] == 1


@pytest.mark.parametrize("error", [SinConexion("x"), TimeoutError(), psycopg.OperationalError("x"), psycopg.errors.UndefinedTable("x")])
def test_un_fallo_de_la_base_no_se_toma_por_un_fallo_del_sismo(cat, monkeypatch, error):
    async def romper(*a):
        raise error

    monkeypatch.setattr(bd, "leer_historial", romper)
    cat.evento("a", AHORA - H, 5.2)
    with pytest.raises(type(error)):
        ciclo(cat)


# --- Verificación --------------------------------------------------------------


def predicha(cat, hace=31 * H, mag=5.5, event_id="a"):
    cuando = AHORA - hace
    cat.evento(event_id, cuando, mag)
    cat.predicciones[event_id] = {"ocurrencia": cuando, "sismo": cat.eventos[event_id][1], "prediccion": None, "resultado": None}
    return cuando


def test_verifica_con_replica_y_guarda_la_mayor(cat):
    t = predicha(cat)
    cat.ingesta = AHORA - 2 * H
    cat.evento("r1", t + 3 * H, 4.6)
    cat.evento("r2", t + 24 * H, 4.9)
    cat.evento("tarde", t + 24 * H + timedelta(seconds=1), 5.9)
    cat.evento("lejos", t + 3 * H, 6.0, lat=12)
    _, verificadas = ciclo(cat)
    assert verificadas["verificada"] == 1 and cat.predicciones["a"]["resultado"] == (True, 4.9)


def test_sin_replica_queda_como_no_cumplida_y_no_se_repite(cat):
    predicha(cat)
    cat.ingesta = AHORA - 2 * H
    ciclo(cat)
    assert cat.predicciones["a"]["resultado"] == (False, None)
    _, otra = ciclo(cat)
    assert not otra["verificada"]


def test_no_verifica_antes_de_30_h(cat):
    predicha(cat, hace=29.9 * H)
    cat.ingesta = AHORA - 2 * H
    _, verificadas = ciclo(cat)
    assert not verificadas and cat.predicciones["a"]["resultado"] is None


@pytest.mark.parametrize("ingesta", [None, AHORA - 7 * H - timedelta(seconds=1), AHORA - 0.5 * H])
def test_sin_ingesta_asentada_tras_el_vencimiento_espera(cat, ingesta):
    """Nunca, solo antes de `vence_en`, o recién vuelta la red (los datos aún están en la tubería)."""
    predicha(cat)  # vence hace 7 h
    cat.ingesta = ingesta
    _, verificadas = ciclo(cat)
    assert verificadas["sin_ingesta"] == 1 and cat.predicciones["a"]["resultado"] is None


def test_con_un_hueco_en_el_catalogo_espera_al_relleno(cat):
    predicha(cat)
    cat.ingesta = AHORA - 2 * H
    cat.hueco = timedelta(hours=11)
    _, verificadas = ciclo(cat)
    assert verificadas["sin_cobertura"] == 1 and cat.predicciones["a"]["resultado"] is None
    cat.hueco = timedelta(minutes=30)
    ciclo(cat)
    assert cat.predicciones["a"]["resultado"] == (False, None)


# --- --retro ------------------------------------------------------------------


def retro(cat, fecha, **kwargs):
    return correr(app.rellenar(None, ModeloFalso(), fecha, reloj=lambda: AHORA, **kwargs))


def test_retro_pagina_y_deja_las_ultimas_24_h_al_ciclo(cat, monkeypatch):
    monkeypatch.setattr(bd, "LOTE", 3)
    cat.ingesta = AHORA - 2 * H
    cat.evento("primero", datetime(2026, 7, 1, tzinfo=UTC), 3.0)
    for i in range(10):
        cat.evento(f"e{i}", datetime(2026, 9, 1 + i, tzinfo=UTC), 5.1, lat=float(i * 5))
    cat.evento("reciente", AHORA - 0.1 * H, 5.1, lat=-50)
    cuenta = retro(cat, date(2026, 8, 15))
    assert cuenta["persistido"] == 10 and cuenta["verificada"] == 10 and "reciente" not in cat.predicciones
    assert {p["prediccion"].origen for p in cat.predicciones.values()} == {"retrospectiva"}
    assert not retro(cat, date(2026, 8, 15))["persistido"]


def test_retro_no_predice_sin_30_dias_de_catalogo_detras(cat):
    cat.evento("primero", datetime(2026, 7, 1, tzinfo=UTC), 3.0)
    cat.evento("sin_historial", datetime(2026, 7, 20, tzinfo=UTC), 5.5)
    cat.evento("con_historial", datetime(2026, 8, 2, tzinfo=UTC), 5.5)
    retro(cat, date(2026, 1, 1))
    assert set(cat.predicciones) == {"con_historial"}


def test_retro_se_detiene_con_la_parada(cat):
    cat.evento("primero", datetime(2026, 7, 1, tzinfo=UTC), 3.0)
    cat.evento("a", datetime(2026, 9, 1, tzinfo=UTC), 5.5)

    async def caso():
        parada = asyncio.Event()
        parada.set()
        return await app.rellenar(None, ModeloFalso(), date(2026, 8, 15), reloj=lambda: AHORA, parada=parada)

    assert not correr(caso()) and not cat.predicciones


@pytest.mark.parametrize("texto", ["2026-13-01", "ayer", "2999-01-01"])
def test_retro_rechaza_fechas_invalidas(texto, capsys):
    with pytest.raises(SystemExit) as salida:
        principal.main(["--retro", texto])
    assert salida.value.code == 2 and "--retro" in capsys.readouterr().err


# --- Bucle, configuración y esquema ----------------------------------------------


def test_el_bucle_reintenta_y_refleja_la_salud(monkeypatch):
    ajustes = ajustes_replicas({"POSTGRES_PASSWORD": "x", "RETRY_INITIAL_SECONDS": "0.01", "RETRY_MAX_SECONDS": "0.01"})
    estado = EstadoSalud(["ciclo"])
    vistos, esquemas = [], []

    async def caso():
        parada = asyncio.Event()

        async def asegurar(db):
            esquemas.append(1)

        async def ciclo_falso(db, modelo, *, parada, logger):
            vistos.append(estado.sano)
            if len(vistos) == 2:
                raise SinConexion("x")
            if len(vistos) == 4:
                parada.set()
            return app.Counter(), app.Counter()

        async def esperar(evento, segundos):
            return evento.is_set()

        monkeypatch.setattr(bd, "asegurar_modelo", asegurar)
        monkeypatch.setattr(app, "ciclo", ciclo_falso)
        monkeypatch.setattr(app, "esperar", esperar)
        await asyncio.wait_for(app._bucle(ajustes, Catalogo(), None, estado, parada, logging.getLogger("prueba")), 5)

    correr(caso())
    assert vistos == [False, True, False, True] and len(esquemas) == 1


def test_ajustes():
    ajustes = ajustes_replicas({"POSTGRES_PASSWORD": "secreta"})
    assert ajustes.intervalo_segundos == 60 and "secreta" not in repr(ajustes)
    assert ajustes.secretos() == ("secreta",)
    with pytest.raises(ConfigError, match="REPLICAS_INTERVALO_SEGUNDOS"):
        ajustes_replicas({"POSTGRES_PASSWORD": "x", "REPLICAS_INTERVALO_SEGUNDOS": "1"})


def test_la_banda_de_latitud_contiene_el_circulo_en_cualquier_punto():
    for latitud in (-89.9, -60.0, 0.0, 45.0, 89.9):
        fuera = min(90.0, latitud + bd.BANDA_LATITUD), max(-90.0, latitud - bd.BANDA_LATITUD)
        for borde in fuera:
            if abs(borde) < 90:
                assert distancia_km(latitud, 179.9, borde, 179.9) > 100


def test_las_consultas_estan_acotadas_y_el_indice_parcial_las_cubre():
    for consulta in (bd.SQL_CANDIDATOS, bd.SQL_SISMOS, bd.SQL_MAYOR_HUECO):
        assert "ocurrencia >" in consulta and "ocurrencia <" in consulta and "NOT" in consulta
    assert "magnitud >= 4.5 AND NOT sintetico" in bd.SQL_SISMOS
    assert any("WHERE magnitud >= 4.5 AND NOT sintetico" in s for s in bd._DDL)
    assert "DO NOTHING" in bd.SQL_INSERTAR and "verificada_en IS NULL" in bd.SQL_VERIFICAR


def test_el_ddl_coincide_con_db_init():
    ruta = Path(__file__).resolve().parents[3] / "db" / "init" / "007_replicas.sql"
    if not ruta.exists():
        pytest.skip("db/init no está en la imagen")

    def normal(texto):
        return re.sub(r"\s+", " ", re.sub(r"--[^\n]*", "", texto)).strip()

    sentencias = {normal(s) for s in ruta.read_text(encoding="utf-8").split(";")}
    assert {normal(s) for s in bd._DDL} <= sentencias
