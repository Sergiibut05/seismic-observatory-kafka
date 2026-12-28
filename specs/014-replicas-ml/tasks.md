# Tareas 014

## Fase 0 — Spec y gobierno

- [x] T1 spec.md: definiciones, partición, tabla y rutas comunes a todas las partes
- [x] T2 Constitución 4.0.0 (VIII redefinido, IX nuevo; I ampliado) y regla de Cursor alineada
- [x] T3 plan.md, research.md y este fichero

## Fase 1 — Lógica común (bloquea lo demás)

- [x] T4 `replicas/variables.py`: distancia, duplicados, variables, resultado y principal, con pruebas de los límites y de que nada posterior al sismo influye
- [x] T5 `replicas/modelo.py`: carga del JSON, probabilidad y aporte de cada variable, con pruebas

## Fase 2 — Entrenamiento

- [x] T6 `ml/`: descarga del catálogo M ≥ 4,5 de 2001–2025 y recuento de completitud
- [x] T7 Tabla de ejemplos con `variables.py` y partición por fecha
- [x] T8 Comparación: tasa base, solo magnitud, sismológico, logística y *gradient boosting*; elección y calibración con 2021–2022
- [x] T9 Prueba final con 2023–2025, todos y solo principales, con intervalos; `ml/metricas.json` y `modelo.json`
- [x] T10 Prueba con los datos de producción de 2026

## Fase 3 — Servicio y API

- [x] T11 `db/init/007_replicas.sql` y su equivalente en `replicas/persistencia.py`
- [x] T12 Servicio `replicas`: predicción, verificación a las 30 h y `--retro`; Compose con healthcheck
- [x] T13 `GET /replicas` y `GET /replicas/resumen`; `docs/CONTRATO-API.md`

## Fase 4 — Panel

- [x] T14 Bloque de réplicas con aviso, factores y balance, en español e inglés

## Fase 5 — Documentación y verificación

- [x] T15 Ficha del modelo, README en inglés y en español, guion de entrevista
- [ ] T16 `pytest` y pruebas del panel dentro de sus imágenes; pila real: predicción guardada antes del plazo, reinicio sin duplicados, verificación y retrospectiva. Hecho todo menos una: falta ver en la pila real una predicción `directo` guardada antes del plazo y comprobada a las 30 h
- [x] T17 Captura nueva del panel y diagrama de arquitectura con `replicas`
