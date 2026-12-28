import { Injectable, computed, signal } from '@angular/core';
import { Instantanea, RutaInstantanea, leerManifiesto } from '../puro/instantanea';

const CARPETA = 'instantanea/';

/**
 * Instantánea de la API servida con el propio panel (014). Mientras `vigente` no es `null`, lo que se
 * ve son datos guardados, no en directo, y cada parte del panel que lo necesita lo dice.
 */
@Injectable({ providedIn: 'root' })
export class InstantaneaService {
  private readonly _vigente = signal<Instantanea | null>(null);
  readonly vigente = this._vigente.asReadonly();
  readonly activa = computed(() => this._vigente() !== null);
  /** Instante UTC (ISO) en que se guardaron los datos, o `null` en directo. */
  readonly generadaEn = computed(() => this._vigente()?.generadaEn ?? null);
  /** `true` mientras se comprueba si la API ha vuelto. */
  readonly comprobando = signal(false);

  /** Lee la instantánea y la deja vigente. Nunca lanza; `false` si no hay ninguna válida. */
  async activar(): Promise<boolean> {
    try {
      const manifiesto = leerManifiesto(await this.leer('manifest.json'));
      if (!manifiesto) throw new Error('manifiesto no válido');
      const respuestas: Instantanea['respuestas'] = {};
      await Promise.all(
        Object.entries(manifiesto.archivos).map(async ([ruta, archivo]) => {
          const cuerpo = await this.leer(archivo);
          if (typeof cuerpo !== 'object' || cuerpo === null)
            throw new Error(`${archivo} no válido`);
          respuestas[ruta as RutaInstantanea] = cuerpo;
        }),
      );
      this._vigente.set({ generadaEn: manifiesto.generadaEn, respuestas });
      return true;
    } catch (e) {
      console.warn(`service=panel result=error componente=instantanea detalle="${String(e)}"`);
      return false;
    }
  }

  desactivar(): void {
    this._vigente.set(null);
  }

  /** `no-cache`: se revalida siempre, para no mezclar archivos de dos instantáneas distintas. */
  private async leer(archivo: string): Promise<unknown> {
    const r = await fetch(CARPETA + archivo, { cache: 'no-cache' });
    if (!r.ok) throw new Error(`HTTP ${r.status} en ${archivo}`);
    return r.json();
  }
}
