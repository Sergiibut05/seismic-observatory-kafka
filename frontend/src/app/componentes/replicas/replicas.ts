import { DOCUMENT, NgTemplateOutlet } from '@angular/common';
import { Component, DestroyRef, computed, inject, signal } from '@angular/core';
import { I18nService } from '../../i18n/i18n.service';
import { PrediccionReplica } from '../../modelos/api';
import { FiltrosStore } from '../../nucleo/filtros.store';
import { PanelDatosService } from '../../nucleo/panel-datos.service';
import { PanelUiStore } from '../../nucleo/panel-ui.store';
import { RELOJ } from '../../nucleo/reloj';
import { formatearCortoUtc, formatearFecha } from '../../puro/formato';
import { SIN_PAIS, nombreVisible } from '../../puro/filtros';
import {
  duracion,
  filaOrigen,
  filasCalibracion,
  fraseFrecuencia,
  frasesFactores,
  frecuencia,
  lugarPrediccion,
  porcentajeProbabilidad,
  puntosFrecuencia,
  resultadoCorto,
  situacion,
} from '../../puro/replicas';
import { AvisoBloque } from '../grafico-barras/aviso-bloque';

/** De los anteriores interesa sobre todo cómo acabaron: unos pocos sin resultado y más ya comprobados. */
export const MAX_ABIERTAS = 3;
export const MAX_COMPROBADAS = 5;
const PASO_RELOJ_MS = 30_000;
/** Lo que tarda el mapa en recuperar su tamaño al volver a su pestaña en el móvil (`Mapa.reajustar`). */
const ESPERA_MAPA_MS = 120;

/**
 * Probabilidad de réplica (014): el último terremoto de M ≥ 5 con su probabilidad en grande, por qué,
 * los anteriores con su resultado y el balance entre lo esperado y lo ocurrido. No usa los filtros.
 */
@Component({
  selector: 'app-replicas',
  imports: [AvisoBloque, NgTemplateOutlet],
  templateUrl: './replicas.html',
  styleUrl: './replicas.css',
})
export class Replicas {
  private readonly datosPanel = inject(PanelDatosService);
  private readonly store = inject(FiltrosStore);
  private readonly ui = inject(PanelUiStore);
  private readonly reloj = inject(RELOJ);
  private readonly documento = inject(DOCUMENT);
  protected readonly i18n = inject(I18nService);

  protected readonly bloque = this.datosPanel.replicas;
  protected readonly bloqueResumen = this.datosPanel.replicasResumen;
  protected readonly esReplay = computed(() => this.store.vista().modo === 'replay');
  protected readonly datos = computed(() => this.bloque().datos);

  /** Una API anterior a 014 (404) o una instantánea sin réplicas: el bloque no aparece. */
  protected readonly oculto = computed(() => {
    const { datos, error } = this.bloque();
    return datos === null && (error?.status === 404 || error?.tipo === 'no_guardado');
  });

  /** Avanza solo, sin esperar a la siguiente ronda, para la cuenta atrás. */
  private readonly ahora = signal(this.reloj());

  constructor() {
    const paso = setInterval(() => this.ahora.set(this.reloj()), PASO_RELOJ_MS);
    inject(DestroyRef).onDestroy(() => clearInterval(paso));
  }

  protected readonly ultimo = computed(() => {
    const d = this.datos();
    const p = d?.predicciones[0];
    if (!d || !p) return null;
    const t = this.i18n.t();
    const f = frecuencia(p.probabilidad);
    return {
      p,
      lugar: lugarPrediccion(p, t),
      // El país se repite solo si el lugar de la fuente no lo trae ya.
      pais:
        p.lugar && p.pais_nombre && p.pais_nombre !== SIN_PAIS && !p.lugar.includes(p.pais_nombre)
          ? nombreVisible(p.pais_nombre, t)
          : null,
      porcentaje: porcentajeProbabilidad(p.probabilidad, t),
      frase: fraseFrecuencia(p.probabilidad, d.definicion, t),
      puntos: puntosFrecuencia(f),
      factores: frasesFactores(p.factores, d.definicion, t),
      enMapa: this.enMapa(p),
    };
  });

  /** Qué ha pasado, o cuánto falta para saberlo. */
  protected readonly desenlace = computed(() => {
    const p = this.ultimo()?.p;
    const d = this.datos()?.definicion;
    if (!p || !d) return null;
    const t = this.i18n.t();
    const s = situacion(p, this.ahora());
    const plazo = `${formatearCortoUtc(p.vence_en, t)} UTC`;
    const mag = this.i18n.magnitud(d.magnitud_replica);
    const h = d.horas;
    switch (s) {
      case 'en_plazo': {
        const resto = duracion(Date.parse(p.vence_en) - this.ahora(), t);
        return {
          s,
          titulo: t('replicas.des_en_plazo', { resto }),
          texto: t('replicas.des_en_plazo_txt', { plazo }),
        };
      }
      case 'por_comprobar':
        return {
          s,
          titulo: t('replicas.des_por_comprobar'),
          texto: t('replicas.des_por_comprobar_txt', { plazo }),
        };
      case 'cumplida':
        return {
          s,
          titulo: t('replicas.des_cumplida'),
          texto:
            p.magnitud_replica === null
              ? t('replicas.des_cumplida_txt', { mag, h })
              : t('replicas.des_cumplida_mag', { mag: this.i18n.magnitud(p.magnitud_replica), h }),
        };
      default:
        return {
          s,
          titulo: t('replicas.des_no_cumplida'),
          texto: t('replicas.des_no_cumplida_txt', { mag, h }),
        };
    }
  });

