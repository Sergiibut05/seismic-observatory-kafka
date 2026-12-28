"""Copia a Supabase, desde el PostgreSQL local, lo que leen los cuadros de mando (notebook y Metabase).

Solo añade: no borra ni modifica nada de lo que ya hay en Supabase.

- `live.evento_actual`: los terremotos reales (no sintéticos) que Supabase aún no tiene. Un evento
  local se salta si Supabase ya tiene ese mismo terremoto aunque sea con otro id (comparten un
  informe de origen: misma fuente y mismo id en la fuente), para no duplicarlo.
- `live.versiones_evento`: la versión vigente de cada evento copiado (con su JSON original, del que
  los cuadros de mando extraen coordenadas y lugar).
- `ingesta.consultas`: las consultas a los feeds que Supabase no tiene (misma fuente y misma hora).

Uso (desde la raíz del repo, con el stack de compose.yaml levantado):

    docker run --rm --network seismic-observatory_default --env-file .env \
        -e LOCAL_DB_URL="postgresql://observatorio:<clave>@postgres:5432/observatorio" \
        -v ./scripts:/scripts:ro observatorio-jupyter:local \
        python /scripts/copiar_a_supabase.py [--desde 2026-06-10] [--seco]
"""

import argparse
import os
import time

import psycopg
from psycopg.types.json import Jsonb

LOTE = 2000
COLS_EVENTO = ["event_id", "updated", "ocurrencia", "magnitud", "profundidad", "longitud", "latitud",
               "pais_codigo", "pais_nombre", "source", "mode", "sintetico", "ingested_at", "processed_at", "fuentes"]
COLS_VERSION = ["event_id", "updated", "schema_version", "source", "mode", "sintetico", "ingested_at",
                "processed_at", "topic", "particion", "offset_kafka", "original", "fuentes"]
COLS_CONSULTA = ["url", "acabada_en", "http_status", "bytes", "sha256", "features", "publicados", "omitidos",
                 "excluidos", "copia_nueva", "error", "fuente"]


def informes(event_id: str, original) -> set[tuple[str, str]]:
    """(fuente, id en la fuente) de los informes que forman el evento."""
    claves = set()
    for f in (original or {}).get("fuentes") or []:
        if f.get("fuente") and f.get("id"):
            claves.add((f["fuente"], str(f["id"])))
    # El id canónico también identifica a quien creó el evento: USGS tal cual, el resto con prefijo.
    fuente, _, resto = event_id.partition("-")
    claves.add((fuente, resto) if fuente == "emsc" and resto else ("usgs", event_id))
    return claves


def main():
    args = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    args.add_argument("--desde", default="1970-01-01", help="solo eventos ocurridos desde esta fecha (UTC)")
    args.add_argument("--seco", action="store_true", help="cuenta lo que copiaría, sin escribir nada")
    a = args.parse_args()
    t0 = time.monotonic()

    local = psycopg.connect(os.environ["LOCAL_DB_URL"], connect_timeout=15)
    remoto = psycopg.connect(os.environ["SUPABASE_DB_URL"], sslmode="require", connect_timeout=15)

    # ── Lo que ya tiene Supabase ──────────────────────────────────────
    ids_remotos, informes_remotos = set(), set()
    for event_id, original in remoto.execute(
            "SELECT e.event_id, v.original FROM live.evento_actual e "
            "LEFT JOIN live.versiones_evento v ON v.event_id = e.event_id AND v.updated = e.updated"):
        ids_remotos.add(event_id)
        informes_remotos |= informes(event_id, original)
    print(f"Supabase tiene {len(ids_remotos)} eventos.", flush=True)

    # ── Eventos y su versión vigente, por lotes ───────────────────────
    sel = ", ".join([f"e.{c}" for c in COLS_EVENTO] + [f"v.{c} AS v_{c}" for c in COLS_VERSION])
    copiados = repetidos = 0
    with local.cursor(name="eventos") as cur:
        cur.itersize = LOTE
        cur.execute(f"""
            SELECT {sel} FROM live.evento_actual e
            JOIN live.versiones_evento v ON v.event_id = e.event_id AND v.updated = e.updated
            WHERE NOT e.sintetico AND e.ocurrencia >= %s ORDER BY e.ocurrencia""", (a.desde,))
        while filas := cur.fetchmany(LOTE):
            nuevos = []
            for fila in filas:
                evento, version = fila[:len(COLS_EVENTO)], fila[len(COLS_EVENTO):]
                original = version[COLS_VERSION.index("original")]
                if evento[0] in ids_remotos or informes(evento[0], original) & informes_remotos:
                    repetidos += 1
                    continue
                nuevos.append((evento, version))
            if nuevos and not a.seco:
                with remoto.transaction(), remoto.cursor() as w:
                    with w.copy(f"COPY live.evento_actual ({', '.join(COLS_EVENTO)}) FROM STDIN") as cp:
                        for evento, _ in nuevos:
                            cp.write_row(evento)
                    with w.copy(f"COPY live.versiones_evento ({', '.join(COLS_VERSION)}) FROM STDIN") as cp:
                        i = COLS_VERSION.index("original")
                        for _, version in nuevos:
                            cp.write_row(version[:i] + (Jsonb(version[i]),) + version[i + 1:])
            copiados += len(nuevos)
            print(f"  eventos: {copiados} copiados, {repetidos} ya estaban ({time.monotonic() - t0:.0f} s)", flush=True)

    # ── Consultas a los feeds ─────────────────────────────────────────
    ya = set(remoto.execute("SELECT fuente, acabada_en FROM ingesta.consultas").fetchall())
    consultas = [c for c in local.execute(f"SELECT {', '.join(COLS_CONSULTA)} FROM ingesta.consultas "
                                          "WHERE acabada_en IS NOT NULL")
                 if (c[-1], c[1]) not in ya]
    if consultas and not a.seco:
        with remoto.transaction(), remoto.cursor() as w:
            with w.copy(f"COPY ingesta.consultas ({', '.join(COLS_CONSULTA)}) FROM STDIN") as cp:
                for c in consultas:
                    cp.write_row(c)
    if not a.seco:
        remoto.execute("ANALYZE live.evento_actual")
        remoto.execute("ANALYZE live.versiones_evento")
        remoto.execute("ANALYZE ingesta.consultas")
        remoto.commit()

    modo = "(en seco, sin escribir) " if a.seco else ""
    print(f"Listo {modo}en {time.monotonic() - t0:.0f} s: {copiados} eventos nuevos, {repetidos} ya estaban, "
          f"{len(consultas)} consultas nuevas.")


if __name__ == "__main__":
    main()
