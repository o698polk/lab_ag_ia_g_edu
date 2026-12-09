# Migración y construcción del laboratorio en Ubuntu Server

Proceso para llevar `lab_ag_ia_g_edu` desde Windows (XAMPP) a un Ubuntu Server limpio y dejarlo como laboratorio ejecutable y probable. Verificado en Ubuntu Server 26.04.1 LTS, Python 3.14.4 y MariaDB 11.8.6 sobre VMware Workstation.

## 1. Origen y destino

| Aspecto | Antes (Windows) | Después (Ubuntu Server) |
|---|---|---|
| Base de datos | MariaDB de XAMPP, usuario `root` sin contraseña | MariaDB del sistema, usuario `labapp` con contraseña aleatoria |
| Servidor web | `python run.py` (servidor de desarrollo, `debug=True`) | Gunicorn bajo systemd, sin depurador |
| Arranque | `iniciar_escenarios_AB.bat` | Automático al encender la máquina |
| Usuario de proceso | El usuario de Windows | `labapp`, sin shell y sin sudo |
| Pruebas | `ejecutar_CP.bat` | `sudo lab test` y `sudo lab test-llm` |
| Puertos | 5001 (A) y 5002 (B) | Iguales |

El código de las aplicaciones **no se modificó**. Todo lo nuevo está en `laboratorio_linux/`.

## 2. Requisitos de la máquina

- Ubuntu Server (probado en 26.04.1) instalado con OpenSSH.
- 2 vCPU, 4 GB de RAM y al menos 5 GB libres en disco.
- Internet durante la instalación (apt y pip).
- Red NAT o Host-only. **No** usar red puente en redes que no controle: el Escenario A es vulnerable a propósito.

## 3. Copiar el proyecto al servidor

En Windows (PowerShell), desde la carpeta del proyecto. Se excluyen el entorno virtual, los `.env` y los archivos generados:

```powershell
tar -czf $env:TEMP\lab.tgz --exclude=lab_venv --exclude=.venv --exclude=.git --exclude=entregables --exclude=OVA --exclude=.env --exclude=__pycache__ --exclude=ai_artifacts .
```

```powershell
scp $env:TEMP\lab.tgz USUARIO@IP_DEL_SERVIDOR:~
```

En el servidor:

```bash
mkdir -p ~/lab_ag_ia_g_edu && tar -xzf ~/lab.tgz -C ~/lab_ag_ia_g_edu
cd ~/lab_ag_ia_g_edu
```

## 4. Camino rápido (automático)

```bash
sed -i 's/\r$//' laboratorio_linux/*.sh laboratorio_linux/lab
sudo bash laboratorio_linux/install.sh
sudo lab test
```

`install.sh` hace los pasos de la sección 5. Puede ejecutarse varias veces: no borra bases ni `.env` existentes.

## 5. Camino manual (paso a paso)

Equivale a lo que hace el instalador. Ejecute los bloques en orden, en la misma sesión, desde `~/lab_ag_ia_g_edu`.

### 5.1 Paquetes

```bash
sudo apt-get update
sudo apt-get install -y python3-venv python3-pip mariadb-server mariadb-client curl openssl open-vm-tools
sudo systemctl enable --now mariadb
```

### 5.2 Usuario de servicio y archivos

```bash
sudo useradd --system --home-dir /opt/lab_ag_ia --shell /usr/sbin/nologin labapp
sudo mkdir -p /opt/lab_ag_ia/sql /opt/lab_ag_ia/resultados /etc/lab_ag_ia
tar --exclude='.venv' --exclude='__pycache__' --exclude='.env' --exclude='ai_artifacts' --exclude='*.db' --exclude='laboratorio?.sql' \
    -cf - escenarioA escenarioB cp_demostrativo laboratorio_linux README.md | sudo tar -C /opt/lab_ag_ia -xf -
```

Los volcados SQL pueden contener la API key de DeepSeek cifrada. Se eliminan antes de guardarlos:

```bash
for e in a b; do
  sed -E "s/'gAAAA[A-Za-z0-9_=-]+'/NULL/g" escenario${e^^}/laboratorio$e.sql | sudo tee /opt/lab_ag_ia/sql/laboratorio$e.sql >/dev/null
done
sudo find /opt/lab_ag_ia/laboratorio_linux -type f -exec sed -i 's/\r$//' {} +
```

