import { Component, computed, inject } from '@angular/core';
import { I18nService } from '../../i18n/i18n.service';
import { FiltrosStore } from '../../nucleo/filtros.store';
import { PanelDatosService } from '../../nucleo/panel-datos.service';
import { RELOJ } from '../../nucleo/reloj';
import { ResumenService } from '../../nucleo/resumen.service';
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
  private readonly resumen = inject(ResumenService);
  private readonly store = inject(FiltrosStore);
  private readonly reloj = inject(RELOJ);
  protected readonly i18n = inject(I18nService);

  /** En REPRODUCCIÓN no hay «últimas 24 h» ni comparación. */
  protected readonly visible = computed(() => this.store.vista().modo === 'live');
  /** Sin fechas en los filtros, el mapa y estas cifras son de las últimas 24 h. */
  protected readonly ultimas24h = this.datos.mapaUltimas24h;

  protected readonly actividad = this.resumen.actividad;
  protected readonly mayor = this.resumen.mayor;
  protected readonly frente2025 = this.resumen.frente2025;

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
