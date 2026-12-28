# Research 014

## Por qué este problema

- **Decisión**: dado un terremoto de M ≥ 5,0, estimar la probabilidad de otro de M ≥ 4,5 a ≤ 100 km en 24 h.
- **Razón**: es de lo poco que se puede decir sobre terremotos futuros con base conocida. Tras un terremoto hay más terremotos cerca, su número baja con el tiempo (ley de Omori) y los grandes son mucho menos frecuentes que los pequeños (Gutenberg-Richter). Además, se comprueba solo: a las 24 h se sabe si la hubo.
- **Descartado: decir dónde o cuándo habrá un terremoto.** No existe un método fiable. Un modelo que lo prometiera sería falso.
- **Descartado: estimar la magnitud de un terremoto a partir de sus coordenadas.** Es fácil de montar y no dice nada útil: aprende qué red registra cada zona.
- **«Réplica» es una forma corta de decirlo.** Lo que se mide es «otro terremoto de M ≥ 4,5 cerca y pronto». No se comprueba que esté causado por el primero, y puede ser mayor que él.

## Por qué M ≥ 4,5 y no M ≥ 4,0

- **Problema**: el catálogo mundial de USGS no está completo por debajo de ~4,5. En EE. UU. recoge terremotos pequeños; en el resto del mundo, casi solo los de M ≥ 4,5 ([research 013](../013-multifuente/research.md), «Por qué una segunda fuente»).
- **Consecuencia con 4,0**: en zonas con pocas estaciones faltarían réplicas que sí ocurrieron. El resultado «no hubo» querría decir a veces «nadie la registró», y el modelo aprendería dónde hay sismógrafos.
- **Medido** (`ml/metricas.json`, `completitud`): se ajusta la recta de Gutenberg-Richter con los M ≥ 5,0 y se compara lo registrado con lo que tocaría en cada magnitud. Una proporción cercana a 1 indica catálogo completo; muy por debajo, que faltan. La recta es una aproximación (por eso hay valores por encima de 1), pero la caída por debajo de 4,4 es clara.

| Magnitud | 2001–2010 | 2011–2020 | 2021–2025 |
|---|---|---|---|
| 4,0 | 0,22 | 0,17 | 0,12 |
| 4,2 | 0,43 | 0,49 | 0,49 |
| 4,4 | 0,76 | 0,97 | 1,06 |
| 4,5 | 0,92 | 1,21 | 1,21 |
| 5,0 | 1,03 | 1,09 | 1,08 |

- **Decisión**: 4,5 para el historial y para el resultado. Se pierden ejemplos y se gana que la pregunta signifique lo mismo en todo el mundo.
- **Lo que no arregla**: justo después de un terremoto grande, su propia señal tapa a las réplicas, y faltan incluso algunas de M ≥ 4,5. No se corrige.

## Ventana, radio y duplicados

- **100 km y 24 h**, iguales para todas las magnitudes. Un radio que creciera con la magnitud se ajustaría mejor a la física: la zona de réplicas de un M 8 supera los 100 km. Se descarta porque la pregunta dejaría de ser la misma para todos los sismos y costaría más explicarla. Efecto: en los muy grandes se cuentan de menos.
- **Duplicados a ≤ 30 s y ≤ 100 km**: es la regla medida en la 013. Sin ella, dos informes del mismo terremoto contarían como «terremoto y réplica», y el modelo acertaría sin mérito.
- **Coste de esa regla**: una réplica real en los primeros 30 s se pierde.

## Partición por fecha

