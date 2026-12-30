# Observatorio de actividad sísmica

[English version](README.md) · Esta es la guía completa; la portada en inglés es un resumen.

Recoge en tiempo real los terremotos que publican el **USGS** y el **EMSC**, los mueve por **Kafka**, junta con
**PySpark** los que son el mismo terremoto visto por las dos fuentes, los valida y les asigna país por coordenadas, los
guarda en **PostgreSQL** y los enseña en un **panel Angular** con mapa plano y globo 3D.

La pregunta que responde: **¿dónde se está registrando actividad sísmica y cómo se compara con un periodo histórico
equivalente?**

Como ampliación, un modelo pequeño estima, para cada terremoto de M ≥ 5,0, la probabilidad de que haya otro de M ≥ 4,5
cerca en las 24 h siguientes, y comprueba después si acertó. Es experimental y va aparte del resto de cifras: ver
[El modelo de réplicas](#el-modelo-de-réplicas).

<p align="center">
  <img src="docs/img/panel.png" alt="Panel en tema papel: cuatro cifras clave arriba, el mapa plano con un círculo por terremoto coloreado por profundidad y, al lado, los eventos por día y por hora" width="900">
</p>

> Proyecto de Sistemas de Big Data (sesiones 1–8, RA1). La memoria técnica, con el análisis y las pruebas de aceptación,
> está en [docs/MEMORIA.md](docs/MEMORIA.md).
>
> **Panel publicado:** <https://seismic-observatory-kafka.netlify.app/> (en directo mientras el backend y el túnel están
> encendidos en el equipo del alumno; si no, enseña una copia guardada y dice de cuándo es). **Vídeo de demostración:** <https://youtu.be/sGycpZkdeCE>.

## Enlaces

