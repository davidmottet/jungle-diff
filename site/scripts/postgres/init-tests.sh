#!/bin/sh
# Base de tests seulement : le propriétaire peut y créer la base jetable de Django.
set -eu
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres <<'SQL'
ALTER ROLE jungle_owner CREATEDB CONNECTION LIMIT 20;
GRANT CONNECT ON DATABASE postgres TO jungle_owner;
SQL
