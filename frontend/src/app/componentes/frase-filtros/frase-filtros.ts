import { Component, booleanAttribute, computed, inject, input } from '@angular/core';
import { I18nService } from '../../i18n/i18n.service';
import { FiltrosStore } from '../../nucleo/filtros.store';
import { InstantaneaService } from '../../nucleo/instantanea.service';
import { PanelDatosService } from '../../nucleo/panel-datos.service';
import { PanelUiStore } from '../../nucleo/panel-ui.store';
import { TrozoFrase, trozosFrase } from '../../puro/frase-filtros';

/** Frase editable de filtros activos (010). Abre el formulario único, no uno nuevo. */
@Component({
  selector: 'app-frase-filtros',
  templateUrl: './frase-filtros.html',
  styleUrl: './frase-filtros.css',
})
export class FraseFiltros {
  private readonly store = inject(FiltrosStore);
  private readonly datos = inject(PanelDatosService);
  protected readonly ui = inject(PanelUiStore);
  /** 015: en la fila de escritorio el modo ya tiene su propio selector al lado. */
  readonly sinModo = input(false, { transform: booleanAttribute });
  protected readonly i18n = inject(I18nService);

  /** 014: con datos guardados no hay pluma en marcha ni pone «En directo». */
  protected readonly sinConexion = inject(InstantaneaService).activa;

  protected readonly trozos = computed<TrozoFrase[]>(() => {
    const pais = this.store.aplicados().pais;
    const nombre = this.datos
      .opcionesPais()
      .datos?.categorias.find((c) => c.codigo === pais)?.nombre;
    const trozos = trozosFrase(
      this.store.vista(),
      this.store.aplicados(),
      this.i18n.t(),
      nombre,
      this.sinConexion(),
    );
    return this.sinModo() ? trozos.filter((t) => t.id !== 'modo') : trozos;
  });

  protected readonly esReplay = computed(() => this.store.vista().modo === 'replay');

  protected abrir(trozo: TrozoFrase): void {
    this.ui.abrirFiltro(trozo.campo);
  }
}
