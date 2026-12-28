import { crearTraductor } from '../i18n/traducir';
import { DefinicionReplica, PrediccionReplica } from '../modelos/api';
import {
  duracion,
  filaOrigen,
  filasCalibracion,
  fraseFrecuencia,
  frasesFactores,
  frecuencia,
  lugarPrediccion,
  porcentajeProbabilidad,
  puntosFrecuencia,
  resultadoCorto,
  situacion,
} from './replicas';

const EN = crearTraductor('en');
/** Las unidades van con espacio duro para que «24 h» no se parta al final de una línea. */
const plano = (s: string) => s.replace(/\u00a0/g, ' ');
const DEF: DefinicionReplica = {
  magnitud_sismo: 5,
  magnitud_replica: 4.5,
  radio_km: 100,
  horas: 24,
};
const VENCE = '2026-11-03T10:00:00.000Z';

const prediccion = (extra: Partial<PrediccionReplica> = {}): PrediccionReplica => ({
  event_id: 'us1',
  ocurrencia: '2026-11-02T10:00:00.000Z',
  emitida_en: '2026-11-02T10:04:00.000Z',
  vence_en: VENCE,
  origen: 'directo',
  magnitud: 5.6,
  profundidad: 10,
  latitud: 0,
  longitud: 0,
  lugar: 'Fiji region',
  pais_nombre: 'Fiyi',
  principal: true,
  probabilidad: 0.31,
  factores: [],
  estado: 'pendiente',
  magnitud_replica: null,
  ...extra,
});

describe('probabilidad en palabras', () => {
  it.each([
    [0.31, 3, 10],
    [0.28, 3, 10],
    [0.5, 5, 10],
    [0.94, 9, 10],
    [0.2, 1, 5],
    [0.14, 1, 7],
    [0.04, 1, 25],
    [0.013, 1, 75],
  ])('%f → %i de cada %i', (p, k, n) => {
    expect(frecuencia(p)).toEqual({ k, n, limite: null });
  });

  it('la frecuencia nunca se aleja de la probabilidad más de lo que se redondea', () => {
    for (let p = 0.01; p < 0.95; p += 0.001) {
      const { k, n } = frecuencia(p);
      expect(Math.abs(k / n - p), String(p)).toBeLessThanOrEqual(0.051);
    }
  });

  it('en los extremos no da nada por seguro ni por imposible', () => {
    expect(frecuencia(0.002)).toEqual({ k: 1, n: 100, limite: 'menos' });
    expect(frecuencia(0.99)).toEqual({ k: 9, n: 10, limite: 'mas' });
    expect(porcentajeProbabilidad(0.002)).toBe('<1 %');
    expect(porcentajeProbabilidad(0.999)).toBe('>99 %');
    expect(porcentajeProbabilidad(0.31, EN)).toBe('31%');
  });

  it('la frase concuerda en número y lleva la definición', () => {
    expect(plano(fraseFrecuencia(0.31, DEF))).toBe(
      '3 de cada 10 terremotos como este tienen otro de M ≥ 4,5 a menos de 100 km en las 24 h siguientes.',
    );
    expect(fraseFrecuencia(0.2, DEF)).toContain('1 de cada 5 terremotos como este tiene otro');
    expect(fraseFrecuencia(0.001, DEF)).toContain('Menos de 1 de cada 100');
    expect(fraseFrecuencia(0.31, DEF, EN)).toContain('3 in 10 earthquakes like this one are');
  });

  it('un punto por caso, y ninguno si serían demasiados', () => {
    expect(puntosFrecuencia(frecuencia(0.31))).toEqual([
      ...Array(3).fill(true),
      ...Array(7).fill(false),
    ]);
    expect(puntosFrecuencia(frecuencia(0.013))).toBeNull();
  });
});

describe('plazo y resultado', () => {
  const antes = Date.parse(VENCE) - 1;
  const despues = Date.parse(VENCE);

  it('una pendiente con el plazo acabado no se da por fallada: está por comprobar', () => {
    expect(situacion(prediccion(), antes)).toBe('en_plazo');
    expect(situacion(prediccion(), despues)).toBe('por_comprobar');
    expect(situacion(prediccion({ estado: 'no_cumplida' }), antes)).toBe('no_cumplida');
  });

  it('resultado corto con la magnitud si se conoce', () => {
    expect(resultadoCorto(prediccion({ estado: 'cumplida', magnitud_replica: 4.8 }), despues)).toBe(
      'Sí, M 4,8',
    );
    expect(resultadoCorto(prediccion({ estado: 'cumplida' }), despues)).toBe('Sí la hubo');
    expect(resultadoCorto(prediccion(), antes)).toBe('En plazo');
  });

  it('duración en horas y minutos, nunca negativa', () => {
    expect(plano(duracion(17 * 3_600_000 + 24 * 60_000 + 59_000))).toBe('17 h 24 min');
    expect(plano(duracion(24 * 60_000))).toBe('24 min');
    expect(plano(duracion(-5))).toBe('menos de 1 min');
  });

  it('sin lugar usa el país y, sin país, la etiqueta traducida', () => {
    expect(lugarPrediccion(prediccion())).toBe('Fiji region');
    expect(lugarPrediccion(prediccion({ lugar: null }))).toBe('Fiyi');
    expect(lugarPrediccion(prediccion({ lugar: null, pais_nombre: null }), EN)).toBe(
      'No country assigned',
    );
  });
});

