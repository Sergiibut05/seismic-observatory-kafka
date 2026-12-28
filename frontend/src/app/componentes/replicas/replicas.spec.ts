import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { I18nService } from '../../i18n/i18n.service';
import { PrediccionReplica, RespuestaReplicas, ResumenReplicas } from '../../modelos/api';
import { FiltrosStore } from '../../nucleo/filtros.store';
import { Bloque, PanelDatosService } from '../../nucleo/panel-datos.service';
import { PanelUiStore } from '../../nucleo/panel-ui.store';
import { RELOJ } from '../../nucleo/reloj';
import { ErrorPanel } from '../../puro/errores';
import { Replicas } from './replicas';

const AHORA = Date.parse('2026-11-02T16:36:00Z');

const bloque = <T>(datos: T | null, extra: Partial<Bloque<T>> = {}): Bloque<T> => ({
  estado: 'ok',
  datos,
  lecturaOk: AHORA,
  error: null,
  ...extra,
});
const error = (status: number, tipo: ErrorPanel['tipo'] = 'http'): Partial<Bloque<never>> => ({
  estado: 'error',
  error: { tipo, motivo: `estado ${status}`, status, parametro: null },
});

const prediccion = (n: number, extra: Partial<PrediccionReplica> = {}): PrediccionReplica => ({
  event_id: `us${n}`,
  ocurrencia: '2026-11-02T10:00:00.000Z',
  emitida_en: '2026-11-02T10:04:30.000Z',
  vence_en: '2026-11-03T10:00:00.000Z',
  origen: 'directo',
  magnitud: 5.6,
  profundidad: 10,
  latitud: 0,
  longitud: 0,
  lugar: `Lugar ${n}`,
  pais_nombre: 'Sin país asignado',
  principal: true,
  probabilidad: 0.31,
  factores: [
    { variable: 'n_7d', valor: 3, efecto: 0.8 },
    { variable: 'profundidad', valor: 10, efecto: -0.2 },
  ],
  estado: 'pendiente',
  magnitud_replica: null,
  ...extra,
});

const respuesta = (predicciones: PrediccionReplica[]): RespuestaReplicas => ({
  modelo: {
    version: 'v1',
    entrenado_hasta: '2022-12-31',
    brier: 0.1,
    auc: 0.8,
    auc_principales: 0.7,
  },
  definicion: { magnitud_sismo: 5, magnitud_replica: 4.5, radio_km: 100, horas: 24 },
  aviso: 'Estimación estadística experimental.',
  predicciones,
  total: predicciones.length,
  generated_at: '2026-11-02T16:36:00.000Z',
});

const VACIO = {
  verificadas: 0,
  pendientes: 0,
  esperadas: 0,
  observadas: 0,
  tasa_esperada: null,
  tasa_observada: null,
  brier: null,
};
const RESUMEN: ResumenReplicas = {
  directo: { ...VACIO, pendientes: 2 },
  retrospectiva: {
    verificadas: 50,
    pendientes: 0,
    esperadas: 10,
    observadas: 12,
    tasa_esperada: 0.2,
    tasa_observada: 0.24,
    brier: 0.12,
  },
  calibracion: [
    { desde: 0, hasta: 0.2, n: 45, esperada: 0.1, observada: 0.13 },
    { desde: 0.2, hasta: 0.4, n: 5, esperada: 0.3, observada: 0.4 },
    { desde: 0.4, hasta: 0.6, n: 0, esperada: null, observada: null },
  ],
  generated_at: '2026-11-02T16:36:00.000Z',
};

let ahora = AHORA;

async function montar(
  b: Bloque<RespuestaReplicas>,
  { resumen = bloque(RESUMEN), enMapa = [] as string[] } = {},
) {
  const mapa = signal(
    bloque({ features: enMapa.map((event_id) => ({ properties: { event_id } })) }),
  );
  TestBed.configureTestingModule({
    providers: [
      { provide: RELOJ, useValue: () => ahora },
      {
        provide: PanelDatosService,
        useValue: { replicas: signal(b), replicasResumen: signal(resumen), mapa },
      },
    ],
  });
  const fixture = TestBed.createComponent(Replicas);
  await fixture.whenStable();
  const el = fixture.nativeElement as HTMLElement;
  const texto = (sel: string) =>
    (el.querySelector(sel)?.textContent ?? '').replace(/\s+/g, ' ').trim();
  return { fixture, el, texto, store: TestBed.inject(FiltrosStore) };
}

