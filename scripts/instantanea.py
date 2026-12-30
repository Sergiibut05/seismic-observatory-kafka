"""Guarda las respuestas de la API que el panel enseña cuando el equipo que la sirve está apagado.

Pide lo mismo que el panel con los filtros por defecto y lo deja en `frontend/public/instantanea/`, un
JSON por ruta y un `manifest.json` con la fecha. Netlify lo publica con el panel, que solo lo usa si la
API no responde al abrirlo, y siempre avisando de cuándo son los datos.

- Si falla una ruta imprescindible no se toca nada: se queda la instantánea anterior completa.
- `/replicas` y `/replicas/resumen` son opcionales: una API anterior a la feature 014 responde 404 y el
  panel oculta ese bloque.

Uso (desde la raíz del repo, sin instalar nada):

    python scripts/instantanea.py [--api http://127.0.0.1:8000]
"""

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode

DESTINO = Path(__file__).resolve().parents[1] / "frontend" / "public" / "instantanea"
LIMITE_BYTES = 1_500_000
ESPERA_S = 60
ESPACIOS = (",", ":")

# Ruta → nombre del archivo. Los nombres y las rutas los valida también el panel (puro/instantanea.ts).
OBLIGATORIAS = {
    "/status": "status.json",
    "/eventos/mapa": "eventos-mapa.json",
    "/eventos": "eventos.json",
    "/recuentos/pais": "recuentos-pais.json",
    "/recuentos/subregion": "recuentos-subregion.json",
    "/recuentos/hora": "recuentos-hora.json",
    "/distribuciones/magnitud": "distribuciones-magnitud.json",
    "/distribuciones/profundidad": "distribuciones-profundidad.json",
    "/comparacion-historica": "comparacion-historica.json",
}
# Tras «#», el nombre de una segunda consulta a la misma ruta.
OPCIONALES = {
    "/recuentos/hora#dias": "recuentos-dias.json",
    "/replicas": "replicas.json",
    "/replicas/resumen": "replicas-resumen.json",
}
DIAS_TENDENCIA = 14  # los mismos que puro/indicadores.ts


class RutaAusente(Exception):
    """La API responde, pero no tiene esa ruta (404 suyo, en JSON)."""


def iso(instante: datetime) -> str:
    return instante.strftime("%Y-%m-%dT%H:%M:%S.") + f"{instante.microsecond // 1000:03d}Z"


def consultas(ahora: datetime) -> dict[str, dict]:
    """Parámetros por defecto del panel: el mapa, últimas 24 h; la tabla, la primera página de 50."""
    hoy = ahora.replace(hour=0, minute=0, second=0, microsecond=0)
    return {
        "/recuentos/hora#dias": {"desde": iso(hoy - timedelta(days=DIAS_TENDENCIA))},
        "/eventos/mapa": {"desde": iso(ahora - timedelta(hours=24))},
        "/eventos": {"limite": 50, "desplazamiento": 0},
        "/replicas": {"limite": 40},
    }


def pedir(api: str, ruta: str, parametros: dict) -> dict:
    url = f"{api}{ruta}" + (f"?{urlencode(parametros)}" if parametros else "")
    # La cabecera evita la página de aviso de ngrok si --api es la URL pública.
    peticion = urllib.request.Request(url, headers={"ngrok-skip-browser-warning": "1"})
    try:
        with urllib.request.urlopen(peticion, timeout=ESPERA_S) as r:
            cuerpo = json.load(r)
    except urllib.error.HTTPError as e:
        # El 404 de un túnel caído es HTML: ese no significa que falte la ruta.
        if e.code == 404 and "json" in e.headers.get("Content-Type", ""):
            raise RutaAusente(ruta) from e
        raise
    if not isinstance(cuerpo, dict):
        raise ValueError(f"{ruta} no devolvió un objeto JSON")
    return cuerpo


def descargar(api: str, ahora: datetime) -> tuple[dict[str, dict], list[str]]:
    parametros = consultas(ahora)
    respuestas, ausentes = {}, []
    for ruta in {**OBLIGATORIAS, **OPCIONALES}:
        try:
            respuestas[ruta] = pedir(api, ruta.split("#")[0], parametros.get(ruta, {}))
        except RutaAusente:
            if ruta in OBLIGATORIAS:
                raise
            ausentes.append(ruta)
    if respuestas["/status"].get("base_de_datos") != "conectada":
        raise ValueError("la API no tiene conexión con su base de datos")
    return respuestas, ausentes


def guardar(destino: Path, respuestas: dict[str, dict], ausentes: list[str], ahora: datetime) -> int:
    """Escribe los archivos y devuelve los bytes. El manifiesto va el último: sin él no hay instantánea."""
    nombres = {**OBLIGATORIAS, **OPCIONALES}
    archivos = {
        nombres[ruta]: json.dumps(cuerpo, ensure_ascii=False, separators=ESPACIOS)
        for ruta, cuerpo in respuestas.items()
    }
    manifiesto = {
        "version": 1,
        "generada_en": iso(ahora),
        "archivos": {ruta: nombres[ruta] for ruta in respuestas},
        "ausentes": ausentes,
    }
    archivos["manifest.json"] = json.dumps(manifiesto, ensure_ascii=False, indent=2) + "\n"
    total = sum(len(texto.encode()) for texto in archivos.values())
    if total >= LIMITE_BYTES:
        raise ValueError(f"la instantánea ocupa {total} bytes y el máximo es {LIMITE_BYTES}")

    destino.mkdir(parents=True, exist_ok=True)
    for nombre, texto in archivos.items():
        temporal = destino / f".{nombre}.tmp"
        temporal.write_text(texto, encoding="utf-8")
        os.replace(temporal, destino / nombre)
    for nombre in set(nombres.values()) - set(archivos):  # una ruta que antes estaba y ya no
        (destino / nombre).unlink(missing_ok=True)
    return total


def main() -> int:
    args = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    args.add_argument("--api", default="http://127.0.0.1:8000", help="origen de la API (por defecto, %(default)s)")
    api = args.parse_args().api.rstrip("/")
    ahora = datetime.now(timezone.utc)
    try:
        respuestas, ausentes = descargar(api, ahora)
        total = guardar(DESTINO, respuestas, ausentes, ahora)
    except (OSError, ValueError, RutaAusente) as e:
        print(f"service=instantanea result=error motivo={type(e).__name__}: {e}", file=sys.stderr)
        return 1
    print(
        f"service=instantanea result=persistido rutas={len(respuestas)} "
        f"ausentes={','.join(ausentes) or '-'} bytes={total} generada_en={iso(ahora)}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
