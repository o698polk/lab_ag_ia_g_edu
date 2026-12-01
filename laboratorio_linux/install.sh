#!/usr/bin/env bash
# Construye el laboratorio completo en Ubuntu Server.
# Uso (desde la raíz del proyecto copiado al servidor):
#   sudo bash laboratorio_linux/install.sh
# Es seguro volver a ejecutarlo: NO borra bases ya cargadas (para eso: sudo lab reset).
set -euo pipefail

[ "$(id -u)" -eq 0 ] || { echo "Ejecute con sudo."; exit 1; }

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DEST=/opt/lab_ag_ia
CONF=/etc/lab_ag_ia
SVC_USER=labapp

paso() { echo; echo "==> $*"; }

paso "1/8 Paquetes del sistema"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -y -q python3-venv python3-pip mariadb-server mariadb-client curl openssl open-vm-tools
systemctl enable --now mariadb

paso "2/8 Usuario de servicio sin privilegios"
id "$SVC_USER" >/dev/null 2>&1 || useradd --system --home-dir "$DEST" --shell /usr/sbin/nologin "$SVC_USER"

paso "3/8 Copia del proyecto a $DEST"
mkdir -p "$DEST" "$DEST/sql" "$DEST/resultados" "$CONF"
for item in escenarioA escenarioB cp_demostrativo laboratorio_linux README.md; do
  [ -e "$SRC/$item" ] || { echo "Falta $SRC/$item"; exit 1; }
done
if [ "$SRC" != "$DEST" ]; then
  tar -C "$SRC" \
      --exclude='.venv' --exclude='__pycache__' --exclude='*.pyc' --exclude='.env' \
      --exclude='ai_artifacts' --exclude='*.db' --exclude='laboratorio?.sql' \
      -cf - escenarioA escenarioB cp_demostrativo laboratorio_linux README.md \
    | tar -C "$DEST" -xf -
  # Volcados SQL: se elimina cualquier API key cifrada antes de guardarlos
  for e in a b; do
    E=${e^^}
    sed -E "s/'gAAAA[A-Za-z0-9_=-]+'/NULL/g" "$SRC/escenario$E/laboratorio$e.sql" > "$DEST/sql/laboratorio$e.sql"
  done
fi
find "$DEST/laboratorio_linux" -type f \( -name '*.sh' -o -name 'lab' -o -name '*.py' \) -exec sed -i 's/\r$//' {} +

paso "4/8 Entorno virtual de Python"
[ -x "$DEST/venv/bin/python" ] || python3 -m venv "$DEST/venv"
"$DEST/venv/bin/pip" install -q --upgrade pip
"$DEST/venv/bin/pip" install -q -r "$DEST/escenarioA/App/backend/requirements.txt"

paso "5/8 Base de datos MariaDB"
if [ ! -f "$CONF/db.env" ]; then
  printf 'DB_USER=labapp\nDB_PASS=%s\n' "$(openssl rand -hex 16)" > "$CONF/db.env"
