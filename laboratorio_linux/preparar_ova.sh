#!/usr/bin/env bash
# Deja la máquina lista para exportarse como OVA. Uso: sudo bash preparar_ova.sh
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Ejecute con sudo."; exit 1; }

# 1) Red portable: el instalador ata la configuración a la MAC de esta VM y,
#    al importar el OVA, VMware asigna otra MAC y la máquina quedaría sin IP.
mkdir -p /root/netplan.orig
mv /etc/netplan/*.yaml /root/netplan.orig/ 2>/dev/null || true
cat > /etc/netplan/01-laboratorio.yaml <<'EOF'
network:
  version: 2
  ethernets:
    lab:
      match:
        name: "en*"
      dhcp4: true
      dhcp-identifier: mac
      optional: true
EOF
chmod 600 /etc/netplan/01-laboratorio.yaml
netplan generate

# 2) Sin claves de IA ni resultados de pruebas anteriores
lab borrar-clave
find /opt/lab_ag_ia/resultados -mindepth 1 -delete   # incluye carpetas de campañas

# 3) Menos tamaño
apt-get clean
journalctl --rotate >/dev/null 2>&1 || true
journalctl --vacuum-time=1s >/dev/null 2>&1 || true

echo "Listo. Apague con: sudo poweroff"
