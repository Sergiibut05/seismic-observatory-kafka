import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { RecuentosHora } from '../../modelos/api';
import { FiltrosStore } from '../../nucleo/filtros.store';
import { Bloque, PanelDatosService } from '../../nucleo/panel-datos.service';
import { Evolucion } from './evolucion';

function bloque<T>(datos: T | null, extra: Partial<Bloque<T>> = {}): Bloque<T> {
  return {
    estado: 'ok',
    datos,
    lecturaOk: Date.parse('2026-11-02T16:00:00Z'),
    error: null,
    ...extra,
  };
}

/** 24 ventanas, 3 en cero. */
const HORA: RecuentosHora = {
  desde: '2026-11-01T16:00:00.000Z',
  hasta: '2026-11-02T16:00:00.000Z',
  total: 100,
  ventanas: Array.from({ length: 24 }, (_, i) => ({
    inicio: new Date(Date.UTC(2026, 10, 1, 16 + i)).toISOString(),
    recuento: i % 8 === 3 ? 0 : i + 1,
  })),
};
/** 14 días completos (100, 110, … 230) y hoy, en curso, con 40. */
const DIAS: RecuentosHora = {
  desde: '2026-10-19T00:00:00.000Z',
  hasta: '2026-11-02T16:00:00.000Z',
  total: 2350,
  ventanas: Array.from({ length: 15 }, (_, i) => ({
    inicio: new Date(Date.UTC(2026, 9, 19 + i)).toISOString(),
    recuento: i === 14 ? 40 : 100 + i * 10,
  })),
};

async function montar(
  opciones: {
    dias?: Bloque<RecuentosHora>;
    acotada?: { desde: string; hasta: string };
    antes?: (store: FiltrosStore) => void;
  } = {},
) {
  TestBed.configureTestingModule({
    providers: [
      {
        provide: PanelDatosService,
        useValue: {
          tendencia: signal(opciones.dias ?? bloque(DIAS)),
          porHora: signal(bloque(HORA)),
          horaAcotada: signal(opciones.acotada ?? null),
        },
      },
    ],
  });
  opciones.antes?.(TestBed.inject(FiltrosStore));
  const fixture = TestBed.createComponent(Evolucion);
  await fixture.whenStable();
  const el = fixture.nativeElement as HTMLElement;
  return {
    fixture,
    el,
    dias: el.querySelector('section[aria-labelledby="titulo-evolucion-dias"]'),
    hora: el.querySelector('section[aria-labelledby="titulo-recuentos-hora"]')!,
  };
}

describe('Evolucion: por días (015)', () => {
  it('un punto por día; hoy va aparte, hueco, y no entra en la media ni es el máximo', async () => {
    const { dias } = await montar();
    expect(dias!.querySelectorAll('g.linea__punto')).toHaveLength(15);
    expect(dias!.querySelectorAll('g.linea__punto--curso')).toHaveLength(1);
    expect(dias!.querySelector('.linea__trazo--curso')).not.toBeNull();
    expect(dias!.querySelector('.linea__ref-texto')?.textContent).toContain('media 165');
    expect(dias!.querySelector('.linea__valor')?.textContent?.trim()).toBe('230');
    expect(dias!.querySelector('svg')?.getAttribute('aria-label')).toContain('230');
  });

  it('la escala empieza en cero y la tabla equivalente trae todos los días', async () => {
    const { dias } = await montar();
    expect(dias!.querySelector('.linea__marca')?.textContent?.trim()).toBe('0');
    const filas = dias!.querySelectorAll('details tbody tr');
    expect(filas).toHaveLength(15);
    expect(filas[14].textContent).toContain('día en curso');
  });

  it('al señalar un día sale su cifra', async () => {
    const { fixture, dias } = await montar();
    dias!.querySelectorAll('g.linea__punto')[2].dispatchEvent(new Event('mouseenter'));
    await fixture.whenStable();
    expect(dias!.querySelector('.linea__tip')?.textContent).toMatch(/21\/10.*120/s);
  });

  it('en REPRODUCCIÓN, o si la copia sin conexión no la trae, esa parte no aparece', async () => {
    const replay = await montar({ antes: (s) => s.fijarModo('replay') });
    expect(replay.dias).toBeNull();
    expect(replay.hora).not.toBeNull();
    TestBed.resetTestingModule();
    const sinGuardar = await montar({
      dias: bloque<RecuentosHora>(null, {
        estado: 'error',
        error: { tipo: 'no_guardado', motivo: '', status: 0, parametro: null },
      }),
    });
    expect(sinGuardar.dias).toBeNull();
  });
});

describe('Evolucion: por horas', () => {
  it('24 ventanas horarias con 3 en cero se ven todas y se etiquetan como UTC', async () => {
    const { hora } = await montar();
    expect(hora.querySelectorAll('g.grafico__barra')).toHaveLength(24);
    expect(hora.querySelectorAll('g[data-tipo="cero"]')).toHaveLength(3);
    expect(hora.textContent).toContain('UTC');
    expect(hora.textContent).toContain('3 sin eventos');
    // (300 − 4 − 12 − 20) / 24 = 11
    expect(hora.textContent).toContain('media 11');
  });

  it('avisa si la ventana horaria se acotó a 31 días', async () => {
    const { hora } = await montar({
      acotada: { desde: '2026-10-02T00:00:00.000Z', hasta: '2026-11-02T00:00:00.000Z' },
    });
    expect(hora.textContent).toContain('supera 31 días');
  });

  it('dice que son las últimas 24 h solo si no hay fechas en los filtros', async () => {
    expect((await montar()).hora.textContent).toContain('Últimas 24 h');
    TestBed.resetTestingModule();
    const conFechas = await montar({
      antes: (store) => {
        store.editarCampo('desde', '2026-11-01T16:00');
        expect(store.aplicarYa()).toBe(true);
      },
    });
    expect(conFechas.hora.textContent).not.toContain('Últimas 24 h');
  });
});
