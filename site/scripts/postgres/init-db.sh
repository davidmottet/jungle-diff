#!/bin/sh
# Lancé une seule fois par PostgreSQL, à la création de la base. Trois rôles :
#   postgres      administrateur : sans mot de passe, il n'existe que depuis l'intérieur de ce conteneur (pg_hba.conf)
#   jungle_owner  propriétaire des tables : sert aux mises à jour du schéma (service « migrate ») et aux copies
#   jungle_app    le site : lit et écrit les données, ne peut ni créer, ni modifier, ni supprimer une table
# Leurs mots de passe et leurs délais sont posés juste après, par roles.sh.
set -eu
if [ -z "${JD_DB_PASSWORD:-}" ] || [ -z "${JD_DB_OWNER_PASSWORD:-}" ]; then
  echo "Il manque JD_DB_PASSWORD ou JD_DB_OWNER_PASSWORD." >&2; exit 1
fi
if [ "$JD_DB_PASSWORD" = "$JD_DB_OWNER_PASSWORD" ]; then
  echo "JD_DB_PASSWORD et JD_DB_OWNER_PASSWORD doivent être différents." >&2; exit 1
fi
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres <<'SQL'
CREATE ROLE jungle_owner LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION CONNECTION LIMIT 5;
CREATE ROLE jungle_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION CONNECTION LIMIT 60;
CREATE DATABASE jungle OWNER jungle_owner;
REVOKE ALL ON DATABASE jungle, postgres, template1 FROM PUBLIC;
GRANT CONNECT ON DATABASE jungle TO jungle_app;
ALTER ROLE CURRENT_USER PASSWORD NULL;
SQL
