import { readFileSync } from 'node:fs';
import { PaisGlobo, puntoEnPais } from './globo';
import { altitudParaPais, encuadrePais } from './pais-globo';

// `ng test` se lanza desde frontend/.
const paises = (
  JSON.parse(readFileSync('public/datos/paises-globo.geojson', 'utf8')) as { features: PaisGlobo[] }
).features;
const pais = (codigo: string) => paises.find((p) => p.properties.ADM0_A3 === codigo)!;

describe('encuadrePais (016), con las fronteras del globo', () => {
  it('todos los países tienen nombre y encuadre', () => {
    for (const p of paises) {
      expect(p.properties.NOMBRE, p.properties.ADM0_A3 ?? '').toBeTruthy();
      const e = encuadrePais(p);
      expect(e, p.properties.NOMBRE ?? '').not.toBeNull();
      expect(Math.abs(e!.centro.lat)).toBeLessThanOrEqual(90);
      expect(e!.radio).toBeGreaterThan(0);
    }
  });

  it('el nombre cae dentro del país, también si es curvo o son islas', () => {
    for (const p of paises.filter((x) => x.geometry)) {
      const { rotulo } = encuadrePais(p)!;
      expect(puntoEnPais(rotulo.lng, rotulo.lat, p), p.properties.NOMBRE ?? '').toBe(true);
    }
  });

  it.each([
    ['ESP', 40, -4],
    ['USA', 39, -98], // sin Alaska
    ['FRA', 46.5, 2.5], // sin la Guayana
    ['JPN', 37, 139],
    ['RUS', 62, 97],
    ['CHL', -37, -71],
  ])('%s se centra donde toca', (codigo, lat, lng) => {
    const { centro } = encuadrePais(pais(codigo))!;
    expect(Math.abs(centro.lat - lat)).toBeLessThan(4);
    expect(Math.abs(centro.lng - lng)).toBeLessThan(5);
  });

  it('un país demasiado pequeño para dibujarlo se centra en su punto', () => {
    const tonga = pais('TON');
    expect(tonga.geometry).toBeNull();
    const { centro } = encuadrePais(tonga)!;
    expect(centro.lat).toBeCloseTo(-21, 0);
    expect(centro.lng).toBeCloseTo(-175, 0);
  });
});

describe('altitudParaPais', () => {
  it('más lejos cuanto mayor es el país y más estrecha la pantalla, dentro de unos límites', () => {
    const espana = altitudParaPais(encuadrePais(pais('ESP'))!.radio, 1366, 616);
    const chile = altitudParaPais(encuadrePais(pais('CHL'))!.radio, 1366, 616);
    expect(chile).toBeGreaterThan(espana);
    expect(altitudParaPais(10, 360, 720)).toBeGreaterThan(altitudParaPais(10, 1366, 616));
    expect(altitudParaPais(0.1, 1366, 616)).toBe(0.45);
    expect(altitudParaPais(60, 360, 720)).toBe(2.2);
  });
});
