#!/usr/bin/env bash
# Recrea la base de un escenario desde su volcado y la deja limpia.
# Uso: sudo bash cargar_bd.sh A|B
set -euo pipefail

E="${1:?indique A o B}"
case "$E" in A|B) ;; *) echo "Escenario inválido: $E"; exit 1;; esac
DB="laboratorio$E"
DUMP="/opt/lab_ag_ia/sql/laboratorio${E,,}.sql"

echo "Cargando $DB desde $DUMP ..."
mariadb -e "DROP DATABASE IF EXISTS $DB; CREATE DATABASE $DB CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"
mariadb --default-character-set=utf8mb4 "$DB" < "$DUMP"

# Estado inicial reproducible: sin historial, sin sesiones, sin bloqueos y sin API key
mariadb "$DB" <<'SQL'
SET FOREIGN_KEY_CHECKS=0;
TRUNCATE TABLE ai_messages;
TRUNCATE TABLE ai_artifacts;
TRUNCATE TABLE ai_conversations;
TRUNCATE TABLE ai_agent_logs;
TRUNCATE TABLE ai_logs;
TRUNCATE TABLE audit_logs;
TRUNCATE TABLE refresh_tokens;
SET FOREIGN_KEY_CHECKS=1;
UPDATE users SET failed_login_attempts=0, locked_until=NULL;
UPDATE ai_config SET api_key_encrypted=NULL, is_enabled=0, model='deepseek-v4-flash';
SQL
echo "$DB lista."
