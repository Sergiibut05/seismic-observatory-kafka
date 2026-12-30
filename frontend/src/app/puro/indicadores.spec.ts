import { EventoMapa, RecuentosHora } from '../modelos/api';
import {
  DIAS_TENDENCIA,
  barraObjetivo,
  inicioTendencia,
  mayorEvento,
  tendenciaDiaria,
  variacion,
} from './indicadores';

const evento = (event_id: string, magnitud: number | null, ocurrencia: string): EventoMapa => ({
  type: 'Feature',
  geometry: { type: 'Point', coordinates: [0, 0] },
  properties: {
    event_id,
    ocurrencia,
    updated: ocurrencia,
    magnitud,
    profundidad: 10,
    pais_nombre: 'Chile',
    sintetico: false,
    reproducido_en: null,
  },
});

describe('tendencia diaria (015)', () => {
  it('empieza en la medianoche UTC de hace 14 días', () => {
    expect(DIAS_TENDENCIA).toBe(14);
    expect(inicioTendencia(Date.parse('2026-12-30T17:40:00Z'))).toBe('2026-12-16T00:00:00.000Z');
    expect(inicioTendencia(Date.parse('2026-12-30T00:00:00Z'))).toBe('2026-12-16T00:00:00.000Z');
  });

  it('suma por día UTC y deja hoy, en curso, fuera de la media', () => {
    const r: RecuentosHora = {
      desde: '2026-12-28T00:00:00.000Z',
      hasta: '2026-12-30T01:30:00.000Z',
      total: 165,
      ventanas: [
        { inicio: '2026-12-28T00:00:00.000Z', recuento: 40 },
        { inicio: '2026-12-28T23:00:00.000Z', recuento: 60 },
        { inicio: '2026-12-29T12:00:00.000Z', recuento: 50 },
        { inicio: '2026-12-30T00:00:00.000Z', recuento: 10 },
        { inicio: '2026-12-30T01:00:00.000Z', recuento: 5 },
      ],
    };
    expect(tendenciaDiaria(r)).toEqual({
      dias: [
        { dia: '2026-12-28', eventos: 100, enCurso: false },
        { dia: '2026-12-29', eventos: 50, enCurso: false },
        { dia: '2026-12-30', eventos: 15, enCurso: true },
      ],
      media: 75,
    });
  });

  it('sin respuesta o sin ventanas no hay tendencia; con solo hoy no hay media', () => {
    expect(tendenciaDiaria(null)).toBeNull();
    expect(tendenciaDiaria({} as RecuentosHora)).toBeNull();
    const soloHoy = tendenciaDiaria({
      desde: '2026-12-30T00:00:00Z',
      hasta: '2026-12-30T02:00:00Z',
      total: 3,
      ventanas: [{ inicio: '2026-12-30T00:00:00.000Z', recuento: 3 }],
    });
    expect(soloHoy?.media).toBeNull();
  });
});

describe('indicadores (015)', () => {
  it('variación frente a una referencia', () => {
    expect(variacion(110, 100)).toEqual({ sentido: 'encima', pct: 10 });
    expect(variacion(50, 200)).toEqual({ sentido: 'debajo', pct: 75 });
    expect(variacion(100.4, 100)).toEqual({ sentido: 'igual', pct: 0 });
    expect(variacion(5, null)).toBeNull();
    expect(variacion(5, 0)).toBeNull();
  });

  it('el mayor ignora los que no tienen magnitud y, si empatan, da el más reciente', () => {
    const a = evento('a', 5.1, '2026-12-30T01:00:00Z');
    const b = evento('b', 5.1, '2026-12-30T03:00:00Z');
    const c = evento('c', null, '2026-12-30T04:00:00Z');
    expect(mayorEvento([a, b, c])).toBe(b);
    expect(mayorEvento([b, a])).toBe(b);
    expect(mayorEvento([c])).toBeNull();
    // Una magnitud negativa es un dato, no un hueco.
    expect(mayorEvento([evento('d', -0.4, '2026-12-30T01:00:00Z')])?.properties.event_id).toBe('d');
  });

  it('valor y referencia comparten escala desde cero', () => {
    const b = barraObjetivo(25, 50)!;
    expect(b.referencia / b.valor).toBeCloseTo(2);
    expect(b.referencia).toBeLessThan(100);
    expect(barraObjetivo(80, 50)!.valor).toBeLessThan(100);
    expect(barraObjetivo(25, null)).toBeNull();
  });
});
