// 014: qué enseña el panel cuando el equipo que sirve la API está apagado al abrirlo.
import { provideHttpClient, withInterceptors } from '@angular/common/http';
import {
  HttpTestingController,
  TestRequest,
  provideHttpClientTesting,
} from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { App } from '../app';
import { cabecerasInterceptor } from './cabeceras.interceptor';
import { ConfigService } from './config.service';
import { FiltrosStore } from './filtros.store';
import { InstantaneaService } from './instantanea.service';
import { ESPERA_INICIAL_MS, PanelDatosService } from './panel-datos.service';

const BASE = 'http://127.0.0.1:8000';
const GENERADA = '2026-12-28T15:21:00.000Z';
const ARCHIVOS: Record<string, unknown> = {
  'config.json': { apiBaseUrl: BASE },
  'instantanea/manifest.json': {
    version: 1,
    generada_en: GENERADA,
    archivos: {
      '/status': 'status.json',
      '/eventos': 'eventos.json',
      '/comparacion-historica': 'comparacion-historica.json',
    },
  },
  'instantanea/status.json': { base_de_datos: 'conectada', eventos_reales: 777 },
  'instantanea/eventos.json': {
    modo: 'live',
    eventos: [],
    total: 135000,
    limite: 50,
    desplazamiento: 0,
  },
  'instantanea/comparacion-historica.json': { marca: 'guardada' },
};

type Fallo = (r: TestRequest) => void;
const sinRed: Fallo = (r) => r.error(new ProgressEvent('error'), { status: 0 });
const ngrokCaido: Fallo = (r) =>
  r.flush('<!DOCTYPE html><html>ERR_NGROK_3200</html>', { status: 404, statusText: 'Not Found' });

async function preparar(archivos = ARCHIVOS) {
  vi.stubGlobal('fetch', async (url: string) => {
    if (url in archivos) return { ok: true, json: async () => archivos[url] };
    // Netlify contesta con index.html (200) por lo que no existe.
    return { ok: true, json: async () => JSON.parse('<!doctype html>') };
  });
  TestBed.configureTestingModule({
    providers: [
      provideHttpClient(withInterceptors([cabecerasInterceptor])),
      provideHttpClientTesting(),
    ],
  });
  await TestBed.inject(ConfigService).cargar();
  const http = TestBed.inject(HttpTestingController);
  const datos = TestBed.inject(PanelDatosService);
  const ronda = async (contestar: Fallo) => {
    const p = datos.rondaCompleta();
    const pedidas = http.match(() => true);
    pedidas.forEach(contestar);
    await p;
    return pedidas;
  };
  return {
    http,
    datos,
    ronda,
    store: TestBed.inject(FiltrosStore),
    instantanea: TestBed.inject(InstantaneaService),
  };
}

