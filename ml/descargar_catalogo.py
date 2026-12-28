"""Descarga el catálogo USGS (FDSN) que usa el modelo de réplicas y lo deja en ml/data/ (fuera de Git).

- catalogo.csv: M ≥ 4,5 de 2001 a 2025, solo terremotos.
- conteos_completitud.csv: cuántos hay por año y décima de magnitud desde 4,0, para comprobar la completitud.

Cada tramo se guarda aparte, así que si se corta se puede repetir sin volver a pedir lo que ya está.
Solo biblioteca estándar:  python ml/descargar_catalogo.py
"""

import argparse
import csv
import io
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

URL = "https://earthquake.usgs.gov/fdsnws/event/1/query"
LIMITE = 20_000  # máximo de filas por consulta que admite USGS
AQUI = Path(__file__).resolve().parent


def pedir(inicio: str, fin: str, magnitud: float) -> list[dict]:
    parametros = {"format": "csv", "starttime": inicio, "endtime": fin, "minmagnitude": magnitud,
                  "eventtype": "earthquake", "orderby": "time-asc"}
    for intento in range(5):
        try:
            with urllib.request.urlopen(f"{URL}?{urllib.parse.urlencode(parametros)}", timeout=120) as r:
                filas = list(csv.DictReader(io.TextIOWrapper(r, encoding="utf-8")))
            break
        except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
            if intento == 4 or getattr(error, "code", 500) == 400:
                raise
            time.sleep(5 * 2**intento)
    if len(filas) >= LIMITE:
        raise RuntimeError(f"{inicio}–{fin}: {len(filas)} filas, el tramo está truncado")
    return filas


def tramos(anio: int, meses: int):
    for mes in range(1, 13, meses):
        fin = f"{anio + 1}-01-01" if mes + meses > 12 else f"{anio}-{mes + meses:02d}-01"
        yield f"{anio}-{mes:02d}-01", fin


def catalogo(carpeta: Path, desde: int, hasta: int, magnitud: float, meses: int) -> list[dict]:
    carpeta.mkdir(parents=True, exist_ok=True)
    todo = {}
    for anio in range(desde, hasta + 1):
        for inicio, fin in tramos(anio, meses):
            ruta = carpeta / f"m{magnitud}_{inicio}.csv"
            if not ruta.exists():
                filas = pedir(inicio, fin, magnitud)
                with open(ruta, "w", newline="", encoding="utf-8") as f:
                    w = csv.writer(f)
                    w.writerow(["id", "time", "latitude", "longitude", "mag", "depth", "type"])
                    w.writerows([[x[c] for c in ("id", "time", "latitude", "longitude", "mag", "depth", "type")]
                                 for x in filas])
                time.sleep(1)
            with open(ruta, encoding="utf-8") as f:
                for x in csv.DictReader(f):
                    if x["type"] == "earthquake" and x["mag"]:
                        todo[x["id"]] = x  # el id evita repetir un sismo que caiga en el borde de dos tramos
        print(anio, len(todo), flush=True)
    return sorted(todo.values(), key=lambda x: (x["time"], x["id"]))


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--destino", type=Path, default=AQUI / "data")
    p.add_argument("--desde", type=int, default=2001)
    p.add_argument("--hasta", type=int, default=2025)
    p.add_argument("--sin-completitud", action="store_true", help="no descarga desde M 4,0")
    a = p.parse_args()

    filas = catalogo(a.destino / "tramos", a.desde, a.hasta, 4.5, 12)
    with open(a.destino / "catalogo.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "t", "latitud", "longitud", "magnitud", "profundidad"])
        for x in filas:
            t = datetime.fromisoformat(x["time"].replace("Z", "+00:00")).astimezone(timezone.utc).timestamp()
            w.writerow([x["id"], f"{t:.3f}", x["latitude"], x["longitude"], x["mag"], x["depth"]])
    print("catalogo.csv:", len(filas), "terremotos")

    if a.sin_completitud:
        return
    # Para la completitud basta con contar: se bajan desde M 4,0 y solo se guarda el recuento.
    conteo = Counter()
    for x in catalogo(a.destino / "tramos", a.desde, a.hasta, 4.0, 3):
        conteo[x["time"][:4], f"{float(x['mag']):.1f}"] += 1
    with open(a.destino / "conteos_completitud.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["anio", "magnitud", "n"])
        w.writerows([anio, mag, n] for (anio, mag), n in sorted(conteo.items()))


if __name__ == "__main__":
    main()
