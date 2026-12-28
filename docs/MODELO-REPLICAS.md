# Ficha del modelo de réplicas

Qué hace el modelo de la feature 014, con qué datos se entrenó, cómo de bien funciona y dónde falla. Las decisiones con
sus alternativas están en [research.md](../specs/014-replicas-ml/research.md). Las cifras salen de
[ml/metricas.json](../ml/metricas.json).

> **Es una estimación estadística experimental, hecha en un proyecto de curso.** No es una alerta, no evalúa el riesgo y no
> predice terremotos. Para decisiones de seguridad, sigue siempre a los organismos oficiales.

## Qué responde

Acaba de haber un terremoto de M ≥ 5,0. ¿Qué probabilidad hay de que en las 24 h siguientes haya al menos otro de M ≥ 4,5
a 100 km o menos?

| Sirve para | No sirve para |
| --- | --- |
| Ver cómo cambia la actividad esperable cerca de un terremoto que ya ha ocurrido | Saber dónde o cuándo será el próximo terremoto |
| Enseñar un modelo evaluado por fecha y comprobado con datos nuevos | Avisar a la población o decidir si un edificio es seguro |
| Comparar lo estimado con lo que pasó después | Decir si la réplica será grande, o si hará daño |

Se dice «réplica» para abreviar: se cuenta cualquier otro terremoto que cumpla la distancia, el plazo y la magnitud, aunque
no lo haya causado el primero o sea mayor que él.

## Datos

- **Catálogo**: USGS, terremotos de M ≥ 4,5 de todo el mundo, 2001–2025 (dominio público).
- **Por qué 4,5**: por debajo, USGS no registra igual en todo el mundo. Con 4,0, «no hubo réplica» significaría a veces «nadie
  la registró», y el modelo aprendería dónde hay sismógrafos.
- **Duplicados**: dos informes a ≤ 30 s y ≤ 100 km cuentan como el mismo terremoto.
- **En directo**: el PostgreSQL del observatorio, con USGS y EMSC ya fusionados.

| Tramo | Sismos de M ≥ 5,0 | Con réplica | De ellos, principales | Principales con réplica |
| --- | --- | --- | --- | --- |
| Entrenamiento, 2011–2020 | 17.423 | 39,3 % | 10.985 | 23,9 % |
| Validación, 2021–2022 | 3.939 | 43,6 % | 2.317 | 26,2 % |
| Prueba, 2023–2025 | 5.386 | 40,8 % | 3.342 | 24,1 % |

El catálogo entero tiene 176.588 terremotos; en la tabla están los de M ≥ 5,0, que son los que se evalúan.

## Por qué se parte por fecha

Los terremotos vienen en grupos. Un ejemplo inventado: un M 6,1 a las 10:00, un M 5,2 en el mismo sitio a las 10:40 y un
M 5,0 a las 11:10.

- **Reparto al azar**: el de las 11:10 puede caer en entrenamiento y el de las 10:40 en la prueba. Son casi la misma fila
  (mismo lugar, mismo historial) y comparten casi todo el plazo de 24 h, así que casi siempre tienen el mismo resultado. El
  modelo ya ha visto en entrenamiento cómo acabó esa secuencia. En la prueba acierta, pero porque tenía la respuesta delante.
- **Reparto por fecha**: todo lo de la prueba es posterior a todo lo del entrenamiento, como en la realidad.

A eso se le llama **fuga de datos** (*data leakage*): la nota del examen sale mejor de lo que será el modelo en uso. Por
eso hay cuatro tramos seguidos:

| Tramo | Para qué |
| --- | --- |
| 2001–2010 | Solo para saber cómo de activa es cada zona normalmente (tasa de fondo) |
| 2011–2020 | Entrenar |
| 2021–2022 | Elegir el modelo y calibrarlo |
| 2023–2025 | Prueba final: no se usa para elegir ni calibrar |

En cada cambio de tramo se quitan los sismos de las últimas 24 h, porque su resultado cae ya en el tramo siguiente. Además,
ninguna variable usa nada posterior a cada sismo. El mismo código las calcula al entrenar y en directo, y descarta
lo posterior aunque se lo pasen.

