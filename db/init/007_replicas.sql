-- Probabilidad de réplica (feature 014): predicciones y su comprobación. Idempotente.
-- Mismo esquema que backend/observatorio/replicas/persistencia.py (_DDL), que lo crea en volúmenes antiguos.

CREATE SCHEMA IF NOT EXISTS ml;

CREATE TABLE IF NOT EXISTS ml.prediccion (
    event_id          text              PRIMARY KEY CHECK (event_id <> ''),
    modelo_version    text              NOT NULL,
    origen            text              NOT NULL CHECK (origen IN ('directo', 'retrospectiva')),
    ocurrencia        timestamptz       NOT NULL,
    emitida_en        timestamptz       NOT NULL,
    magnitud          double precision  NOT NULL,
    profundidad       double precision,
    latitud           double precision  NOT NULL,
    longitud          double precision  NOT NULL,
    lugar             text,
    pais_nombre       text              NOT NULL,
    principal         boolean           NOT NULL,
    probabilidad      double precision  NOT NULL CHECK (probabilidad >= 0 AND probabilidad <= 1),
    variables         jsonb             NOT NULL,
    factores          jsonb             NOT NULL,
    vence_en          timestamptz       NOT NULL,
    verificada_en     timestamptz,
    hubo_replica      boolean,
    magnitud_replica  double precision,
    CONSTRAINT prediccion_verificacion_coherente CHECK (
        (verificada_en IS NULL) = (hubo_replica IS NULL)
        AND (magnitud_replica IS NULL OR hubo_replica IS TRUE))
);

COMMENT ON TABLE ml.prediccion IS
    'Una estimación por terremoto de M >= 5,0, guardada antes de conocer el resultado. No se reescribe nunca.';
COMMENT ON COLUMN ml.prediccion.origen IS
    'directo = emitida como mucho 1 h después del sismo; retrospectiva = más tarde o con --retro.';
COMMENT ON COLUMN ml.prediccion.hubo_replica IS
    'Nulo hasta verificar: si hubo otro terremoto de M >= 4,5 a <= 100 km en las 24 h siguientes.';

-- Lista de la API y búsqueda de duplicados.
CREATE INDEX IF NOT EXISTS prediccion_ocurrencia_idx ON ml.prediccion (ocurrencia DESC, event_id);
-- Pendientes de verificar: siempre son pocas.
CREATE INDEX IF NOT EXISTS prediccion_pendiente_idx ON ml.prediccion (ocurrencia) WHERE verificada_en IS NULL;
-- Historial y resultado: solo los terremotos de M >= 4,5 (un 3 % de la tabla), por fecha y banda de latitud.
CREATE INDEX IF NOT EXISTS evento_actual_fuertes_idx
    ON live.evento_actual (ocurrencia, latitud) WHERE magnitud >= 4.5 AND NOT sintetico;

INSERT INTO ingesta.version_esquema (version, nombre)
VALUES (7, 'replicas') ON CONFLICT (version) DO NOTHING;
