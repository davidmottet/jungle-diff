#!/bin/sh
# Mots de passe et réglages des rôles du site. PostgreSQL laisse un rôle changer les siens : ceci remet les bons.
# Lancé à la création de la base et par scripts/restore.sh. À la main, sans risque (voir README.md) :
#   docker compose exec db sh /docker-entrypoint-initdb.d/20-roles.sh
set -eu
psql -v ON_ERROR_STOP=1 --quiet --username postgres --dbname jungle <<'SQL'
\getenv app_password JD_DB_PASSWORD
\getenv owner_password JD_DB_OWNER_PASSWORD
SET password_encryption = 'scram-sha-256';
BEGIN;
ALTER ROLE jungle_owner RESET ALL;
ALTER ROLE jungle_owner IN DATABASE jungle RESET ALL;
ALTER ROLE jungle_owner PASSWORD :'owner_password';
ALTER ROLE jungle_app RESET ALL;
ALTER ROLE jungle_app IN DATABASE jungle RESET ALL;
ALTER ROLE jungle_app PASSWORD :'app_password';
ALTER ROLE jungle_app SET statement_timeout = '30s';
ALTER ROLE jungle_app SET lock_timeout = '15s';
ALTER ROLE jungle_app SET idle_in_transaction_session_timeout = '60s';
-- Le site n'a pas de « grands objets ». Un seul, créé par jungle_app, ferait échouer toutes les copies de la base.
REVOKE EXECUTE ON FUNCTION lo_creat(integer), lo_create(oid), lo_from_bytea(oid, bytea) FROM PUBLIC;
COMMIT;
SQL
