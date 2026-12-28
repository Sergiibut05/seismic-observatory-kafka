"""Inferencia del modelo de réplicas: una regresión logística leída de un JSON. Solo biblioteca estándar.

p = sigmoide(a · (intercepto + Σ coeficiente · (f(x) − media) / escala) + b), con a y b de la calibración.
"""

import json
import math
from pathlib import Path

from .variables import Fondo

RUTA = Path(__file__).with_name("modelo.json")

TRANSFORMACIONES = {
    "identidad": lambda x: x,
    # Conteos: de 0 a 1 sismo previo cambia mucho más que de 50 a 51.
    "log1p": lambda x: math.log1p(max(0.0, x)),
    # Tasa de fondo en días/año. El 0,1 es un día en diez años: lo mínimo que se puede distinguir de cero.
    "log10_fondo": lambda x: math.log10(max(0.0, x) + 0.1),
    # Cuánto pasa de 4,4 el mayor de los previos; 0 si no hubo ninguno.
    "exceso": lambda x: max(0.0, x - 4.4),
    # Hasta 35 km no distingue: ahí muchas profundidades son un valor fijo (10, 33 o 35 km), no una medida.
    # Desde 100 km ya casi no hay réplicas y bajar más no cambia nada.
    "log10_35_100": lambda x: math.log10(min(100.0, max(35.0, x))),
}


def sigmoide(z: float) -> float:
    if z >= 0:
        return 1 / (1 + math.exp(-z))
    e = math.exp(z)
    return e / (1 + e)


class Modelo:
    def __init__(self, datos: dict):
        self.version: str = datos["version"]
        self.metricas: dict = datos["metricas"]
        self.entrenado_hasta: str = datos["entrenado_hasta"]
        self._terminos: list[dict] = datos["terminos"]
        self.variables: list[str] = list(dict.fromkeys(t["variable"] for t in self._terminos))
        self._intercepto = float(datos["intercepto"])
        self._a = float(datos["calibracion"]["a"])
        self._b = float(datos["calibracion"]["b"])
        # Formato compacto: {"fila": [columna, tasa, columna, tasa, ...]}
        self.fondo = Fondo(
            {
                (int(fila), int(pares[i])): float(pares[i + 1])
                for fila, pares in datos["fondo"]["filas"].items()
                for i in range(0, len(pares), 2)
            }
        )

    @classmethod
    def cargar(cls, ruta: str | Path | None = None) -> "Modelo":
        return cls(json.loads(Path(ruta or RUTA).read_text(encoding="utf-8")))

    def _efectos(self, valores: dict[str, float]) -> dict[str, float]:
        efectos = dict.fromkeys(self.variables, 0.0)
        for t in self._terminos:
            x = TRANSFORMACIONES[t["transformacion"]](float(valores[t["variable"]]))
            efectos[t["variable"]] += self._a * t["coeficiente"] * (x - t["media"]) / t["escala"]
        return efectos

    def probabilidad(self, valores: dict[str, float]) -> float:
        return sigmoide(self._a * self._intercepto + self._b + sum(self._efectos(valores).values()))

    def factores(self, valores: dict[str, float]) -> list[dict]:
        """Aporte de cada variable en log-odds frente a un sismo medio del entrenamiento, de mayor a menor."""
        return sorted(
            ({"variable": v, "valor": float(valores[v]), "efecto": e} for v, e in self._efectos(valores).items()),
            key=lambda f: -abs(f["efecto"]),
        )
