// Indicadores de cabecera y tendencia diaria (015). Sin Angular.
import { EventoMapa, RecuentosHora } from '../modelos/api';

/** Días completos de la tendencia (además de hoy, en curso). También en `scripts/instantanea.py`. */
export const DIAS_TENDENCIA = 14;
const DIA_MS = 24 * 3600 * 1000;
/** Por debajo de esta diferencia (en %), dos cifras se dan por iguales. */
const DIFERENCIA_MINIMA = 1;

/** Medianoche UTC de hace `DIAS_TENDENCIA` días. */
export function inicioTendencia(ahoraMs: number): string {
  return new Date(Math.floor(ahoraMs / DIA_MS) * DIA_MS - DIAS_TENDENCIA * DIA_MS).toISOString();
}

export interface DiaTendencia {
  /** `2026-12-30`, en UTC. */
  dia: string;
  eventos: number;
  /** Hoy: el día aún no ha terminado y no se compara con los demás. */
  enCurso: boolean;
}

export interface Tendencia {
  dias: DiaTendencia[];
  /** Media de los días completos; `null` si no hay ninguno. */
  media: number | null;
}

/** Suma las ventanas de 1 h por día UTC. El día de `hasta` está en curso. */
export function tendenciaDiaria(r: RecuentosHora | null): Tendencia | null {
  if (!r?.ventanas?.length) return null;
  const porDia = new Map<string, number>();
  for (const v of r.ventanas) {
    const dia = v.inicio.slice(0, 10);
    porDia.set(dia, (porDia.get(dia) ?? 0) + v.recuento);
  }
  const hoy = new Date(r.hasta).toISOString().slice(0, 10);
  const dias = [...porDia].map(([dia, eventos]) => ({ dia, eventos, enCurso: dia === hoy }));
  const completos = dias.filter((d) => !d.enCurso);
  return {
    dias,
    media: completos.length
      ? completos.reduce((s, d) => s + d.eventos, 0) / completos.length
      : null,
  };
}

export interface Variacion {
  sentido: 'encima' | 'debajo' | 'igual';
  /** Diferencia en %, sin signo y redondeada. */
  pct: number;
}

export function variacion(valor: number, referencia: number | null): Variacion | null {
  if (referencia === null || referencia <= 0) return null;
  const pct = (valor / referencia - 1) * 100;
  if (Math.abs(pct) < DIFERENCIA_MINIMA) return { sentido: 'igual', pct: 0 };
  return { sentido: pct > 0 ? 'encima' : 'debajo', pct: Math.round(Math.abs(pct)) };
}

/** El de mayor magnitud; si empatan, el más reciente. Los que no tienen magnitud no cuentan. */
export function mayorEvento(eventos: readonly EventoMapa[]): EventoMapa | null {
  let mayor: EventoMapa | null = null;
  for (const e of eventos) {
    const m = e.properties.magnitud;
    if (m === null) continue;
    const actual = mayor?.properties;
    if (
      !actual ||
      m > (actual.magnitud as number) ||
      (m === actual.magnitud && e.properties.ocurrencia > actual.ocurrencia)
    )
      mayor = e;
  }
  return mayor;
}

/** Barra de objetivo: el valor y su referencia sobre la misma escala desde cero (en %). */
export function barraObjetivo(
  valor: number,
  referencia: number | null,
): { valor: number; referencia: number } | null {
  if (referencia === null || referencia <= 0) return null;
  const max = Math.max(valor, referencia) * 1.1;
  return { valor: (valor / max) * 100, referencia: (referencia / max) * 100 };
}
