import { Component, computed, inject } from '@angular/core';
import { I18nService } from '../../i18n/i18n.service';
import { FiltrosStore } from '../../nucleo/filtros.store';
import { PanelDatosService } from '../../nucleo/panel-datos.service';
import { DatoBarra, etiquetaHoraUtc, etiquetaVentanaUtc } from '../../puro/barras';
import { diaMesUtc, formatearDecimal } from '../../puro/formato';
import { DIAS_TENDENCIA, tendenciaDiaria } from '../../puro/indicadores';
import { AvisoBloque } from '../grafico-barras/aviso-bloque';
import { GraficoBarras, Referencia } from '../grafico-barras/grafico-barras';
import { GraficoLinea, PuntoLinea } from '../grafico-linea/grafico-linea';

/** Cómo cambia la actividad (015): por días, los últimos 14, y por horas UTC. */
@Component({
  selector: 'app-evolucion',
  imports: [AvisoBloque, GraficoBarras, GraficoLinea],
  templateUrl: './evolucion.html',
})
export class Evolucion {
  private readonly datos = inject(PanelDatosService);
  private readonly store = inject(FiltrosStore);
  protected readonly i18n = inject(I18nService);

  protected readonly dias = DIAS_TENDENCIA;
  protected readonly enReproduccion = computed(() => this.store.vista().modo === 'replay');
  protected readonly bloqueDias = this.datos.tendencia;
  protected readonly bloqueHora = this.datos.porHora;
  protected readonly horaAcotada = this.datos.horaAcotada;
  /** Una copia sin conexión anterior a 015 no trae los días: esa parte no aparece. */
  protected readonly conDias = computed(
    () => !this.enReproduccion() && this.bloqueDias().error?.tipo !== 'no_guardado',
  );

  private readonly tendencia = computed(() => tendenciaDiaria(this.bloqueDias().datos));
  protected readonly puntos = computed<PuntoLinea[]>(() => {
    const t = this.i18n.t();
    return (this.tendencia()?.dias ?? []).map((d) => {
      const fecha = diaMesUtc(new Date(`${d.dia}T00:00:00Z`), t);
      return {
        clave: d.dia,
        etiqueta: d.enCurso ? t('evolucion.hoy_en_curso', { fecha }) : fecha,
        etiquetaCorta: d.enCurso ? t('evolucion.hoy') : fecha,
        valor: d.eventos,
        enCurso: d.enCurso,
      };
    });
  });
  protected readonly referenciaDias = computed(() =>
    this.referencia(this.tendencia()?.media ?? null, 0),
  );

  /** Sin fechas, `/recuentos/hora` usa su ventana de 24 h; otros bloques, todo el periodo. */
  protected readonly horaSinFechas = computed(() => {
    const f = this.store.aplicados();
    return !f.desde && !f.hasta;
  });
  protected readonly ventanas = computed<DatoBarra[]>(() => {
    const t = this.i18n.t();
    return (this.bloqueHora().datos?.ventanas ?? []).map((v) => ({
      clave: v.inicio,
      etiqueta: etiquetaVentanaUtc(v.inicio, t),
      etiquetaCorta: etiquetaHoraUtc(v.inicio, t),
      valor: v.recuento,
    }));
  });
  protected readonly ceros = computed(() => this.ventanas().filter((v) => v.valor === 0).length);
  protected readonly referenciaHora = computed(() => {
    const v = this.ventanas();
    return this.referencia(
      v.length === 0 ? null : v.reduce((s, x) => s + (x.valor ?? 0), 0) / v.length,
      1,
    );
  });

  private referencia(media: number | null, decimales: number): Referencia | null {
    if (media === null || media <= 0) return null;
    const valor = formatearDecimal(media, decimales, this.i18n.t());
    return { valor: media, etiqueta: this.i18n.tr('recuentos.media_ref', { valor }) };
  }
}
