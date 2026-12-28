# Constitución del Observatorio de Actividad Sísmica

## Core Principles

### I. Entorno reproducible en Docker Compose
Productor, Kafka, consumidor, PostgreSQL y API MUST ser servicios separados de
`compose.yaml` que arrancan juntos con `docker compose up --build -d` desde un
clon limpio. Desde la 3.0.0 hay un productor por fuente de datos y un servicio
de fusión (Spark), y desde la 4.0.0 un servicio que estima réplicas (principio IX);
los cinco servicios del enunciado MUST seguir existiendo. Los servicios Python MUST
construirse desde una imagen reproducible con dependencias fijadas; MAY
compartir imagen con comandos de inicio distintos. Cada servicio MUST declarar
healthcheck, y quien dependa de Kafka o PostgreSQL MUST reintentar la conexión
con espera progresiva: el orden de arranque no garantiza disponibilidad. Los
datos MUST vivir en volúmenes persistentes y Kafka MUST tener retención
limitada. Dentro de Compose las direcciones MUST usar nombres de servicio,
nunca `localhost`.

### II. Contrato de mensaje explícito y versionado
Hay dos contratos. El de fuente (v1) viaja en un topic por fuente
(`eventos.usgs`, `eventos.emsc`) y en `eventos.replay`: clave = `id` del evento
en esa fuente, con `schema_version`, `source`, `ingested_at`, `mode` y el evento
original sin alterar. El de evento fusionado (v2) viaja en `eventos.live`: clave =
id canónico, con el evento en forma normalizada y la lista de fuentes que lo
componen, cada una con su original sin alterar. Los contratos MUST estar
documentados en `specs/` y compartidos por quien los escribe y quien los lee; un
cambio incompatible MUST subir `schema_version`. La API MUST documentar su contrato
en `docs/CONTRATO-API.md` y el panel MUST consumir solo campos definidos ahí,
nunca la respuesta cruda de USGS.

### III. Al menos una vez con escritura idempotente (NO NEGOCIABLE)
Cada productor MUST marcar una versión `(fuente, id, updated)` como publicada
solo después del acuse de Kafka. La fusión MUST ser determinista: la misma
entrada produce el mismo mensaje fusionado, y MUST escribir en Kafka antes de
confirmar su propio estado, de modo que un fallo provoque una reentrega idéntica
y nunca una pérdida. El estado de la fusión es de la fusión (esquema propio); las
tablas analíticas MUST escribirlas solo el consumidor. El consumidor MUST escribir cada mensaje en una
única transacción de PostgreSQL y MUST confirmar el offset después del commit.
Restricciones únicas y upsert MUST impedir que un reenvío aumente recuentos.
El estado actual de un evento MUST cambiar solo si la versión recibida tiene un
`updated` más reciente; toda versión recibida MUST quedar en el historial sin
sobrescribir una posterior. El orden por partición MUST NOT sustituir a la
comparación de versiones. Las agregaciones MUST calcularse desde el estado
actual, nunca sumando mensajes.

### IV. Trazabilidad y calidad explícita
El GeoJSON original y los metadatos de cada extracción (consulta, fecha,
número de registros, estado HTTP) MUST conservarse antes de transformar, con
una retención definida que evite copias idénticas indefinidas. Cada regla de
validación y transformación MUST estar escrita, probada y contabilizada
(registros afectados). Un registro que no se puede tratar MUST ir a cuarentena
con motivo y referencia al original; MUST NOT descartarse en silencio ni
inventarse valores. Los nulos MUST NOT rellenarse con cero; magnitudes y
profundidades negativas MUST estudiarse antes de rechazarse. Las fechas MUST
almacenarse en UTC, separando tiempo de ocurrencia, actualización USGS e
ingesta. Solo se publican como terremotos los eventos que su fuente marca como tales
(USGS: `properties.type == "earthquake"`; EMSC: `properties.evtype == "ke"`);
el resto MUST conservar su motivo de exclusión. Dos informes de fuentes distintas
sobre el mismo terremoto MUST fusionarse con una regla escrita, probada y medida;
dos informes de la misma fuente MUST NOT fusionarse.

### V. Integración geográfica por geometría
El país de un terremoto MUST obtenerse por punto dentro de polígono contra el
catálogo Natural Earth en EPSG:4326; MUST NOT deducirse del texto de `place`.
`ADM0_A3` MUST verificarse como único antes de usarse como clave y MUST NOT
asumirse como código ISO. La regla para puntos en frontera o con varias
coincidencias MUST estar documentada y ser determinista. Un punto sin
coincidencia MUST quedar como «Sin país asignado» y permanecer en el análisis;
MUST NOT tratarse como error ni asignarse al país más cercano.

