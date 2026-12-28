"""Variables del modelo de réplicas (014): distancias, ventanas, duplicados y ausencia de fuga."""

import pytest

from observatorio.replicas.variables import (
    Fondo,
    Sismo,
    calcular,
    celda,
    centro,
    columnas_de,
    distancia_km,
    es_principal,
    hubo_replica,
    quitar_duplicados,
)

T = 1_700_000_000.0
DIA = 86400
BASE = Sismo(T, 10.0, 20.0, 6.0, 15.0)
SIN_FONDO = Fondo()


def otro(dt, mag=4.5, lat=10.0, lon=20.0, prof=10.0):
    return Sismo(T + dt, lat, lon, mag, prof)


def test_distancia_conocida():
    assert distancia_km(40.4168, -3.7038, 41.3874, 2.1686) == pytest.approx(505, abs=2)  # Madrid-Barcelona
    assert distancia_km(5, 5, 5, 5) == 0


def test_distancia_cruza_180_y_polo():
    assert distancia_km(0, 179.9, 0, -179.9) == pytest.approx(22.2, abs=0.1)
    assert distancia_km(89.9, 0, 89.9, 180) == pytest.approx(22.2, abs=0.1)


def test_historial_al_otro_lado_de_180():
    s = Sismo(T, -20.0, 179.8, 5.5, 10.0)
    assert calcular(s, [otro(-DIA / 2, lat=-20.0, lon=-179.8)], SIN_FONDO)["n_1d"] == 1


def test_historial_cerca_del_polo():
    s = Sismo(T, 89.8, 0.0, 5.5, 10.0)
    assert calcular(s, [otro(-DIA / 2, lat=89.8, lon=180.0)], SIN_FONDO)["n_1d"] == 1


def test_ventanas_anidadas():
    historial = [otro(-0.5 * DIA, 4.6), otro(-3 * DIA, 5.2), otro(-20 * DIA, 5.9), otro(-31 * DIA, 7.0)]
    v = calcular(BASE, historial, SIN_FONDO)
    assert (v["n_1d"], v["n_7d"], v["n_30d"]) == (1, 2, 3)
    assert v["mag_max_7d"] == 5.2


def test_bordes_de_las_ventanas():
    assert calcular(BASE, [otro(-DIA)], SIN_FONDO)["n_1d"] == 1
    assert calcular(BASE, [otro(-DIA - 1)], SIN_FONDO)["n_1d"] == 0
    assert calcular(BASE, [otro(-30 * DIA)], SIN_FONDO)["n_30d"] == 1
    assert calcular(BASE, [otro(-30 * DIA - 1)], SIN_FONDO)["n_30d"] == 0


def test_filtra_radio_y_magnitud():
    lejos = otro(-3600, lat=11.0)  # 111 km
    flojo = otro(-3600, mag=4.4)
    assert calcular(BASE, [lejos, flojo], SIN_FONDO)["n_30d"] == 0


def test_el_futuro_no_cambia_las_variables():
    pasado = [otro(-3600), otro(-5 * DIA, 5.0)]
    futuro = [BASE, otro(-30, 6.5), otro(-10, 6.5), otro(0, 6.5), otro(5, 6.5), otro(3600, 7.0)]
    assert calcular(BASE, pasado + futuro, SIN_FONDO) == calcular(BASE, pasado, SIN_FONDO)
    assert es_principal(BASE, pasado + futuro)


def test_sin_historial_ni_profundidad():
    v = calcular(Sismo(T, 0.0, 0.0, 5.0, None), [], SIN_FONDO)
    assert v == {
        "magnitud": 5.0, "profundidad": 10.0, "n_1d": 0.0, "n_7d": 0.0, "n_30d": 0.0, "mag_max_7d": 0.0,
        "tasa_fondo": 0.0,
    }


def test_duplicados_cuentan_una_vez_y_gana_la_mayor_magnitud():
    a, b = otro(-3600, 4.8), otro(-3590, 5.0, lat=10.3)
    assert quitar_duplicados([a, b]) == [b]
    v = calcular(BASE, [b, a], SIN_FONDO)
    assert v["n_1d"] == 1 and v["mag_max_7d"] == 5.0


def test_no_son_duplicados_si_estan_lejos_o_separados():
    a, lejos, tarde = otro(0), otro(5, lat=12.0), otro(31)
    assert quitar_duplicados([tarde, a, lejos]) == [a, lejos, tarde]


def test_duplicados_en_cadena():
    # A-B y B-C se tocan, pero A-C no: se queda B si es el mayor, y A y C si no lo es.
    a, b, c = otro(0, 4.6), otro(20, 5.0), otro(40, 4.7)
    assert quitar_duplicados([a, b, c]) == [b]
    b = otro(20, 4.5)
    assert quitar_duplicados([a, b, c]) == [a, c]


def test_replica_bordes_de_24_horas():
    assert hubo_replica(BASE, [otro(30)]) == (False, None)
    assert hubo_replica(BASE, [otro(31)]) == (True, 4.5)
    assert hubo_replica(BASE, [otro(DIA)]) == (True, 4.5)
    assert hubo_replica(BASE, [otro(DIA + 1)]) == (False, None)
    assert hubo_replica(BASE, [otro(-3600, 6.0), BASE]) == (False, None)


def test_replica_devuelve_la_mayor():
    assert hubo_replica(BASE, [otro(100, 4.6), otro(200, 5.3), otro(300, 4.4), otro(400, 7, lat=12)]) == (True, 5.3)


def test_principal():
    assert es_principal(BASE, [otro(-DIA, 5.9)])
    assert not es_principal(BASE, [otro(-DIA, 6.0)])
    assert es_principal(BASE, [otro(-31 * DIA, 7.0)])
    assert es_principal(BASE, [otro(-DIA, 7.0, lat=12.0)])


def test_celdas_validas_en_todo_el_planeta():
    for lat in (-90, -89.99, -45.3, 0, 60, 89.99, 90):
        for lon in (-180, -179.99, 0, 179.99, 180):
            fila, columna = celda(lat, lon)
            assert 0 <= fila < 180 and 0 <= columna < columnas_de(fila)
            assert celda(*centro(fila, columna)) == (fila, columna)
    assert celda(10, 180) == celda(10, -180)


def test_tasa_de_fondo():
    fondo = Fondo({celda(10.0, 20.0): 12.5})
    assert calcular(BASE, [], fondo)["tasa_fondo"] == 12.5
    assert fondo.tasa(-10.0, 20.0) == 0.0
