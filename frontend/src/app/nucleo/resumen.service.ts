import { Injectable, computed, inject } from '@angular/core';
import { I18nService } from '../i18n/i18n.service';
import { EventoMapa } from '../modelos/api';
import { nombreVisible } from '../puro/filtros';
import { formatearCortoUtc } from '../puro/formato';
import { textoMagnitud } from '../puro/frase-filtros';
import {
  DIAS_TENDENCIA,
  barraObjetivo,
  mayorEvento,
  tendenciaDiaria,
  variacion,
} from '../puro/indicadores';
import { PanelDatosService } from './panel-datos.service';

/** Las cifras de cabecera, ya redactadas: las comparten los indicadores y el globo (016). */
@Injectable({ providedIn: 'root' })
export class ResumenService {
  private readonly datos = inject(PanelDatosService);
  private readonly i18n = inject(I18nService);

  readonly actividad = computed(() => {
    const total = this.datos.mapa().datos?.total;
    if (total === undefined) return null;
    const media = this.datos.mapaUltimas24h()
      ? (tendenciaDiaria(this.datos.tendencia().datos)?.media ?? null)
      : null;
    const v = variacion(total, media);
    return {
      valor: this.i18n.entero(total),
      sentido: v?.sentido ?? null,
      contexto: v
        ? this.i18n.tr(`kpi.act_${v.sentido}`, {
            pct: v.pct,
            // En un país con pocos terremotos, «0» no diría nada.
            media: this.i18n.decimal(media, (media ?? 0) < 10 ? 1 : 0),
            dias: DIAS_TENDENCIA,
          })
        : this.i18n.tr('kpi.act_sin_media'),
    };
  });

  readonly mayor = computed(() => this.elMayor(this.datos.mapa().datos?.features ?? []));

  elMayor(eventos: readonly EventoMapa[]) {
    const e = mayorEvento(eventos)?.properties;
    if (!e) return null;
    const t = this.i18n.t();
    return {
      id: e.event_id,
      valor: this.i18n.magnitud(e.magnitud),
      lugar: nombreVisible(e.pais_nombre, t),
      hora: `${formatearCortoUtc(e.ocurrencia, t)} UTC`,
    };
  }

  readonly frente2025 = computed(() => {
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
          : this.i18n.tr('kpi.media_2025', {
              media: this.i18n.decimal(media, media < 1 ? 2 : 1),
            }),
    };
  });
}