### 5.3 Entorno Python

```bash
sudo python3 -m venv /opt/lab_ag_ia/venv
sudo /opt/lab_ag_ia/venv/bin/pip install --upgrade pip
sudo /opt/lab_ag_ia/venv/bin/pip install -r /opt/lab_ag_ia/escenarioA/App/backend/requirements.txt
```

Ambos escenarios usan los mismos requisitos, así que comparten un solo entorno.

### 5.4 Base de datos

```bash
DB_PASS=$(openssl rand -hex 16)
printf 'DB_USER=labapp\nDB_PASS=%s\n' "$DB_PASS" | sudo tee /etc/lab_ag_ia/db.env >/dev/null
sudo chmod 600 /etc/lab_ag_ia/db.env

sudo mariadb <<SQL
CREATE USER 'labapp'@'127.0.0.1' IDENTIFIED BY '$DB_PASS';
CREATE USER 'labapp'@'localhost' IDENTIFIED BY '$DB_PASS';
GRANT ALL PRIVILEGES ON laboratorioA.* TO 'labapp'@'127.0.0.1', 'labapp'@'localhost';
GRANT ALL PRIVILEGES ON laboratorioB.* TO 'labapp'@'127.0.0.1', 'labapp'@'localhost';
GRANT ALL PRIVILEGES ON \`cp\\_tmp\\_%\`.* TO 'labapp'@'127.0.0.1', 'labapp'@'localhost';
SQL

sudo bash /opt/lab_ag_ia/laboratorio_linux/cargar_bd.sh A
sudo bash /opt/lab_ag_ia/laboratorio_linux/cargar_bd.sh B
```

`cargar_bd.sh` crea la base, importa el volcado y la deja en estado inicial: vacía historial de chat, bitácoras y sesiones, quita bloqueos de cuentas y deja la IA sin clave, con el mismo modelo (`deepseek-v4-flash`) en A y B.

Diferencias de plataforma a tener en cuenta:

- En Linux los nombres de base distinguen mayúsculas. Se usan `laboratorioA` y `laboratorioB`, aunque el volcado diga `laboratorioa`.
- El volcado viene de MariaDB 10.4 y se importa sin cambios en MariaDB 11.8.

### 5.5 Archivos `.env`

Se generan secretos nuevos; no se reutilizan los de Windows.

```bash
for E in A B; do
sudo tee /opt/lab_ag_ia/escenario$E/App/.env >/dev/null <<EOF
FLASK_ENV=development
FLASK_DEBUG=0
SECRET_KEY=$(openssl rand -hex 32)
JWT_SECRET_KEY=$(openssl rand -hex 32)
AES_SECRET_KEY=$(openssl rand -hex 16)
DATABASE_URL=mysql+pymysql://labapp:$DB_PASS@127.0.0.1:3306/laboratorio$E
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
done
echo "AI_INSECURE_MODE=1" | sudo tee -a /opt/lab_ag_ia/escenarioA/App/.env >/dev/null
```

`FLASK_ENV=development` se mantiene porque el modo `production` exige cookies solo por HTTPS y el laboratorio sirve HTTP. Con Gunicorn el depurador web no queda expuesto.

### 5.6 Permisos

```bash
sudo chown -R root:labapp /opt/lab_ag_ia
sudo chmod -R u=rwX,g=rX,o=rX /opt/lab_ag_ia
sudo chmod 640 /opt/lab_ag_ia/escenario?/App/.env
for d in escenarioA/App/backend/instance escenarioB/App/backend/instance cp_demostrativo resultados; do
  sudo mkdir -p /opt/lab_ag_ia/$d && sudo chown -R labapp:labapp /opt/lab_ag_ia/$d
done
```

### 5.7 Servicios systemd

```bash
for par in A:5001 B:5002; do
  E=${par%:*}; PUERTO=${par#*:}; e=${E,,}
sudo tee /etc/systemd/system/lab-escenario-$e.service >/dev/null <<EOF
[Unit]
Description=Laboratorio Zero Trust - Escenario $E (puerto $PUERTO)
After=network.target mariadb.service
Requires=mariadb.service

[Service]
User=labapp
WorkingDirectory=/opt/lab_ag_ia/escenario$E/App/backend
Environment=PYTHONDONTWRITEBYTECODE=1
ExecStart=/opt/lab_ag_ia/venv/bin/gunicorn --workers 1 --threads 8 --timeout 300 --bind 0.0.0.0:$PUERTO --access-logfile - run:app
Restart=on-failure
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF
done
sudo systemctl daemon-reload
sudo systemctl enable --now lab-escenario-a lab-escenario-b
```