describe('instantánea sin conexión', () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it.each([
    ['fallo de red', sinRed],
    ['página HTML de ngrok', ngrokCaido],
  ])('%s al abrir: datos guardados con su fecha, no como lectura de ahora', async (_, fallo) => {
    const { datos, ronda, instantanea } = await preparar();
    await ronda(fallo);
    expect(instantanea.generadaEn()).toBe(GENERADA);
    expect(datos.status().datos?.eventos_reales).toBe(777);
    expect(datos.tabla().datos?.total).toBe(135000);
    expect(datos.ultimoAccesoOk()).toBeNull();
    // Lo que la instantánea no trae no se inventa.
    expect(datos.replicas()).toMatchObject({ datos: null, error: { tipo: 'no_guardado' } });
  });

  it('una API que contesta con sus propios errores no es un equipo apagado', async () => {
    const { ronda, instantanea } = await preparar();
    await ronda((r) =>
      r.flush({ error: 'servicio_no_disponible' }, { status: 503, statusText: 'Error' }),
    );
    expect(instantanea.activa()).toBe(false);
  });

  it('si ya había datos en directo, se conservan esos y no se cambian por los guardados', async () => {
    const { datos, ronda, instantanea } = await preparar();
    await ronda((r) => r.flush({ base_de_datos: 'conectada', eventos_reales: 1 }));
    await ronda(sinRed);
    expect(instantanea.activa()).toBe(false);
    expect(datos.status().datos?.eventos_reales).toBe(1);
    expect(datos.status().error?.tipo).toBe('red');
  });

  it('una petición colgada no deja el panel cargando para siempre', async () => {
    vi.useFakeTimers();
    const { http, datos, instantanea } = await preparar();
    void datos.rondaCompleta();
    http.match(() => true);
    await vi.advanceTimersByTimeAsync(ESPERA_INICIAL_MS);
    expect(instantanea.activa()).toBe(true);
  });

  it('sin instantánea válida se queda el error de siempre', async () => {
    const { datos, ronda, instantanea } = await preparar({
      'config.json': ARCHIVOS['config.json'],
    });
    await ronda(sinRed);
    expect(instantanea.activa()).toBe(false);
    expect(datos.status().error?.tipo).toBe('red');
    expect(datos.estadoSistema().avisos.map((a) => a.codigo)).toEqual(['api_sin_respuesta']);
  });

  it('con filtros que no cubre, «no disponible» en vez de datos de otra consulta', async () => {
    const { datos, ronda, store } = await preparar();
    await ronda(sinRed);
    store.editar({ desde: '2026-12-01T00:00' });
    store.aplicarYa();
    await ronda(sinRed);
    expect(datos.tabla()).toMatchObject({ datos: null, error: { tipo: 'no_guardado' } });
    // La comparación ignora las fechas: la guardada sigue siendo la suya.
    expect(datos.comparacion().datos).toEqual({ marca: 'guardada' });

    store.restablecer();
    await ronda(sinRed);
    expect(datos.tabla().datos?.total).toBe(135000);
  });

  it('sigue probando con una sola petición y, al volver la API, no queda nada guardado', async () => {
    const { http, datos, ronda, instantanea } = await preparar();
    await ronda(sinRed);
    const sondeo = await ronda(ngrokCaido);
    expect(sondeo.map((r) => r.request.url)).toEqual([`${BASE}/status`]);
    expect(instantanea.activa()).toBe(true);

    const p = datos.rondaCompleta();
    http.expectOne(`${BASE}/status`).flush({ base_de_datos: 'conectada', eventos_reales: 900 });
    await vi.waitFor(() => expect(instantanea.activa()).toBe(false));
    // Antes de que llegue la primera respuesta en directo ya no se ve ningún dato guardado.
    expect(datos.tabla()).toEqual({
      estado: 'cargando',
      datos: null,
      lecturaOk: null,
      error: null,
    });
    http.match(() => true).forEach((r) => r.flush({ marca: 'directo' }));
    await p;
    expect(datos.tabla().datos).toEqual({ marca: 'directo' });
  });

  it('si la API vuelve sin base de datos, se siguen viendo los guardados', async () => {
    const { ronda, instantanea } = await preparar();
    await ronda(sinRed);
    await ronda((r) => r.flush({ base_de_datos: 'fallida' }));
    expect(instantanea.activa()).toBe(true);
  });

  it('el panel lo dice en la banda, la cabecera y el selector, y nunca «En directo»', async () => {
    // `/comparacion-historica` de mentira no sirve para pintar el bloque: aquí, sin guardar.
    const { '/comparacion-historica': _, ...archivos } = (
      ARCHIVOS['instantanea/manifest.json'] as { archivos: Record<string, string> }
    ).archivos;
    const { http, instantanea } = await preparar({
      ...ARCHIVOS,
      'instantanea/manifest.json': { version: 1, generada_en: GENERADA, archivos },
    });
    const fixture = TestBed.createComponent(App);
    fixture.detectChanges();
    http.match(() => true).forEach(sinRed);
    await vi.waitFor(() => expect(instantanea.activa()).toBe(true));
    await fixture.whenStable();
    const el = fixture.nativeElement as HTMLElement;

    const banda = el.querySelector('app-aviso-instantanea')!;
    expect(banda.querySelector('[role="status"]')?.textContent).toContain(
      'Sin conexión con el equipo: datos guardados el 28/12/2026 15:21:00 UTC',
    );
    expect(el.querySelector('header')?.textContent).toContain('SIN CONEXIÓN');
    expect(el.querySelector('app-estado dd')?.textContent).toContain('sin conexión');
    expect(el.querySelector('label[for="vista-modo-live"]')?.textContent?.trim()).toBe(
      'Datos guardados',
    );
    const frase = el.querySelector('.frase:not(.frase--sin-modo)')!;
    expect(frase.textContent).toContain('Datos guardados');
    expect(frase.classList).toContain('frase--replay'); // la pluma, quieta
    const visible = el.querySelector('.app')!.textContent!;
    expect(visible.replace('No son datos en directo', '')).not.toContain('En directo');
    // La tabla no ofrece páginas que no están guardadas.
    expect(el.querySelector('.tabla__paginacion')?.textContent).toContain(
      'Sin conexión solo están guardados',
    );
    for (const b of el.querySelectorAll<HTMLButtonElement>('.tabla__paginacion button'))
      expect(b.disabled).toBe(true);

    banda.querySelector('button')!.click();
    await vi.waitFor(() => http.expectOne(`${BASE}/status`).flush({ base_de_datos: 'conectada' }));
    await vi.waitFor(() => expect(instantanea.activa()).toBe(false));
    await fixture.whenStable();
    expect(el.querySelector('.banda')).toBeNull();
  });
});