describe('factores', () => {
  it('los de más peso primero, en frases y con su sentido', () => {
    const f = frasesFactores(
      [
        { variable: 'magnitud', valor: 5.6, efecto: 0.2 },
        { variable: 'n_7d', valor: 3, efecto: 0.8 },
        { variable: 'profundidad', valor: 550.4, efecto: -0.6 },
        { variable: 'tasa_fondo', valor: 12, efecto: 0.1 },
      ],
      DEF,
    );
    expect(f.map((x) => [plano(x.texto), x.sentido])).toEqual([
      ['3 terremotos de M ≥ 4,5 cerca en la última semana:', 'sube'],
      ['Su profundidad, 550,4 km:', 'baja'],
      ['Su magnitud, 5,6:', 'sube'],
    ]);
    expect(f[0].peso).toBe(1);
    expect(f[1].peso).toBeCloseTo(0.75);
  });

  it('«ninguno» se dice una sola vez, con la ventana más larga y los aportes sumados', () => {
    const f = frasesFactores(
      [
        { variable: 'n_1d', valor: 0, efecto: -0.3 },
        { variable: 'n_7d', valor: 0, efecto: -0.2 },
        { variable: 'n_30d', valor: 0, efecto: -0.1 },
        { variable: 'mag_max_7d', valor: 0, efecto: 0.1 },
        { variable: 'magnitud', valor: 6, efecto: 1 },
      ],
      DEF,
    );
    expect(f).toHaveLength(2);
    expect(plano(f[1].texto)).toBe('Ningún terremoto de M ≥ 4,5 cerca en los últimos 30 días:');
    expect(f[1].sentido).toBe('baja');
    expect(f[1].peso).toBeCloseTo(0.5);
  });

  it('sin ninguno en la semana pero sí en el mes, no dice «30 días»', () => {
    const [semana] = frasesFactores(
      [
        { variable: 'n_1d', valor: 0, efecto: -0.5 },
        { variable: 'n_7d', valor: 0, efecto: -0.2 },
        { variable: 'n_30d', valor: 1, efecto: 0.1 },
      ],
      DEF,
    );
    expect(semana.texto).toContain('en la última semana');
  });

  it('un factor que no mueve nada no se enseña, y uno desconocido no rompe', () => {
    expect(frasesFactores([{ variable: 'magnitud', valor: 5, efecto: 0.001 }], DEF)).toEqual([]);
    expect(frasesFactores([{ variable: 'nueva', valor: null, efecto: 1 }], DEF)[0].texto).toContain(
      'nueva',
    );
  });
});

describe('lo esperado y lo ocurrido', () => {
  const b = {
    verificadas: 71,
    pendientes: 0,
    esperadas: 12.4,
    observadas: 14,
    tasa_esperada: 12.4 / 71,
    tasa_observada: 14 / 71,
    brier: 0.1,
  };

  it('porcentajes con los casos detrás', () => {
    const f = filaOrigen('retrospectiva', b);
    expect(f.rotulo).toBe('Retrospectivas');
    expect(f.observadaTexto).toBe('20 %');
    expect(f.detalle).toBe('14 de 71; se esperaba 17 %');
    expect(f.pocos).toBe(false);
  });

  it('sin casos es ND, nunca 0 %', () => {
    const f = filaOrigen('directo', {
      ...b,
      verificadas: 0,
      tasa_esperada: null,
      tasa_observada: null,
    });
    expect(f.observada).toBeNull();
    expect(f.observadaTexto).toBe('ND');
    expect(f.detalle).toBe('sin casos comprobados');
  });

  it('tramos rotulados y aviso con pocos casos', () => {
    const [bajo, alto] = filasCalibracion([
      { desde: 0, hasta: 0.2, n: 50, esperada: 0.1, observada: 0.12 },
      { desde: 0.8, hasta: 1, n: 3, esperada: 0.85, observada: 1 },
    ]);
    expect(bajo.rotulo).toBe('0–20 %');
    expect(bajo.detalle).toBe('6 de 50; se esperaba 10 %');
    expect(alto.rotulo).toBe('80–100 %');
    expect(alto.pocos).toBe(true);
    expect(alto.detalle).toContain('Pocos casos');
  });
});