**La prueba no es del todo ciega.** Un sondeo rápido, anterior a este modelo, ya había evaluado en 2023–2025 si la idea era viable, y
ayudó a plantear el problema. No se usó para ajustar los coeficientes, pero esos años no estaban sin mirar. Los que sí lo estaban
son los datos de producción de 2026, más abajo.

## Variables

| Variable | Qué es |
| --- | --- |
| `magnitud` | Magnitud del terremoto evaluado |
| `profundidad` | En km. Si no se conoce, se usan 10 km, el valor fijo que pone USGS en esos casos |
| `n_1d`, `n_7d`, `n_30d` | Cuántos terremotos de M ≥ 4,5 hubo a ≤ 100 km en el último día, 7 días y 30 días |
| `mag_max_7d` | La mayor magnitud de esos 7 días (0 si no hubo ninguno) |
| `tasa_fondo` | Días al año con algún M ≥ 4,5 cerca, en 2001–2010. Se cuentan días y no terremotos para que una sola secuencia enorme no convierta una zona en muy activa |

## Modelo y comparación

Se sirve una **regresión logística**: suma cada variable por su peso y convierte el total en una probabilidad. Todos los
modelos se ajustaron con los mismos datos y se calibraron con 2021–2022. Resultado en la prueba final, 2023–2025, con **todos**
los sismos:

| Modelo | Brier | Log-loss | AUC | Diferencia de Brier con la logística (IC 95 %) |
| --- | --- | --- | --- | --- |
| Tasa base (decir siempre el porcentaje medio) | 0,242 | 0,676 | 0,500 | 0,1120 [0,0825; 0,1441] |
| Solo la magnitud | 0,238 | 0,669 | 0,563 | 0,1084 [0,0836; 0,1358] |
| Sismológico (Reasenberg-Jones/Omori) | 0,138 | 0,428 | 0,854 | 0,0081 [0,0054; 0,0111] |
| Sismológico con profundidad | 0,129 | 0,402 | 0,880 | −0,0005 [−0,0022; 0,0013] |
| **Regresión logística (la que se sirve)** | 0,130 | 0,404 | 0,879 | — |
| *Gradient boosting* | 0,127 | 0,395 | 0,884 | −0,0031 [−0,0044; −0,0017] |

El intervalo sale de repetir el cálculo con secuencias enteras de terremotos elegidas al azar (*bootstrap*), porque los sismos de
una misma secuencia no son independientes. Una diferencia negativa quiere decir que ese modelo es mejor que la logística; si el
intervalo incluye el 0, no se distinguen.

- La logística mejora mucho a la tasa base y a mirar solo la magnitud.
- **Empata con el modelo sismológico cuando este también usa la profundidad.** No aporta más acierto que la fórmula de los sismólogos
  con esa variable añadida.
- ***Gradient boosting* gana**, en validación y en prueba, y el intervalo excluye el 0. La ventaja es pequeña (0,003 de Brier).

**Por qué se sirve la logística aunque no sea la mejor.** Es una decisión de diseño, no un resultado: se acepta perder esa
diferencia a cambio de que cada probabilidad se pueda explicar sumando siete aportes y de que el modelo sea un JSON sin
dependencias. Si lo único importante fuera el Brier, habría que servir *gradient boosting*.

Lo que más pesa es cuántos terremotos hubo en el último día. Después, con pesos parecidos, la magnitud (a más, más probable) y la
profundidad (a más, menos probable).

Cómo leer las métricas:

- **Brier**: error medio al cuadrado entre la probabilidad y lo que pasó (0 o 1). Más bajo es mejor.
- **Log-loss**: parecido, pero castiga mucho más estar muy seguro y fallar. Más bajo es mejor.
- **AUC**: si se coge un sismo con réplica y otro sin ella, cuántas veces recibe más probabilidad el primero. 0,5 es azar; 1, perfecto.

## Todos los sismos y solo los principales

Un sismo es **principal** si en los 30 días anteriores no hubo otro igual o mayor a ≤ 100 km. Se miran aparte porque en mitad
de una secuencia es fácil acertar que habrá otro terremoto. Lo difícil es el primero, y es también lo que más interesa.

