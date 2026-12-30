import { Injectable, WritableSignal, computed, inject, signal } from '@angular/core';
import { Observable, Subscription, finalize, tap, throwError, timeout } from 'rxjs';
import {
  ComparacionHistorica,
  Distribucion,
  EstadoApi,
  RecuentosHora,
  RecuentosPais,
  RecuentosSubregion,
  RespuestaEventos,
  RespuestaMapa,
  RespuestaReplicas,
  ResumenReplicas,
} from '../modelos/api';
import { calcularEstado } from '../puro/desactualizado';
import { ErrorPanel, apiNoResponde, clasificarError, errorNoGuardado } from '../puro/errores';
import {
  FiltrosAplicados,
  VistaDatos,
  acotarVentanaHora,
  aQuery,
  filtrosMapa,
} from '../puro/filtros';
import { inicioTendencia } from '../puro/indicadores';
import { RutaInstantanea, coberturaInstantanea } from '../puro/instantanea';
import { ApiService } from './api.service';
import { FiltrosStore } from './filtros.store';
import { InstantaneaService } from './instantanea.service';
import { RELOJ } from './reloj';

/** Bastantes para que, además de las del último día (aún en plazo), haya algunas ya comprobadas. */
export const LIMITE_REPLICAS = 40;
/** Sin ningún dato todavía, lo máximo que se espera a la API antes de darla por apagada. */
export const ESPERA_INICIAL_MS = 15_000;
/** 015: los días ya cerrados apenas cambian; con releerlos cada 10 minutos basta. */
export const VIGENCIA_TENDENCIA_MS = 10 * 60_000;

export type EstadoBloque = 'cargando' | 'ok' | 'error';

/**
 * Estado de un bloque de datos (FR-011).
 *  - `datos`: la última respuesta 200, conservada aunque la siguiente falle.
 *  - `lecturaOk`: instante (ms epoch, medido por el panel) de ese 200.
 *  - `error`: motivo del último fallo; solo se borra con un nuevo 200.
 * Mientras `estado` es `cargando`, `datos` y `error` siguen siendo los anteriores.
 */
export interface Bloque<T> {
  estado: EstadoBloque;
  datos: T | null;
  lecturaOk: number | null;
  error: ErrorPanel | null;
}

const bloqueInicial = <T>(): Bloque<T> => ({
  estado: 'cargando',
  datos: null,
  lecturaOk: null,
  error: null,
});

/** `true` si hay error y se está mostrando la última lectura correcta («desactualizados»). */
export function bloqueConDatosAntiguos(b: Bloque<unknown>): boolean {
  return b.error !== null && b.datos !== null;
}

@Injectable({ providedIn: 'root' })
export class PanelDatosService {
  private readonly api = inject(ApiService);
  private readonly store = inject(FiltrosStore);
  private readonly reloj = inject(RELOJ);
  private readonly instantanea = inject(InstantaneaService);
  private readonly suscripciones = new Map<string, Subscription>();
  /** Si en la ronda en curso ha contestado la propia API, aunque sea con un error suyo. */
  private haContestado = false;

  // Los bloques de la ronda de refresco.
  readonly status = signal<Bloque<EstadoApi>>(bloqueInicial());
  readonly mapa = signal<Bloque<RespuestaMapa>>(bloqueInicial());
  readonly tabla = signal<Bloque<RespuestaEventos>>(bloqueInicial());
  readonly porPais = signal<Bloque<RecuentosPais>>(bloqueInicial());
  readonly porSubregion = signal<Bloque<RecuentosSubregion>>(bloqueInicial());
  readonly porHora = signal<Bloque<RecuentosHora>>(bloqueInicial());
  readonly distMagnitud = signal<Bloque<Distribucion>>(bloqueInicial());
  readonly distProfundidad = signal<Bloque<Distribucion>>(bloqueInicial());
  readonly comparacion = signal<Bloque<ComparacionHistorica>>(bloqueInicial());
  /** 015: recuento por horas de los últimos 14 días y hoy. No usa las fechas de los filtros. */
  readonly tendencia = signal<Bloque<RecuentosHora>>(bloqueInicial());
  private consultaTendencia: string | null = null;
  /** 014: no dependen de los filtros. */
  readonly replicas = signal<Bloque<RespuestaReplicas>>(bloqueInicial());
  readonly replicasResumen = signal<Bloque<ResumenReplicas>>(bloqueInicial());

