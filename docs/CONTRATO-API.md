# Contrato de la API

> Versión **0.5.0** (feature 014-replicas-ml; cambio **aditivo** sobre la 0.4.0 de 013-multifuente, la
> 0.3.0 de 007-memoria, la 0.2.0 de 005-api y la 0.1.0 de 001-esqueleto: ningún campo anterior cambia). El panel solo debe
> consumir campos definidos en este documento (Constitución II). Resumen en [Cambios](#cambios).
>
> Fuente máquina: [specs/001-esqueleto/contracts/api.openapi.yaml](../specs/001-esqueleto/contracts/api.openapi.yaml).
> La API **no** sirve `/docs`, `/redoc` ni `/openapi.json`.

## Convenciones

- Base: `http://127.0.0.1:8000` (publicado solo en el bucle local; HTTPS lo aporta ngrok).
- Formato: JSON UTF-8. Instantes en **UTC**, ISO 8601 con `Z` y **siempre con milisegundos** (`2026-11-02T12:00:00.123Z`; un instante redondo se escribe `2026-01-01T00:00:00.000Z`).
- Solo `GET` (y `OPTIONS` para CORS). Cualquier otro método da **405**. Sin autenticación (CORS no es autenticación) y sin rutas de administración.
- Nombres de campo: los que vienen del contrato Kafka/USGS (`event_id`, `updated`, `source`,
  `processed_at`, `generated_at`) en inglés; los conceptos propios en español.
- Las respuestas no incluyen secretos, cadenas de conexión ni detalles de infraestructura.
- **Nulo ≠ 0**: un dato que no se conoce (magnitud sin informar, base caída, histórico sin cargar) es `null`, nunca `0`.
- Toda cifra sale del **estado actual** (una fila por `event_id`, la versión con `updated` más reciente), nunca de contar mensajes. Los eventos sin país se cuentan como «Sin país asignado».

## CORS

Origen exacto de Netlify (variable `CORS_ORIGEN_NETLIFY`, sin valor por defecto) y `http://localhost:4200`. Métodos `GET` y `OPTIONS`; cabecera permitida `ngrok-skip-browser-warning` (más las simples `Accept`, `Content-Type`…). Sin comodín (`*`) ni credenciales; el preflight se cachea 600 s. Un origen no autorizado no recibe ninguna cabecera `Access-Control-*`. Si la variable está vacía, solo `http://localhost:4200`.

## Filtros comunes

Parámetros de consulta, los mismos en `/eventos`, `/eventos/mapa`, `/recuentos/*` y `/distribuciones/*`. Un parámetro **desconocido o repetido** es 400, igual que un valor mal formado.

| Parámetro | Regla |
| --- | --- |
| `desde`, `hasta` | ISO 8601 **con zona** (`Z` u offset; un `+` se escribe `%2B`). Sin zona = 400. Se pasan a UTC. `desde` inclusivo, `hasta` exclusivo, `desde < hasta`. Se aplican sobre `ocurrencia` |
| `magnitud_min`, `magnitud_max` | Número finito entre −10 y 10, sin notación científica; `min ≤ max`. Con filtro, la magnitud nula **queda fuera**; sin él, entra |
| `pais` | Código `ADM0_A3` (tres mayúsculas, `USA`) o `Sin país asignado` (eventos sin polígono) |
| `subregion` | Texto de hasta 80 caracteres, igualdad exacta con la subregión del catálogo; `Sin país asignado` = eventos sin país. Con `pais`, se combinan con Y |
| `incluir_sinteticos` | `true` o `false` (defecto `false`). Los sintéticos llevan `sintetico: true`. Rige igual con `modo=replay` |
| `modo` | **0.3.0.** `live` (defecto) o `replay`. Cualquier otro valor (`Replay`, `todos`, vacío) o repetido = 400 con `parametro: modo`. Solo elige la tabla (diccionario cerrado en la API); el valor nunca llega al SQL |

`/comparacion-historica` solo admite `magnitud_min`, `magnitud_max`, `pais`, `subregion` y `modo` (este último únicamente con el valor `live`; `replay` es 400).

### `modo=replay` (REPRODUCCIÓN)

- Con `modo=live` (o sin `modo`) la API lee el estado actual de `live.evento_actual`, como en la 0.2.0. Con `modo=replay` lee el estado actual de la **reproducción** (`replay.evento_actual`): tabla propia, nunca mezclada con las cifras en directo. Las cifras siguen saliendo del estado actual, no de contar mensajes.
- Aplica a `/eventos`, `/eventos/mapa`, `/recuentos/{pais,subregion,hora}` y `/distribuciones/{magnitud,profundidad}` (7 rutas). Todos los filtros comunes valen igual.
- **Dos tiempos**: `ocurrencia` es el tiempo **original** del evento (`properties.time` de USGS); `reproducido_en` es el instante UTC en que se reprodujo (el `ingested_at` que fija la reproducción). En `live` `reproducido_en` es `null`: allí `ingested_at` es ingesta, no reproducción.
- Toda respuesta de esas rutas (y la de la comparación) lleva `"modo": "live" | "replay"`; en el mapa es un miembro más de la `FeatureCollection`.
- La reproducción vacía no es un error: `total: 0` y listas vacías.

## Errores

Cuerpo genérico, sin SQL, rutas, trazas ni el valor recibido.

| Estado | Cuerpo | Cuándo |
| --- | --- | --- |
| 400 | `{"error":"parametro_invalido","parametro":"magnitud_min"}` | Valor mal formado, parámetro desconocido o repetido |
| 503 | `{"error":"servicio_no_disponible"}` | PostgreSQL no responde o se agota el tiempo (5 s). **Nunca** una lista vacía ni ceros |
| 500 | `{"error":"error_interno"}` | Fallo no previsto |
| 404 / 405 | — | Ruta inexistente (`/docs`…) / método distinto de `GET` y `OPTIONS` |

## `GET /health`

Salud de la API. **200** solo si la API puede operar, incluida la conexión a PostgreSQL;
**503** en otro caso. El cuerpo no detalla el motivo (consulta los logs).

```json
{ "status": "ok" }
```

```json
{ "status": "unhealthy" }
```

## `GET /status`

Estado del sistema para el panel. **Siempre 200** mientras la API esté viva.

| Campo | Tipo | Descripción |
| --- | --- | --- |
| `base_de_datos` | `"conectada"` \| `"fallida"` | Resultado de la última comprobación de la conexión a PostgreSQL |
| `eventos_reales` | entero \| `null` | Eventos distintos (`event_id`) **no** sintéticos. `null` = no disponible (la base no responde); nunca se informa como 0 |
| `eventos_sinteticos` | entero \| `null` | Eventos distintos sintéticos. `null` = no disponible |
| `eventos_replay` | entero \| `null` | **0.3.0.** Eventos distintos del estado actual de la reproducción (`replay.evento_actual`). `0` si la tabla existe y está vacía; `null` con la base caída o si la tabla no existe |
| `ultimo_evento` | objeto \| `null` | Última versión procesada por el consumidor; `null` si no hay eventos o la base no responde |
| `ultimo_evento.event_id` | texto | Identificador del evento |
| `ultimo_evento.updated` | instante UTC | Versión del evento |
| `ultimo_evento.source` | texto | Origen (`usgs`, `emsc`, `synthetic-smoke`…); en un evento fusionado, su fuente principal |
| `ultimo_evento.sintetico` | booleano | `true` si es un dato sintético |
| `ultimo_evento.processed_at` | instante UTC | Cuándo lo procesó el consumidor |
| `ultima_ingesta_correcta` | instante UTC \| `null` | **0.2.0.** Fin de la última consulta correcta a una fuente (HTTP 200, o 204 «sin eventos», sin error). Desde la 0.4.0, de cualquier fuente. `null` si aún no hubo ninguna o la base no responde |
| `ingesta_por_fuente` | objeto \| `null` | **0.4.0.** Última consulta correcta de cada fuente: `{"emsc": instante, "usgs": instante}`. `null` con la base caída |
| `periodo_consultado` | objeto \| `null` | **0.2.0.** `{desde, hasta}`: primera y última `ocurrencia` de los eventos **reales** del estado actual. `null` sin eventos reales o con la base caída |
| `datos_desactualizados` | booleano \| `null` | **0.2.0.** `true` si no hay ingesta correcta o la última supera el umbral; `false` si es reciente; `null` con la base caída |
| `umbral_datos_desactualizados_segundos` | entero | **0.2.0.** Umbral configurado (`DATOS_DESACTUALIZADOS_SEGUNDOS`, defecto 300, mínimo 60). Se informa siempre |
| `generated_at` | instante UTC | Cuándo se generó la respuesta |

```json
{
  "base_de_datos": "conectada",
  "eventos_reales": 254,
  "eventos_sinteticos": 2,
  "eventos_replay": 100,
  "ultimo_evento": {
    "event_id": "mb90211798",
    "updated": "2026-11-02T15:59:20.370Z",
    "source": "usgs",
    "sintetico": false,
    "processed_at": "2026-11-02T16:00:27.936Z"
  },
  "ultima_ingesta_correcta": "2026-11-02T16:03:28.431Z",
  "periodo_consultado": { "desde": "2026-11-01T15:04:56.675Z", "hasta": "2026-11-02T15:47:36.330Z" },
  "datos_desactualizados": false,
  "umbral_datos_desactualizados_segundos": 300,
  "generated_at": "2026-11-02T16:03:31.832Z"
}
```

Con PostgreSQL caído (los datos de la base, `null`; el umbral es configuración y se informa):

```json
{
  "base_de_datos": "fallida",
  "eventos_reales": null,
  "eventos_sinteticos": null,
  "eventos_replay": null,
  "ultimo_evento": null,
  "ultima_ingesta_correcta": null,
  "periodo_consultado": null,
  "datos_desactualizados": null,
  "umbral_datos_desactualizados_segundos": 300,
  "generated_at": "2026-11-02T12:00:05.000Z"
}
```

Reglas: los recuentos son de **eventos**, no de versiones ni de mensajes; los sintéticos nunca se
suman a los reales; el panel debe mostrar «ND»/«no disponible» ante `null` (no un 0).

## `GET /eventos`

Lista paginada (tabla alternativa al mapa). Filtros comunes más `limite` (1–500, defecto 100) y `desplazamiento` (0–100.000, defecto 0). Orden: `ocurrencia` descendente y `event_id` ascendente.

```json
{
  "modo": "live",
  "eventos": [
    {
      "event_id": "hv75067836",
      "ocurrencia": "2026-11-02T15:41:58.430Z",
      "updated": "2026-11-02T15:45:31.280Z",
      "magnitud": 2.1,
      "profundidad": 30.52,
      "longitud": -155.461,
      "latitud": 19.1575,
      "pais_codigo": null,
      "pais_nombre": "Sin país asignado",
      "subregion": null,
      "sintetico": false,
      "reproducido_en": null,
      "fuentes": ["emsc", "usgs"]
    }
  ],
  "total": 254,
  "limite": 100,
  "desplazamiento": 0
}
```

Con `?modo=replay` (ejemplo recortado: un evento de la reproducción; tiempo original y tiempo de reproducción por separado):

```json
{
  "modo": "replay",
  "eventos": [
    {
      "event_id": "us7000mabc",
      "ocurrencia": "2025-03-01T11:58:12.000Z",
      "updated": "2025-03-01T12:20:05.123Z",
      "magnitud": 4.6,
      "profundidad": 10.0,
      "longitud": -72.1,
      "latitud": -33.4,
      "pais_codigo": "CHL",
      "pais_nombre": "Chile",
      "subregion": "South America",
      "sintetico": false,
      "reproducido_en": "2026-11-08T14:30:00.456Z"
    }
  ],
  "total": 100,
  "limite": 100,
  "desplazamiento": 0
}
```

`fuentes` (**0.4.0**) son las fuentes que componen el evento, en orden alfabético: `["usgs"]`, `["emsc"]` o, si las dos publicaron el mismo terremoto y se fusionó, `["emsc", "usgs"]`; también en `properties` del mapa. `total` es el de eventos que cumplen los filtros, no el de la página. `magnitud` y `profundidad` pueden ser `null` (sin valor); la profundidad en km puede ser negativa. `pais_codigo` y `subregion` son `null` para «Sin país asignado».

## `GET /eventos/mapa`

GeoJSON `FeatureCollection` listo para `L.geoJSON`. Mismos filtros, sin paginar, con los **más recientes** hasta un tope fijo de 5000. Coordenadas `[longitud, latitud]`; la profundidad va en `properties`.

```json
{
  "type": "FeatureCollection",
  "modo": "live",
  "features": [
    {
      "type": "Feature",
      "geometry": { "type": "Point", "coordinates": [-155.461, 19.1575] },
      "properties": {
        "event_id": "hv75067836",
        "ocurrencia": "2026-11-02T15:41:58.430Z",
        "updated": "2026-11-02T15:45:31.280Z",
        "magnitud": 2.1,
        "profundidad": 30.52,
        "pais_nombre": "Sin país asignado",
        "sintetico": false,
        "reproducido_en": null
      }
    }
  ],
  "total": 254,
  "devueltos": 1,
  "limite": 5000,
  "truncado": false,
  "generated_at": "2026-11-02T16:03:32.143Z"
}
```

Si hay más eventos que el tope, `truncado` es `true` y `total` es el total **real**; el panel debe avisarlo, nunca mostrar un corte silencioso.

## `GET /recuentos/pais` y `GET /recuentos/subregion`

Filtros comunes. «Sin país asignado» es una categoría más (en país con `codigo: null`; en subregión, los eventos sin país no tienen subregión y van con ese nombre). Orden por recuento descendente. La suma de las categorías es `total` y coincide con el `total` de `/eventos` con los mismos filtros.

```json
{
  "modo": "live",
  "total": 254,
  "categorias": [
    { "codigo": "USA", "nombre": "Estados Unidos", "recuento": 197 },
    { "codigo": null, "nombre": "Sin país asignado", "recuento": 48 }
  ]
}
```

```json
{
  "modo": "live",
  "total": 254,
  "categorias": [
    { "nombre": "Northern America", "recuento": 198 },
    { "nombre": "Sin país asignado", "recuento": 48 }
  ]
}
```

## `GET /recuentos/hora`

Una ventana por cada hora UTC de `[desde, hasta)`, **incluidas las horas con 0 eventos**. Sin `desde` ni `hasta`: últimas 24 h; solo `desde` llega hasta ahora; solo `hasta` retrocede 24 h. Máximo 31 días (400 si se excede). La primera y la última ventana pueden ser parciales si `desde`/`hasta` no son horas en punto. Un evento a las 10:59:59.999Z y otro a las 11:00:00.000Z caen en ventanas distintas.

**`modo=replay` (0.3.0).** Los eventos reproducidos no son de las últimas 24 h, así que «últimas 24 h hasta ahora» daría 24 ceros. Sin `desde` ni `hasta`, la ventana de 24 h **termina en el último `ocurrencia` de la reproducción** (+1 ms, porque `hasta` es exclusivo); con la reproducción vacía, son las 24 h hasta ahora. Con solo `desde`, la ventana llega hasta ese mismo final por defecto. Con `desde` y `hasta` explícitos funciona igual que en `live`. Límite: 24 h pueden no cubrir una reproducción larga; usa `desde`/`hasta`.

```json
{
  "modo": "live",
  "desde": "2026-11-02T06:00:00.000Z",
  "hasta": "2026-11-02T09:00:00.000Z",
  "total": 3,
  "ventanas": [
    { "inicio": "2026-11-02T06:00:00.000Z", "recuento": 0 },
    { "inicio": "2026-11-02T07:00:00.000Z", "recuento": 2 },
    { "inicio": "2026-11-02T08:00:00.000Z", "recuento": 1 }
  ]
}
```

## `GET /distribuciones/magnitud` y `GET /distribuciones/profundidad`

Filtros comunes. Intervalos fijos `[desde, hasta)` con extremos abiertos (`desde`/`hasta` `null`), todos presentes aunque tengan 0:

- magnitud: `< 0`, `0–1`, `1–2`, …, `8–9`, `≥ 9`.
- profundidad (`unidad: "km"`): `< 0`, `0–10`, `10–30`, `30–70`, `70–150`, `150–300`, `300–500`, `500–700`, `≥ 700`.

Un valor nulo **no cae en ningún intervalo ni se cuenta como 0**: va a `sin_valor`. `total` = intervalos + `sin_valor`.

```json
{
  "modo": "live",
  "unidad": "magnitud",
  "total": 254,
  "sin_valor": 0,
  "intervalos": [
    { "desde": null, "hasta": 0, "etiqueta": "< 0", "recuento": 1 },
    { "desde": 0, "hasta": 1, "etiqueta": "0–1", "recuento": 46 }
  ]
}
```

## `GET /comparacion-historica`

Eventos reales de las **últimas 24 h** frente a la **media diaria de 2025**. Solo `magnitud_min`, `magnitud_max`, `pais`, `subregion` y `modo` (el resto, 400). **0.3.0:** la comparación solo existe en directo: `modo=live` (o sin `modo`) vale y la respuesta declara `"modo": "live"`; `modo=replay` es 400 `{"error":"parametro_invalido","parametro":"modo"}`. Magnitud mínima efectiva = máx(4, `magnitud_min`), declarada en `filtros_efectivos`. Denominador: 365 días, incluidos los de cero eventos. El histórico sale de una tabla propia (18.302 eventos de 2025), no del estado actual.

| Campo | Descripción |
| --- | --- |
| `ventana_actual` | `{desde, hasta, eventos}`: 24 h hasta `generated_at` |
| `historico_2025.estado` | `cargado` o `no_cargado` |
| `historico_2025.eventos` / `media_diaria` | Eventos de 2025 con los mismos filtros y `eventos / 365`. **0** con un país sin eventos en 2025; `null` si no está cargado |
| `cociente` | `ventana_actual.eventos / media_diaria`; `null` si la media es 0 o no está cargado |
| `filtros_efectivos` | `magnitud_min` (efectiva), `magnitud_max`, `pais`, `subregion` |
| `aviso` | Siempre presente: el último periodo puede estar incompleto por retrasos y revisiones de USGS |

```json
{
  "modo": "live",
  "ventana_actual": { "desde": "2026-11-01T16:03:32.143Z", "hasta": "2026-11-02T16:03:32.143Z", "eventos": 30 },
  "historico_2025": { "estado": "cargado", "eventos": 18302, "dias": 365, "media_diaria": 50.1425 },
  "cociente": 0.6,
  "filtros_efectivos": { "magnitud_min": 4.0, "magnitud_max": null, "pais": null, "subregion": null },
  "aviso": "El último periodo puede estar incompleto: USGS publica con retraso y revisa los eventos después.",
  "generated_at": "2026-11-02T16:03:32.143Z"
}
```

Con el histórico sin cargar (200, nunca un 0 inventado; el panel muestra «no disponible»):

```json
{
  "modo": "live",
  "ventana_actual": { "desde": "2026-11-01T16:04:51.483Z", "hasta": "2026-11-02T16:04:51.483Z", "eventos": 0 },
  "historico_2025": { "estado": "no_cargado", "eventos": null, "dias": 365, "media_diaria": null },
  "cociente": null,
  "filtros_efectivos": { "magnitud_min": 4.0, "magnitud_max": null, "pais": null, "subregion": null },
  "aviso": "El último periodo puede estar incompleto: USGS publica con retraso y revisa los eventos después. El histórico de 2025 no está cargado: no hay media ni cociente.",
  "generated_at": "2026-11-02T16:04:51.483Z"
}
```

## `GET /replicas`

**0.5.0.** Probabilidad estimada de que, tras un terremoto de M ≥ 5,0, haya al menos otro de M ≥ 4,5 a ≤ 100 km en las 24 h siguientes. Es una estimación estadística experimental: **no es una alerta ni predice terremotos** (`aviso` va siempre). La emite el servicio `replicas`; la API solo la lee.

Único parámetro: `limite` (1–100, defecto 20); otro valor, repetido o cualquier otro parámetro = 400. Orden: `ocurrencia` descendente y `event_id` ascendente. No admite los filtros comunes.

```json
{
  "modelo": { "version": "2026.12-1", "entrenado_hasta": "2022-12-31", "brier": 0.12, "auc": 0.78, "auc_principales": 0.7 },
  "definicion": { "magnitud_sismo": 5.0, "magnitud_replica": 4.5, "radio_km": 100, "horas": 24 },
  "aviso": "Estimación estadística experimental. No es una alerta ni predice terremotos.",
  "predicciones": [
    {
      "event_id": "us7000abcd",
      "ocurrencia": "2026-12-20T12:00:00.000Z",
      "emitida_en": "2026-12-20T12:09:31.204Z",
      "vence_en": "2026-12-21T12:00:00.000Z",
      "origen": "directo",
      "magnitud": 5.6,
      "profundidad": 10.0,
      "latitud": -20.1,
      "longitud": -70.3,
      "lugar": "40 km NW of Iquique, Chile",
      "pais_nombre": "Chile",
      "principal": true,
      "probabilidad": 0.31,
      "factores": [{ "variable": "n_7d", "valor": 3.0, "efecto": 0.8 }],
      "estado": "pendiente",
      "magnitud_replica": null
    }
  ],
  "total": 1,
  "generated_at": "2026-12-20T12:10:00.000Z"
}
```

(Cifras de ejemplo, no resultados del modelo.)

| Campo | Descripción |
| --- | --- |
| `modelo` | Ficha del modelo vigente (no necesariamente el que emitió cada predicción). `null` si no se puede leer |
| `origen` | `directo`: emitida como mucho 1 h después del sismo. `retrospectiva`: emitida más tarde o al rellenar el pasado, siempre sin usar nada posterior al sismo |
| `magnitud`, `profundidad`, `latitud`, `longitud`, `lugar` | Lo que se sabía **al emitirla**: una predicción no se reescribe aunque el sismo se revise. `profundidad` y `lugar` pueden ser `null` |
| `principal` | `true` si no había otro de magnitud igual o mayor a ≤ 100 km en los 30 días anteriores |
| `probabilidad` | Entre 0 y 1, con 4 decimales |
| `factores` | Aporte de cada variable en *log-odds* frente a un sismo medio, de mayor a menor en valor absoluto |
| `estado` | `pendiente`, `cumplida` (hubo réplica) o `no_cumplida`. Se decide a las 30 h, y solo si hay ingesta correcta posterior a `vence_en` y el catálogo de esas 24 h no tiene huecos: tras un corte de red puede seguir `pendiente` más tiempo |
| `magnitud_replica` | La mayor de las réplicas; `null` si está pendiente o no hubo |
| `total` | Predicciones guardadas, no las de la respuesta |

Sin predicciones, o si el servicio aún no ha creado la tabla: `predicciones: []` y `total: 0`. Con la base caída, 503.

## `GET /replicas/resumen`

**0.5.0.** Balance de lo predicho frente a lo ocurrido, separado por `origen`. Sin parámetros (cualquiera = 400).

```json
{
  "directo": { "verificadas": 4, "pendientes": 1, "esperadas": 1.2, "observadas": 1, "tasa_esperada": 0.3, "tasa_observada": 0.25, "brier": 0.15 },
  "retrospectiva": { "verificadas": 0, "pendientes": 0, "esperadas": 0.0, "observadas": 0, "tasa_esperada": null, "tasa_observada": null, "brier": null },
  "calibracion": [
    { "desde": 0.0, "hasta": 0.2, "n": 3, "esperada": 0.1, "observada": 0.0 },
    { "desde": 0.2, "hasta": 0.4, "n": 0, "esperada": null, "observada": null },
    { "desde": 0.4, "hasta": 0.6, "n": 0, "esperada": null, "observada": null },
    { "desde": 0.6, "hasta": 0.8, "n": 0, "esperada": null, "observada": null },
    { "desde": 0.8, "hasta": 1.0, "n": 1, "esperada": 0.9, "observada": 1.0 }
  ],
  "generated_at": "2026-12-20T12:10:00.000Z"
}
```

- `esperadas` es la suma de las probabilidades de las verificadas y `observadas`, cuántas tuvieron réplica: en un modelo bien calibrado se parecen. Las tasas las dividen entre `verificadas`; con 0 son `null`, igual que `brier` (error cuadrático medio; menos es mejor).
- `calibracion`: 5 tramos iguales de probabilidad (`desde` inclusivo, `hasta` exclusivo salvo en el último) con los dos orígenes juntos. Los tramos vacíos llevan `n: 0`; sin ninguna verificada, la lista es `[]`.

## Cambios

| Versión | Feature | Cambio |
| --- | --- | --- |
| 0.1.0 | 001-esqueleto | `GET /health`, `GET /status` |
| 0.2.0 | 005-api | Aditivo: `/eventos`, `/eventos/mapa`, `/recuentos/{pais,subregion,hora}`, `/distribuciones/{magnitud,profundidad}`, `/comparacion-historica`; `/status` añade `ultima_ingesta_correcta`, `periodo_consultado`, `datos_desactualizados` y `umbral_datos_desactualizados_segundos` (los campos de la 0.1.0 no cambian); filtros comunes, errores 400/503/500 genéricos y CORS (`GET`/`OPTIONS`, `ngrok-skip-browser-warning`) |
| 0.4.0 | 013-multifuente | Aditivo: `fuentes` en `eventos[]` y en `properties` del mapa; `/status` añade `ingesta_por_fuente` y `ultima_ingesta_correcta` cuenta también las respuestas 204 (sin eventos) y la ingesta de EMSC. Los `event_id` de eventos que creó EMSC llevan el prefijo `emsc-` |
| 0.3.0 | 007-memoria | Aditivo (REPRODUCCIÓN en la API): parámetro `modo` (`live` por defecto \| `replay`) en `/eventos`, `/eventos/mapa`, `/recuentos/{pais,subregion,hora}` y `/distribuciones/{magnitud,profundidad}` (7 rutas); `/comparacion-historica` admite `modo=live` y rechaza `replay` con 400 `parametro: modo`; campo `modo` en todas las respuestas (en el mapa, miembro de la `FeatureCollection`); `reproducido_en` en `eventos[]` y en `properties` del mapa (instante UTC en replay, `null` en live); `/status` añade `eventos_replay` (entero o `null`); `/recuentos/hora` en replay ancla la ventana por defecto al último `ocurrencia`. Rutas, `incluir_sinteticos`, errores 503/500, CORS y límites no cambian |
| 0.5.0 | 014-replicas-ml | Aditivo: `GET /replicas` y `GET /replicas/resumen`. Ninguna ruta ni campo anterior cambia |

### Tabla de cambios de la 0.3.0

| Cambio | Detalle |
| --- | --- |
| `modo` (parámetro) | `live` (defecto) \| `replay`; 7 rutas. `/comparacion-historica`: `live` vale, `replay` → 400 `{"error":"parametro_invalido","parametro":"modo"}`. Otro valor o repetido → 400 |
| `modo` (respuesta) | en todas: `"modo": "live"` \| `"replay"` |
| `reproducido_en` | `/eventos` (`eventos[]`) y `properties` del mapa: instante UTC en replay (= `ingested_at`), `null` en live |
| `/status` | `eventos_replay`: entero o `null` (base caída o tabla inexistente) |
| `/recuentos/hora` en replay | sin `desde`/`hasta`: 24 h que terminan en el último `ocurrencia` replay |
| Sin cambios | rutas, `incluir_sinteticos` (rige también en replay), errores 503/500, CORS, límites |
