import {
  Component,
  DestroyRef,
  ElementRef,
  afterNextRender,
  computed,
  inject,
  input,
  signal,
  viewChild,
} from '@angular/core';
import { I18nService } from '../../i18n/i18n.service';
import { escalaMaxima, indicesEtiquetasVisibles, marcasEscala } from '../../puro/barras';
import { Referencia } from '../grafico-barras/grafico-barras';

export interface PuntoLinea {
  clave: string;
  /** Texto completo (tooltip y tabla). */
  etiqueta: string;
  /** Texto del eje. */
  etiquetaCorta: string;
  valor: number;
  /** Periodo sin terminar: tramo discontinuo y punto hueco. */
  enCurso?: boolean;
}

const ANCHO_INICIAL = 420;
const M_SUP = 22;
const r1 = (n: number) => Math.round(n * 10) / 10;

/**
 * Línea en SVG propio para una tendencia (015): escala desde cero, una sola serie, media como
 * referencia y la tabla equivalente en un `<details>`, como `GraficoBarras`.
 */
@Component({
  selector: 'app-grafico-linea',
  templateUrl: './grafico-linea.html',
  styleUrl: './grafico-linea.css',
})
export class GraficoLinea {
  readonly titulo = input.required<string>();
  readonly puntos = input.required<PuntoLinea[]>();
  readonly unidad = input('eventos');
  readonly referencia = input<Referencia | null>(null);
  readonly alto = input(120);

  protected readonly i18n = inject(I18nService);
  protected readonly activo = signal<number | null>(null);
  private readonly lienzo = viewChild<ElementRef<HTMLElement>>('lienzo');
  private readonly anchoMedido = signal<number | null>(null);

  constructor() {
    const destruir = inject(DestroyRef);
    afterNextRender(() => {
      const el = this.lienzo()?.nativeElement;
      if (!el || typeof ResizeObserver === 'undefined') return;
      const observador = new ResizeObserver((entradas) => {
        const ancho = Math.round(entradas[0]?.contentRect.width ?? 0);
        if (ancho > 0) this.anchoMedido.set(ancho);
      });
      observador.observe(el);
      destruir.onDestroy(() => observador.disconnect());
    });
  }

  protected readonly g = computed(() => {
    const puntos = this.puntos();
    const ref = this.referencia();
    const W = this.anchoMedido() ?? ANCHO_INICIAL;
    const max = escalaMaxima(puntos.map((p) => p.valor));
    const valores = marcasEscala(max);
    const mI = 14 + Math.max(...valores.map((v) => this.i18n.entero(v).length)) * 6.6;
    const mD = ref ? 14 + ref.etiqueta.length * 6.2 : 12;
    const ancho = Math.max(24, W - mI - mD);
    const base = M_SUP + this.alto();
    const ranura = ancho / Math.max(puntos.length, 1);
    const y = (v: number) => r1(base - (v / max) * this.alto());
    const visibles = new Set(
      indicesEtiquetasVisibles(puntos.length, Math.max(1, Math.floor(ancho / 48))),
    );
    // El último día se rotula siempre; el anterior, solo si no se pisan.
    const ultimo = puntos.length - 1;
    if (ultimo >= 0 && !visibles.has(ultimo)) {
      for (const i of visibles) if ((ultimo - i) * ranura < 44) visibles.delete(i);
      visibles.add(ultimo);
    }
    const mayor = Math.max(0, ...puntos.filter((p) => !p.enCurso).map((p) => p.valor));
    const elementos = puntos.map((p, i) => ({
      ...p,
      x: r1(mI + (i + 0.5) * ranura),
      y: y(p.valor),
      hx: r1(mI + i * ranura),
      eje: visibles.has(i) ? p.etiquetaCorta : null,
      esMax: !p.enCurso && p.valor === mayor && mayor > 0,
    }));
    // Con dos máximos iguales se rotula el último.
    const iMax = elementos.map((e) => e.esMax).lastIndexOf(true);
    const camino = (es: typeof elementos) =>
      es.map((e, i) => `${i ? 'L' : 'M'}${e.x} ${e.y}`).join('');
    const cerrados = elementos.filter((e) => !e.enCurso);
    return {
      W,
      H: base + 26,
      mI,
      ancho,
      base,
      ranura: r1(ranura),
      elementos: elementos.map((e, i) => ({ ...e, esMax: i === iMax })),
      linea: camino(cerrados),
      enCurso: elementos.some((e) => e.enCurso) ? camino(elementos.slice(-2)) : '',
      marcas: valores.map((v) => ({ texto: this.i18n.entero(v), y: y(v) })),
      referencia: ref && ref.valor > 0 ? { y: y(ref.valor), etiqueta: ref.etiqueta } : null,
    };
  });

  protected readonly tip = computed(() => {
    const i = this.activo();
    const e = i === null ? undefined : this.g().elementos[i];
    if (!e) return null;
    const lado = e.x < 90 ? 'izquierda' : e.x > this.g().W - 90 ? 'derecha' : 'centro';
    return { ...e, lado, texto: this.i18n.entero(e.valor) };
  });

  protected readonly textoAlt = computed(() => {
    const e = this.g().elementos.find((x) => x.esMax);
    if (!e) return this.i18n.tr('grafico.alt_vacio', { titulo: this.titulo() });
    return this.i18n.tr('evolucion.alt', {
      titulo: this.titulo(),
      n: this.puntos().length,
      max: this.i18n.entero(e.valor),
      dia: e.etiqueta,
      ref: this.referencia()?.etiqueta ?? '',
    });
  });
}