  /** 016: con qué filtros se pidió lo que hay en `mapa`; mientras llega otra cosa, no son los aplicados. */
  readonly filtrosDelMapa = signal<FiltrosAplicados | null>(null);

  // Opciones de los selectores: sin filtros, solo al arrancar (fuera de la ronda de 60 s).
  readonly opcionesPais = signal<Bloque<RecuentosPais>>(bloqueInicial());
  readonly opcionesSubregion = signal<Bloque<RecuentosSubregion>>(bloqueInicial());

  /** Ventana efectiva de `/recuentos/hora` cuando se acotó a 31 días; si no, `null`. */
  readonly horaAcotada = signal<{ desde: string; hasta: string } | null>(null);

  /** Última respuesta correcta de `/status` medida por el panel (ms epoch), o `null`. */
  /** El mapa en directo y sin fechas enseña solo las últimas 24 h (`filtrosMapa`). */
  readonly mapaUltimas24h = computed(
    () => filtrosMapa(this.store.aplicados(), this.store.vista(), 0).ultimas24h,
  );
  readonly ultimoAccesoOk = computed(() => this.status().lecturaOk);
  /** Avisos destacados: API sin respuesta, base fallida, datos desactualizados. */
  readonly estadoSistema = computed(() =>
    // Con la instantánea, el aviso es el suyo: el estado guardado no dice nada del de ahora.
    this.instantanea.activa()
      ? { avisos: [] }
      : calcularEstado(this.status().datos, this.status().error !== null),
  );

  /**
   * Una ronda en directo. Si la API no contesta y aún no hay ningún dato, se enseña la instantánea;
   * con ella puesta, cada ronda solo comprueba si la API ha vuelto y no se mezclan datos de las dos.
   */
  async rondaCompleta(): Promise<void> {
    if (this.instantanea.activa()) {
      this.mostrarInstantanea();
      if (!(await this.apiHaVuelto())) return;
      this.volverADirecto();
      void this.cargarOpciones();
    }
    this.haContestado = false;
    await this.rondaDirecto();
    if (!this.haContestado && !this.hayDatos() && (await this.instantanea.activar())) {
      this.cancelarTodo();
      this.mostrarInstantanea();
    }
  }

  /**
   * `/status` + 10 bloques de datos (11 GET) y, si toca, la tendencia. En REPRODUCCIÓN no se piden
   * `/comparacion-historica`, las réplicas ni la tendencia (solo existen en directo): 8 GET.
   * Resuelve cuando todos terminan.
   */
  private rondaDirecto(): Promise<void> {
    const f = this.store.aplicados();
    const vista = this.store.vista();
    const q = (extra: Record<string, string | number> = {}) =>
      aQuery(f, 'completo', extra, undefined, vista);
    const tareas: Promise<void>[] = [
      this.cargar('status', this.status, () => this.api.status()),
      this.cargar('mapa', this.mapa, () =>
        this.api
          .eventosMapa(
            aQuery(filtrosMapa(f, vista, this.reloj()).filtros, 'completo', {}, undefined, vista),
          )
          .pipe(tap(() => this.filtrosDelMapa.set(f))),
      ),
      this.cargarTabla(),
      this.cargar('porPais', this.porPais, () => this.api.recuentosPais(q())),
      this.cargar('porSubregion', this.porSubregion, () => this.api.recuentosSubregion(q())),
      this.cargarHora(f),
      this.cargar('distMagnitud', this.distMagnitud, () => this.api.distribucionMagnitud(q())),
      this.cargar('distProfundidad', this.distProfundidad, () =>
        this.api.distribucionProfundidad(q()),
      ),
    ];
    if (vista.modo === 'live') {
      // La comparación solo usa magnitud y país/subregión; nunca lleva `modo` ni sintéticos.
      tareas.push(
        this.cargar('comparacion', this.comparacion, () =>
          this.api.comparacionHistorica(aQuery(f, 'comparacion')),
        ),
        this.cargar('replicas', this.replicas, () =>
          this.api.replicas(`limite=${LIMITE_REPLICAS}`),
        ),
        this.cargar('replicasResumen', this.replicasResumen, () => this.api.replicasResumen()),
        this.cargarTendencia(f, vista),
      );
    }
    return Promise.all(tareas).then(() => undefined);
  }

