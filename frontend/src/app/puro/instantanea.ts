// Instantánea (014): respuestas de la API guardadas con el panel para cuando el equipo que la sirve
// está apagado. La genera `scripts/instantanea.py`. Sin Angular.
import { FiltrosAplicados, VistaDatos } from './filtros';

/**
 * Rutas que el panel pide con los filtros por defecto; son las claves de `manifest.archivos`.
 * Lo que va tras `#` distingue dos consultas a la misma ruta.
 */
export const RUTAS_INSTANTANEA = [
  '/status',
  '/eventos/mapa',
  '/eventos',
  '/recuentos/pais',
  '/recuentos/subregion',
  '/recuentos/hora',
  '/distribuciones/magnitud',
  '/distribuciones/profundidad',
  '/comparacion-historica',
  '/recuentos/hora#dias',
  '/replicas',
  '/replicas/resumen',
] as const;
export type RutaInstantanea = (typeof RUTAS_INSTANTANEA)[number];

export interface ManifiestoInstantanea {
  /** Instante UTC en que se guardaron las respuestas. */
  generadaEn: string;
  archivos: Partial<Record<RutaInstantanea, string>>;
}

export interface Instantanea {
  generadaEn: string;
  /** Falta la ruta que no se pudo guardar (p. ej. `/replicas` con una API antigua). */
  respuestas: Partial<Record<RutaInstantanea, object>>;
}

const ARCHIVO = /^[a-z0-9-]{1,60}\.json$/;

const esObjeto = (v: unknown): v is Record<string, unknown> =>
  typeof v === 'object' && v !== null && !Array.isArray(v);

/** Valida el manifiesto; `null` si no lo es (p. ej. el `index.html` que Netlify sirve por lo que falta). */
export function leerManifiesto(crudo: unknown): ManifiestoInstantanea | null {
  if (!esObjeto(crudo) || !esObjeto(crudo['archivos'])) return null;
  const generadaEn = crudo['generada_en'];
  if (typeof generadaEn !== 'string' || Number.isNaN(Date.parse(generadaEn))) return null;
  const archivos: ManifiestoInstantanea['archivos'] = {};
  for (const ruta of RUTAS_INSTANTANEA) {
    const nombre = crudo['archivos'][ruta];
    if (typeof nombre === 'string' && ARCHIVO.test(nombre)) archivos[ruta] = nombre;
  }
  return archivos['/status'] ? { generadaEn, archivos } : null;
}

/**
 * Qué consultas cubre la instantánea con lo elegido en el panel. Solo se guardan las de los filtros
 * por defecto: con cualquier otro filtro, vista o página hay que decir que no hay datos, no enseñar otros.
 */
export function coberturaInstantanea(
  f: FiltrosAplicados,
  vista: VistaDatos,
  desplazamiento: number,
): { filtrados: boolean; tabla: boolean; comparacion: boolean; tendencia: boolean } {
  const directo = vista.modo === 'live';
  const filtrados = directo && !vista.sinteticos && Object.keys(f).length === 0;
  // La comparación ignora las fechas y los sintéticos, también sin conexión.
  const comparacion =
    directo &&
    f.magnitudMin === undefined &&
    f.magnitudMax === undefined &&
    f.pais === undefined &&
    f.subregion === undefined;
  return {
    filtrados,
    tabla: filtrados && desplazamiento === 0,
    comparacion,
    // La tendencia ignora las fechas, pero sí cuenta los sintéticos.
    tendencia: comparacion && !vista.sinteticos,
  };
}