| Modelo | Brier | Log-loss | AUC | Diferencia de Brier con la logística (IC 95 %) |
| --- | --- | --- | --- | --- |
| Tasa base (decir siempre el porcentaje medio) | 0,183 | 0,552 | 0,500 | 0,0392 [0,0328; 0,0455] |
| Solo la magnitud | 0,213 | 0,617 | 0,654 | 0,0689 [0,0629; 0,0750] |
| Sismológico (Reasenberg-Jones/Omori) | 0,156 | 0,484 | 0,712 | 0,0120 [0,0092; 0,0148] |
| Sismológico con profundidad | 0,144 | 0,449 | 0,775 | 0,0005 [−0,0013; 0,0024] |
| **Regresión logística (la que se sirve)** | 0,144 | 0,448 | 0,774 | — |
| *Gradient boosting* | 0,141 | 0,440 | 0,782 | −0,0031 [−0,0047; −0,0016] |

La mejora sobre la tasa base baja del 46 % con todos al 21 % con los principales, y el AUC, de 0,879 a 0,774. **Esta es la
cifra que hay que dar al hablar del primer terremoto de una secuencia.** «Solo la magnitud» sale peor que la tasa base porque se calibró
con todos los sismos, y los principales tienen réplica menos veces.

## Calibración

Calibrado quiere decir que, de los sismos a los que se dio un 30 %, tuvieron réplica unos 30 de cada 100.

Logística, prueba 2023–2025, todos los sismos:

| Probabilidad dada | Sismos | Media dada | Con réplica de verdad |
| --- | --- | --- | --- |
| 0–5 % | 243 | 3,9 % | 3,7 % |
| 5–10 % | 475 | 7,2 % | 5,5 % |
| 10–15 % | 665 | 13,0 % | 11,6 % |
| 15–20 % | 708 | 17,3 % | 17,8 % |
| 20–30 % | 765 | 24,3 % | 22,6 % |
| 30–40 % | 417 | 34,9 % | 37,2 % |
| 40–50 % | 291 | 45,0 % | 40,6 % |
| 50–60 % | 247 | 54,8 % | 47,8 % |
| 60–80 % | 426 | 70,2 % | 68,8 % |
| 80–100 % | 1.149 | 95,0 % | 95,7 % |

Se ajusta bien en casi todos los tramos. El peor es el de 50–60 %, donde promete de más. Por años y magnitudes:

| Grupo | Sismos | Media dada | Con réplica de verdad | Brier | AUC |
| --- | --- | --- | --- | --- | --- |
| 2023 | 1.775 | 42,3 % | 41,5 % | 0,126 | 0,887 |
| 2024 | 1.499 | 32,4 % | 32,0 % | 0,138 | 0,836 |
| 2025 | 2.112 | 47,6 % | 46,4 % | 0,127 | 0,894 |
| M 5,0–5,9 | 4.997 | 40,1 % | 39,5 % | 0,128 | 0,879 |
| M 6,0–6,9 | 344 | 57,8 % | 52,0 % | 0,166 | 0,838 |
| M ≥ 7,0 | 45 | 81,2 % | 93,3 % | 0,054 | 0,976 |

- Con M 6,0–6,9 da probabilidades algo altas, y con M ≥ 7,0, bajas. De estos últimos solo hay 45: la cifra es orientativa.

## Prueba con los datos de producción

Es la prueba más parecida al uso real: los terremotos que recogió el propio observatorio (USGS y EMSC fusionados), del 31 de julio al
27 de diciembre de 2026. Son datos posteriores a todo lo anterior, pero **retrospectivos**: el cálculo se hizo en diciembre, con
magnitudes ya revisadas.

| | Sismos | Con réplica | Media dada | Brier | Brier de la tasa base | AUC (IC 95 %) |
| --- | --- | --- | --- | --- | --- | --- |
| Todos | 877 | 41,0 % | 40,3 % | 0,137 | 0,242 | 0,860 [0,774; 0,911] |
| Solo principales | 526 | 24,5 % | 22,9 % | 0,154 | 0,185 | 0,741 [0,691; 0,792] |

- La media dada se parece a lo que pasó. En los principales el acierto es algo menor que en 2023–2025, con un intervalo ancho por
  tener menos casos.
