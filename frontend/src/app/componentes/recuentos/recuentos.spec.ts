import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { RecuentosPais, RecuentosSubregion } from '../../modelos/api';
import { Bloque, PanelDatosService } from '../../nucleo/panel-datos.service';
import { Recuentos } from './recuentos';

function bloque<T>(datos: T | null, extra: Partial<Bloque<T>> = {}): Bloque<T> {
  return {
    estado: 'ok',
    datos,
    lecturaOk: Date.parse('2026-11-02T16:00:00Z'),
    error: null,
    ...extra,
  };
}

const PAIS: RecuentosPais = {
  total: 60,
  categorias: [
    { codigo: 'CHL', nombre: 'Chile', recuento: 10 },
    { codigo: null, nombre: 'Sin país asignado', recuento: 50 },
  ],
};
const SUBREGION: RecuentosSubregion = {
  total: 60,
  categorias: [
    { nombre: 'South America', recuento: 10 },
    { nombre: 'Sin país asignado', recuento: 50 },
  ],
};

async function montar(pais: Bloque<RecuentosPais> = bloque(PAIS)) {
  TestBed.configureTestingModule({
    providers: [
      {
        provide: PanelDatosService,
        useValue: { porPais: signal(pais), porSubregion: signal(bloque(SUBREGION)) },
      },
    ],
  });
  const fixture = TestBed.createComponent(Recuentos);
  await fixture.whenStable();
  return { fixture, el: fixture.nativeElement as HTMLElement };
}

describe('Recuentos', () => {
  it('«Sin país asignado» aparece como una categoría más', async () => {
    const { el } = await montar();
    const barras = el.querySelectorAll(
      'section[aria-labelledby="titulo-recuentos-grupo"] g.grafico__barra',
    );
    expect(barras).toHaveLength(2);
    expect(
      el.querySelector('section[aria-labelledby="titulo-recuentos-grupo"]')?.textContent,
    ).toContain('Sin país asignado');
  });

  it('el selector cambia a subregión sin perder «Sin país asignado»', async () => {
    const { fixture, el } = await montar();
    el.querySelector<HTMLButtonElement>('button[data-agrupacion="subregion"]')!.click();
    await fixture.whenStable();
    const parte = el.querySelector('section[aria-labelledby="titulo-recuentos-grupo"]')!;
    expect(parte.textContent).toContain('Eventos por subregión');
    expect(parte.textContent).toContain('South America');
    expect(parte.textContent).toContain('Sin país asignado');
    expect(
      el.querySelector('button[data-agrupacion="subregion"]')?.getAttribute('aria-pressed'),
    ).toBe('true');
  });

  it('datos clave: países asignados (sin contar «Sin país asignado»)', async () => {
    const { el } = await montar();
    const grupo = el.querySelector(
      'section[aria-labelledby="titulo-recuentos-grupo"] .datos-clave',
    )!;
    expect(grupo.textContent).toMatch(/60\s+eventos/);
    expect(grupo.textContent).toMatch(/1\s+países/);
  });

  it('estado vacío con texto claro', async () => {
    const { el } = await montar(bloque<RecuentosPais>({ total: 0, categorias: [] }));
    expect(el.textContent).toContain('No hay eventos que cumplan los filtros actuales.');
  });

  it('error con datos antiguos: los muestra etiquetados', async () => {
    const { el } = await montar(
      bloque(PAIS, {
        estado: 'error',
        error: {
          tipo: 'servicio_no_disponible',
          motivo: 'El servicio no está disponible',
          status: 503,
          parametro: null,
        },
      }),
    );
    expect(el.textContent).toContain('Datos desactualizados');
    expect(el.textContent).toContain('El servicio no está disponible');
    expect(el.textContent).toContain('Chile');
    expect(el.querySelector('[role="alert"]')).toBeNull();
  });

  it('carga inicial y error sin datos', async () => {
    const cargando = await montar(
      bloque<RecuentosPais>(null, { estado: 'cargando', lecturaOk: null }),
    );
    expect(cargando.el.textContent).toContain('Cargando datos');
    TestBed.resetTestingModule();
    const fallo = await montar(
      bloque<RecuentosPais>(null, {
        estado: 'error',
        lecturaOk: null,
        error: { tipo: 'red', motivo: 'Sin conexión con la API', status: 0, parametro: null },
      }),
    );
    expect(fallo.el.textContent).toContain(
      'No se pudieron cargar los datos: Sin conexión con la API',
    );
  });

  it('más de 10 países: el gráfico agrupa el resto y la tabla los lista todos', async () => {
    const muchos: RecuentosPais = {
      total: 400,
      categorias: Array.from({ length: 20 }, (_, i) => ({
        codigo: `P${i}`,
        nombre: `País ${i}`,
        recuento: 20 - i,
      })),
    };
    const { el } = await montar(bloque(muchos));
    const parte = el.querySelector('section[aria-labelledby="titulo-recuentos-grupo"]')!;
    expect(parte.querySelectorAll('g.grafico__barra')).toHaveLength(11);
    expect(parte.querySelectorAll('details tbody tr')).toHaveLength(20);
  });
});
