// Textos y cuentas del bloque «Probabilidad de réplica» (014). Sin Angular.
// Una probabilidad se dice siempre dos veces: en tanto por ciento y como frecuencia («3 de cada 10»).
import { T_ES, Traductor, localeDe } from '../i18n/traducir';
import { Clave } from '../i18n/es';
import {
  BalanceReplicas,
  DefinicionReplica,
  FactorReplica,
  PrediccionReplica,
  TramoCalibracion,
} from '../modelos/api';
import { nombreVisible, SIN_PAIS } from './filtros';
import {
  formatearDecimal,
  formatearEntero,
  formatearMagnitud,
  formatearProfundidad,
} from './formato';

/** Con menos casos comprobados, un porcentaje dice muy poco y se avisa. */
export const POCOS_CASOS = 10;
/** Más puntos que estos no se cuentan de un vistazo. */
const MAX_PUNTOS = 25;
/** Un aporte menor que esto (en log-odds) no mueve la probabilidad ni un punto. */
const EFECTO_MINIMO = 0.02;

export interface Frecuencia {
  k: number;
  n: number;
  /** `menos`: menos de k de cada n; `mas`: más de k de cada n. */
  limite: 'menos' | 'mas' | null;
}

/**
 * «k de cada n» con números que se entienden: «1 de cada n» cuando es poco probable y décimas cuando no.
 * Nunca llega a «0 de cada n» ni a «10 de cada 10»: el modelo no da nada por seguro.
 */
export function frecuencia(p: number): Frecuencia {
  if (p < 0.01) return { k: 1, n: 100, limite: 'menos' };
  if (p >= 0.95) return { k: 9, n: 10, limite: 'mas' };
  if (p < 0.28) {
    const n = 1 / p;
    return { k: 1, n: n < 20 ? Math.round(n) : Math.round(n / 5) * 5, limite: null };
  }
  return { k: Math.round(p * 10), n: 10, limite: null };
}

/** Un punto por caso, relleno si le sigue otro terremoto; nulo si serían demasiados para contarlos. */
export function puntosFrecuencia(f: Frecuencia): boolean[] | null {
  if (f.n > MAX_PUNTOS) return null;
  return Array.from({ length: f.n }, (_, i) => i < f.k);
}

/** «3 de cada 10 terremotos como este tienen otro de M ≥ 4,5 a menos de 100 km en las 24 h siguientes.» */
export function fraseFrecuencia(p: number, d: DefinicionReplica, t: Traductor = T_ES): string {
  const f = frecuencia(p);
  const clave: Clave =
    f.limite === 'menos'
      ? 'replicas.frase_menos'
      : f.limite === 'mas'
        ? 'replicas.frase_mas'
        : f.k === 1
          ? 'replicas.frase_una'
          : 'replicas.frase_varias';
  return t(clave, {
    k: f.k,
    n: f.n,
    mag: formatearMagnitud(d.magnitud_replica, t),
    km: formatearEntero(d.radio_km, t),
    h: formatearEntero(d.horas, t),
  });
}

/** Porcentaje sin decimales; en los extremos «<1 %» y «>99 %», nunca 0 % ni 100 %. */
export function porcentajeProbabilidad(p: number, t: Traductor = T_ES): string {
  const signo = p < 0.01 ? '<' : p > 0.99 ? '>' : '';
  const n = p < 0.01 ? 1 : p > 0.99 ? 99 : Math.round(p * 100);
  return `${signo}${n}${t.idioma === 'en' ? '%' : ' %'}`;
}

/** Porcentaje de una tasa observada o esperada: aquí 0 % y 100 % sí son resultados posibles. */
export function porcentajeTasa(v: number, t: Traductor = T_ES): string {
  const n = new Intl.NumberFormat(localeDe(t.idioma), { maximumFractionDigits: 0 }).format(v * 100);
  return t.idioma === 'en' ? `${n}%` : `${n} %`;
}

/** «17 h 24 min», «24 min» o «menos de 1 min». */
export function duracion(ms: number, t: Traductor = T_ES): string {
  const min = Math.floor(Math.max(0, ms) / 60_000);
  if (min < 1) return t('replicas.dur_menos');
  const h = Math.floor(min / 60);
  return h === 0 ? t('replicas.dur_min', { m: min }) : t('replicas.dur_h', { h, m: min % 60 });
}

export type SituacionReplica = 'en_plazo' | 'por_comprobar' | 'cumplida' | 'no_cumplida';

/** Una predicción pendiente con el plazo acabado aún no tiene resultado: se comprueba unas horas después. */
export function situacion(p: PrediccionReplica, ahoraMs: number): SituacionReplica {
  if (p.estado !== 'pendiente') return p.estado;
  return ahoraMs < Date.parse(p.vence_en) ? 'en_plazo' : 'por_comprobar';
}

/** Resultado en pocas palabras, para la lista. */
export function resultadoCorto(p: PrediccionReplica, ahoraMs: number, t: Traductor = T_ES): string {
  const s = situacion(p, ahoraMs);
  if (s === 'cumplida' && p.magnitud_replica !== null) {
    return t('replicas.res_cumplida_mag', { mag: formatearMagnitud(p.magnitud_replica, t) });
  }
  return t(`replicas.res_${s}`);
}

/** El lugar que da la fuente (no se traduce) o, si falta, el país. */
export function lugarPrediccion(p: PrediccionReplica, t: Traductor = T_ES): string {
  return p.lugar?.trim() || nombreVisible(p.pais_nombre ?? SIN_PAIS, t);
}

export interface FraseFactor {
  clave: string;
  texto: string;
  sentido: 'sube' | 'baja';
  /** Peso relativo al factor mayor, de 0 a 1. */
  peso: number;
}