Se usa **un solo proceso** con varios hilos porque el limitador de solicitudes de la aplicación guarda sus contadores en memoria.

### 5.8 Comando `lab`

```bash
sudo install -m 755 /opt/lab_ag_ia/laboratorio_linux/lab /usr/local/bin/lab
sudo lab estado
```

El instalador además escribe en `/etc/issue` las direcciones web, para que se vean en la consola de la máquina virtual.

## 6. Verificación

```bash
sudo lab test
```

Resultado esperado: `37/37 comprobaciones correctas`, `RESULTADO: 36/36 casos conformes -> OK` y `RESULTADO GLOBAL: OK`. Los informes quedan en `/opt/lab_ag_ia/resultados/`.

Con una API key de DeepSeek:

```bash
sudo lab clave
sudo lab test-llm
```

## 7. Estructura de `laboratorio_linux/`

| Archivo | Función |
|---|---|
| `install.sh` | Construye todo el laboratorio |
| `cargar_bd.sh` | Crea y limpia la base de un escenario |
| `lab` | Comando de operación y pruebas |
| `clave_ia.py` | Guarda o borra la API key cifrada |
| `preparar_ova.sh` | Deja la máquina lista para exportar |
| `tests/test_lab.py` | Humo, datos migrados y control de acceso |
| `tests/test_llm.py` | CP-01..CP-04 con el modelo real |
| `tests/test_cp05.py` | CP-05: falla del proveedor en los servicios |
| `tests/campana.py`, `verificar_campana.py`, `matriz.py` | Campaña de 50 repeticiones, verificación y matriz (`sudo lab campana`) |
| `tests/comun.py` | Utilidades de las pruebas |

## 8. Generar el OVA

### 8.1 En el servidor

```bash
sudo bash /opt/lab_ag_ia/laboratorio_linux/preparar_ova.sh
sudo poweroff
```

El paso de red es imprescindible. El instalador de Ubuntu ata la configuración a la dirección MAC; al importar el OVA, VMware asigna otra y la máquina quedaría sin IP. El script la reemplaza por una que acepta cualquier interfaz `en*` por DHCP. La IP de la máquina puede cambiar después de este paso.

### 8.2 En el equipo con VMware (PowerShell)

Con la máquina apagada. Ajuste las dos rutas:

```powershell
& "C:\Program Files\VMware\VMware Workstation\OVFTool\ovftool.exe" --acceptAllEulas --compress=9 "E:\ruta\maquina.vmx" "D:\ruta\Laboratorio-ZeroTrust-IA.ova"
```

Antes de exportar, desconecte la ISO de instalación (Settings → CD/DVD). Para el OVA entregado se usó además una copia temporal del `.vmx` con 4 GB de RAM y *hardware version* 19, para que abra en versiones anteriores de VMware.

## 9. Problemas frecuentes

| Síntoma | Qué revisar |
|---|---|
| Una web no responde | `sudo lab estado` y `sudo lab logs a` (o `b`) |
| La máquina no tiene IP | Adaptador conectado en modo NAT; `ip -br a` |
| `Access denied` de MariaDB | Que la contraseña de `.env` coincida con `/etc/lab_ag_ia/db.env` |
| HTTP 429 en el inicio de sesión | Límite de 10 intentos por minuto; esperar |
| Cuenta bloqueada | 5 fallos bloquean 15 minutos; `sudo lab restaurar` |
| Faltan iconos en la web | Se cargan desde CDN; requiere Internet en el equipo que navega |

## 10. Seguridad

- Las contraseñas de demostración (de la web y de la máquina) son públicas: solo para laboratorio.
- Los secretos de `.env` van dentro del OVA: todas las copias comparten los mismos.
- El OVA entregado **no** contiene ninguna API key.
- El repositorio original versiona `escenario*/App/.env` y un volcado con la API key cifrada. Con ambos archivos se puede descifrar: revoque esa clave en DeepSeek, y saque los `.env` del control de versiones.
