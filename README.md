# Seismic Activity Observatory

[Versión en español (full guide)](README.es.md)

A real-time pipeline that collects earthquakes from two agencies (USGS and EMSC), merges the reports that describe the same
event and shows them on a live map. For each M ≥ 5.0 earthquake, a small model also estimates the probability of another
one nearby within 24 hours, stores it before the outcome is known, and checks it afterwards.

<p align="center">
  <img src="docs/img/panel-en.png" alt="Dashboard: four key figures on top, a flat map with one circle per earthquake coloured by depth, and events per day and per hour beside it" width="900">
</p>

**[Open the live dashboard](https://seismic-observatory-kafka.netlify.app/)** (in Spanish and English) ·
[Video demo](https://youtu.be/sGycpZkdeCE)

| What | URL | Access |
| --- | --- | --- |
| Angular dashboard | <https://seismic-observatory-kafka.netlify.app/> | Open |
| Metabase dashboard | [Public dashboard](https://observatorio.taile57346.ts.net:8443/public/dashboard/84516547-c2e4-4b79-bd48-c9eb52b9c3ac) | Open, read-only |
| Metabase | <https://observatorio.taile57346.ts.net:8443/dashboard/2> | Login |
| Jupyter (`cuadro_mando.ipynb`) | <https://observatorio.taile57346.ts.net/lab> | Token |

The backend runs on a laptop. If it is off, the dashboard shows the last saved snapshot, with its date, and the other links do
not respond.

It started as a Big Data course project and kept growing. Code comments, specs and logs are in Spanish.

## What is interesting here

- **Two sources, one earthquake.** In one 24-hour sample, Europe had 0 events in USGS and 98 in EMSC, so both are needed. Reports
  from different sources count as the same event if they are at most 30 s and 100 km apart. The thresholds were
  [measured on real data](specs/013-multifuente/research.md), not guessed.
- **Crashes do not lose or duplicate events.** Every stage writes first and confirms later, and event writes are idempotent. The merge
  step was [killed between its Kafka write and its database commit](specs/013-multifuente/evidencias/resiliencia-fusion.txt): on
  restart it sent the same message again and the consumer discarded it.
- **Revisions are part of the design.** Agencies correct magnitude and depth after publishing. The current state only accepts newer
  versions, the history keeps them all, and counts never come from counting messages.
- **The ML part is evaluated the way it is used.** Data is split by date, never at random, and the model is compared with
  five others, including one that beats it. Training and serving share one implementation of the features. The served model is a
  JSON file read with plain Python.
- **Predictions can be audited.** Each one is stored with its timestamp and model version and never rewritten. The outcome is added
  later, and estimates computed after the fact are counted separately.

## Architecture

<p align="center"><img src="docs/img/architecture.svg" alt="Data flow: USGS and EMSC, each with its producer and Kafka topic, PySpark merge, eventos.live, consumer, PostgreSQL, API, tunnel and dashboard" width="100%"></p>

The `replicas` service reads stored earthquakes from PostgreSQL and writes its estimates to a
separate table, `ml.prediccion`, which the API serves.

| Stage | Technology |
| --- | --- |
| Ingestion | Python, aiokafka; one producer per source, polling every 60 s |
| Messaging | Apache Kafka 4.1 (KRaft, single node) |
| Merge | PySpark 4.2 Structured Streaming |
| Validation and storage | Python consumer, PostgreSQL 17; country by point-in-polygon |
| Aftershock estimates | Plain Python, same image as the backend |
| API | FastAPI, read-only |
| Dashboard | Angular 21, Leaflet, globe.gl |

Spark is oversized for the live flow of a few hundred events a day. It earned its place in the 2025–2026 backfill (about
227,000 reports) and as a learning goal.

## Quick start

You need Docker with Compose v2, Node.js 22 and about 2 GB of free RAM for Spark.

```bash
cp .env.example .env            # then set POSTGRES_PASSWORD
docker compose up --build -d
curl http://127.0.0.1:8000/status

cd frontend && npm ci && npm start    # http://localhost:4200
```

The first build takes several minutes. Do not run `docker compose down -v`: it deletes collected data that the live feed no
longer offers. The [Spanish guide](README.es.md#puesta-en-marcha) covers the backfill, remote access and troubleshooting.

## The aftershock model

**Question:** after an M ≥ 5.0 earthquake, how likely is at least one more of M ≥ 4.5 within 100 km in the next 24 hours?

A calibrated logistic regression on seven features: magnitude, depth, recent nearby activity and the area's usual rate. Trained on
2011–2020, calibrated on 2021–2022 and tested on 2023–2025 (5,386 earthquakes, 41% followed by another). Lower Brier is
better; an AUC of 0.5 is chance.

| 2023–2025 test set | Brier, all | AUC, all | Brier, mainshocks only | AUC, mainshocks only |
| --- | --- | --- | --- | --- |
| Base rate (always the average) | 0.242 | 0.500 | 0.183 | 0.500 |
| Seismological (Reasenberg-Jones/Omori) | 0.138 | 0.854 | 0.156 | 0.712 |
| Seismological, with depth | 0.129 | 0.880 | 0.144 | 0.775 |
| **Logistic regression (served)** | 0.130 | 0.879 | 0.144 | 0.774 |
| Gradient boosting | 0.127 | 0.884 | 0.141 | 0.782 |

- **The test set is not perfectly blind.** An early feasibility check had already looked at 2023–2025. The 2026 data below had not been
  looked at.
- **Mainshocks are the honest number.** In the middle of an active sequence, another earthquake is easy to call. The first one is
  not, and there the improvement over the base rate drops from 46% to 21%.
- **The served model is not the best one.** Gradient boosting is slightly but consistently better, and the seismological formula with
  depth ties. I kept the logistic regression because each probability can be explained as a sum of seven contributions.
- **On the observatory's own data** (August–December 2026, computed afterwards) it gave an average of 40% and 41% happened,
  over 877 earthquakes.

<p align="center">
  <img src="docs/img/replicas-en.png" alt="Aftershock probability block: the latest estimate and the facts behind it, earlier estimates with their outcome, and expected versus observed rates" width="900">
</p>

**What it is not.** It is an experimental statistical estimate. It does not predict earthquakes, it is not an alert and it must
not be used for safety decisions.

The [model card](docs/MODELO-REPLICAS.md) (in Spanish) has the data, the full comparison, calibration and limitations.

## Analytics dashboards

<p align="center">
  <a href="https://observatorio.taile57346.ts.net:8443/public/dashboard/84516547-c2e4-4b79-bd48-c9eb52b9c3ac"><img src="docs/img/metabase.png" alt="Metabase dashboard: five KPIs, an earthquake map, events per day, magnitudes, countries and the strongest events" width="900"></a>
</p>

A weekly view of activity and data collection, in [Metabase](metabase/provision.py) (created by a script) and in a
[Jupyter notebook](notebooks/cuadro_mando.ipynb). Both read a copy of the data in Supabase, updated once a day.

## Tests

```bash
docker compose run --rm --no-deps consumer pytest -q    # backend, no Kafka or PostgreSQL needed
cd frontend && npm test                                 # dashboard
```

Tests against the running stack are recorded in each feature's `evidencias/` folder.

## Repository layout

```text
backend/     Producers, merge, consumer, aftershock service and API
ml/          Training and evaluation of the aftershock model
frontend/    Angular dashboard
db/init/     SQL schema
metabase/    Metabase dashboard as code
notebooks/   Analysis notebooks
specs/       One folder per feature: spec, plan, decisions, evidence
docs/        Report, API contract, model card, sources and licences
```

The project follows spec-driven development: the spec and the plan come before the code. It started from the
[juanarrow/binance-kafka](https://github.com/juanarrow/binance-kafka) template, of which only the Spec Kit setup remains.

**Data:** USGS (public domain), EMSC (CC BY 4.0), Natural Earth (public domain).
[Details](docs/FUENTES-Y-LICENCIAS.md).