| Qué | URL | Acceso |
| --- | --- | --- |
| Panel Angular | <https://seismic-observatory-kafka.netlify.app/> | Abierto |
| Cuadro de mando de Metabase | [Dashboard público](https://observatorio.taile57346.ts.net:8443/public/dashboard/84516547-c2e4-4b79-bd48-c9eb52b9c3ac) | Abierto, solo lectura |
| Metabase | <https://observatorio.taile57346.ts.net:8443/dashboard/2> | Usuario y contraseña |
| Jupyter (`cuadro_mando.ipynb`) | <https://observatorio.taile57346.ts.net/lab> | Token (`JUPYTER_TOKEN`) |

Todo menos el panel se sirve desde un portátil: si está apagado, los enlaces no responden y el panel enseña la última copia
guardada, con su fecha y solo con los filtros por defecto.
Las URLs no cambian al reiniciarlo; Metabase puede tardar un par de minutos en volver. El token y las contraseñas están
solo en `.env`, nunca en Git.

## Índice

1. [Cómo funciona](#cómo-funciona)
2. [Puesta en marcha](#puesta-en-marcha)
3. [Qué se ve en el panel](#qué-se-ve-en-el-panel)
4. [Cuadros de mando (Jupyter y Metabase)](#cuadros-de-mando-jupyter-y-metabase)
5. [El modelo de réplicas](#el-modelo-de-réplicas)
6. [La API](#la-api)
7. [Operaciones habituales](#operaciones-habituales)
8. [Pruebas](#pruebas)
9. [Publicar el panel para la defensa (Netlify + ngrok)](#publicar-el-panel-para-la-defensa-netlify--ngrok)
   - [Acceso remoto a Jupyter y Metabase (Tailscale Funnel)](#acceso-remoto-a-jupyter-y-metabase-tailscale-funnel)
10. [Configuración, puertos y listeners](#configuración-puertos-y-listeners)
11. [Solución de problemas](#solución-de-problemas)
12. [Estructura del repositorio](#estructura-del-repositorio)
13. [Cómo se ha desarrollado](#cómo-se-ha-desarrollado)

---

## Cómo funciona

<p align="center"><img src="docs/img/architecture.svg" alt="Flujo de datos: USGS y EMSC con su productor y su topic, fusión con PySpark, eventos.live, consumidor, PostgreSQL, API, ngrok y panel" width="100%"></p>

Nueve servicios en Docker Compose: los cinco del enunciado, un segundo productor y la fusión de la feature 013, el
servicio de réplicas de la 014 y Jupyter para explorar PostgreSQL.

```text
USGS (feed 24 h) ─► producer      ─► eventos.usgs ┐
EMSC (FDSN)      ─► producer-emsc ─► eventos.emsc ├─► fusion (PySpark) ─► eventos.live ─► consumer ─► PostgreSQL ─► api

PostgreSQL (sismos ya guardados) ─► replicas ─► PostgreSQL (ml.prediccion) ─► api
```

| Servicio | Tecnología | Qué hace |
| --- | --- | --- |
| `producer` | Python + aiokafka | Cada 60 s descarga el feed de 24 h del USGS y publica en `eventos.usgs` solo lo nuevo o revisado |
| `producer-emsc` | Python + aiokafka (misma imagen) | Lo mismo con EMSC (FDSN, ventana de 26 h) hacia `eventos.emsc` |
| `kafka` | Apache Kafka 4.1 (KRaft) | Un topic por fuente, `eventos.live` (eventos ya fusionados) y `eventos.replay` |
| `fusion` | PySpark 4.2 Structured Streaming | Lee los topics por fuente, junta los informes del mismo terremoto (≤ 30 s y ≤ 100 km entre fuentes distintas) y escribe el evento fusionado en `eventos.live` |
| `consumer` | Python + aiokafka | Valida, manda a cuarentena lo que no se puede tratar, asigna país por polígono y escribe de forma idempotente |
| `postgres` | PostgreSQL 17 | Estado actual, historial de versiones, originales, cuarentena, registro de ingesta y estado de la fusión |
| `api` | FastAPI | Solo lectura. Es lo único que se expone por el túnel |
| `replicas` | Python + psycopg (misma imagen) | Mira en PostgreSQL si hay sismos nuevos de M ≥ 5,0, guarda la probabilidad de réplica en `ml.prediccion` y, pasado el plazo, apunta si la hubo |
| `jupyter` | JupyterLab + psycopg | Notebooks para consultar PostgreSQL; disponible solo en `127.0.0.1:8888` |

El **panel** (Angular + Leaflet + globe.gl) no es un servicio de Compose: se compila y se publica en Netlify, o se
ejecuta en local con `npm start`.

### Garantías de entrega

<p align="center"><img src="docs/img/delivery.svg" alt="Doce pasos en tres carriles: los productores marcan publicado solo tras el acuse de Kafka; la fusión escribe en Kafka antes de guardar su estado; el consumidor confirma el offset solo tras el COMMIT en PostgreSQL" width="100%"></p>

- El productor marca un evento como **publicado solo después del acuse de Kafka** (`acks=all`). Si Kafka no responde,
  reintenta con espera creciente (1, 2, 4, 8, 16, 30 s…).
- La fusión (Spark) **escribe en `eventos.live` antes de guardar su estado**. Si se cae entre ambos pasos, repite el lote
  desde su *checkpoint* y emite exactamente los mismos mensajes, que el consumidor descarta como duplicados (probado con
  un corte a propósito en esa ventana: [evidencia](specs/013-multifuente/evidencias/resiliencia-fusion.txt)).
- El consumidor guarda cada mensaje en **una transacción** y **confirma el offset solo después del `COMMIT`**. Si se cae
  entre ambos pasos, Kafka le vuelve a entregar el mensaje y la escritura idempotente lo descarta.

### Revisiones: estado actual frente a historial

<p align="center"><img src="docs/img/revisions.svg" alt="Cuatro versiones del mismo evento: solo la más reciente cambia el estado actual; el historial guarda todas las distintas" width="100%"></p>

El USGS corrige los terremotos (magnitud, profundidad…) y vuelve a publicarlos con otro `updated`. Por eso hay dos tablas:

- **Estado actual** (`live.evento_actual`): una fila por evento, que solo se sustituye si llega un `updated` más
  reciente.
- **Historial** (`live.versiones_evento`): una fila por `(event_id, updated)`, que nunca se sobrescribe.

Los recuentos y las distribuciones salen del estado actual, nunca de contar mensajes.

### Reglas de datos

- **Dos fuentes, un evento.** USGS cubre bien EE. UU. y lo grande del mundo; EMSC, Europa y el Mediterráneo (en
  24 h, Europa: USGS 0, EMSC 98). Un terremoto que publican las dos sale una sola vez, con `fuentes = [emsc, usgs]`: la
  regla y su medición están en [specs/013-multifuente/research.md](specs/013-multifuente/research.md).
- **País por coordenadas.** Punto en polígono contra Natural Earth (EPSG:4326, código `ADM0_A3`), nunca leyendo el texto
  `place`. Si no cae en ningún país (casi siempre, en el mar): «Sin país asignado».
- **Los nulos no se rellenan.** Sin magnitud o sin profundidad, el valor queda vacío y el panel lo marca como «ND».
- **Tiempos en UTC.** Ocurrencia, `updated` e ingesta se guardan por separado como `timestamptz`.
- **La reproducción va aparte.** El histórico de 2025 se reproduce por su propio topic y su propio esquema, y el panel lo
  rotula «REPRODUCCIÓN».

---

## Puesta en marcha

<p align="center"><img src="docs/img/quickstart.svg" alt="Terminal: crear .env, docker compose up y npm start; al lado, el navegador abre el panel con el mapa de terremotos" width="100%"></p>

### Requisitos

- **Docker Desktop** con Compose v2, con los puertos 8000 y 9092 libres en `127.0.0.1`, y unos 2 GB de RAM libres
  para la fusión (Spark), y el puerto 8888 libre para Jupyter. La primera construcción de la imagen de Spark tarda
  varios minutos.
- **Node.js LTS**, para el panel.
- **Python 3.12+**, solo para descargar el histórico.

Todas las órdenes son de **PowerShell** y se ejecutan desde la raíz del repositorio.

### 1. Crear el `.env`

```powershell
Copy-Item .env.example .env
# Contraseña aleatoria para PostgreSQL; .env se guarda en UTF-8 sin BOM y no se sube a Git
$pw = -join ((48..57) + (65..90) + (97..122) | Get-Random -Count 24 | ForEach-Object { [char]$_ })
$texto = [IO.File]::ReadAllText("$PWD\.env") -replace '(?m)^POSTGRES_PASSWORD=[^\r\n]*', "POSTGRES_PASSWORD=$pw"
[IO.File]::WriteAllText("$PWD\.env", $texto, (New-Object Text.UTF8Encoding($false)))
git check-ignore .env      # debe imprimir ".env"
```

### 2. Levantar los servicios

```powershell
docker compose up --build -d
docker compose ps                              # los servicios; Spark puede tardar unos minutos en estar healthy
Invoke-RestMethod http://127.0.0.1:8000/status # eventos_reales sube tras el primer ciclo (60 s)
```

El orden de arranque da igual: cada servicio reintenta con espera creciente hasta que su dependencia responde.

### 3. Abrir Jupyter y conectar con PostgreSQL

Abre <http://127.0.0.1:8888>. Jupyter genera un token de acceso; puedes obtener el enlace con token en los logs:

```powershell
docker compose logs jupyter
```

El notebook [notebooks/conexion_postgres.ipynb](notebooks/conexion_postgres.ipynb) ya incluye una consulta de prueba.
En modo local, Compose conecta Jupyter con `postgres:5432`; las credenciales se leen de `.env`.

Para usar PostgreSQL en la EC2 bastión, configura el túnel antes de iniciar los servicios en modo AWS:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass -Force
.\scripts\aws-bastion-tunnel.ps1
docker compose -f compose.yaml -f compose.aws.yaml up --build -d
docker compose stop postgres   # conserva el volumen local; la EC2 es ahora la base activa
```

El túnel se ejecuta en un contenedor interno de Compose; el puerto 5432 de EC2 no se publica. El script inicia la
instancia si está detenida y limita SSH a direcciones IPv4 `/32` listadas en `AWS_BASTION_ALLOWED_CIDRS` más la IP
pública actual del PC. Configura en `.env` el ID de instancia, grupo de seguridad, esas direcciones, ruta a la clave
privada y ruta al `known_hosts`. La huella del host debe verificarse contra la salida de consola de EC2 y fijarse
como `observatorio-bastion` en ese fichero; SSH exige `StrictHostKeyChecking=yes` y falla si cambia la clave del
servidor. No aceptes una huella obtenida solo con `ssh-keyscan`.

El perfil `local-db` permite volver al PostgreSQL local cuando se use el overlay AWS:

```powershell
docker compose -f compose.yaml -f compose.aws.yaml --profile local-db up -d postgres
```

Los notebooks se guardan en `notebooks/` en el anfitrión.

### 4. Abrir el panel

```powershell
cd frontend
npm ci
npm start          # http://localhost:4200, contra la API local (frontend/public/config.json)
```

`npm start` comprueba antes que la copia del catálogo de países coincide con su huella (`npm run catalogo:verificar`).

### Parar y volver a arrancar

```powershell
docker compose down     # para y elimina los contenedores; los datos se conservan
docker compose up -d    # vuelve a arrancar con los mismos datos
```

> [!WARNING]
> **No uses `docker compose down -v`.** Borra los volúmenes `kafka_data` y `postgres_data`, y con ellos datos reales
> del feed que ya no se pueden volver a descargar (el feed solo cubre 24 h).

---

## Qué se ve en el panel

| Bloque | Qué muestra |
| --- | --- |
| Estado del sistema | Último acceso correcto a la API, última ingesta del USGS, periodo consultado y eventos reales. Si la API cae, lo avisa y conserva los últimos datos marcados como desactualizados |
| Tema | Papel (por defecto) o noche. Al pasar a noche, una gota de tinta se derrama desde el botón de la cabecera hasta cubrir la ventana; al volver a papel, se recoge hacia él |
| Origen de los datos | «En directo» o «REPRODUCCIÓN», y el interruptor de casos de prueba sintéticos (apagado por defecto) |
| Indicadores | Cuatro cifras con su referencia al lado: terremotos en 24 h frente a la media de 14 días, el mayor, los de magnitud ≥ 4 frente a la media de 2025 y la probabilidad de réplica del último terremoto fuerte |
| Filtros | En una fila sobre las cifras; cada uno abre el formulario. Fechas en UTC, magnitud mínima y máxima, país y subregión. Afectan a todos los bloques salvo la comparación histórica, que solo usa magnitud y país o subregión |
| Mapa | Sin fechas en los filtros, **solo las últimas 24 h** (con fechas, el rango elegido). **Plano** (Leaflet): círculo por evento, tamaño = magnitud, color = profundidad. **Globo 3D** (globe.gl), a pantalla completa: columna por evento cuya altura sigue la magnitud y pulsos rojos en los 60 más recientes, con cinta de 24 h. Al elegir un país, en el globo o en los filtros, se marca con su nombre, la cámara se centra en él y las cifras pasan a ser las suyas. Los dos dibujan el mismo mundo (Natural Earth, sin teselas externas) y al cambiar de uno a otro se conserva la región que se miraba |
| Evolución | Eventos por día en los últimos 14 días, con su media y hoy marcado como día sin terminar, y eventos por hora UTC |
| Eventos | Tabla paginada; «Ver en el mapa» centra el evento en el plano o en el globo |
| Réplicas | Para los últimos sismos de M ≥ 5,0, la probabilidad de otro de M ≥ 4,5 cerca en 24 h, qué la sube o la baja, y el balance entre lo estimado y lo ocurrido. Lleva su aviso: experimental, no es una alerta |
| Comparación histórica | Eventos de las últimas 24 h frente a la media diaria de 2025 (magnitud ≥ 4): dos barras sobre la misma escala y su cociente, dicho también en palabras («52 % por debajo de la media diaria») |
| Recuentos | Por país o subregión (lista ordenada con la parte del total de cada uno): las 10 primeras categorías y el resto agrupado; la tabla las trae todas |
| Distribuciones | Por magnitud y por profundidad, con el intervalo más frecuente; la de profundidad lleva bajo el eje los colores del mapa. Cada gráfica tiene tooltip y su tabla equivalente |

<p align="center">
  <img src="docs/img/panel-graficas.png" alt="Gráficas en tema papel: eventos por país con su porcentaje, comparación con la media de 2025 y distribuciones" width="49%">
  <img src="docs/img/panel-globo.png" alt="Globo 3D en tema noche con Japón elegido: el país marcado, centrado y con su nombre, y un panel con sus cifras y su gráfica por horas" width="49%">
</p>

El panel se refresca solo cada 60 s y se pausa cuando la pestaña está oculta. Los recuentos, las distribuciones y la
comparación describen lo que han publicado USGS y EMSC: no predicen terremotos ni evalúan el riesgo. El único bloque que
estima algo futuro es el de réplicas; va aparte, con su aviso, y tampoco es una alerta: da una probabilidad, no dice
que vaya a haber un terremoto ni que no lo vaya a haber.

---

## Cuadros de mando (Jupyter y Metabase)

Dos cuadros con los mismos datos y las mismas definiciones, pensados para que el responsable del observatorio revise la
semana: cuánta actividad hubo, si pasó algo importante y dónde, y si la recogida de datos funcionó.

<p align="center">
  <a href="https://observatorio.taile57346.ts.net:8443/public/dashboard/84516547-c2e4-4b79-bd48-c9eb52b9c3ac"><img src="docs/img/metabase.png" alt="Cuadro de Metabase: cinco KPIs arriba, mapa de terremotos y eventos por día en el centro, y magnitudes, países y los más fuertes abajo" width="900"></a>
</p>

| KPI | Qué mide | Con qué se compara |
| --- | --- | --- |
| Eventos | Terremotos distintos en la ventana (7 días por defecto) | La ventana anterior |
| Magnitud máxima | La mayor magnitud de la ventana | La ventana anterior |
| Eventos fuertes | Terremotos con magnitud ≥ 4,5 (umbral configurable) | La ventana anterior |
| Cobertura multifuente | % de terremotos que registran USGS y EMSC a la vez | La ventana anterior |
| Disponibilidad del feed | % de consultas a las fuentes sin error | Objetivo del 99 % |

- **Notebook** ([notebooks/cuadro_mando.ipynb](notebooks/cuadro_mando.ipynb)): extracción, calidad, limpieza, KPIs,
  cuadro en Plotly con un desplegable de zona que filtra todos los gráficos, y conclusiones que se calculan con los
  datos. Al ejecutarlo exporta [notebooks/cuadro_mando.html](notebooks/cuadro_mando.html), que se abre sin Jupyter.
- **Metabase** ([metabase/provision.py](metabase/provision.py)): cabe en una pantalla de 1920×1080 sin desplazarse.
  Tiene filtros de días, fecha, zona, país, fuente, magnitud, profundidad y umbral, y al pulsar un día, un país o una
  magnitud se filtra el cuadro entero. El script lo crea o lo actualiza sin cambiar su URL.

**Datos.** Los dos leen de Supabase, no del PostgreSQL local. Tiene
los terremotos desde el 10 de junio de 2026 y se actualiza una vez al día, de madrugada; la ventana de 7 días se cuenta
desde el último evento copiado. Metabase muestra los datos nuevos solo; el notebook, al volver a ejecutarlo. Para
copiarlos a mano, ver [Copiar los datos a Supabase](#operaciones-habituales).

**Duplicados.** El USGS publica a veces el mismo terremoto con ids de redes distintas. Los dos cuadros los descartan con
el criterio de la fusión (≤ 30 s y unos 100 km) y se quedan con el que tiene más fuentes.

---

## El modelo de réplicas

Cuando entra un terremoto de M ≥ 5,0, el servicio `replicas` estima la probabilidad de que haya al menos otro de M ≥ 4,5 a ≤ 100 km en
las 24 h siguientes. La guarda **antes** de conocer el resultado, no la reescribe y a las 30 h comprueba qué pasó.

> [!NOTE]
> Es una estimación estadística experimental. No es una alerta, no evalúa el riesgo y no predice terremotos.

Es una regresión logística con siete variables: magnitud, profundidad, terremotos cercanos recientes (1, 7 y 30 días y el mayor de la
semana) y actividad habitual de la zona. Se entrenó con 2011–2020, se calibró con 2021–2022 y se probó con 2023–2025: siempre por
fecha, porque repartir al azar mezclaría terremotos de una misma secuencia en los dos lados. En el Brier, menos es mejor; un AUC de 0,5
es azar.

| Prueba 2023–2025 | Brier, todos | AUC, todos | Brier, solo principales | AUC, solo principales |
| --- | --- | --- | --- | --- |
| Tasa base (siempre la media) | 0,242 | 0,500 | 0,183 | 0,500 |
| Sismológico (Reasenberg-Jones/Omori) | 0,138 | 0,854 | 0,156 | 0,712 |
| Sismológico con profundidad | 0,129 | 0,880 | 0,144 | 0,775 |
| **Regresión logística (servida)** | 0,130 | 0,879 | 0,144 | 0,774 |
| *Gradient boosting* | 0,127 | 0,884 | 0,141 | 0,782 |

- **La prueba no es del todo ciega**: un sondeo previo ya había mirado 2023–2025. Los datos de 2026 sí estaban sin mirar.
- **La cifra honesta es la de los principales**, los que no tenían otro igual o mayor cerca en 30 días. En mitad de una secuencia es
  fácil acertar que habrá otro.
- ***Gradient boosting* es algo mejor**, y el modelo sismológico con profundidad empata. Se sirve la logística porque cada
  probabilidad se puede explicar sumando siete aportes: es una decisión de diseño.

<p align="center">
  <img src="docs/img/replicas-es.png" alt="Bloque de probabilidad de réplica: la última estimación y sus motivos, las anteriores con su resultado, y lo esperado frente a lo ocurrido" width="900">
</p>

Datos, calibración, límites y cómo se reentrena, en la [ficha del modelo](docs/MODELO-REPLICAS.md).

---

## La API

Base local: `http://127.0.0.1:8000`. Contrato completo en [docs/CONTRATO-API.md](docs/CONTRATO-API.md) y en
OpenAPI ([api.openapi.yaml](specs/001-esqueleto/contracts/api.openapi.yaml)); la API no publica `/docs` porque es lo que
queda expuesto por el túnel.

| Ruta | Para qué |
| --- | --- |
| `GET /health` | Vivo o no (lo usa el healthcheck) |
| `GET /status` | Recuentos, última ingesta y estado de Kafka y PostgreSQL |
| `GET /eventos` | Lista paginada con filtros |
| `GET /eventos/mapa` | GeoJSON para el mapa (hasta 5000 eventos, avisa si trunca) |
| `GET /recuentos/pais` · `/recuentos/subregion` · `/recuentos/hora` | Recuentos |
| `GET /distribuciones/magnitud` · `/distribuciones/profundidad` | Histogramas, con los nulos aparte |
| `GET /comparacion-historica` | Últimas 24 h frente a la media diaria de 2025 |
| `GET /replicas` | Últimas estimaciones de réplica, con el modelo, la definición y el aviso (`limite` de 1 a 100, por defecto 20) |
| `GET /replicas/resumen` | Balance de las ya comprobadas: esperadas frente a observadas, Brier y calibración, con `directo` y `retrospectiva` por separado |

Filtros comunes (no valen para `/replicas`): `desde`, `hasta` (ISO 8601, UTC), `magnitud_min`, `magnitud_max`, `pais`, `subregion`, `incluir_sinteticos` y
`modo=live|replay`; las listas, además, `limite` y `desplazamiento`.

```powershell
(Invoke-RestMethod "http://127.0.0.1:8000/eventos?magnitud_min=4&limite=5").eventos | Format-Table
```

---

## Operaciones habituales

<details>
<summary><b>Ver qué está haciendo cada servicio</b></summary>

```powershell
docker compose logs producer --since 2m     # result=publicado / omitido
docker compose logs consumer --since 2m     # result=persistido / omitido / rechazado
```

Los logs usan el formato `clave=valor`, por ejemplo
`service=producer result=publicado event_id=us7000abcd updated=...`.
</details>

<details>
<summary><b>Prueba de humo y casos controlados</b></summary>

```powershell
# Un evento sintético con acuse de Kafka; con --repeat 5 se omite como duplicado
docker compose exec producer python -m observatorio.producer.smoke
docker compose exec producer python -m observatorio.producer.smoke --repeat 5

# Ocho casos: nuevo, revisión, antigua, reenvío, magnitud nula, coordenadas inválidas, mar y profundidad negativa
docker compose exec -T producer python -m observatorio.producer.casos

# Borrar solo los sintéticos (los reales no se tocan)
Get-Content -Raw -Encoding utf8 scripts/borrar_sinteticos.sql | docker compose exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f -'
```

Los sintéticos llevan la marca «SINTÉTICO» y solo se ven en el panel con el interruptor encendido.
</details>

<details>
<summary><b>Rellenar la base con 2025 y 2026 (feature 013)</b></summary>

Publica en los topics por fuente todos los terremotos M ≥ 2,5 desde la fecha indicada hasta ahora, de USGS y EMSC;
pasan por la misma fusión que el directo. Cuenta antes y parte cada tramo para que ninguna consulta se trunque (EMSC
corta a ~10.000 filas sin avisar). Repetirlo no republica nada.

```powershell
docker compose run --rm producer python -m observatorio.relleno --desde 2025-01-01 --magnitud-min 2.5
docker compose logs fusion --since 5m          # result=listo action=lote … fusionados=… emitidos=…
```

Los originales de cada tramo quedan en `data/relleno/<fuente>/`.
</details>

<details>
<summary><b>Copiar los datos a Supabase (cuadros de mando)</b></summary>

[scripts/copiar_a_supabase.py](scripts/copiar_a_supabase.py) copia del PostgreSQL local los eventos y las consultas que
Supabase aún no tiene. Solo añade: no borra ni modifica lo que ya hay, y se puede repetir. Con `--seco` cuenta sin
escribir, y sin `--desde` sigue desde la última copia. En el portátil lo lanza un temporizador de systemd cada día a las
05:00. Usa la imagen de Jupyter y la `SUPABASE_DB_URL` de `.env`:

```bash
CLAVE=$(grep '^POSTGRES_PASSWORD=' .env | cut -d= -f2-)
docker run --rm --network seismic-observatory_default --env-file .env \
  -e LOCAL_DB_URL="postgresql://observatorio:$CLAVE@postgres:5432/observatorio" \
  -v ./scripts:/scripts:ro observatorio-jupyter:local \
  python /scripts/copiar_a_supabase.py
```
</details>

<details>
<summary><b>Probabilidad de réplica: ver qué hace y rellenar el pasado (feature 014)</b></summary>

```powershell
docker compose logs replicas --since 24h       # component=prediccion / component=verificacion
docker compose run --rm replicas python -m observatorio.replicas --retro 2026-08-01
```

El servicio mira cada `REPLICAS_INTERVALO_SEGUNDOS` (60) si hay sismos de M ≥ 5,0 de las últimas 24 h sin estimación.
`--retro` rellena desde la fecha indicada, sin usar nada posterior a cada sismo, y lo marca `retrospectiva`; se puede
repetir. Empieza como pronto 30 días después del primer sismo de la base, para tener el historial completo.
</details>

<details>
<summary><b>Copia para cuando la API está apagada</b></summary>

[scripts/instantanea.py](scripts/instantanea.py) guarda en `frontend/public/instantanea/` lo que responde la API con los
filtros por defecto. Netlify lo publica con el panel, que solo lo usa si la API no responde y siempre dice de cuándo son
los datos.

```powershell
python scripts/instantanea.py                  # con la API en http://127.0.0.1:8000
```
</details>

<details>
<summary><b>Histórico de 2025 y reproducción</b></summary>

La descarga se hace una vez, en el anfitrión, y no entra en Git:

```powershell
$env:PYTHONPATH = "$PWD\backend"
$env:HISTORICO_DIR = "$PWD\data\historico"
python -m observatorio.historico                         # data/historico/2025/eventos.geojson + manifest.json
docker compose exec producer python -m observatorio.replay
```

La reproducción manda 40 eventos por `eventos.replay` y se guardan en `replay.versiones_evento`, sin tocar
`eventos_reales`. En el panel se ven eligiendo «REPRODUCCIÓN».
</details>

<details>
<summary><b>Retención de Kafka</b></summary>

`eventos.live` conserva los mensajes **7 días** (`TOPIC_RETENTION_MS=604800000`). Para cambiarlo, edita el valor en
`.env` y recrea el productor con `docker compose up -d producer`, que reconcilia el topic (`action=topic_reconciliado`).
</details>

<details>
<summary><b>Aplicar cambios de esquema sin perder datos</b></summary>

`db/init/*.sql` solo se ejecuta sobre un volumen vacío. Los ficheros son idempotentes; para aplicarlos sobre un volumen
existente ([research.md, R-07](specs/001-esqueleto/research.md#r-07--evolución-del-esquema-sobre-volúmenes-existentes)):

```powershell
docker compose exec postgres sh -c 'for f in /docker-entrypoint-initdb.d/*.sql; do psql -v ON_ERROR_STOP=1 -U $POSTGRES_USER -d $POSTGRES_DB -f $f || exit 1; done'
```
</details>

---

## Pruebas

```powershell
docker compose run --rm --no-deps consumer pytest -q     # backend, sin Kafka ni PostgreSQL
cd frontend; npx ng test --watch=false                   # panel (Vitest + jsdom)
```

Las once pruebas de aceptación del enunciado, con sus evidencias, están en la [memoria, §13](docs/MEMORIA.md#s13).

---

## Publicar el panel para la defensa (Netlify + ngrok)

El panel se publica en Netlify y llega a la API de tu equipo por un túnel HTTPS de ngrok. Resumen (la guía completa,
con el plan B local, está en la [memoria, §14](docs/MEMORIA.md#s14)):

1. Levanta la pila y espera a que esté `healthy`.
2. Abre el túnel: `ngrok http 8000`, y copia la URL HTTPS.
3. Pon esa URL en la variable de entorno `API_BASE_URL` del sitio en Netlify (sin barra final): al compilar, `netlify.toml`
   genera con ella `public/config.json`. En local se edita `frontend/public/config.json`, que no se sube a Git.
4. En `.env`, `CORS_ORIGEN_NETLIFY=https://seismic-observatory-kafka.netlify.app` y `docker compose up -d api`.
5. Despliega en Netlify: compila desde el repositorio con `netlify.toml` (carpeta, `npm run build` y redirección de la SPA).

> [!NOTE]
> La URL gratuita de ngrok puede cambiar cada vez que reinicias el túnel; si cambia, repite los pasos 3 y 5. El
> authtoken de ngrok se configura en tu equipo, nunca en Git ni en Angular.

### Acceso remoto a Jupyter y Metabase (Tailscale Funnel)

La analítica ([compose.analitica.yaml](compose.analitica.yaml): Jupyter con `cuadro_mando.ipynb` y Metabase, contra
Supabase) puede abrirse desde cualquier sitio añadiendo [compose.remoto.yaml](compose.remoto.yaml). Un contenedor de
Tailscale publica ambos servicios por HTTPS con **URL fija** en `*.ts.net`: no hay que abrir puertos en el router ni
tener dominio, y la URL no cambia al reiniciar el equipo. La configuración del proxy está en
[tailscale/serve.json](tailscale/serve.json).

Una sola vez, en la [consola de Tailscale](https://login.tailscale.com/admin) (cuenta gratuita):

1. **DNS** → activa *MagicDNS* y *HTTPS Certificates*. Apunta el nombre de la tailnet (`tailXXXX.ts.net`).
2. **Access controls**: la política debe dar el atributo `funnel` a tu usuario (la política por defecto ya trae
   `"nodeAttrs": [{"target": ["autogroup:member"], "attr": ["funnel"]}]`).
3. **Settings → Keys** → *Generate auth key* (sin etiquetas) y pégala en `.env` como `TS_AUTHKEY`.
4. En `.env`: `JUPYTER_TOKEN` (larga y aleatoria), `SUPABASE_DB_URL` y `METABASE_ADMIN_PASSWORD`.

En el equipo que queda encendido:

```powershell
docker compose -f compose.analitica.yaml -f compose.remoto.yaml up -d --build
docker compose -f compose.analitica.yaml -f compose.remoto.yaml logs tailscale   # espera a ver el nombre .ts.net
# Pon METABASE_SITE_URL=https://observatorio.tailXXXX.ts.net:8443 en .env y aprovisiona Metabase:
docker compose -f compose.analitica.yaml -f compose.remoto.yaml run --rm metabase-setup
```

Después, en **Machines**, abre el equipo `observatorio` y elige *Disable key expiry* para que no haya que volver a
autenticarlo a los 180 días.

| Servicio | URL | Acceso |
| --- | --- | --- |
| Jupyter | `https://observatorio.tailXXXX.ts.net/lab?token=<JUPYTER_TOKEN>` | Token de `.env`; ejecuta celdas en el contenedor |
| Metabase | `https://observatorio.tailXXXX.ts.net:8443` | `METABASE_ADMIN_EMAIL` / `METABASE_ADMIN_PASSWORD` |
| Dashboard público | La URL `…/public/dashboard/<uuid>` que imprime `metabase-setup` | Sin usuario, solo lectura |

Para añadir el PostgreSQL local como segunda fuente de Metabase (con la pila de `compose.yaml` levantada en el mismo
equipo), mete también `-f compose.analitica-local.yaml` antes de `compose.remoto.yaml` en las dos órdenes.

> [!WARNING]
> Funnel publica en Internet. Jupyter ejecuta código, así que su único cerrojo es `JUPYTER_TOKEN`: no lo compartas y
> cámbialo si se filtra (`up -d` de nuevo). Con acceso remoto el Jupyter de la analítica no publica el `8888` en el
> anfitrión, así que no choca con el Jupyter de `compose.yaml`. Para que solo entren tus dispositivos (con la app de
> Tailscale), borra el bloque `AllowFunnel` de `tailscale/serve.json`.

---

## Configuración, puertos y listeners

Toda la configuración va en `.env`; la plantilla, sin secretos, es [.env.example](.env.example). Las más útiles:

| Variable | Por defecto | Qué controla |
| --- | --- | --- |
| `POSTGRES_PASSWORD` | (vacía) | Obligatoria: sin ella Compose no arranca |
| `POLL_INTERVAL_SECONDS` | `60` | Cada cuánto consulta el productor al USGS |
| `TOPIC_RETENTION_MS` | `604800000` | Retención de `eventos.live` (7 días) |
| `FEED_RETENTION_HOURS` | `48` | Cuánto se guardan las copias del feed en `data/usgs/` |
| `CORS_ORIGEN_NETLIFY` | (vacía) | Origen del panel publicado al que la API deja leer |
| `REPLICAS_INTERVALO_SEGUNDOS` | `60` | Cada cuánto busca `replicas` sismos nuevos y estimaciones por comprobar |
| `DATOS_DESACTUALIZADOS_SEGUNDOS` | `300` | A partir de cuándo `/status` considera vieja la ingesta |

| Puerto en el anfitrión | Servicio | Para qué |
| --- | --- | --- |
| `127.0.0.1:8000` | `api` | La API (el túnel de ngrok apunta aquí) |
| `127.0.0.1:8888` | `jupyter` | JupyterLab; requiere el token que aparece en sus logs |
| `127.0.0.1:9092` | `kafka` | Solo para inspeccionar desde el anfitrión (listener `HOST`) |

PostgreSQL (`5432`) no se publica: solo se llega desde la red de Compose. Dentro de Compose se usan siempre los nombres de
servicio (`kafka:19092`, `postgres:5432`), nunca `localhost`. Jupyter también está limitado al anfitrión local.

---

## Solución de problemas

| Síntoma | Qué hacer |
| --- | --- |
| `docker compose` falla nombrando `POSTGRES_PASSWORD` | Falta en `.env`: repite el paso 1 de la puesta en marcha |
| «port is already allocated» | `Get-NetTCPConnection -LocalPort 8000,8888,9092 -State Listen` y detén el proceso que lo usa |
| `error during connect` o Docker no responde | Abre Docker Desktop y espera a que diga «Engine running» |
| Jupyter pide un token | `docker compose logs jupyter` muestra la URL de acceso con el token |
| El panel dice «La API no responde» | `docker compose ps`; si `api` está parada, `docker compose start api`. El panel se recupera solo |
| `eventos_reales` no sube | `docker compose logs producer --since 5m`: sin red, el productor reintenta solo |
| `consumer` se reinicia en bucle tras cargar muchos datos | Imagen antigua, que leía todas las versiones al arrancar: `docker compose up -d --build consumer` |
| `npm start` falla en `catalogo:verificar` | `npm run catalogo:copiar` restaura la copia del catálogo |

---

## Estructura del repositorio

```text
backend/          Productores, consumidor, API, réplicas y fusión (Python 3.12; la fusión con su propia imagen, Dockerfile.fusion)
jupyter/          Imagen JupyterLab con psycopg
metabase/         Aprovisionamiento de Metabase por su API (provision.py)
tailscale/        Configuración de Tailscale Funnel para el acceso remoto (compose.remoto.yaml)
ml/               Entrenamiento y evaluación del modelo de réplicas; su catálogo, en ml/data/, queda fuera de Git
notebooks/        Notebooks de análisis (montados en Jupyter)
db/init/          Esquema SQL idempotente
frontend/         Panel Angular (Leaflet + globe.gl)
catalogo/         Países de Natural Earth (1:50m, 242 países) y su manifiesto
scripts/          Descarga del catálogo, limpieza de sintéticos, copia a Supabase y copia de la API para el panel
docs/             Memoria, contrato de la API, ficha del modelo, fuentes y licencias, enunciado e imágenes
specs/NNN-*/      Una carpeta por feature: spec, plan, tareas y evidencias
data/             Feed y histórico descargados (fuera de Git)
compose.yaml      Los nueve servicios
```

---

## Cómo se ha desarrollado

**Origen del repositorio.** El repositorio parte de la plantilla
[juanarrow/binance-kafka](https://github.com/juanarrow/binance-kafka) (remoto `upstream`), un ejemplo con Kafka y
cotizaciones de Binance. De ella se conserva la configuración de Spec Kit (`.specify/` y las skills de `.cursor/skills/`);
su código (productor, consumidor en Node, panel y `docker-compose.yml`) se retiró, y todo lo demás (backend, esquema SQL,
panel Angular, catálogo, memoria y specs) se ha desarrollado en este repositorio.

Con Spec-Driven Development ([GitHub Spec Kit](https://github.com/github/spec-kit)): cada feature tiene su carpeta en
`specs/NNN-nombre/` con `spec.md`, `plan.md` y `tasks.md` antes de escribir código, y su propia rama. En Cursor hay
cuatro subagentes (`analyst`, `architect`, `developer`, `verifier`) definidos en `.cursor/agents/`; la
[memoria, §16](docs/MEMORIA.md#s16) cuenta en qué features se usaron y en cuáles no.

| Feature | Alcance |
| --- | --- |
| 001-esqueleto | Compose con los cinco servicios, healthchecks, esquema SQL, prueba de humo y recuperación ante caídas |
| 002-ingesta-live | Productor USGS, versiones publicadas y reintentos |
| 003-consumidor | Calidad, cuarentena, punto en polígono y estado actual por versión |
| 004-historico-replay | Descarga de 2025 y reproducción aislada |
| 005-api | Consultas, comparación con 2025 y CORS |
| 006-panel | Panel Angular + Leaflet ([guía](specs/006-panel/quickstart.md)) |
| 007-memoria | [Memoria](docs/MEMORIA.md), casos sintéticos y pruebas de aceptación |
| 008-globo | Vista de globo 3D con pulsos (ampliación) |
| 009-i18n | Panel en español e inglés (ampliación) |
| 010-escena | Globo a pantalla completa y panel adaptado al móvil (ampliación) |
| 011-identidad | Identidad «papel y tinta»: temas papel y noche con una gota de tinta como transición, un mismo mundo para plano y globo, estilo suave y bloques de análisis rediseñados (ampliación) |
| 013-multifuente | EMSC como segunda fuente, un topic por fuente, fusión con PySpark y relleno de 2025–2026 (ampliación) |
| 014-replicas-ml | Probabilidad de réplica para sismos de M ≥ 5,0: modelo entrenado aparte, servicio que guarda la estimación antes del resultado y la comprueba (ampliación; [ficha](docs/MODELO-REPLICAS.md)) |

### Datos y licencias

- **Países:** Natural Earth Admin 0, 1:50m, versionado en `catalogo/`. Se regenera con
  `python scripts/descargar_paises.py`, que valida `ADM0_A3`, geometrías y CRS y escribe la huella en
  `catalogo/paises.manifest.json`.
- **Terremotos:** USGS (dominio público) y EMSC (CC BY 4.0). El feed y el histórico se descargan en `data/` y no se suben a Git.
- Detalle en [docs/FUENTES-Y-LICENCIAS.md](docs/FUENTES-Y-LICENCIAS.md).
