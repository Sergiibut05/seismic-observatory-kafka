"""Relleno del estado actual al arrancar: por lotes y sin cargar la tabla de versiones entera."""

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

from observatorio.consumer import persistencia

T0 = datetime(2026, 12, 1, tzinfo=timezone.utc)


class BaseFalsa:
    """Aplica el LIMIT y el cursor (event_id, updated) sobre una lista ordenada."""

    def __init__(self, filas):
        self.filas = filas
        self.lotes = []

    async def consultar(self, consulta, params=None, timeout=3.0):
        _, ultimo_id, ultimo_updated, limite = params
        filas = [f for f in self.filas if ultimo_id is None or (f[0], f[1]) > (ultimo_id, ultimo_updated)]
        if filas:
            self.lotes.append(len(filas[:limite]))
        return filas[:limite]

    @asynccontextmanager
    async def transaccion(self, timeout=10.0):
        yield object()


def test_recorre_todas_las_versiones_por_lotes(monkeypatch):
    monkeypatch.setattr(persistencia, "LOTE_RELLENO", 2)
    # Contenido no válido: se salta, pero el recorrido tiene que avanzar y terminar igualmente.
    filas = [(f"ev{i // 2}", T0 + timedelta(hours=i), "usgs", "live", False, T0, T0, {}) for i in range(5)]
    db = BaseFalsa(filas)

    total = asyncio.run(asyncio.wait_for(persistencia.rellenar_estado(db, None, "live"), 5))

    assert total == 5
    assert db.lotes == [2, 2, 1]


def test_sin_versiones_pendientes_no_escribe():
    db = BaseFalsa([])
    assert asyncio.run(persistencia.rellenar_estado(db, None, "live")) == 0
    assert db.lotes == []