### VI. Aislamiento de replay y datos sintéticos
La reproducción histórica MUST viajar por Kafka en un topic propio, MUST
escribir en un esquema o tablas separados de los datos live, MUST conservar el
tiempo original y añadir el de reproducción, y MUST etiquetarse «REPRODUCCIÓN»
en API y panel. El replay MUST reutilizar el mismo procesamiento del
consumidor. Datos ficticios, casos dañados a propósito y réplicas para pruebas
de escala MUST estar marcados como sintéticos y MUST NOT entrar en el análisis
real ni en las conclusiones.

### VII. Superficie mínima expuesta y sin secretos
Solo la API de consulta MAY publicarse, y solo a través de ngrok o en
`127.0.0.1`. Kafka, PostgreSQL, rutas de administración y los endpoints de
salud internos de productor y consumidor MUST NOT exponerse por el túnel. La
salud y el estado de la API MAY ser públicos si devuelven solo información
agregada, porque el panel muestra el estado del sistema. CORS MUST autorizar solo el origen exacto de
Netlify y el de desarrollo. El repositorio, la imagen y el bundle de Angular
MUST NOT contener secretos: el authtoken de ngrok y las contraseñas viven en
`.env` (ignorado por Git) y `.env.example` MUST ir sin credenciales. La API
MUST escuchar en `0.0.0.0:8000` en HTTP dentro de Docker; el HTTPS lo aporta
ngrok.

### VIII. Simplicidad y evidencia
La pila MUST limitarse a lo que exige `docs/ENUNCIADO.md` más las ampliaciones
justificadas en un `research.md`. Spark (PySpark, Structured Streaming) está
admitido para fusionar fuentes (feature 013) y el aprendizaje automático, solo
para la feature 014 y con las condiciones del principio IX; Flink, Kubernetes y
cualquier otro uso de aprendizaje automático siguen fuera. Una dependencia, servicio o abstracción
adicional MUST justificarse en el `research.md` de la feature. Cada feature
MUST cerrar con evidencia verificable (tests, consultas, capturas o logs)
ligada a las pruebas de aceptación del apartado 11 del enunciado. Toda
afirmación analítica MUST citar cifras, filtros y periodo, comparar muestras
equivalentes y MUST NOT presentarse como predicción ni evaluación de riesgo. La
única salida del proyecto que estima algo futuro es la del principio IX, y no es
una afirmación analítica: no se deduce de las estadísticas descriptivas ni las
modifica.

### IX. Aprendizaje automático acotado, evaluado y separado
El único uso admitido es la feature 014: estimar la probabilidad de que un
terremoto de M ≥ 5,0 vaya seguido de otro de M ≥ 4,5 a ≤ 100 km en 24 h. El
enunciado (apartado 2) no exige aprendizaje automático, así que es una
ampliación: quitarla MUST NOT afectar a ningún requisito del enunciado.
Condiciones, todas obligatorias:

- **Experimental y etiquetado.** API y panel MUST acompañar cada probabilidad de
  un aviso que diga que es una estimación estadística experimental.
- **Nunca alerta ni evaluación de riesgo.** MUST NOT generar avisos, niveles de
  peligro ni recomendaciones, ni afirmar que un terremoto va a ocurrir o no.
- **Evaluado por fecha.** Entrenamiento, validación y prueba MUST separarse por
  fecha, en ese orden y nunca al azar. Ninguna variable MUST usar datos
  posteriores al sismo evaluado. El periodo de prueba MUST NOT usarse para elegir
  ni calibrar el modelo.
- **Comparado con una referencia.** Las métricas MUST publicarse junto a las de
  referencias más simples, con los mismos datos, y también solo para sismos
  principales. Si una referencia gana al modelo servido, MUST decirse.
- **Predicción antes que resultado.** En directo, la probabilidad MUST guardarse
  antes de conocer el resultado, con su hora y la versión del modelo, y MUST NOT
  reescribirse. Lo calculado después MUST marcarse `retrospectiva` y contarse
  aparte en el balance.
- **Separado de lo descriptivo.** Las predicciones MUST vivir en su propio
  esquema (`ml`), que solo escribe su servicio, y en rutas de la API y un bloque del panel
  propios. MUST NOT entrar en los recuentos, las distribuciones, la comparación
  histórica ni las conclusiones que pide el apartado 8 del enunciado, y ese
  análisis MUST seguir sin presentarse como predicción.

## Restricciones de plataforma

