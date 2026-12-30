// Diccionario en español: es la referencia. Las claves de `EN` salen de aquí (si falta una, no compila).
// Los marcadores `{nombre}` se sustituyen con `crearTraductor`.
export const ES = {
  // Cabecera y selector de idioma
  'cabecera.titulo': 'Observatorio de actividad sísmica',
  'cabecera.saltar': 'Saltar al contenido',
  'cabecera.replay': 'REPRODUCCIÓN: no son datos en directo · tiempos en UTC',
  'cabecera.directo': 'Eventos reales de USGS y EMSC, tiempos en UTC',
  'selector.idioma': 'Idioma',

  // Pantalla de error de configuración
  'config.titulo': 'Configuración no válida',
  'config.ayuda_a': 'Edita',
  'config.ayuda_b': '(una sola clave,',
  'config.ayuda_c': ') y vuelve a compilar. Usa',
  'config.ayuda_d': 'como modelo: HTTPS de ngrok, o',
  'config.ayuda_e': 'solo en desarrollo.',
  'config.falta_url': 'Falta «apiBaseUrl» en config.json.',
  'config.url_invalida': '«apiBaseUrl» no es una URL válida.',
  'config.url_https': '«apiBaseUrl» debe usar HTTPS (http solo en localhost o 127.0.0.1).',
  'config.url_origen': '«apiBaseUrl» debe ser solo el origen de la API, sin ruta ni credenciales.',
  'config.url_marcador': '«apiBaseUrl» aún tiene el marcador SUBDOMINIO: pega la URL de ngrok.',
  'config.no_se_pudo_leer': 'No se pudo leer config.json.',
  'config.json_invalido': 'config.json no se pudo leer o no es un JSON válido.',

  // Valores de dominio que se muestran como etiqueta fija
  'dominio.sin_pais': 'Sin país asignado',
  'dominio.sin_pais_mar': 'Sin país asignado (mar o fuera de fronteras)',
  'dominio.sintetico': 'SINTÉTICO',
  'dominio.replay': 'REPRODUCCIÓN',

  // Formato y fechas
  'formato.nd': 'ND',
  'etiqueta.antiguos': 'datos del {hora}, desactualizados',
  'etiqueta.antiguos_nd': 'datos de {nd}, desactualizados',

  // Errores de la API (motivos legibles)
  'errores.red': 'La API no responde (red, túnel de ngrok caído o bloqueo CORS).',
  'errores.parametro': 'La API rechazó el parámetro «{parametro}».',
  'errores.parametro_generico': 'La API rechazó la consulta por un parámetro no válido.',
  'errores.servicio': 'Servicio no disponible: la base de datos no responde.',
  'errores.interno': 'Error interno de la API.',
  'errores.respuesta_invalida':
    'La API devolvió una respuesta que no es JSON (¿página de aviso de ngrok?).',
  'errores.no_guardado':
    'sin conexión con el equipo solo hay datos guardados con los filtros por defecto. Restablece los filtros para verlos.',
  'errores.http': 'La API respondió con el estado HTTP {status}.',
  'errores.metodo': 'El panel solo realiza peticiones GET.',
  'errores.configuracion': 'La configuración de la API no es válida.',
  'errores.desconocido': 'Error inesperado en el panel.',

  // Avisos del estado del sistema
  'avisos.api_sin_respuesta': 'La API no responde: se muestran los últimos datos recibidos.',
  'avisos.base_fallida': 'La base de datos no responde: las cifras no están disponibles.',
  'avisos.datos_desactualizados':
    'Los datos están desactualizados: la última ingesta de las fuentes es antigua.',

  // Estado del sistema
  'estado.aria': 'Estado del sistema',
  'estado.ultimo_acceso': 'Último acceso correcto a la API',
  'estado.ultima_ingesta': 'Última ingesta correcta (USGS y EMSC)',
  'estado.periodo': 'Periodo consultado',
  'estado.eventos_reales': 'Eventos reales',
  'estado.eventos_replay': 'Eventos en reproducción',
  'estado.comprobando': 'comprobando…',
  'estado.sin_conexion': 'sin conexión',

  // Origen de los datos
  'vista.aria': 'Origen de los datos',
  'vista.leyenda': 'Datos',
  'vista.directo': 'En directo',
  'vista.guardados': 'Datos guardados',
  'vista.replay': 'REPRODUCCIÓN',
  'vista.sinteticos': 'Incluir casos de prueba sintéticos',
  'vista.sinteticos_ayuda':
    'Apagado por defecto: así solo se ven eventos reales. La comparación histórica nunca los usa.',
  'vista.franja_replay':
    'Estos no son datos en directo: son eventos ya recibidos que se vuelven a publicar. «Ocurrencia» es el tiempo original; «Reproducido» es cuándo se reprodujeron. La comparación histórica solo existe en directo.',
  'vista.franja_sinteticos_a': 'Casos de prueba sintéticos incluidos:',
  'vista.franja_sinteticos_b': 'no son terremotos reales; llevan la marca «SINTÉTICO».',

  // Filtros
  'filtros.titulo': 'Filtros',
  'filtros.intro':
    'Mapa, tabla, recuentos y distribuciones usan todos los filtros. La comparación histórica solo usa magnitud y país o subregión.',
  'filtros.desde': 'Desde (UTC)',
  'filtros.desde_ayuda': 'Fecha y hora en UTC, no en hora local.',
  'filtros.hasta': 'Hasta (UTC)',
  'filtros.hasta_ayuda': 'Debe ser posterior a «Desde».',
  'filtros.magnitud_min': 'Magnitud mínima',
  'filtros.magnitud_min_ayuda': 'Entre −10 y 10, p. ej. 4,5.',
  'filtros.magnitud_max': 'Magnitud máxima',
  'filtros.magnitud_max_ayuda': 'No menor que la mínima.',
  'filtros.pais': 'País',
  'filtros.todos_paises': 'Todos los países',
  'filtros.cargando_paises': 'Cargando países…',
  'filtros.pais_ayuda': 'País según el polígono de sus coordenadas.',
  'filtros.subregion': 'Subregión',
  'filtros.todas_subregiones': 'Todas las subregiones',
  'filtros.subregion_ayuda': 'Se combina con el país (Y).',
  'filtros.error': 'Error: {mensaje}',
  'filtros.opciones_error': 'No se pudieron cargar las opciones de país o subregión ({motivo}).',
  'filtros.hora_acotada': 'El recuento por hora admite como máximo 31 días: se muestra {ventana}.',
  'filtros.aplicar': 'Aplicar',
  'filtros.restablecer': 'Restablecer',
  'filtros.estado_errores':
    'Corrige los errores para aplicar los filtros; mientras tanto se mantienen los anteriores.',
  'filtros.estado_pendiente':
    'Cambios pendientes: se aplican solos tras una breve pausa o con «Aplicar».',
  'filtros.estado_aplicados': 'Filtros aplicados.',
  'filtros.err_fecha': 'Fecha no válida (UTC, formato AAAA-MM-DDThh:mm).',
  'filtros.err_fecha_orden': 'La fecha final debe ser posterior a la inicial.',
  'filtros.err_magnitud': 'Introduce un número entre −10 y 10.',
  'filtros.err_magnitud_orden': 'La magnitud máxima no puede ser menor que la mínima.',
  'filtros.err_pais': 'Código de país no válido (tres letras mayúsculas).',
  'filtros.err_subregion': 'Máximo 80 caracteres.',
  'filtros.origen_sinteticos': 'Se incluyen casos de prueba sintéticos, marcados como «SINTÉTICO».',
  'filtros.origen_replay':
    'Datos de REPRODUCCIÓN: eventos ya recibidos que se vuelven a publicar; no son datos en directo.',
  'filtros.origen_reales': 'Solo se muestran eventos reales.',
  'filtros.cerrar': 'Cerrar filtros',
  'filtros.dialogo_aria': 'Filtros del panel',

  // Frase de filtros y superficies (010)
  'frase.aria': 'Filtros activos; cada trozo abre el formulario',
  'frase.todos_paises': 'todos los países',
  'frase.todas_magnitudes': 'todas las magnitudes',
  'frase.todo_periodo': 'todo el periodo',
  'frase.mag_min': '≥ {valor}',
  'frase.mag_max': '≤ {valor}',
  'frase.mag_rango': '{min}–{max}',
  'superficie.aria': 'Qué se muestra',
  'superficie.mapa': 'Mapa',
  'superficie.tabla': 'Tabla',
  'superficie.analisis': 'Análisis',

  // Mapa
  'mapa.titulo': 'Mapa de eventos',
  'mapa.tipo_aria': 'Tipo de mapa',
  'mapa.plano': 'Plano',
  'mapa.globo': 'Globo 3D',
  'mapa.usa_filtros': 'Usa todos los filtros.',
  'mapa.ultimas_24h': 'Sin fechas: últimas 24 h.',
  'mapa.replay_nota': 'REPRODUCCIÓN: eventos reproducidos, no en directo.',
  'mapa.dibujados': '{n} eventos dibujados.',
  'mapa.truncado':
    'Aviso: el mapa muestra {devueltos} de {total} eventos (límite de la API). La tabla y los recuentos incluyen todos; acota los filtros para ver el resto.',
  'mapa.error_antiguo': 'No se pudo actualizar el mapa ({motivo}). Se muestran {datos}.',
  'mapa.error_carga': 'No se pudo cargar el mapa ({motivo}).',
  'mapa.seleccion_fuera':
    'El evento seleccionado no está entre los dibujados en el mapa; consúltalo en la tabla.',
  'mapa.error_fronteras':
    'No se pudieron cargar las fronteras de los países; el mapa sigue con los eventos.',
  'mapa.lienzo_aria': 'Mapa de eventos sísmicos',
  'mapa.descripcion':
    'Mapa interactivo: cada evento es un círculo; su tamaño indica la magnitud y su color la profundidad. Con el mapa enfocado, las flechas lo desplazan y + y − cambian el zoom. La tabla de eventos es la alternativa por teclado: el botón «Ver en el mapa» abre la ficha del evento.',
  'mapa.cargando': 'Cargando eventos…',
  'mapa.leyenda_resumen': 'Cómo leer el mapa',
  'mapa.leyenda_radio': 'Círculo más grande, magnitud mayor',
  'mapa.leyenda_color': 'Color: profundidad en km',
  'mapa.leyenda_escala_aria': 'Escala de profundidad',
  'mapa.superficie': 'superficie',
  'mapa.mas_profundo': 'más profundo',
  'mapa.leyenda_nd': 'Gris con borde discontinuo: sin dato (ND)',
  'mapa.leyenda_sintetico': 'SINTÉTICO: contorno grueso discontinuo',
  'mapa.pista': 'Pasa el ratón por un círculo para ver la magnitud; púlsalo para ver la ficha.',
  'mapa.no_disponible': 'Mapa no disponible en este entorno. Los eventos están en la tabla.',
  'mapa.anuncio': 'Evento {id} seleccionado; ficha abierta en el mapa.',
  'mapa.acercar': 'Acercar',
  'mapa.alejar': 'Alejar',
  'mapa.cerrar_ficha': 'Cerrar ficha',
  'mapa.fuente_fronteras': 'Fronteras: Natural Earth',
  'mapa.fuente_datos': 'Terremotos: USGS · EMSC (CC BY 4.0)',
  'globo.leyenda_altura': 'Columna más alta, magnitud mayor',

  // Ficha y resumen del evento
  'ficha.aria_real': 'Ficha del terremoto {id}',
  'ficha.aria_sintetico': 'Ficha del caso de prueba sintético {id}',
  'ficha.titulo': 'Magnitud {magnitud}',
  'ficha.ocurrencia': 'Ocurrencia',
  'ficha.profundidad': 'Profundidad',
  'ficha.actualizado': 'Actualizado',
  'ficha.reproducido': 'Reproducido',
  'ficha.id': 'Identificador',
  'ficha.fuentes': 'Fuentes',
  'ficha.resumen_sin_pais': 'sin país asignado',

  // Globo 3D
  'globo.aria':
    'Globo 3D con los eventos del filtro. El tamaño y la altura marcan la magnitud; el color del cuerpo, la profundidad, como en el mapa plano. Los pulsos rojos marcan los 60 terremotos más recientes. Arrastra para girar, rueda para acercar, pulsa un punto para seleccionarlo o un país para centrarlo y ver solo sus datos. La tabla de eventos es la alternativa accesible.',
  'globo.cargando': 'Cargando el globo…',
  'globo.sin_webgl':
    'Este navegador no puede dibujar el globo 3D (necesita WebGL). Usa la vista «Plano».',
  'globo.inactivo': 'Globo 3D no disponible en este entorno.',
  'cinta.aria': 'Recorte local de las últimas 24 horas; no consulta la API',
  'cinta.etiqueta': 'Hasta',

  // Identidad (011): tema
  'tema.boton': 'Modo noche',
  'estado.corto_api': 'API',
  'estado.corto_usgs': 'Ingesta',
  'estado.corto_periodo': 'Periodo',
  'estado.corto_eventos': 'Eventos',
  'estado.corto_replay': 'Reproducidos',
  'tema.papel': 'Papel',
  'tema.noche': 'Noche',
  'escena.mundo': 'Todo el mundo',
  'escena.ver_mundo': 'Ver todo el mundo',
  'escena.mayor': 'El mayor:',
  'escena.pais_sin_datos':
    '{pais}: ningún terremoto registrado con país asignado. Las cifras son de todo el mundo.',
  'escena.pais_sin_conexion':
    'Sin conexión no se puede filtrar por {pais}. Las cifras son de todo el mundo.',
  'escena.grafica': 'Gráfica',
  'escena.serie_hora': 'Hora',
  'escena.serie_magnitud': 'Magnitud',
  'escena.serie_profundidad': 'Profundidad',

  // Tabla de eventos
  'tabla.titulo': 'Eventos',
  'tabla.nota': 'Usa todos los filtros. Orden: el de la API (más recientes primero).',
  'tabla.error_actualizar': 'No se pudo actualizar la tabla ({motivo}).',
  'tabla.se_muestran': 'Se muestran {datos}.',
  'tabla.vacio': 'Ningún evento cumple los filtros.',
  'tabla.resumen':
    '{total} eventos con los filtros aplicados; mostrando del {primero} al {ultimo}. Tiempos en UTC.',
  'tabla.col_ocurrencia': 'Ocurrencia (UTC)',
  'tabla.col_ocurrencia_original': 'Ocurrencia original (UTC)',
  'tabla.col_magnitud': 'Magnitud',
  'tabla.col_profundidad': 'Profundidad',
  'tabla.col_pais': 'País',
  'tabla.col_subregion': 'Subregión',
  'tabla.col_actualizado': 'Actualizado (UTC)',
  'tabla.col_reproducido': 'Reproducido (UTC)',
  'tabla.col_id': 'Identificador',
  'tabla.col_mapa': 'Mapa',
  'tabla.ver_aria': 'Ver en el mapa el evento {id}',
  'tabla.ver': 'Ver en el mapa',
  'tabla.seleccionado': 'Seleccionado',
  'tabla.paginacion_aria': 'Paginación de la tabla de eventos',
  'tabla.anterior': 'Anterior',
  'tabla.siguiente': 'Siguiente',
  'tabla.pagina': 'Página {pagina} de {paginas}',
  'tabla.solo_guardados': 'Sin conexión solo están guardados los {n} más recientes',
  'tabla.cargando': 'Cargando eventos…',
  'tabla.sin_datos': 'No hay datos de la tabla todavía.',

  // Comparación histórica
  'comparacion.titulo': 'Comparación histórica',
  'comparacion.nota_replay': 'Solo existe en directo',
  'comparacion.nota_directo':
    'Solo usa magnitud y país/subregión; ignora las fechas; cuenta solo USGS, como la base de 2025',
  'comparacion.solo_directo':
    'La comparación histórica solo existe en directo. En REPRODUCCIÓN no se calcula: las cifras de reproducción no se pueden comparar con la media diaria de 2025. Vuelve a «En directo» para verla.',
  'comparacion.ultimas_24h': 'Últimas 24 h',
  'comparacion.eventos_ventana': 'eventos · {desde} a {hasta}',
  'comparacion.media': 'Media diaria de 2025',
  'comparacion.no_cargado': 'el histórico de 2025 no está cargado',
  'comparacion.eventos_dias': '{eventos} eventos en {dias} días',
  'comparacion.cociente': 'Cociente (24 h ÷ media 2025)',
  'comparacion.cociente_ayuda': '1 = igual que la media diaria',
  'comparacion.v_debajo': '{pct} % por debajo de la media diaria',
  'comparacion.v_encima': '{pct} % por encima de la media diaria',
  'comparacion.v_igual': 'Igual que la media diaria',
  'comparacion.filtro_efectivo': 'Filtro efectivo:',
  'comparacion.no_disponible_ahora': 'Comparación no disponible por ahora.',
  'comparacion.aviso':
    'El último periodo puede estar incompleto: USGS publica con retraso y revisa los eventos después.',
  'comparacion.no_disponible': 'no disponible',
  'comparacion.f_sin_limites': 'magnitud: sin límites',
  'comparacion.f_min': 'magnitud ≥ {valor}',
  'comparacion.f_max': 'magnitud ≤ {valor}',
  'comparacion.f_y': 'y',
  'comparacion.f_completo': '{magnitud} · país: {pais} · subregión: {subregion}',
  'comparacion.f_todos': 'todos',
  'comparacion.f_todas': 'todas',

  // Bloques compartidos por recuentos y distribuciones
  'bloque.estado_actual': 'Estado actual de cada evento, con todos los filtros activos',
  'bloque.sin_eventos': 'No hay eventos que cumplan los filtros actuales.',

  // Probabilidad de réplica (014)
  'replicas.titulo': 'Probabilidad de réplica',
  'replicas.nota': 'Experimental, no es una alerta. No depende de los filtros.',
  'replicas.aviso':
    'Es una estimación estadística experimental hecha con terremotos pasados. No es una alerta ni predice terremotos: para decisiones de seguridad, sigue a las autoridades de cada lugar.',
  'replicas.solo_directo':
    'Las probabilidades de réplica solo existen en directo. Vuelve a «En directo» para verlas.',
  'replicas.vacio':
    'Aún no hay ninguna estimación. Aparecerá aquí con el próximo terremoto de M ≥ {mag}.',
  'replicas.ultimo': 'Último terremoto de M ≥ {mag}',
  'replicas.frase_una':
    '{k} de cada {n} terremotos como este tiene otro de M ≥ {mag} a menos de {km} km en las {h} h siguientes.',
  'replicas.frase_varias':
    '{k} de cada {n} terremotos como este tienen otro de M ≥ {mag} a menos de {km} km en las {h} h siguientes.',
  'replicas.frase_menos':
    'Menos de {k} de cada {n} terremotos como este tiene otro de M ≥ {mag} a menos de {km} km en las {h} h siguientes.',
  'replicas.frase_mas':
    'Más de {k} de cada {n} terremotos como este tienen otro de M ≥ {mag} a menos de {km} km en las {h} h siguientes.',
  'replicas.dur_menos': 'menos de 1 min',
  'replicas.dur_min': '{m} min',
  'replicas.dur_h': '{h} h {m} min',
  'replicas.des_en_plazo': 'Quedan {resto} de plazo.',
  'replicas.des_en_plazo_txt': 'Se sabrá después del {plazo}.',
  'replicas.des_por_comprobar': 'Plazo terminado, sin comprobar.',
  'replicas.des_por_comprobar_txt':
    'Acabó el {plazo}; se esperan unas horas por si llegan informes tardíos.',
  'replicas.des_cumplida': 'Sí la hubo.',
  'replicas.des_cumplida_txt': 'Hubo otro de M ≥ {mag} cerca en las {h} h siguientes.',
  'replicas.des_cumplida_mag': 'El mayor de las {h} h siguientes fue de M {mag}.',
  'replicas.des_no_cumplida': 'No la hubo.',
  'replicas.des_no_cumplida_txt': 'Ningún otro de M ≥ {mag} cerca en las {h} h siguientes.',
  'replicas.emision_directo':
    'Calculada en directo, {tras} después del terremoto y antes de saber el resultado.',
  'replicas.emision_retro':
    'Retrospectiva: calculada más tarde, solo con lo que se sabía en el momento del terremoto.',
  'replicas.porque': 'Por qué',
  'replicas.porque_nota':
    'Comparado con un terremoto medio. La barra indica cuánto pesa cada dato.',
  'replicas.sube': 'la sube',
  'replicas.baja': 'la baja',
  'replicas.fac_magnitud': 'Su magnitud, {valor}:',
  'replicas.fac_profundidad': 'Su profundidad, {valor}:',
  'replicas.fac_n_1d_0': 'Ningún terremoto de M ≥ {mag} cerca en el último día:',
  'replicas.fac_n_1d_1': '1 terremoto de M ≥ {mag} cerca en el último día:',
  'replicas.fac_n_1d_n': '{n} terremotos de M ≥ {mag} cerca en el último día:',
  'replicas.fac_n_7d_0': 'Ningún terremoto de M ≥ {mag} cerca en la última semana:',
  'replicas.fac_n_7d_1': '1 terremoto de M ≥ {mag} cerca en la última semana:',
  'replicas.fac_n_7d_n': '{n} terremotos de M ≥ {mag} cerca en la última semana:',
  'replicas.fac_n_30d_0': 'Ningún terremoto de M ≥ {mag} cerca en los últimos 30 días:',
  'replicas.fac_n_30d_1': '1 terremoto de M ≥ {mag} cerca en los últimos 30 días:',
  'replicas.fac_n_30d_n': '{n} terremotos de M ≥ {mag} cerca en los últimos 30 días:',
  'replicas.fac_mag_max_7d': 'El mayor de los cercanos en la última semana fue de M {valor}:',
  'replicas.fac_tasa_fondo_0': 'Zona donde casi nunca hay terremotos de M ≥ {mag}:',
  'replicas.fac_tasa_fondo': 'Zona con terremotos de M ≥ {mag} unos {n} días al año:',
  'replicas.fac_otro': 'Otro dato del modelo ({variable}):',
  'replicas.anteriores': 'Los anteriores',
  'replicas.abiertas': 'Aún sin resultado, los más recientes',
  'replicas.comprobadas': 'Ya comprobados',
  'replicas.anteriores_nota':
    'Los subrayados están en el mapa. Un porcentaje bajo que acaba en «sí la hubo» no es un error por sí solo: cuenta el conjunto.',
  'replicas.sin_anteriores': 'Este es el primero: los siguientes se irán guardando aquí.',
  'replicas.marca_retro': 'retrospectiva',
  'replicas.ver_aria': 'Ver en el mapa: {lugar}',
  'replicas.res_en_plazo': 'En plazo',
  'replicas.res_por_comprobar': 'Por comprobar',
  'replicas.res_cumplida': 'Sí la hubo',
  'replicas.res_cumplida_mag': 'Sí, M {mag}',
  'replicas.res_no_cumplida': 'No la hubo',
  'replicas.balance': 'Lo esperado y lo ocurrido',
  'replicas.ley_ocurrio': 'veces que ocurrió',
  'replicas.ley_esperado': 'lo que esperaba el modelo',
  'replicas.por_origen': 'Según cuándo se calculó',
  'replicas.por_tramo': 'Según la probabilidad que dio (en directo y retrospectivas juntas)',
  'replicas.origen_directo': 'En directo',
  'replicas.origen_retro': 'Retrospectivas',
  'replicas.casos': '{k} de {n}',
  'replicas.sin_casos': 'sin casos comprobados',
  'replicas.detalle': '{casos}; se esperaba {esperada}',
  'replicas.detalle_pocos': '{casos}; se esperaba {esperada}. Pocos casos',
  'replicas.balance_nota':
    'Cuanto más cerca acabe cada barra de su raya, mejor. Las retrospectivas se calcularon más tarde, sin usar nada posterior a cada terremoto; las de en directo, antes de saber el resultado.',
  'replicas.sin_balance':
    'Todavía no hay predicciones comprobadas. Pendientes: {n}. Cada una se comprueba sola cuando pasa su plazo.',
  'replicas.tabla_titulo': 'Parte de los terremotos con réplica: esperada y ocurrida',
  'replicas.col_grupo': 'Grupo',
  'replicas.col_casos': 'Comprobadas',
  'replicas.col_esperada': 'Esperada',
  'replicas.col_observada': 'Ocurrida',
  'replicas.modelo': 'Modelo {version}, entrenado con datos hasta {fecha}.',
  'replicas.modelo_auc':
    'Acierto al ordenar (AUC; 0,5 es azar y 1 es perfecto): {auc}; solo con sismos principales, {principales}.',

  // Datos guardados cuando la API no responde (014)
  'instantanea.titulo': 'Sin conexión con el equipo: datos guardados el {fecha}.',
  'instantanea.texto':
    'No son datos en directo. «Últimas 24 h» son las anteriores a esa fecha, y sin conexión no hay datos para otros filtros. El panel reintenta la conexión cada minuto.',
  'instantanea.reintentar': 'Reintentar ahora',
  'instantanea.comprobando': 'Comprobando…',
  'cabecera.instantanea': 'SIN CONEXIÓN: datos guardados el {fecha}',

  // Recuentos
  'recuentos.titulo': 'Recuentos',
  'recuentos.grupo_pais': 'Eventos por país',
  'recuentos.grupo_subregion': 'Eventos por subregión',
  'recuentos.agrupar': 'Agrupar por',
  'recuentos.total': 'Total',
  'recuentos.repartidos': 'Repartidos en',
  'recuentos.eventos': 'eventos',
  'recuentos.n_paises': 'países',
  'recuentos.n_subregiones': 'subregiones',
  'recuentos.mayor': 'Mayor',
  'recuentos.media_ref': 'media {valor}',
  'recuentos.eje_eventos': 'Eventos (recuento)',
  'recuentos.resto_nota':
    'El gráfico muestra las {n} mayores categorías y agrupa el resto; la tabla incluye todas.',
  'recuentos.hora_titulo': 'Eventos por hora (UTC)',
  'recuentos.hora_acotada':
    'El rango pedido supera 31 días: se muestran los 31 días hasta {hasta}.',
  'recuentos.sin_ventanas': 'No hay ventanas horarias para el periodo consultado.',
  'recuentos.ventanas': '{n} ventanas de 1 h, {ceros} sin eventos.',

  // Indicadores y evolución (015)
  'evolucion.titulo': 'Evolución',
  'evolucion.dias_titulo': 'Eventos por día (UTC)',
  'evolucion.hoy': 'hoy',
  'evolucion.hoy_en_curso': '{fecha}, día en curso',
  'evolucion.dias_nota':
    'Media de los {n} días completos. Hoy, con punto hueco, aún no ha terminado. No usa las fechas de los filtros.',
  'evolucion.hora_24h': 'Últimas 24 h.',
  'evolucion.hora_replay': 'Últimas 24 h hasta el último evento reproducido.',
  'evolucion.col_dia': 'Día',
  'evolucion.alt': '{titulo}: {n} días; el máximo es {max}, el {dia}; {ref}.',
  'kpi.aria': 'Lo más importante',
  'kpi.act': 'Terremotos en 24 h',
  'kpi.act_periodo': 'Terremotos en las fechas elegidas',
  'kpi.act_encima': '{pct} % más que la media de {dias} días ({media})',
  'kpi.act_debajo': '{pct} % menos que la media de {dias} días ({media})',
  'kpi.act_igual': 'Igual que la media de {dias} días ({media})',
  'kpi.act_sin_media': 'USGS y EMSC, sin duplicados',
  'kpi.mayor': 'El mayor en 24 h',
  'kpi.mayor_periodo': 'El mayor en las fechas elegidas',
  'kpi.frente': 'USGS en 24 h, magnitud {mag}',
  'kpi.media_2025': 'Media de 2025: {media} al día. El dato de hoy aún es provisional',
  'kpi.sin_2025': 'Sin histórico de 2025 con el que comparar',
  'kpi.replica_tras': 'Tras el terremoto de {lugar}',

  // Distribuciones
  'distribuciones.titulo': 'Distribuciones',
  'distribuciones.magnitud': 'Magnitud',
  'distribuciones.profundidad': 'Profundidad',
  'distribuciones.nota_a': '{n} eventos; de ellos',
  'distribuciones.sin_magnitud': 'sin magnitud registrada (no cuentan como 0).',
  'distribuciones.sin_profundidad': 'sin profundidad registrada (no cuentan como 0).',
  'distribuciones.grafico_magnitud': 'Distribución de la magnitud',
  'distribuciones.grafico_profundidad': 'Distribución de la profundidad',
  'distribuciones.eje_magnitud': 'Magnitud (intervalos)',
  'distribuciones.eje_profundidad': 'Profundidad (km, intervalos; el color es el del mapa)',
  'distribuciones.eventos': 'Eventos',
  'distribuciones.moda': 'Intervalo más frecuente',

  // Gráfico de barras
  'grafico.eventos': 'eventos',
  'grafico.sin_valor': 'Sin valor',
  'grafico.resto': 'Resto',
  'grafico.leyenda_aria': 'Cómo leer las barras',
  'grafico.leyenda_cero': 'Línea con borde: 0, sin eventos',
  'grafico.leyenda_sin_valor': 'Rayada: eventos sin valor (no son 0)',
  'grafico.leyenda_nd': 'valor desconocido',
  'grafico.ver_tabla': 'Ver «{titulo}» como tabla',
  'grafico.col_categoria': 'Categoría',
  'grafico.col_observacion': 'Observación',
  'grafico.obs_cero': 'Sin eventos (0)',
  'grafico.obs_sin_valor': 'Eventos sin valor registrado (no cuentan como 0)',
  'grafico.obs_nd': 'Valor desconocido (ND)',
  'grafico.alt_vacio': '{titulo}. Sin categorías que mostrar.',
  'grafico.alt_resumen': '{n} categorías, {total} {unidad} en total.',
  'grafico.alt_mayor': 'Mayor: {etiqueta}, {valor}.',
  'grafico.alt_ceros': '{n} categorías con 0.',
  'grafico.alt_sin_valor': 'Sin valor: {valor}.',
  'grafico.alt_nd': '{n} categorías con valor desconocido (ND).',
  'grafico.alt_tabla': 'La tabla equivalente está debajo del gráfico.',

  // Carga y error de un bloque
  'aviso.cargando': 'Cargando datos…',
  'aviso.error': 'No se pudieron cargar los datos: {motivo}',
  'aviso.antiguos':
    'Datos desactualizados: no se pudo actualizar ({motivo}). Se muestra la última lectura correcta, de las {hora}.',

  // Nota sobre el alcance de las cifras
  'nota.aria': 'Límite de las cifras',
  'nota.texto':
    'Estas cifras describen lo que USGS y EMSC han publicado en el periodo filtrado. No predicen terremotos ni evalúan el riesgo. La red no detecta todos los eventos por igual y el tipo de magnitud puede cambiar de un evento a otro: compara solo muestras con los mismos filtros.',
} as const;

export type Clave = keyof typeof ES;