  /** Cuándo se calculó: en directo (antes de saber el resultado) o a posteriori. */
  protected readonly emision = computed(() => {
    const p = this.ultimo()?.p;
    if (!p) return '';
    const t = this.i18n.t();
    if (p.origen === 'retrospectiva') return t('replicas.emision_retro');
    const tras = duracion(Date.parse(p.emitida_en) - Date.parse(p.ocurrencia), t);
    return t('replicas.emision_directo', { tras });
  });

  /** Dos grupos: las que aún no tienen resultado y las comprobadas, cada uno del más reciente al más antiguo. */
  protected readonly anteriores = computed(() => {
    const resto = (this.datos()?.predicciones ?? []).slice(1);
    const abiertas = resto.filter((p) => p.estado === 'pendiente').slice(0, MAX_ABIERTAS);
    const comprobadas = resto.filter((p) => p.estado !== 'pendiente').slice(0, MAX_COMPROBADAS);
    return [
      { clave: 'replicas.abiertas' as const, filas: abiertas.map((p) => this.fila(p)) },
      { clave: 'replicas.comprobadas' as const, filas: comprobadas.map((p) => this.fila(p)) },
    ].filter((g) => g.filas.length > 0);
  });

  private fila(p: PrediccionReplica) {
    const t = this.i18n.t();
    return {
      p,
      porcentaje: porcentajeProbabilidad(p.probabilidad, t),
      lugar: lugarPrediccion(p, t),
      meta: `M ${this.i18n.magnitud(p.magnitud)} · ${formatearCortoUtc(p.ocurrencia, t)} UTC`,
      situacion: situacion(p, this.ahora()),
      resultado: resultadoCorto(p, this.ahora(), t),
      retro: p.origen === 'retrospectiva',
      enMapa: this.enMapa(p),
    };
  }

  protected readonly balance = computed(() => {
    const r = this.bloqueResumen().datos;
    if (!r) return null;
    const t = this.i18n.t();
    const verificadas = r.directo.verificadas + r.retrospectiva.verificadas;
    return {
      hay: verificadas > 0,
      origenes: [
        filaOrigen('directo', r.directo, t),
        filaOrigen('retrospectiva', r.retrospectiva, t),
      ],
      tramos: verificadas > 0 ? filasCalibracion(r.calibracion, t) : [],
      pendientes: r.directo.pendientes + r.retrospectiva.pendientes,
    };
  });

  protected readonly modelo = computed(() => {
    const m = this.datos()?.modelo;
    if (!m) return null;
    const t = this.i18n.t();
    const partes = [
      t('replicas.modelo', { version: m.version, fecha: formatearFecha(m.entrenado_hasta, t) }),
    ];
    if (m.auc_principales !== null && m.auc !== null) {
      partes.push(
        t('replicas.modelo_auc', {
          auc: this.i18n.decimal(m.auc, 2),
          principales: this.i18n.decimal(m.auc_principales, 2),
        }),
      );
    }
    return partes.join(' ');
  });

  /** Eventos que el mapa tiene dibujados ahora (sin fechas, los de las últimas 24 h). */
  private readonly dibujados = computed(
    () => new Set(this.datosPanel.mapa().datos?.features?.map((f) => f.properties.event_id)),
  );
  private enMapa(p: PrediccionReplica): boolean {
    return this.dibujados().has(p.event_id);
  }

  protected seleccionado(p: PrediccionReplica): boolean {
    return this.store.eventoSeleccionado() === p.event_id;
  }

  /** El mismo mecanismo que «Ver en el mapa» de la tabla; además, lleva la vista hasta el mapa. */
  protected verEnMapa(p: PrediccionReplica): void {
    const enOtraPestana = this.ui.superficie() !== 'mapa';
    if (enOtraPestana) this.ui.fijarSuperficie('mapa');
    const mostrar = () => {
      this.store.eventoSeleccionado.set(p.event_id);
      const reducido =
        typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches;
      this.documento
        .querySelector('app-mapa')
        ?.scrollIntoView?.({ block: 'start', behavior: reducido ? 'auto' : 'smooth' });
    };
    if (enOtraPestana) setTimeout(mostrar, ESPERA_MAPA_MS);
    else mostrar();
  }
}
