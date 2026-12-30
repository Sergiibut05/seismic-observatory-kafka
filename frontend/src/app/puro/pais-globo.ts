// Dónde mirar y dónde escribir el nombre de un país en el globo (016). Sin Angular.
import { PaisGlobo, anillosDe, puntoEnPais } from './globo';

export interface Lugar {
  lat: number;
  lng: number;
}
export interface EncuadrePais {
  centro: Lugar;
  /** Punto dentro del país para el nombre: el centro de un país curvado puede caer fuera. */
  rotulo: Lugar;
  /** Distancia del centro al borde más lejano, en grados. */
  radio: number;
}

type Vector = [number, number, number];
/** Cuentan los trozos de al menos esta parte del mayor: Alaska o la Guayana no mueven el centro. */
const PARTE_MINIMA = 0.25;
const RADIO_SIN_POLIGONO = 2;
const FOV_VERTICAL_GRADOS = 50; // cámara de globe.gl
/** Parte de la media pantalla que ocupa el país. */
const OCUPACION = 0.5;
const ALTITUD_PAIS_MIN = 0.45;
const ALTITUD_PAIS_MAX = 2.2;

const rad = (g: number) => (g * Math.PI) / 180;
const grados = (r: number) => (r * 180) / Math.PI;
const suma = (a: Vector, b: Vector): Vector => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
const escalar = (a: Vector, k: number): Vector => [a[0] * k, a[1] * k, a[2] * k];
const punto = (a: Vector, b: Vector) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];

function vector([lng, lat]: readonly number[]): Vector {
  const c = Math.cos(rad(lat));
  return [c * Math.cos(rad(lng)), c * Math.sin(rad(lng)), Math.sin(rad(lat))];
}
function lugar(v: Vector): Lugar {
  return {
    lat: grados(Math.atan2(v[2], Math.hypot(v[0], v[1]))),
    lng: grados(Math.atan2(v[1], v[0])),
  };
}

/** Integral de la normal sobre el polígono: apunta a su centro y mide más o menos su área. */
function centroide(anillo: readonly number[][]): Vector {
  const v = anillo.map(vector);
  let c: Vector = [0, 0, 0];
  for (let i = 1; i < v.length; i++) {
    const [a, b] = [v[i - 1], v[i]];
    const n: Vector = [
      a[1] * b[2] - a[2] * b[1],
      a[2] * b[0] - a[0] * b[2],
      a[0] * b[1] - a[1] * b[0],
    ];
    const l = Math.hypot(...n);
    if (l > 1e-12) c = suma(c, escalar(n, Math.asin(Math.min(1, l)) / l / 2));
  }
  // El sentido de giro del anillo decide el signo: el centro es el que queda en su lado del globo.
  return punto(c, v.reduce(suma)) < 0 ? escalar(c, -1) : c;
}

/** En la latitud dada, el medio del tramo más ancho que cae dentro del anillo. */
function medioDelTramo(anillo: readonly number[][], lat: number): Lugar | null {
  const cortes: number[] = [];
  for (let i = 1; i < anillo.length; i++) {
    const [[x1, y1], [x2, y2]] = [anillo[i - 1], anillo[i]];
    if (y1 > lat !== y2 > lat) cortes.push(x1 + ((lat - y1) / (y2 - y1)) * (x2 - x1));
  }
  cortes.sort((a, b) => a - b);
  let mejor: Lugar | null = null;
  let ancho = 0;
  for (let i = 0; i + 1 < cortes.length; i += 2) {
    if (cortes[i + 1] - cortes[i] <= ancho) continue;
    ancho = cortes[i + 1] - cortes[i];
    mejor = { lat, lng: (cortes[i] + cortes[i + 1]) / 2 };
  }
  return mejor;
}

export function encuadrePais(p: PaisGlobo): EncuadrePais | null {
  if (!p.geometry) {
    const c = p.properties.CENTRO;
    if (!c) return null;
    const sitio = { lat: c[1], lng: c[0] };
    return { centro: sitio, rotulo: sitio, radio: RADIO_SIN_POLIGONO };
  }
  const trozos = anillosDe(p.geometry)
    .map(([exterior]) => ({ exterior, c: centroide(exterior) }))
    .map((t) => ({ ...t, area: Math.hypot(...t.c) }))
    .sort((a, b) => b.area - a.area);
  const mayor = trozos[0];
  if (!mayor?.area) return null;
  const cuentan = trozos.filter((t) => t.area >= mayor.area * PARTE_MINIMA);
  const s = cuentan.map((t) => t.c).reduce(suma);
  const c = escalar(s, 1 / Math.hypot(...s));
  const cosMin = Math.min(
    ...cuentan.map((t) => Math.min(...t.exterior.map((x) => punto(c, vector(x))))),
  );
  const centro = lugar(c);
  const enMayor = lugar(mayor.c);
  return {
    centro,
    rotulo: puntoEnPais(centro.lng, centro.lat, p)
      ? centro
      : (medioDelTramo(mayor.exterior, enMayor.lat) ?? enMayor),
    radio: grados(Math.acos(Math.max(-1, Math.min(1, cosMin)))),
  };
}

/** Altitud de cámara con la que un país de ese radio se ve entero y con sitio alrededor. */
export function altitudParaPais(radio: number, ancho: number, alto: number): number {
  const estrecho = ancho > 0 && alto > 0 ? Math.min(1, ancho / alto) : 1;
  const tan = Math.tan(rad(FOV_VERTICAL_GRADOS / 2)) * estrecho * OCUPACION;
  const r = rad(Math.min(radio, 60));
  const altitud = Math.sin(r) / tan + Math.cos(r) - 1;
  return Math.max(ALTITUD_PAIS_MIN, Math.min(ALTITUD_PAIS_MAX, altitud));
}
