import { readFileSync } from 'node:fs';
import { VISTA_VIVO } from './filtros';
import { RUTAS_INSTANTANEA, coberturaInstantanea, leerManifiesto } from './instantanea';

const FECHA = '2026-12-28T15:00:00.000Z';

describe('leerManifiesto', () => {
  it('se queda con las rutas conocidas y los nombres de archivo simples', () => {
    const m = leerManifiesto({
      version: 1,
      generada_en: FECHA,
      archivos: {
        '/status': 'status.json',
        '/eventos': '../../config.json',
        '/recuentos/pais': 'https://ejemplo.com/x.json',
        '/otra': 'otra.json',
      },
    });
    expect(m).toEqual({ generadaEn: FECHA, archivos: { '/status': 'status.json' } });
  });

  it.each([
    ['no es un objeto', '<!doctype html>'],
    ['sin fecha', { archivos: { '/status': 'status.json' } }],
    ['fecha no válida', { generada_en: 'ayer', archivos: { '/status': 'status.json' } }],
    ['sin /status', { generada_en: FECHA, archivos: { '/eventos': 'eventos.json' } }],
  ])('no válido: %s', (_, crudo) => {
    expect(leerManifiesto(crudo)).toBeNull();
  });
});

describe('coberturaInstantanea', () => {
  it('con los filtros por defecto lo cubre todo', () => {
    expect(coberturaInstantanea({}, VISTA_VIVO, 0)).toEqual({
      filtrados: true,
      tabla: true,
      comparacion: true,
      tendencia: true,
    });
  });

  it('un filtro de fecha deja solo la comparación, que las ignora; uno de magnitud, nada', () => {
    expect(coberturaInstantanea({ desde: FECHA }, VISTA_VIVO, 0)).toEqual({
      filtrados: false,
      tabla: false,
      comparacion: true,
      tendencia: true,
    });
    expect(coberturaInstantanea({ magnitudMin: 0 }, VISTA_VIVO, 0).comparacion).toBe(false);
  });

  it('otra página, los sintéticos o REPRODUCCIÓN no están guardados', () => {
    expect(coberturaInstantanea({}, VISTA_VIVO, 50)).toMatchObject({
      filtrados: true,
      tabla: false,
    });
    expect(coberturaInstantanea({}, { modo: 'live', sinteticos: true }, 0)).toMatchObject({
      filtrados: false,
      tendencia: false,
    });
    expect(coberturaInstantanea({}, { modo: 'replay', sinteticos: false }, 0)).toEqual({
      filtrados: false,
      tabla: false,
      comparacion: false,
      tendencia: false,
    });
  });
});

describe('instantánea publicada con el panel', () => {
  it('cada archivo del manifiesto existe, es JSON y el total no llega a 1,5 MB', () => {
    const carpeta = 'public/instantanea/';
    const m = leerManifiesto(JSON.parse(readFileSync(`${carpeta}manifest.json`, 'utf8')));
    expect(m).not.toBeNull();
    let total = 0;
    for (const archivo of Object.values(m!.archivos)) {
      expect(typeof JSON.parse(readFileSync(carpeta + archivo, 'utf8')), archivo).toBe('object');
      total += readFileSync(carpeta + archivo).length;
    }
    expect(total).toBeLessThan(1_500_000);
    // Pueden faltar las que llegaron después (014 y 015); el resto, no.
    const opcionales = ['/recuentos/hora#dias', '/replicas', '/replicas/resumen'];
    for (const ruta of RUTAS_INSTANTANEA) {
      if (!opcionales.includes(ruta)) expect(m!.archivos[ruta], ruta).toBeDefined();
    }
  });
});