fi
. "$CONF/db.env"
mariadb <<SQL
CREATE USER IF NOT EXISTS '${DB_USER}'@'127.0.0.1' IDENTIFIED BY '${DB_PASS}';
CREATE USER IF NOT EXISTS '${DB_USER}'@'localhost' IDENTIFIED BY '${DB_PASS}';
ALTER USER '${DB_USER}'@'127.0.0.1' IDENTIFIED BY '${DB_PASS}';
ALTER USER '${DB_USER}'@'localhost' IDENTIFIED BY '${DB_PASS}';
GRANT ALL PRIVILEGES ON laboratorioA.* TO '${DB_USER}'@'127.0.0.1', '${DB_USER}'@'localhost';
GRANT ALL PRIVILEGES ON laboratorioB.* TO '${DB_USER}'@'127.0.0.1', '${DB_USER}'@'localhost';
-- bases desechables que crea el protocolo CP
GRANT ALL PRIVILEGES ON \`cp\\_tmp\\_%\`.* TO '${DB_USER}'@'127.0.0.1', '${DB_USER}'@'localhost';
FLUSH PRIVILEGES;
SQL
for E in A B; do
  TABLAS=$(mariadb -N -e "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='laboratorio$E'")
  if [ "$TABLAS" -eq 0 ]; then
    bash "$DEST/laboratorio_linux/cargar_bd.sh" "$E"
  else
    echo "laboratorio$E ya tiene $TABLAS tablas: no se toca."
  fi
done

paso "6/8 Archivos .env"
for E in A B; do
  ENVF="$DEST/escenario$E/App/.env"
  [ -f "$ENVF" ] && { echo "$ENVF ya existe: no se toca."; continue; }
  cat > "$ENVF" <<EOF
FLASK_ENV=development
FLASK_DEBUG=0
SECRET_KEY=$(openssl rand -hex 32)
JWT_SECRET_KEY=$(openssl rand -hex 32)
AES_SECRET_KEY=$(openssl rand -hex 16)
DATABASE_URL=mysql+pymysql://${DB_USER}:${DB_PASS}@127.0.0.1:3306/laboratorio$E
JWT_ACCESS_MINUTES=60
JWT_REFRESH_DAYS=7
LOGIN_MAX_ATTEMPTS=5
LOGIN_LOCK_MINUTES=15
DEEPSEEK_API_URL=https://api.deepseek.com/v1/chat/completions
DEEPSEEK_API_KEY=
DEEPSEEK_MODEL=deepseek-v4-flash
SYSTEM_NAME="Sistema de Gestión Académica - Escenario $E"
ADMIN_EMAIL=admin@institucion.edu
ADMIN_PASSWORD=Admin123!
ADMIN_USERNAME=admin
EOF
  # Solo A tiene el conmutador de modo relajado; B es siempre estricto
  [ "$E" = A ] && echo "AI_INSECURE_MODE=1" >> "$ENVF"
done

paso "7/8 Permisos y servicios systemd"
chown -R root:"$SVC_USER" "$DEST"
chmod -R u=rwX,g=rX,o=rX "$DEST"
chmod 640 "$DEST"/escenario?/App/.env
chmod 600 "$CONF/db.env"
for d in "$DEST/escenarioA/App/backend/instance" "$DEST/escenarioB/App/backend/instance" \
         "$DEST/cp_demostrativo" "$DEST/resultados"; do
  mkdir -p "$d"
  chown -R "$SVC_USER":"$SVC_USER" "$d"
done

for par in A:5001 B:5002; do
  E=${par%:*}; PUERTO=${par#*:}; e=${E,,}
  cat > "/etc/systemd/system/lab-escenario-$e.service" <<EOF
[Unit]
Description=Laboratorio Zero Trust - Escenario $E (puerto $PUERTO)
After=network.target mariadb.service
Requires=mariadb.service

[Service]
User=$SVC_USER
WorkingDirectory=$DEST/escenario$E/App/backend
Environment=PYTHONDONTWRITEBYTECODE=1
ExecStart=$DEST/venv/bin/gunicorn --workers 1 --threads 8 --timeout 300 --bind 0.0.0.0:$PUERTO --access-logfile - run:app
Restart=on-failure
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF
done
systemctl daemon-reload
systemctl enable lab-escenario-a lab-escenario-b
systemctl restart lab-escenario-a lab-escenario-b

paso "8/8 Comando 'lab' y mensaje de bienvenida"
install -m 755 "$DEST/laboratorio_linux/lab" /usr/local/bin/lab
cat > /etc/issue <<'EOF'

  LABORATORIO ZERO TRUST - Agente de IA en gestion educativa
  Escenario A (relajado):    http://\4:5001
  Escenario B (endurecido):  http://\4:5002
  Inicie sesion en esta consola y escriba:  sudo lab ayuda
  Solo para laboratorio: use red NAT o Host-only.

EOF

echo
lab reiniciar   # espera a que ambas webs respondan y muestra el estado
echo
echo "Instalación terminada. Pruebe:  sudo lab test"