  /** Solo la tabla (cambio de página). Cancela una petición de tabla anterior en vuelo. */
  cargarTabla(): Promise<void> {
    if (this.instantanea.activa()) {
      this.mostrarInstantanea();
      return Promise.resolve();
    }
    const f = this.store.aplicados();
    const { limite, desplazamiento } = this.store.pagina();
    const vista = this.store.vista();
    return this.cargar('tabla', this.tabla, () =>
      this.api.eventos(aQuery(f, 'completo', { limite, desplazamiento }, undefined, vista)),
    );
  }

  /**
   * Opciones de país y subregión sin filtros (2 GET): al arrancar y cada vez que cambia la vista,
   * porque los países con eventos de la reproducción no son los mismos que los de en directo.
   */
  cargarOpciones(): Promise<void> {
    if (this.instantanea.activa()) return Promise.resolve();
    const q = aQuery({}, 'completo', {}, undefined, this.store.vista());
    return Promise.all([
      this.cargar('opcionesPais', this.opcionesPais, () => this.api.recuentosPais(q)),
      this.cargar('opcionesSubregion', this.opcionesSubregion, () =>
        this.api.recuentosSubregion(q),
      ),
    ]).then(() => undefined);
  }

  /** Solo se vuelve a pedir si cambian los filtros, falló o ya no es reciente. */
  private cargarTendencia(f: FiltrosAplicados, vista: VistaDatos): Promise<void> {
    const ahora = this.reloj();
    const sinFechas = { ...f, desde: inicioTendencia(ahora) };
    delete sinFechas.hasta;
    const query = aQuery(sinFechas, 'hora', {}, ahora, vista);
    const { estado, lecturaOk } = this.tendencia();
    const reciente =
      estado === 'ok' && lecturaOk !== null && ahora - lecturaOk < VIGENCIA_TENDENCIA_MS;
    if (reciente && query === this.consultaTendencia) return Promise.resolve();
    // Con otros filtros, los días de antes no valen ni mientras llegan los nuevos.
    if (query !== this.consultaTendencia) this.tendencia.set(bloqueInicial());
    this.consultaTendencia = query;
    return this.cargar('tendencia', this.tendencia, () => this.api.recuentosHora(query));
  }

  private cargarHora(f: FiltrosAplicados): Promise<void> {
    const ahora = this.reloj();
    const acotada = acotarVentanaHora(f, ahora);
    this.horaAcotada.set(
      acotada.acotado
        ? { desde: acotada.filtros.desde ?? '', hasta: acotada.filtros.hasta ?? '' }
        : null,
    );
    const vista = this.store.vista();
    return this.cargar('porHora', this.porHora, () =>
      this.api.recuentosHora(aQuery(f, 'hora', {}, ahora, vista)),
    );
  }

  private bloques(): WritableSignal<Bloque<unknown>>[] {
    return [
      this.status,
      this.mapa,
      this.tabla,
      this.porPais,
      this.porSubregion,
      this.porHora,
      this.distMagnitud,
      this.distProfundidad,
      this.comparacion,
      this.tendencia,
      this.replicas,
      this.replicasResumen,
      this.opcionesPais,
      this.opcionesSubregion,
    ] as WritableSignal<Bloque<unknown>>[];
  }

  private hayDatos(): boolean {
    return this.bloques().some((b) => b().datos !== null);
  }

