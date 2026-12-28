// Tipos de la API 0.3.0 (docs/CONTRATO-API.md). Solo campos documentados.
// Un dato desconocido es `null`, nunca 0: los componentes deben pintarlo «ND».

/** Instante UTC ISO 8601 con `Z` y milisegundos. */
export type InstanteUtc = string;

/** `live` (en directo) o `replay` (REPRODUCCIÓN). Toda respuesta de datos lo indica desde 0.3.0. */
export type { ModoDatos } from '../puro/filtros';
import type { ModoDatos } from '../puro/filtros';

export interface EstadoApi {
  base_de_datos: 'conectada' | 'fallida';
  eventos_reales: number | null;
  eventos_sinteticos: number | null;
  /** Eventos de `replay.evento_actual`; `null` si no hay base de datos. */
  eventos_replay: number | null;
  ultimo_evento: {
    event_id: string;
    updated: InstanteUtc;
    source: string;
    sintetico: boolean;
    processed_at: InstanteUtc;
  } | null;
  ultima_ingesta_correcta: InstanteUtc | null;
  /** 013: última consulta correcta de cada fuente (`{ emsc, usgs }`); `null` sin base de datos. */
  ingesta_por_fuente?: Record<string, InstanteUtc> | null;
  periodo_consultado: { desde: InstanteUtc; hasta: InstanteUtc } | null;
  datos_desactualizados: boolean | null;
  umbral_datos_desactualizados_segundos: number;
  generated_at: InstanteUtc;
}

export interface EventoTabla {
  event_id: string;
  ocurrencia: InstanteUtc;
  updated: InstanteUtc;
  magnitud: number | null;
  profundidad: number | null;
  longitud: number;
  latitud: number;
  pais_codigo: string | null;
  pais_nombre: string;
  subregion: string | null;
  sintetico: boolean;
  /** Instante UTC en que se reprodujo (solo con `modo=replay`); `null` en directo. */
  reproducido_en: InstanteUtc | null;
  /** 013: fuentes que componen el evento (`['emsc', 'usgs']`). */
  fuentes?: string[];
}

export interface RespuestaEventos {
  modo: ModoDatos;
  eventos: EventoTabla[];
  total: number;
  limite: number;
  desplazamiento: number;
}

export interface PropiedadesEventoMapa {
  event_id: string;
  ocurrencia: InstanteUtc;
  updated: InstanteUtc;
  magnitud: number | null;
  profundidad: number | null;
  pais_nombre: string;
  sintetico: boolean;
  /** Instante UTC en que se reprodujo (solo con `modo=replay`); `null` en directo. */
  reproducido_en: InstanteUtc | null;
  /** 013: fuentes que componen el evento (`['emsc', 'usgs']`). */
  fuentes?: string[];
}

export interface EventoMapa {
  type: 'Feature';
  /** Coordenadas `[longitud, latitud]`. */
  geometry: { type: 'Point'; coordinates: [number, number] };
  properties: PropiedadesEventoMapa;
}

export interface RespuestaMapa {
  type: 'FeatureCollection';
  modo: ModoDatos;
  features: EventoMapa[];
  total: number;
  devueltos: number;
  limite: number;
  truncado: boolean;
  generated_at: InstanteUtc;
}

export interface CategoriaPais {
  codigo: string | null;
  nombre: string;
  recuento: number;
}

export interface CategoriaSubregion {
  nombre: string;
  recuento: number;
}

/*
 * Recuentos y distribuciones también traen `modo` en 0.3.0; el panel no lo lee (la vista ya
 * decide qué pide), así que es opcional para no obligar a rellenarlo en cada prueba.
 */
export interface RecuentosPais {
  modo?: ModoDatos;
  total: number;
  categorias: CategoriaPais[];
}

export interface RecuentosSubregion {
  modo?: ModoDatos;
  total: number;
  categorias: CategoriaSubregion[];
}

export interface VentanaHora {
  inicio: InstanteUtc;
  recuento: number;
}

export interface RecuentosHora {
  modo?: ModoDatos;
  desde: InstanteUtc;
  hasta: InstanteUtc;
  total: number;
  ventanas: VentanaHora[];
}

export interface IntervaloDistribucion {
  desde: number | null;
  hasta: number | null;
  etiqueta: string;
  recuento: number;
}

export interface Distribucion {
  modo?: ModoDatos;
  unidad: 'magnitud' | 'km';
  total: number;
  sin_valor: number;
  intervalos: IntervaloDistribucion[];
}

export interface FiltrosEfectivos {
  magnitud_min: number | null;
  magnitud_max: number | null;
  pais: string | null;
  subregion: string | null;
}

export interface ComparacionHistorica {
  ventana_actual: { desde: InstanteUtc; hasta: InstanteUtc; eventos: number };
  historico_2025: {
    estado: 'cargado' | 'no_cargado';
    eventos: number | null;
    dias: number;
    media_diaria: number | null;
  };
  cociente: number | null;
  filtros_efectivos: FiltrosEfectivos;
  aviso: string;
  generated_at: InstanteUtc;
}

// ── 014: probabilidad de réplica (`/replicas` y `/replicas/resumen`) ─────────

/** `directo`: emitida ≤ 1 h después del sismo; `retrospectiva`: calculada más tarde. */
export type OrigenPrediccion = 'directo' | 'retrospectiva';
export type EstadoPrediccion = 'pendiente' | 'cumplida' | 'no_cumplida';

export interface FactorReplica {
  variable: string;
  valor: number | null;
  /** Aporte en log-odds frente a un sismo medio: positivo sube la probabilidad, negativo la baja. */
  efecto: number;
}

export interface PrediccionReplica {
  event_id: string;
  ocurrencia: InstanteUtc;
  emitida_en: InstanteUtc;
  vence_en: InstanteUtc;
  origen: OrigenPrediccion;
  magnitud: number;
  profundidad: number | null;
  latitud: number;
  longitud: number;
  lugar: string | null;
  pais_nombre: string | null;
  principal: boolean;
  /** De 0 a 1. */
  probabilidad: number;
  factores: FactorReplica[];
  estado: EstadoPrediccion;
  magnitud_replica: number | null;
}

export interface DefinicionReplica {
  magnitud_sismo: number;
  magnitud_replica: number;
  radio_km: number;
  horas: number;
}

export interface RespuestaReplicas {
  modelo: {
    version: string;
    entrenado_hasta: string;
    brier: number | null;
    auc: number | null;
    auc_principales: number | null;
  } | null;
  definicion: DefinicionReplica;
  aviso: string;
  predicciones: PrediccionReplica[];
  total: number;
  generated_at: InstanteUtc;
}

/** Predicciones ya comprobadas de un origen: cuántas réplicas se esperaban y cuántas hubo. */
export interface BalanceReplicas {
  verificadas: number;
  pendientes: number;
  esperadas: number;
  observadas: number;
  tasa_esperada: number | null;
  tasa_observada: number | null;
  brier: number | null;
}

export interface TramoCalibracion {
  desde: number;
  hasta: number;
  n: number;
  esperada: number | null;
  observada: number | null;
}

export interface ResumenReplicas {
  directo: BalanceReplicas;
  retrospectiva: BalanceReplicas;
  /** Tramos de probabilidad con los dos orígenes juntos; vacío si no hay nada comprobado. */
  calibracion: TramoCalibracion[];
  generated_at: InstanteUtc;
}
