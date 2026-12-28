# 014 · Probabilidad de réplica (ML)

**Objetivo.** Cuando entra un terremoto de M ≥ 5,0, estimar la probabilidad de que haya al menos otro de M ≥ 4,5 a
≤ 100 km en las 24 h siguientes, guardarla **antes** de conocer el resultado y comprobarla sola cuando pasa el plazo.
Es una estimación estadística experimental: no es una alerta ni una herramienta de emergencias.

## Definiciones (las usan entrenamiento, servicio, API y panel)

| Concepto | Definición |
| --- | --- |
| Sismo evaluado | M ≥ 5,0, real (no sintético) |
| Resultado positivo | ≥ 1 terremoto de M ≥ 4,5 con distancia de círculo máximo ≤ 100 km y tiempo en (t + 30 s, t + 24 h] |
| Historial | Solo terremotos de M ≥ 4,5, a ≤ 100 km, con tiempo < t − 30 s |
| Duplicado | Otro informe a ≤ 30 s y ≤ 100 km: cuenta como el mismo terremoto en historial y en resultado |
| Sismo principal | Sin otro de magnitud ≥ la suya en el historial de 30 días |
| Magnitud 4,5 | USGS no registra de forma completa por debajo de ~4,5 en todo el mundo: con 4,0 se aprendería la red sísmica |

## Datos y partición (siempre por fecha, nunca aleatoria)

- Catálogo USGS M ≥ 4,5, 2001–2025, en `ml/data/` (fuera de Git; un script lo descarga).
- Tasa de fondo por celda: SOLO 2001–2010 (estrictamente anterior a todo lo que se entrena).
- Entrenamiento 2011–2020 · validación (elegir y calibrar) 2021–2022 · prueba final 2023–2025.
  No es del todo ciega: ver `research.md`, «Partición por fecha».
- Prueba con datos de producción: el PostgreSQL local (USGS + EMSC fusionados), de julio a diciembre de 2026.

## Modelo

Regresión logística sobre pocas variables, calibrada. Se compara con: tasa base, solo magnitud, un modelo sismológico
tipo Reasenberg-Jones/Omori ajustado con los mismos datos, y gradient boosting. Se sirve la logística salvo que otro
mejore de forma clara (Brier, con intervalo por bootstrap); si gana otro, se dice, no se oculta.
Se informa de Brier, log-loss, AUC y curva de calibración, para todos y **solo para sismos principales**.

El modelo servido es un JSON de coeficientes y la inferencia es Python puro: el backend no gana dependencias.

## Módulo `backend/observatorio/replicas/`

```python
# variables.py — ÚNICA implementación de las variables; la usan entrenamiento y servicio
@dataclass(frozen=True)
class Sismo: t: float; latitud: float; longitud: float; magnitud: float; profundidad: float | None  # t = epoch en s (UTC)
MAG_EVALUADA=5.0; MAG_REPLICA=4.5; RADIO_KM=100.0; VENTANA_S=86400; SEPARACION_S=30; HISTORIAL_DIAS=30
def distancia_km(lat1, lon1, lat2, lon2) -> float
def quitar_duplicados(sismos: list[Sismo]) -> list[Sismo]
def calcular(sismo: Sismo, historial: Iterable[Sismo], fondo: Fondo) -> dict[str, float]   # filtra radio, tiempo y magnitud ella misma
def hubo_replica(sismo: Sismo, posteriores: Iterable[Sismo]) -> tuple[bool, float | None]  # (resultado, magnitud máxima)
def es_principal(sismo: Sismo, historial: Iterable[Sismo]) -> bool
# modelo.py
class Modelo:  # Modelo.cargar(ruta=None) lee modelo.json del paquete
    version: str; variables: list[str]; fondo: Fondo; metricas: dict
    def probabilidad(self, valores: dict[str, float]) -> float
    def factores(self, valores) -> list[dict]  # [{"variable","valor","efecto"}] por |efecto| descendente; efecto = aporte en log-odds frente a la media
```

Nombres de variables: `magnitud`, `profundidad`, `n_1d`, `n_7d`, `n_30d`, `mag_max_7d`, `tasa_fondo` (y transformadas
internas si hacen falta). El historial necesario es de 30 días como mucho.

## Tabla `ml.prediccion` (`db/init/007_replicas.sql`, idempotente; el servicio también la asegura al arrancar)

`event_id` PK · `modelo_version` · `origen` ('directo' | 'retrospectiva') · `ocurrencia` · `emitida_en` · `magnitud` ·
`profundidad` · `latitud` · `longitud` · `lugar` · `pais_nombre` · `principal` bool · `probabilidad` · `variables` jsonb ·
`factores` jsonb · `vence_en` (ocurrencia + 24 h) · `verificada_en` · `hubo_replica` bool · `magnitud_replica`.

- La predicción no se reescribe nunca aunque el sismo se revise: se guarda lo que se sabía al emitirla.
- `directo` = emitida ≤ 1 h después del sismo. Lo que llegue más tarde es `retrospectiva`.
- Se verifica a las 30 h (margen para informes tardíos) y solo si la ingesta funcionó después de `vence_en`.
- `python -m observatorio.replicas --retro AAAA-MM-DD` rellena el pasado como `retrospectiva`, sin usar nada posterior a cada sismo.

## API (solo lectura)

`GET /replicas?limite=20` (1–100), por `ocurrencia` descendente:

```json
{"modelo": {"version": "…", "entrenado_hasta": "2022-12-31", "brier": 0.0, "auc": 0.0, "auc_principales": 0.0},
 "definicion": {"magnitud_sismo": 5.0, "magnitud_replica": 4.5, "radio_km": 100, "horas": 24},
 "aviso": "Estimación estadística experimental. No es una alerta ni predice terremotos.",
 "predicciones": [{"event_id": "…", "ocurrencia": "…Z", "emitida_en": "…Z", "vence_en": "…Z", "origen": "directo",
   "magnitud": 5.6, "profundidad": 10.0, "latitud": 0.0, "longitud": 0.0, "lugar": "…", "pais_nombre": "…",
   "principal": true, "probabilidad": 0.31, "factores": [{"variable": "n_7d", "valor": 3, "efecto": 0.8}],
   "estado": "pendiente|cumplida|no_cumplida", "magnitud_replica": null}],
 "total": 0, "generated_at": "…Z"}
```

`GET /replicas/resumen`: balance de las verificadas, separado por origen:

```json
{"directo": {"verificadas": 0, "pendientes": 0, "esperadas": 0.0, "observadas": 0, "tasa_esperada": null, "tasa_observada": null, "brier": null},
 "retrospectiva": {"…": "igual"},
 "calibracion": [{"desde": 0.0, "hasta": 0.2, "n": 0, "esperada": null, "observada": null}],
 "generated_at": "…Z"}
```

`calibracion`: 5 tramos iguales de probabilidad, con los dos orígenes juntos. Sin tabla o sin datos: listas vacías y ceros, no error.