  /** Pone en cada bloque lo guardado; lo que no cubren los filtros elegidos queda como no disponible. */
  private mostrarInstantanea(): void {
    const respuestas = this.instantanea.vigente()?.respuestas;
    if (!respuestas) return;
    const cubre = coberturaInstantanea(
      this.store.aplicados(),
      this.store.vista(),
      this.store.pagina().desplazamiento,
    );
    const poner = <T>(
      destino: WritableSignal<Bloque<T>>,
      ruta: RutaInstantanea,
      cubierto = true,
    ) => {
      const datos = cubierto ? ((respuestas[ruta] ?? null) as T | null) : null;
      const error: ErrorPanel | null = datos ? null : errorNoGuardado();
      destino.set({ estado: datos ? 'ok' : 'error', datos, lecturaOk: null, error });
    };
    this.horaAcotada.set(null);
    poner(this.status, '/status');
    poner(this.mapa, '/eventos/mapa', cubre.filtrados);
    poner(this.tabla, '/eventos', cubre.tabla);
    poner(this.porPais, '/recuentos/pais', cubre.filtrados);
    poner(this.porSubregion, '/recuentos/subregion', cubre.filtrados);
    poner(this.porHora, '/recuentos/hora', cubre.filtrados);
    poner(this.distMagnitud, '/distribuciones/magnitud', cubre.filtrados);
    poner(this.distProfundidad, '/distribuciones/profundidad', cubre.filtrados);
    poner(this.comparacion, '/comparacion-historica', cubre.comparacion);
    poner(this.tendencia, '/recuentos/hora#dias', cubre.tendencia);
    poner(this.replicas, '/replicas');
    poner(this.replicasResumen, '/replicas/resumen');
    poner(this.opcionesPais, '/recuentos/pais');
    poner(this.opcionesSubregion, '/recuentos/subregion');
  }

  /** Una sola petición a `/status`: la API ha vuelto cuando contesta y tiene su base de datos. */
  private apiHaVuelto(): Promise<boolean> {
    this.instantanea.comprobando.set(true);
    return new Promise<boolean>((resolver) => {
      this.conEspera(this.api.status())
        .pipe(finalize(() => this.instantanea.comprobando.set(false)))
        .subscribe({
          next: (s) => resolver(s.base_de_datos === 'conectada'),
          error: () => resolver(false),
        });
    });
  }

  /** Fuera todo lo guardado antes de pedir: ningún dato de la instantánea puede quedar como si fuera de ahora. */
  private volverADirecto(): void {
    this.instantanea.desactivar();
    for (const b of this.bloques()) b.set(bloqueInicial());
  }

  private cancelarTodo(): void {
    for (const s of this.suscripciones.values()) s.unsubscribe();
    this.suscripciones.clear();
  }

  /** Una petición colgada (túnel abierto, equipo suspendido) cuenta como API sin respuesta. */
  private conEspera<T>(peticion: Observable<T>): Observable<T> {
    return peticion.pipe(
      timeout({ first: ESPERA_INICIAL_MS, with: () => throwError(() => ({ status: 0 })) }),
    );
  }

  /**
   * Pide un bloque. Una petición nueva del mismo bloque cancela la anterior en vuelo
   * (nunca hay dos del mismo bloque a la vez). Nunca rechaza: el fallo queda en el bloque.
   */
  private cargar<T>(
    nombre: string,
    destino: WritableSignal<Bloque<T>>,
    peticion: () => Observable<T>,
  ): Promise<void> {
    return new Promise<void>((resolver) => {
      this.suscripciones.get(nombre)?.unsubscribe();
      destino.update((b) => ({ ...b, estado: 'cargando' }));
      const s = (this.hayDatos() ? peticion() : this.conEspera(peticion()))
        .pipe(finalize(() => resolver()))
        .subscribe({
          next: (datos) => {
            this.haContestado = true;
            destino.set({ estado: 'ok', datos, lecturaOk: this.reloj(), error: null });
          },
          error: (e: unknown) => {
            if (!apiNoResponde(e)) this.haContestado = true;
            const error = clasificarError(e);
            destino.update((b) => ({ ...b, estado: 'error', error }));
            console.warn(
              `service=panel result=error bloque=${nombre} tipo=${error.tipo} motivo="${error.motivo}"`,
            );
          },
        });
      this.suscripciones.set(nombre, s);
    });
  }
}
