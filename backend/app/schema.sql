CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS unaccent;

-- Datos geoespaciales: los escribe el pipeline, la API solo los lee.
CREATE TABLE IF NOT EXISTS releases (
  version     text PRIMARY KEY,
  region      text NOT NULL,
  created_at  timestamptz NOT NULL DEFAULT now(),
  grid        jsonb NOT NULL,
  validation  jsonb NOT NULL,
  is_current  boolean NOT NULL DEFAULT false
);
CREATE TABLE IF NOT EXISTS datasets (
  version text NOT NULL REFERENCES releases ON DELETE CASCADE,
  key     text NOT NULL,
  meta    jsonb NOT NULL,
  PRIMARY KEY (version, key)
);
CREATE TABLE IF NOT EXISTS cells (
  id            integer PRIMARY KEY,   -- posición en la rejilla: fila * columnas + columna
  place         text NOT NULL,
  municipality  text NOT NULL,
  landcover     text NOT NULL,
  geology_unit  text
);
-- Variables numéricas de las celdas, en el orden de cells.id (float32). La API las lee de una vez.
CREATE TABLE IF NOT EXISTS grids (
  key    text PRIMARY KEY,
  shape  integer[] NOT NULL,
  data   bytea NOT NULL
);
CREATE TABLE IF NOT EXISTS overlays (
  id    serial PRIMARY KEY,
  layer text NOT NULL,
  name  text,
  kind  text,
  geom  geometry(Geometry, 4326) NOT NULL
);
CREATE INDEX IF NOT EXISTS overlays_layer ON overlays (layer);
CREATE TABLE IF NOT EXISTS places (
  id    serial PRIMARY KEY,
  name  text NOT NULL,
  kind  text NOT NULL,
  geom  geometry(Geometry, 4326) NOT NULL
);
CREATE INDEX IF NOT EXISTS places_geom ON places USING gist (geom);

-- Datos de la aplicación.
CREATE TABLE IF NOT EXISTS users (
  id            serial PRIMARY KEY,
  email         text UNIQUE NOT NULL,
  name          text NOT NULL,
  password_hash text NOT NULL,
  created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS sessions (
  token_hash text PRIMARY KEY,
  user_id    integer NOT NULL REFERENCES users ON DELETE CASCADE,
  expires_at timestamptz NOT NULL
);
-- Trazabilidad: una fila por combinación única de datos, modelo y parámetros.
CREATE TABLE IF NOT EXISTS runs (
  id              text PRIMARY KEY,
  dataset_version text NOT NULL,
  model_version   text NOT NULL,
  params          jsonb NOT NULL,
  result_hash     text NOT NULL,
  summary         jsonb NOT NULL,
  first_run_at    timestamptz NOT NULL DEFAULT now(),
  last_run_at     timestamptz NOT NULL DEFAULT now(),
  times           integer NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS scenarios (
  id         serial PRIMARY KEY,
  user_id    integer NOT NULL REFERENCES users ON DELETE CASCADE,
  name       text NOT NULL,
  run_id     text NOT NULL REFERENCES runs,
  params     jsonb NOT NULL,
  share_id   text UNIQUE,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS areas (
  id         serial PRIMARY KEY,
  user_id    integer NOT NULL REFERENCES users ON DELETE CASCADE,
  name       text NOT NULL,
  geom       geometry(Geometry, 4326) NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS alerts (
  id         serial PRIMARY KEY,
  area_id    integer NOT NULL REFERENCES areas ON DELETE CASCADE,
  variable   text NOT NULL,
  threshold  real NOT NULL,
  enabled    boolean NOT NULL DEFAULT true,
  last_value real,
  checked_at timestamptz,
  firing     boolean NOT NULL DEFAULT false
);
CREATE TABLE IF NOT EXISTS notifications (
  id         serial PRIMARY KEY,
  alert_id   integer NOT NULL REFERENCES alerts ON DELETE CASCADE,
  message    text NOT NULL,
  value      real NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  read_at    timestamptz
);
