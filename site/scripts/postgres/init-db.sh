#!/bin/sh
# Lancé une seule fois par PostgreSQL, à la création de la base. Trois rôles :
#   postgres      administrateur : sans mot de passe, il n'existe que depuis l'intérieur de ce conteneur (pg_hba.conf)
#   jungle_owner  propriétaire des tables : sert aux mises à jour du schéma (service « migrate ») et aux copies
#   jungle_app    le site : lit et écrit les données, ne peut ni créer, ni modifier, ni supprimer une table
set -eu
if [ -z "${JD_DB_PASSWORD:-}" ] || [ -z "${JD_DB_OWNER_PASSWORD:-}" ]; then
  echo "Il manque JD_DB_PASSWORD ou JD_DB_OWNER_PASSWORD." >&2; exit 1
fi
if [ "$JD_DB_PASSWORD" = "$JD_DB_OWNER_PASSWORD" ]; then
  echo "JD_DB_PASSWORD et JD_DB_OWNER_PASSWORD doivent être différents." >&2; exit 1
fi
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres <<'SQL'
\getenv app_password JD_DB_PASSWORD
\getenv owner_password JD_DB_OWNER_PASSWORD
SET password_encryption = 'scram-sha-256';
CREATE ROLE jungle_owner LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION CONNECTION LIMIT 5
  PASSWORD :'owner_password';
CREATE ROLE jungle_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION CONNECTION LIMIT 60
  PASSWORD :'app_password';
ALTER ROLE jungle_app SET statement_timeout = '30s';
ALTER ROLE jungle_app SET lock_timeout = '15s';
ALTER ROLE jungle_app SET idle_in_transaction_session_timeout = '60s';
CREATE DATABASE jungle OWNER jungle_owner;
REVOKE ALL ON DATABASE jungle, postgres, template1 FROM PUBLIC;
GRANT CONNECT ON DATABASE jungle TO jungle_app;
ALTER ROLE CURRENT_USER PASSWORD NULL;
SQL