- Backend en Python 3.12 con `aiokafka`, `asyncpg`/`psycopg`, `shapely` y
  `fastapi`/`uvicorn`; versiones fijadas en `requirements.txt`. La fusión usa
  PySpark 4 con su conector de Kafka, también con versiones fijadas.
- Kafka 4.1 en modo KRaft, un único nodo, sin ZooKeeper. El listener interno
  es `kafka:19092`; el del host, `localhost:9092`, solo para inspección.
- PostgreSQL con esquema inicial versionado en `db/init/`. Índices y
  restricciones MUST justificarse en el `data-model.md` de la feature.
- Frontend Angular + Leaflet compilado como SPA y publicado en Netlify. La URL
  de la API se lee de `public/config.json`. El panel consulta la API cada 60 s
  y cada productor consulta su fuente cada 60 s, de forma independiente.
- Datos descargados (histórico, originales) fuera de Git, en `data/`, con un
  script que los regenera. Los puertos publicados al host se documentan en un
  único sitio.
- Los logs de productor y consumidor MUST identificar servicio, `event_id`,
  versión y resultado (publicado, omitido, actualizado, cuarentena, error).

## Flujo de trabajo

- `docs/ENUNCIADO.md` es la fuente de requisitos. Toda spec MUST trazar sus
  requisitos a un apartado del enunciado.
- Desarrollo dirigido por especificación con Spec Kit: `spec.md` →
  `plan.md` → `tasks.md` → implementación → verificación, en una rama
  `NNN-nombre` por feature. Un cambio de comportamiento MUST actualizar spec o
  plan antes que el código.
- Roles: `analyst` redacta y aclara la spec; `architect` produce plan, modelo
  de datos y contratos; `developer` implementa por tareas con tests; `verifier`
  ejecuta `/speckit-analyze`, tests y pruebas de aceptación, y guarda evidencias
  en `specs/NNN-nombre/evidencias/` sin tocar código de producción.
- La lógica de validación, versionado e integración geográfica MUST tener tests
  unitarios con pytest. Antes de fusionar una feature, la pila MUST arrancar con
  Docker Compose y sus pruebas MUST pasar.
- Las decisiones técnicas relevantes MUST registrarse en el `research.md` de la
  feature con alternativas descartadas, para poder defenderlas individualmente.
- Documentación, mensajes de commit y comentarios en español. Excepción:
  `README.md`, la portada del repositorio, va en inglés; la guía completa en
  español es `README.es.md` y las dos MUST enlazarse.

## Governance

Esta constitución prevalece sobre atajos locales y convenciones no escritas;
solo `docs/ENUNCIADO.md` está por encima en cuanto a requisitos. Una enmienda
MUST documentarse en este fichero, MUST incrementar la versión según semver e
incluir la fecha. MAJOR elimina o redefine un principio; MINOR añade un
principio o sección o amplía materialmente una regla; PATCH aclara redacción
sin cambiar la regla. El cumplimiento se comprueba en el «Constitution Check»
de cada `plan.md` y en la verificación final de cada feature: arranque con un
comando, contrato versionado, idempotencia probada, cuarentena con motivo,
aislamiento de replay, ausencia de secretos y ausencia de complejidad no
justificada.

**Version**: 4.0.0 | **Ratified**: 2026-10-26 | **Last Amended**: 2026-12-28

### Historial de enmiendas

- **4.0.0 (2026-12-28, feature 014)**. MAJOR: redefine VIII, que excluía el aprendizaje
  automático, y añade IX, que lo admite solo para la feature 014 y con condiciones. Amplía I (el
  servicio `replicas`) y permite la portada en inglés. Motivo: el autor quiere añadir al proyecto un modelo que
  aproveche los datos que ya recoge y que pueda comprobarse con terremotos nuevos. El enunciado no exige
  aprendizaje automático, pero tampoco lo prohíbe; lo que prohíbe (apartado 8) es presentar las
  estadísticas descriptivas como predicción o evaluación de riesgo, y eso no cambia: por
  eso el modelo va separado, etiquetado y evaluado aparte.
- **3.0.0 (2026-11-14, feature 013)**. MAJOR: redefine II (dos contratos: de fuente v1 y
  fusionado v2; la clave de `eventos.live` pasa a ser el id canónico) y VIII (Spark admitido
  para la fusión). Amplía I (un productor por fuente y servicio de fusión), III (fusión
  determinista que escribe en Kafka antes de confirmar su estado; el estado de la fusión es
  propio) y IV (tipo de evento por fuente; regla de fusión escrita y medida). Motivo: USGS solo
  cubre la sismicidad pequeña de EE. UU.; en Europa daba 0 eventos en 24 h frente a 98 de EMSC.
- **2.0.1 (2026-11-02)**. PATCH de redacción.