/** Ventana más larga sin ningún terremoto previo: «ninguno en 30 días» ya incluye el día y la semana. */
function ventanaVacia(factores: readonly FactorReplica[]): '1d' | '7d' | '30d' {
  const vacia = (v: string) => factores.some((f) => f.variable === v && f.valor === 0);
  return vacia('n_30d') ? '30d' : vacia('n_7d') || vacia('mag_max_7d') ? '7d' : '1d';
}

function textoFactor(
  f: FactorReplica,
  vacia: '1d' | '7d' | '30d',
  d: DefinicionReplica,
  t: Traductor,
): string {
  const mag = formatearMagnitud(d.magnitud_replica, t);
  const v = f.valor;
  if (v === null || !Number.isFinite(v)) return t('replicas.fac_otro', { variable: f.variable });
  switch (f.variable) {
    case 'magnitud':
      return t('replicas.fac_magnitud', { valor: formatearMagnitud(v, t) });
    case 'profundidad':
      return t('replicas.fac_profundidad', { valor: formatearProfundidad(v, t) });
    case 'n_1d':
    case 'n_7d':
    case 'n_30d':
      return v <= 0
        ? t(`replicas.fac_n_${vacia}_0`, { mag })
        : t(`replicas.fac_${f.variable}_${v === 1 ? '1' : 'n'}`, { n: formatearEntero(v, t), mag });
    case 'mag_max_7d':
      return v <= 0
        ? t(`replicas.fac_n_${vacia}_0`, { mag })
        : t('replicas.fac_mag_max_7d', { valor: formatearMagnitud(v, t) });
    case 'tasa_fondo': // días al año con algún terremoto de esa magnitud a ≤ 100 km
      return v < 1.5
        ? t('replicas.fac_tasa_fondo_0', { mag })
        : t('replicas.fac_tasa_fondo', { n: formatearEntero(v, t), mag });
    default:
      return t('replicas.fac_otro', { variable: f.variable });
  }
}

/**
 * Los factores que más pesan, en frases. Varias variables pueden contar lo mismo («ninguno en los
 * últimos 30 días»): se juntan en una frase y se suman sus aportes, que en log-odds son aditivos.
 */
export function frasesFactores(
  factores: readonly FactorReplica[],
  d: DefinicionReplica,
  t: Traductor = T_ES,
  max = 3,
): FraseFactor[] {
  const vacia = ventanaVacia(factores);
  const porTexto = new Map<string, { clave: string; efecto: number }>();
  for (const f of factores) {
    if (!Number.isFinite(f.efecto)) continue;
    const texto = textoFactor(f, vacia, d, t);
    const previo = porTexto.get(texto);
    if (previo) previo.efecto += f.efecto;
    else porTexto.set(texto, { clave: f.variable, efecto: f.efecto });
  }
  const orden = [...porTexto]
    .map(([texto, f]) => ({ texto, ...f }))
    .filter((f) => Math.abs(f.efecto) >= EFECTO_MINIMO)
    .sort((a, b) => Math.abs(b.efecto) - Math.abs(a.efecto));
  const mayor = Math.abs(orden[0]?.efecto ?? 1);
  return orden.slice(0, max).map(({ clave, texto, efecto }) => ({
    clave,
    texto,
    sentido: efecto > 0 ? 'sube' : 'baja',
    peso: Math.abs(efecto) / mayor,
  }));
}

/** Una fila de «lo esperado y lo ocurrido»: barra con lo ocurrido y raya con lo esperado, de 0 a 1. */
export interface FilaBalance {
  clave: string;
  rotulo: string;
  n: number;
  esperada: number | null;
  observada: number | null;
  esperadaTexto: string;
  observadaTexto: string;
  /** «14 de 71»: los casos detrás del porcentaje. */
  casos: string;
  detalle: string;
  pocos: boolean;
}

function fila(
  clave: string,
  rotulo: string,
  n: number,
  esperada: number | null,
  observada: number | null,
  t: Traductor,
): FilaBalance {
  const hay = n > 0 && esperada !== null && observada !== null;
  const pocos = hay && n < POCOS_CASOS;
  const casos = hay
    ? t('replicas.casos', {
        k: formatearEntero(Math.round(observada * n), t),
        n: formatearEntero(n, t),
      })
    : t('replicas.sin_casos');
  const esperadaTexto = hay ? porcentajeTasa(esperada, t) : t('formato.nd');
  return {
    clave,
    rotulo,
    n,
    esperada: hay ? esperada : null,
    observada: hay ? observada : null,
    esperadaTexto,
    observadaTexto: hay ? porcentajeTasa(observada, t) : t('formato.nd'),
    casos,
    detalle: !hay
      ? casos
      : t(pocos ? 'replicas.detalle_pocos' : 'replicas.detalle', {
          casos,
          esperada: esperadaTexto,
        }),
    pocos,
  };
}

export function filaOrigen(
  origen: 'directo' | 'retrospectiva',
  b: BalanceReplicas,
  t: Traductor = T_ES,
): FilaBalance {
  const rotulo = t(origen === 'directo' ? 'replicas.origen_directo' : 'replicas.origen_retro');
  return fila(origen, rotulo, b.verificadas, b.tasa_esperada, b.tasa_observada, t);
}

/** «0–20 %», «20–40 %»… */
export function filasCalibracion(
  tramos: readonly TramoCalibracion[],
  t: Traductor = T_ES,
): FilaBalance[] {
  return tramos.map((c) => {
    const desde = formatearDecimal(c.desde * 100, 0, t);
    return fila(
      `t${desde}`,
      `${desde}–${porcentajeTasa(c.hasta, t)}`,
      c.n,
      c.esperada,
      c.observada,
      t,
    );
  });
}
