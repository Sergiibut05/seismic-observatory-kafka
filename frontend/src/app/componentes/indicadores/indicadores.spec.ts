import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { FiltrosStore } from '../../nucleo/filtros.store';
import { PanelDatosService } from '../../nucleo/panel-datos.service';
import { RELOJ } from '../../nucleo/reloj';
import { Indicadores } from './indicadores';

const AHORA = Date.parse('2026-12-30T12:00:00Z');
const bloque = (datos: unknown) =>
  signal({ estado: datos ? 'ok' : 'cargando', datos, lecturaOk: null, error: null });

const evento = (event_id: string, magnitud: number | null, pais_nombre: string) => ({
  properties: { event_id, magnitud, pais_nombre, ocurrencia: '2026-12-30T09:05:00.000Z' },
});
const MAPA = {
  total: 550,
  features: [evento('a', 4.1, 'Chile'), evento('b', 5.6, 'Japan'), evento('c', null, 'Peru')],
};
/** 14 días completos con 500 cada uno y hoy con 200. */
const DIAS = {
  desde: '2026-12-16T00:00:00.000Z',
  hasta: '2026-12-30T12:00:00.000Z',
  total: 7200,
  ventanas: Array.from({ length: 15 }, (_, i) => ({
    inicio: new Date(Date.UTC(2026, 11, 16 + i)).toISOString(),
    recuento: i === 14 ? 200 : 500,
  })),
};
const COMPARACION = {
  ventana_actual: { desde: '', hasta: '', eventos: 14 },
  historico_2025: { estado: 'cargado', eventos: 18302, dias: 365, media_diaria: 50.14 },
  cociente: 0.28,
  filtros_efectivos: { magnitud_min: 4, magnitud_max: null },
};
const REPLICAS = {
  predicciones: [
    {
      event_id: 'r',
      magnitud: 5.6,
      lugar: '80 km al este de Hachinohe',
      pais_nombre: 'Japan',
      probabilidad: 0.12,
      estado: 'pendiente',
      vence_en: '2027-01-01T09:05:00.000Z',
    },
  ],
};

async function montar(datos: Record<string, unknown> = {}, ultimas24h = true) {
  TestBed.configureTestingModule({
    providers: [
      { provide: RELOJ, useValue: () => AHORA },
      {
        provide: PanelDatosService,
        useValue: {
          mapa: bloque('mapa' in datos ? datos['mapa'] : MAPA),
          tendencia: bloque('tendencia' in datos ? datos['tendencia'] : DIAS),
          comparacion: bloque('comparacion' in datos ? datos['comparacion'] : COMPARACION),
          replicas: bloque('replicas' in datos ? datos['replicas'] : REPLICAS),
          mapaUltimas24h: signal(ultimas24h),
        },
      },
    ],
  });
  const fixture = TestBed.createComponent(Indicadores);
  await fixture.whenStable();
  const el = fixture.nativeElement as HTMLElement;
  return { fixture, el, kpis: Array.from(el.querySelectorAll('.kpi')) };
}

describe('Indicadores (015)', () => {
  it('cuatro cifras, cada una con algo con lo que compararla', async () => {
    const { kpis } = await montar();
    expect(kpis).toHaveLength(4);
    expect(kpis[0].textContent).toMatch(/550.*10 % más que la media de 14 días \(500\)/s);
    expect(kpis[1].textContent).toMatch(/5,6.*30\/12 09:05 UTC/s);
    expect(kpis[2].textContent).toMatch(/≥ 4.*14.*Media de 2025: 50,1 al día/s);
    expect(kpis[3].textContent).toMatch(/12 %.*Tras el terremoto de 80 km al este de Hachinohe/s);
  });

  it('el mayor se abre en el mapa', async () => {
    const { el } = await montar();
    el.querySelector<HTMLButtonElement>('.kpi__contexto button')!.click();
    expect(TestBed.inject(FiltrosStore).eventoSeleccionado()).toBe('b');
  });

  it('con fechas en los filtros no compara con la media diaria', async () => {
    const { kpis } = await montar({}, false);
    expect(kpis[0].textContent).toContain('fechas elegidas');
    expect(kpis[0].textContent).not.toContain('media de 14 días');
  });

  it('mientras carga guarda el sitio de las cuatro, sin inventar ceros', async () => {
    const { kpis } = await montar({
      mapa: null,
      tendencia: null,
      comparacion: null,
      replicas: null,
    });
    expect(kpis).toHaveLength(4);
    for (const k of kpis) expect(k.querySelector('.kpi__valor')?.textContent).toBe('–');
  });

  it('sin histórico de 2025 lo dice y no dibuja la barra', async () => {
    const { el, kpis } = await montar({
      comparacion: { ...COMPARACION, historico_2025: { estado: 'no_cargado', media_diaria: null } },
    });
    expect(kpis[2].textContent).toContain('Sin histórico de 2025');
    expect(el.querySelector('.objetivo')).toBeNull();
  });

  it('en REPRODUCCIÓN no aparece', async () => {
    const { fixture, el } = await montar();
    TestBed.inject(FiltrosStore).fijarModo('replay');
    await fixture.whenStable();
    expect(el.querySelector('.kpis')).toBeNull();
  });
});
