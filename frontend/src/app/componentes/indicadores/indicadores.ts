import { Component, computed, inject } from '@angular/core';
import { I18nService } from '../../i18n/i18n.service';
import { FiltrosStore } from '../../nucleo/filtros.store';
import { PanelDatosService } from '../../nucleo/panel-datos.service';
import { RELOJ } from '../../nucleo/reloj';
import { nombreVisible } from '../../puro/filtros';
import { formatearCortoUtc } from '../../puro/formato';
import { textoMagnitud } from '../../puro/frase-filtros';
import {
  DIAS_TENDENCIA,
  barraObjetivo,
  mayorEvento,
  tendenciaDiaria,
  variacion,
} from '../../puro/indicadores';
import { duracion, lugarPrediccion, porcentajeProbabilidad, situacion } from '../../puro/replicas';

/**
 * Lo importante de un vistazo (015): cuatro cifras, cada una con algo con lo que compararla. Salen de
 * los mismos bloques que las gráficas de abajo, así que nunca dicen otra cosa.
 */
@Component({
  selector: 'app-indicadores',
  templateUrl: './indicadores.html',
  styleUrl: './indicadores.css',
})
export class Indicadores {
  private readonly datos = inject(PanelDatosService);
  private readonly store = inject(FiltrosStore);
  private readonly reloj = inject(RELOJ);
  protected readonly i18n = inject(I18nService);

  /** En REPRODUCCIÓN no hay «últimas 24 h» ni comparación. */
  protected readonly visible = computed(() => this.store.vista().modo === 'live');
  /** Sin fechas en los filtros, el mapa y estas cifras son de las últimas 24 h. */
  protected readonly ultimas24h = this.datos.mapaUltimas24h;

  protected readonly actividad = computed(() => {
    const total = this.datos.mapa().datos?.total;
    if (total === undefined) return null;
    const media = this.ultimas24h()
      ? (tendenciaDiaria(this.datos.tendencia().datos)?.media ?? null)
      : null;
    const v = variacion(total, media);
    return {
      valor: this.i18n.entero(total),
      sentido: v?.sentido ?? null,
      contexto: v
        ? this.i18n.tr(`kpi.act_${v.sentido}`, {
            pct: v.pct,
            media: this.i18n.entero(media),
            dias: DIAS_TENDENCIA,
          })
        : this.i18n.tr('kpi.act_sin_media'),
    };
  });

  protected readonly mayor = computed(() => {
    const e = mayorEvento(this.datos.mapa().datos?.features ?? [])?.properties;
    if (!e) return null;
    const t = this.i18n.t();
    return {
      id: e.event_id,
      valor: this.i18n.magnitud(e.magnitud),
      lugar: nombreVisible(e.pais_nombre, t),
      hora: `${formatearCortoUtc(e.ocurrencia, t)} UTC`,
    };
  });

  protected readonly frente2025 = computed(() => {
    const d = this.datos.comparacion().datos;
    if (!d?.ventana_actual || !d.historico_2025) return null;
    const f = d.filtros_efectivos;
    const media = d.historico_2025.estado === 'cargado' ? d.historico_2025.media_diaria : null;
    return {
      valor: this.i18n.entero(d.ventana_actual.eventos),
      magnitud: textoMagnitud(
        { magnitudMin: f?.magnitud_min ?? undefined, magnitudMax: f?.magnitud_max ?? undefined },
        this.i18n.t(),
      ),
      barra: barraObjetivo(d.ventana_actual.eventos, media),
      contexto:
        media === null
          ? this.i18n.tr('kpi.sin_2025')
          : this.i18n.tr('kpi.media_2025', { media: this.i18n.decimal(media, 1) }),
    };
  });

  protected readonly replica = computed(() => {
    const p = this.datos.replicas().datos?.predicciones?.[0];
    if (!p) return null;
    const t = this.i18n.t();
    const s = situacion(p, this.reloj());
    return {
      valor: porcentajeProbabilidad(p.probabilidad, t),
      // Sin magnitud: la del cálculo puede no ser ya la del mapa (USGS la revisa).
      tras: t('kpi.replica_tras', { lugar: lugarPrediccion(p, t) }),
      estado:
        s === 'en_plazo'
          ? t('replicas.des_en_plazo', {
              resto: duracion(Date.parse(p.vence_en) - this.reloj(), t),
            })
          : t(`replicas.des_${s}`),
    };
  });

  protected verEnMapa(id: string): void {
    this.store.eventoSeleccionado.set(id);
  }
}