- **¿Cambia algo mezclar fuentes?** Se calcularon los mismos 852 terremotos con la base del observatorio y con el catálogo de USGS. La
  probabilidad cambia de media 0,5 puntos, y en el 95 % de los casos, menos de 2,8. El resultado (hubo o no réplica) coincide en el 99,2 %.

## Limitaciones

- **Solo da una probabilidad.** Un 10 % que acaba en réplica no es un fallo, y un 70 % que no, tampoco. Se juzga el conjunto.
- **Los primeros minutos.** Tras un terremoto grande, su propia señal tapa a las réplicas y el catálogo queda incompleto. Una
  réplica en los primeros 30 s se toma por duplicado.
- **Radio fijo.** La zona de réplicas de un terremoto muy grande supera los 100 km, y ahí se cuentan de menos.
- **La predicción sale con los datos del momento.** La magnitud y la profundidad se corrigen después, y la probabilidad
  guardada no cambia. El entrenamiento usa valores ya corregidos, así que en directo puede ir algo peor.
- **`directo` admite hasta 1 h de retraso.** Los organismos tardan en publicar. En ese rato puede haber habido ya una réplica;
  las variables no la miran, pero la hora de emisión queda guardada para poder comprobarlo.
- **Otra mezcla de fuentes.** Se entrenó con USGS y en directo hay USGS y EMSC. La diferencia medida es pequeña (apartado anterior).
- **Aún no hay balance en directo que valga.** El servicio es nuevo. Con unas pocas decenas de casos, puede salir bien o mal por azar.
- **No se ha comparado con los pronósticos oficiales**, como los que publica USGS tras algunos terremotos.

## Cómo se comprueba solo

1. Entra un terremoto de M ≥ 5,0. El servicio `replicas` guarda en `ml.prediccion` la probabilidad, las variables, la versión
   del modelo y la hora.
2. Esa fila no se vuelve a calcular, aunque el sismo se revise o cambie el modelo.
3. A las 30 h (24 h de plazo y 6 de margen para informes tardíos) busca si hubo réplica y lo apunta. Si la recogida de datos no
   funcionó después del plazo, o si en esas 24 h hay más de 3 h sin ningún terremoto en la base (señal de que faltan datos),
   espera: que no esté en la base no prueba que no la hubiera.
4. `GET /replicas/resumen` compara lo esperado con lo observado. Lo emitido como mucho 1 h después del sismo es `directo`; el
   resto es `retrospectiva` y se cuenta aparte.

Para comprobar que las directas se guardaron antes del resultado:

```sql
SELECT event_id, ocurrencia, emitida_en, vence_en, probabilidad, hubo_replica
FROM ml.prediccion WHERE origen = 'directo' ORDER BY ocurrencia DESC;   -- emitida_en siempre antes de vence_en
```

## Cómo se reentrena

El entrenamiento va en su propia imagen y no se despliega. En Bash, desde la raíz del repositorio:

```bash
docker build -t observatorio-ml:local ml
correr() { docker run --rm -u "$(id -u):$(id -g)" -v "$PWD":/repo "$@"; }

correr observatorio-ml:local python ml/descargar_catalogo.py    # catálogo 2001–2025, en ml/data/ (fuera de Git)
correr observatorio-ml:local python ml/entrenar.py              # ajusta y compara en validación; escribe modelo.json
correr observatorio-ml:local python ml/entrenar.py --prueba     # además, la prueba final 2023–2025
```

`entrenar.py` escribe `ml/metricas.json` y `backend/observatorio/replicas/modelo.json`. La prueba final va detrás de una opción para
no mirarla mientras se decide el modelo. También comprueba que añadir terremotos futuros no cambia las variables, y que Python puro
da lo mismo que scikit-learn. Para la prueba con producción (`--produccion`) hacen falta además el catálogo USGS de 2026 en
`ml/data/2026/` y acceso a PostgreSQL. Después hay que reconstruir la imagen del backend, que lleva el modelo dentro.

Se cambia la versión en `modelo.json` y el servicio la guarda con cada predicción nueva; las antiguas conservan la suya. Si se
reentrena con años de la prueba, hace falta un periodo posterior para volver a evaluarlo.