describe('Replicas', () => {
  beforeEach(() => (ahora = AHORA));
  afterEach(() => {
    vi.useRealTimers();
    localStorage.clear();
  });

  it('el último, con la probabilidad en grande, en palabras y con su cuenta atrás', async () => {
    const { el, texto } = await montar(bloque(respuesta([prediccion(1)])));
    expect(texto('.ultimo__cifra')).toBe('31 %');
    expect(texto('.ultimo__frase')).toContain('3 de cada 10 terremotos como este tienen otro');
    expect(texto('#replicas-lugar')).toBe('Lugar 1');
    expect(texto('.desenlace')).toBe(
      'Quedan 17 h 24 min de plazo. Se sabrá después del 03/11 10:00 UTC.',
    );
    expect(texto('.ultimo__emision')).toContain('4 min después del terremoto');
    // Los puntos dibujan la frase: 3 de 10, ocultos para lectores de pantalla.
    expect(el.querySelectorAll('.punto')).toHaveLength(10);
    expect(el.querySelectorAll('.punto--lleno')).toHaveLength(3);
    expect(el.querySelector('.puntos')?.getAttribute('aria-hidden')).toBe('true');
  });

  it('la cuenta atrás avanza sola y, acabado el plazo, queda por comprobar', async () => {
    // Solo el reloj del componente: `whenStable` necesita los `setTimeout` de verdad.
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] });
    const { fixture, texto } = await montar(bloque(respuesta([prediccion(1)])));
    ahora = AHORA + 60_000;
    vi.advanceTimersByTime(30_000);
    await fixture.whenStable();
    expect(texto('.desenlace')).toContain('17 h 23 min');
    ahora = Date.parse('2026-11-03T11:00:00Z');
    vi.advanceTimersByTime(30_000);
    await fixture.whenStable();
    expect(texto('.desenlace')).toContain('Plazo terminado, sin comprobar');
  });

  it('explica por qué, con palabras además de la flecha', async () => {
    const { el } = await montar(bloque(respuesta([prediccion(1)])));
    const filas = [...el.querySelectorAll('.porque li')].map((li) =>
      li.textContent?.replace(/\s+/g, ' ').trim(),
    );
    expect(filas).toEqual([
      '3 terremotos de M ≥ 4,5 cerca en la última semana: la sube',
      'Su profundidad, 10 km: la baja',
    ]);
  });

  it('dice que es experimental y no una alerta, sin `role="alert"` ni la palabra «riesgo»', async () => {
    const { el, texto } = await montar(bloque(respuesta([prediccion(1)])));
    expect(texto('.bloque__nota')).toContain('Experimental, no es una alerta');
    expect(texto('.bloque__nota')).toContain('No depende de los filtros');
    expect(texto('.replicas__aviso')).toContain('No es una alerta ni predice terremotos');
    expect(el.querySelector('[role="alert"], .aviso--alerta')).toBeNull();
    expect(el.textContent?.toLowerCase()).not.toContain('riesgo');
  });

  it('los anteriores: resultado, marca de retrospectiva y botón solo si están en el mapa', async () => {
    const { el, store, fixture } = await montar(
      bloque(
        respuesta([
          prediccion(1),
          prediccion(2, { estado: 'cumplida', magnitud_replica: 4.8 }),
          prediccion(3, { estado: 'no_cumplida', origen: 'retrospectiva', probabilidad: 0.05 }),
        ]),
      ),
      { enMapa: ['us2'] },
    );
    const filas = [...el.querySelectorAll('.anterior')];
    expect(filas).toHaveLength(2);
    expect(filas[0].textContent).toContain('Sí, M 4,8');
    expect(filas[0].textContent).not.toContain('retrospectiva');
    expect(filas[1].textContent).toContain('No la hubo');
    expect(filas[1].textContent).toContain('retrospectiva');
    expect(filas[1].querySelector('button')).toBeNull();

    const boton = filas[0].querySelector('button')!;
    expect(boton.getAttribute('aria-label')).toBe('Ver en el mapa: Lugar 2');
    boton.click();
    await fixture.whenStable();
    expect(store.eventoSeleccionado()).toBe('us2');
    expect(boton.getAttribute('aria-pressed')).toBe('true');
  });

  it('aunque haya muchos en plazo, se ven los ya comprobados, en su propio grupo', async () => {
    const abiertas = Array.from({ length: 12 }, (_, i) => prediccion(i + 1));
    const hechas = Array.from({ length: 7 }, (_, i) =>
      prediccion(i + 20, { estado: 'no_cumplida' }),
    );
    const { el } = await montar(bloque(respuesta([...abiertas, ...hechas])));
    const seccion = el.querySelector('section[aria-labelledby="replicas-anteriores"]')!;
    expect([...seccion.querySelectorAll('h4')].map((h) => h.textContent)).toEqual([
      'Aún sin resultado, los más recientes',
      'Ya comprobados',
    ]);
    const [a, b] = [...seccion.querySelectorAll('ul')].map((u) => u.children.length);
    expect([a, b]).toEqual([3, 5]);
  });

  it('en el móvil pasa a la pestaña del mapa antes de seleccionar', async () => {
    const { el, store } = await montar(bloque(respuesta([prediccion(1)])), { enMapa: ['us1'] });
    const ui = TestBed.inject(PanelUiStore);
    ui.fijarSuperficie('analisis');
    vi.useFakeTimers();
    el.querySelector<HTMLButtonElement>('.ultimo__ver')!.click();
    expect(ui.superficie()).toBe('mapa');
    expect(store.eventoSeleccionado()).toBeNull();
    vi.advanceTimersByTime(200);
    expect(store.eventoSeleccionado()).toBe('us1');
  });

  it('el balance separa en directo y retrospectivas, y dice que la calibración las junta', async () => {
    const { el } = await montar(bloque(respuesta([prediccion(1)])));
    const [origen, tramos] = [...el.querySelectorAll('.grupo')];
    const filas = [...origen.querySelectorAll('.fila')].map((f) =>
      f.textContent?.replace(/\s+/g, ' ').trim(),
    );
    expect(filas).toEqual([
      'En directo ND sin casos comprobados',
      'Retrospectivas 24 % 12 de 50; se esperaba 20 %',
    ]);
    expect(tramos.querySelector('h4')?.textContent).toContain('en directo y retrospectivas juntas');
    expect((origen.querySelector('.fila__barra') as HTMLElement).style.inlineSize).toBe('24%');
    expect(tramos.querySelectorAll('.fila')[1].classList).toContain('fila--pocos');
    expect(tramos.querySelectorAll('.fila__barra')).toHaveLength(2); // el tramo vacío no dibuja un cero
    // Tabla equivalente con todas las filas.
    expect(el.querySelectorAll('.como-tabla tbody tr')).toHaveLength(5);
    expect(el.querySelectorAll('.como-tabla thead th[scope="col"]')).toHaveLength(4);
  });

  it('sin nada comprobado lo dice y no dibuja la gráfica', async () => {
    const { el, texto } = await montar(bloque(respuesta([prediccion(1)])), {
      resumen: bloque({ ...RESUMEN, retrospectiva: VACIO, calibracion: [] }),
    });
    expect(el.querySelector('.fila')).toBeNull();
    expect(texto('section[aria-labelledby="replicas-balance"]')).toContain('Pendientes: 2');
  });

  it('vacío: explica cuándo aparecerá la primera', async () => {
    const { el, texto } = await montar(bloque(respuesta([])));
    expect(texto('.bloque__vacio')).toContain('próximo terremoto de M ≥ 5,0');
    expect(el.querySelector('.ultimo')).toBeNull();
  });

  it('cargando, y error con y sin datos', async () => {
    let m = await montar(bloque<RespuestaReplicas>(null, { estado: 'cargando' }));
    expect(m.texto('.cargando')).toBe('Cargando datos…');
    TestBed.resetTestingModule();
    m = await montar(bloque<RespuestaReplicas>(null, error(503)));
    expect(m.texto('.aviso--atencion')).toContain('No se pudieron cargar los datos');
    TestBed.resetTestingModule();
    m = await montar(bloque(respuesta([prediccion(1)]), error(503)));
    expect(m.texto('.aviso--atencion')).toContain('Datos desactualizados');
    expect(m.texto('.ultimo__cifra')).toBe('31 %');
  });

  it('API anterior a 014 (404) o instantánea sin réplicas: el bloque no aparece', async () => {
    let m = await montar(bloque<RespuestaReplicas>(null, error(404)));
    expect(m.el.querySelector('section')).toBeNull();
    TestBed.resetTestingModule();
    m = await montar(bloque<RespuestaReplicas>(null, error(0, 'no_guardado')));
    expect(m.el.querySelector('section')).toBeNull();
  });

  it('en REPRODUCCIÓN no enseña cifras: solo existen en directo', async () => {
    const { el, store, fixture } = await montar(bloque(respuesta([prediccion(1)])));
    store.fijarModo('replay');
    await fixture.whenStable();
    expect(el.querySelector('.ultimo')).toBeNull();
    expect(el.textContent).toContain('solo existen en directo');
  });

  it('en inglés cambian los textos y los números', async () => {
    const { texto, fixture } = await montar(bloque(respuesta([prediccion(1)])));
    TestBed.inject(I18nService).fijar('en');
    await fixture.whenStable();
    expect(texto('#titulo-replicas')).toBe('Aftershock probability');
    expect(texto('.ultimo__cifra')).toBe('31%');
    expect(texto('.ultimo__frase')).toContain('M ≥ 4.5');
  });
});
