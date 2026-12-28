import argparse
import asyncio
from datetime import date, datetime, timezone

from observatorio.common.config import ajustes_replicas, cargar_o_salir
from observatorio.common.logging import configurar_logging
from observatorio.replicas.app import ejecutar, ejecutar_retro


def _fecha(texto: str) -> date:
    try:
        fecha = datetime.strptime(texto, "%Y-%m-%d").date()
    except ValueError:
        raise argparse.ArgumentTypeError("debe ser una fecha AAAA-MM-DD") from None
    if fecha > datetime.now(timezone.utc).date():
        raise argparse.ArgumentTypeError("no puede ser una fecha futura")
    return fecha


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m observatorio.replicas", description="Probabilidad de réplica.")
    parser.add_argument(
        "--retro", type=_fecha, metavar="AAAA-MM-DD",
        help="rellena las predicciones retrospectivas desde esa fecha (UTC) y termina",
    )
    argumentos = parser.parse_args(argv)
    ajustes = cargar_o_salir("replicas", ajustes_replicas)
    configurar_logging("replicas", ajustes.log_level, ajustes.secretos())
    if argumentos.retro is not None:
        raise SystemExit(asyncio.run(ejecutar_retro(ajustes, argumentos.retro)))
    asyncio.run(ejecutar(ajustes))


if __name__ == "__main__":
    main()
