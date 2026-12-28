# Plan 014: probabilidad de réplica

- **Rama**: `feature/ml-replicas` | **Spec**: [spec.md](./spec.md) | **Research**: [research.md](./research.md) | **Ficha del modelo**: [docs/MODELO-REPLICAS.md](../../docs/MODELO-REPLICAS.md)
- **Stack**: el del backend (Python 3.12, psycopg 3, FastAPI) sin dependencias nuevas. Entrenamiento aparte, en `ml/`, con sus propias dependencias.
- **Contratos**: tabla `ml.prediccion` y dos rutas `GET` nuevas, en [spec.md](./spec.md) y [docs/CONTRATO-API.md](../../docs/CONTRATO-API.md). Kafka no cambia.

## Arquitectura

```text
Entrenar (a mano, de vez en cuando)
  USGS 2001–2025 ─► ml/ (descarga, entrena, evalúa) ─► ml/metricas.json
                                                    └► backend/observatorio/replicas/modelo.json

En marcha
  consumer ─► PostgreSQL (live.evento_actual) ─► replicas ─► ml.prediccion ─► API ─► panel
                                                    └─ a las 30 h: mira si hubo réplica y lo apunta
```

## Decisiones

1. **Un solo cálculo de variables** (`replicas/variables.py`, biblioteca estándar): lo importan el entrenamiento y el servicio. La función filtra ella misma por radio, tiempo y magnitud, aunque le pasen sismos de más.
2. **Modelo en JSON** (`replicas/modelo.json`): términos de la logística (variable, transformación, media, escala, coeficiente), intercepto, calibración, tasa de fondo por celda, versión y métricas. `replicas/modelo.py` lo lee y calcula la probabilidad y el aporte de cada variable.
3. **Tasa de fondo**: celdas de ~1° con área parecida. Cuenta **días** al año con algún M ≥ 4,5 cerca, no terremotos, para que una sola secuencia enorme no convierta una zona en muy activa.
4. **Servicio `replicas`**: proceso propio con la imagen del backend. En cada vuelta busca sismos de M ≥ 5,0 de las últimas 24 h sin predicción, lee su historial de 30 días y guarda; después revisa las que ya han vencido. Un sismo con datos raros se registra y se salta; un fallo de la base hace reintentar la vuelta con espera creciente.
5. **Consultas acotadas**: por fecha, banda de latitud y magnitud, con índice parcial `live.evento_actual (ocurrencia, latitud) WHERE magnitud >= 4.5 AND NOT sintetico`, y candidatos por páginas. Es la lección del fallo del consumidor (`7dd3d23`): nada de cargar tablas enteras.
6. **La predicción no se reescribe**: `INSERT … ON CONFLICT DO NOTHING`. La verificación solo rellena `verificada_en`, `hubo_replica` y `magnitud_replica`, y solo si estaban vacías.
7. **Un terremoto, una predicción**: si llega otro informe a ≤ 30 s y ≤ 100 km de uno ya evaluado, no se vuelve a evaluar.
8. **Verificación a las 30 h**, solo si la ingesta funcionó después de `vence_en` y si en la ventana no hay un silencio de más de 3 h en el catálogo (indicaría que faltan datos). Si no, queda pendiente.
9. **Relleno del pasado**: `python -m observatorio.replicas --retro AAAA-MM-DD`, marcado `retrospectiva`. Empieza como pronto 30 días después del primer sismo de la base, para que el historial esté completo.
10. **API**: `GET /replicas` y `GET /replicas/resumen`, solo lectura; sin tabla o sin datos, listas vacías y ceros. El aviso viaja en la respuesta.
11. **Panel**: bloque propio, con el aviso y el balance. No se mezcla con recuentos ni con la comparación histórica.
12. **Esquema**: `db/init/007_replicas.sql` para volúmenes nuevos; el servicio crea lo mismo al arrancar en los antiguos.

## Constitution Check (4.0.0)

- **I**: siguen los cinco servicios del enunciado; se añade `replicas`, con healthcheck, reintentos y la imagen compartida del backend.
- **II**: ningún mensaje de Kafka cambia. Las rutas nuevas son aditivas y se documentan en `docs/CONTRATO-API.md`.
- **III**: el servicio no toca `live.*`, salvo por un índice; escribe solo en `ml.prediccion`, de forma idempotente (clave `event_id`).
- **IV**: `variables` guarda los valores exactos con los que se calculó cada probabilidad. Los tiempos van en UTC, con ocurrencia, emisión, vencimiento y verificación por separado. La profundidad desconocida se guarda nula; para el cálculo se usan 10 km, el valor fijo de USGS, y queda escrito en `variables`.
- **V**: `pais_nombre` se copia del evento (punto en polígono); `lugar` es solo texto para mostrar.
- **VI**: los sintéticos quedan fuera (`NOT sintetico`) y la reproducción también: solo se lee `live`.
- **VII**: nada nuevo expuesto salvo dos rutas de lectura. El modelo es un JSON, sin código ejecutable.
- **VIII**: sin dependencias nuevas en el backend; el servicio y el modelo se justifican en research.md.
- **IX**: experimental y etiquetado (aviso en API y panel); nunca alerta; partición por fecha; comparado con referencias y también en solo principales; predicción guardada antes del resultado y sin reescribir; esquema, rutas y bloque propios.
- **Enunciado**: el apartado 2 no exige aprendizaje automático, así que esta feature es una **ampliación** sin requisito al que trazarse. El apartado 8 pide no presentar las estadísticas como predicción: los bloques descriptivos no cambian y `docs/MEMORIA.md`, que es la entrega, tampoco.
- **Desviaciones**: la rama se llama `feature/ml-replicas` y no `014-replicas-ml`; la spec es más corta que la plantilla (sin historias de usuario) y no hay `data-model.md` aparte: la tabla y sus índices están en la spec, en este plan y en el SQL.

## Estructura

```text
ml/                                  # entrenamiento: descarga, ajuste, evaluación, metricas.json; ml/data/ fuera de Git
backend/observatorio/replicas/
  variables.py                       # definición única de variables, duplicados, resultado y principal
  modelo.py | modelo.json            # inferencia y coeficientes
  persistencia.py                    # SQL y esquema
  app.py | __main__.py               # servicio y --retro
backend/observatorio/api/            # /replicas y /replicas/resumen
backend/tests/unit/                  # variables, modelo, servicio y rutas
db/init/007_replicas.sql
compose.yaml                         # servicio replicas
frontend/src/app/                    # bloque de réplicas, modelo de datos y textos
docs/MODELO-REPLICAS.md | docs/CONTRATO-API.md | README.md | README.es.md
```

## Pruebas

- **pytest** (sin infraestructura): distancia al cruzar el meridiano 180; límites de tiempo, radio y magnitud; duplicados; que nada posterior al sismo cambie las variables; `hubo_replica`; `es_principal`; carga del JSON y probabilidad; servicio y API.
- **Entrenamiento**: métricas en validación y prueba, para todos y para principales, con intervalo por *bootstrap*; prueba aparte con los datos de producción de 2026.
- **Pila real**: predicción nueva con `emitida_en` anterior a `vence_en`; reinicio del servicio sin duplicados; verificación de las vencidas; rutas de la API y bloque del panel.
