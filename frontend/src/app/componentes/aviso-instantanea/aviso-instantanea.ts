import { Component, computed, inject } from '@angular/core';
import { I18nService } from '../../i18n/i18n.service';
import { InstantaneaService } from '../../nucleo/instantanea.service';
import { RefrescoService } from '../../nucleo/refresco.service';

/**
 * Banda visible mientras el panel enseña la instantánea (014): de cuándo son los datos, qué significa
 * «últimas 24 h» con ellos y un botón para no esperar al siguiente reintento.
 */
@Component({
  selector: 'app-aviso-instantanea',
  templateUrl: './aviso-instantanea.html',
  styleUrl: './aviso-instantanea.css',
})
export class AvisoInstantanea {
  protected readonly instantanea = inject(InstantaneaService);
  private readonly refresco = inject(RefrescoService);
  protected readonly i18n = inject(I18nService);

  protected readonly fecha = computed(() => this.i18n.instante(this.instantanea.generadaEn()));

  protected reintentar(): void {
    if (!this.instantanea.comprobando()) this.refresco.refrescarAhora();
  }
}