- **Decisión**: tasa de fondo 2001–2010, entrenamiento 2011–2020, validación 2021–2022, prueba 2023–2025. Aparte, los datos de producción de 2026.
- **Descartada: partición aleatoria** (`train_test_split`). Los terremotos vienen en grupos. Si uno de una secuencia cae en entrenamiento y otro, de minutos después, en prueba, el modelo se examina con algo que casi ha visto. Eso es **fuga de datos**: la nota sale mejor de lo que será en la realidad. Ejemplo en la [ficha del modelo](../../docs/MODELO-REPLICAS.md#por-qué-se-parte-por-fecha).
- **La tasa de fondo también puede filtrar**: si se calculara con todo el catálogo, una celda con una secuencia grande en 2024 tendría una tasa alta y el modelo «sabría» en 2023 que allí iba a pasar algo. Por eso sale solo de 2001–2010.
- **La prueba no se usa para elegir ni calibrar**: eso se hace con validación.
- **No es del todo ciega**. Antes de escribir la spec se hizo un sondeo rápido para ver si la idea era viable. Entrenaba con 2017–2022, con otras variables, y se evaluó en 2023–2025; ya dio un AUC de ~0,78 en principales. Influyó en plantear el problema (M ≥ 4,5, separar los principales, partir de la logística), no en los coeficientes. El periodo que nadie había mirado es el de producción, agosto–diciembre de 2026.

## Qué modelo se sirve

- **Decisión de partida**: regresión logística con pocas variables, calibrada. Se sustituye solo si otra opción mejora de forma clara el Brier, con intervalo por *bootstrap*.
- **Se compara con**: la tasa base (decir siempre el porcentaje medio), solo la magnitud, un modelo sismológico tipo Reasenberg-Jones/Omori (sin y con la profundidad) y *gradient boosting*.
- **Por qué logística**: cada variable tiene un coeficiente, se ve hacia dónde empuja la probabilidad, y cabe en un fichero que se lee a simple vista.

**Resultado** (Brier, menos es mejor; tablas completas en la [ficha](../../docs/MODELO-REPLICAS.md#modelo-y-comparación)):

| | Validación 2021–2022 | Prueba 2023–2025 | Prueba, solo principales |
|---|---|---|---|
| Tasa base | 0,2476 | 0,2417 | 0,1829 |
| Solo la magnitud | 0,2406 | 0,2381 | 0,2126 |
| Sismológico | 0,1433 | 0,1378 | 0,1557 |
| Sismológico con profundidad | 0,1382 | 0,1292 | 0,1442 |
| Logística | 0,1386 | 0,1297 | 0,1437 |
| *Gradient boosting* | 0,1352 | 0,1266 | 0,1406 |

- *Gradient boosting* gana a la logística en validación: −0,0034 de Brier, IC 95 % [−0,0048; −0,0019]. En la prueba se repite: −0,0031 [−0,0044; −0,0017].
- **Decisión final: se sirve la logística igualmente.** Es una decisión de diseño, no un resultado. La diferencia es consistente pero pequeña, y a cambio cada probabilidad se explica sumando siete aportes y el backend no gana dependencias.
- **Roza la regla de la spec** («se sirve la logística salvo que otro mejore de forma clara, con intervalo por *bootstrap*»): el intervalo excluye el cero, así que la mejora existe; lo que se ha juzgado es que 0,003 no compensa. Se deja escrito para que se pueda discutir.
- La logística **empata** con el modelo sismológico con profundidad (el intervalo de la diferencia incluye el cero). Se podría haber servido cualquiera de los dos.

### Por qué no redes neuronales

- Son siete variables en una tabla, con una fila por terremoto. En tablas pequeñas, los modelos lineales y los árboles suelen bastar; las redes destacan con muchos datos sin tabular (imágenes, audio, texto).
- Harían falta más decisiones (capas, regularización, parada), más dependencias y sería más difícil decir por qué da una probabilidad.
- **No se ha probado.** No se afirma que una red fuera peor: se afirma que no hay motivo para empezar por ella.

### Por qué no Spark MLlib

- El catálogo de entrenamiento cabe en memoria: no hay nada que repartir entre máquinas.
- En directo se evalúa un sismo cada vez. Levantar una sesión de Spark para una fila cuesta una máquina virtual de Java, y la fusión ya ocupa 1–2 GB de RAM (research 013).
- Spark se queda en lo que hace: leer dos topics y fusionar.

### Por qué JSON y no pickle

- **Decisión**: el modelo servido es `modelo.json` (coeficientes, medias, tasa de fondo y métricas), y la inferencia es Python puro.
- **Descartado: pickle o joblib de scikit-learn.** Cargar un pickle puede ejecutar código, depende de la versión de la librería con la que se guardó y obligaría a meter scikit-learn en la imagen del backend.
- El JSON se puede leer y comparar en Git: se ve qué coeficiente cambió.
- **Coste**: hay que escribir a mano la fórmula de la logística. Son pocas líneas, y las pruebas comparan su resultado con el del entrenamiento.
- **Las variables se calculan en un solo sitio** (`variables.py`), que usan entrenamiento y servicio. Con dos versiones, un pequeño desacuerdo (un `<` por un `<=`) estropearía la probabilidad sin dar error.

## Cómo entran los sismos en el servicio

- **Decisión**: el servicio `replicas` consulta PostgreSQL cada poco tiempo y busca sismos de M ≥ 5,0 sin predicción.
- **Descartado: otro consumidor de Kafka** sobre `eventos.live`.
  - Para calcular las variables hacen falta 30 días de historial, y están en PostgreSQL, no en el mensaje.
  - Los dos consumidores van a su ritmo: el mensaje podría llegar al modelo antes de que el otro consumidor hubiera guardado los sismos anteriores.
  - Con la consulta, un reinicio no necesita offsets: lo que falta por predecir es lo que no está en `ml.prediccion`.
  - Una revisión que sube un sismo de 4,9 a 5,1 entra igual: al consultar el estado actual, ya cumple.
- **Coste**: unos segundos o minutos de retraso y una consulta periódica. Para una ventana de 24 h no importa.
- **Descartado: calcular en la API** al pedir la página. La API es de solo lectura, y la predicción dependería de que alguien abriera el panel.
- **Descartado: hacerlo en el consumidor.** Un fallo del modelo pararía la ingesta.

## Guardar la predicción antes del resultado

- **Decisión**: la probabilidad se guarda al emitirla, con su hora y la versión del modelo, y no se reescribe aunque el sismo se revise o el modelo cambie. El resultado se apunta después en columnas aparte.
- **Razón**: si se calculara al final, no habría forma de demostrar que no se miró el resultado. Con `emitida_en` anterior a `vence_en`, se puede comprobar con una consulta.
- **`directo` y `retrospectiva`**: lo emitido hasta 1 h después del sismo es `directo`; lo demás, `retrospectiva`, y se cuenta aparte. La retrospectiva usa solo datos anteriores a cada sismo, pero con sus valores ya revisados: en directo se tiene peor información.
- **Se comprueba a las 30 h**, no a las 24, para dar margen a los informes tardíos, y solo si la ingesta funcionó después de `vence_en`. Si el portátil estuvo apagado, «no hay réplica en la base» no significa que no la hubiera. Por lo mismo, si dentro de las 24 h hay un silencio de más de 3 h en todo el catálogo, no se verifica hasta que se rellene: USGS y EMSC juntos publican decenas de terremotos por hora, y un hueco así indica que faltan datos.
- **Descartado: actualizar la probabilidad con cada revisión.** Sería más exacta, pero ya no se sabría qué se dijo en su momento.

## Qué métrica manda

- **Brier** (media del cuadrado de la diferencia entre la probabilidad y lo que pasó, 0 o 1): se elige con ella porque premia que la probabilidad sea buena, no solo el orden.
- **AUC**: mide si los casos con réplica reciben más probabilidad que los que no. No dice si un 30 % es de verdad un 30 %.
- **Calibración**: de los sismos a los que se dio un 30 %, ¿la hubo en torno al 30 %? Es lo que ve quien lee el panel.
- **La exactitud (% de aciertos) no se usa**: si pasa en pocos casos, decir siempre «no» acierta mucho y no sirve.
- **Solo sismos principales, aparte**: en mitad de una secuencia activa es fácil acertar que habrá otro terremoto. Lo difícil es el primero. Dar solo la cifra de todos quedaría mejor de lo que es.

## Dependencias y sitio

- Las de entrenamiento van aparte y no entran en la imagen del backend. Entrenar es una orden puntual en `ml/`.
- El catálogo se descarga con un script en `ml/data/`, fuera de Git (la regla `data/` de `.gitignore` lo cubre).
- Un servicio más en Compose, con la imagen del backend que ya existe.
