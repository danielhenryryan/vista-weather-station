#!/bin/bash
# Vista weather station installer. Run on the Pi, from this folder:  bash install.sh
# Safe to run again after copying a newer version of the code.
set -e
cd "$(dirname "$0")"
DIR="$(pwd)"
USER_NAME="$(id -un)"

if [ "$USER_NAME" = "root" ]; then
    echo "Run this as your normal user (no sudo): it asks for sudo itself where needed."
    exit 1
fi
if ! command -v nmcli >/dev/null; then
    echo "NetworkManager (nmcli) is missing. Vista needs Raspberry Pi OS Bookworm or newer."
    exit 1
fi

echo "== Installing packages (a few minutes on a Pi Zero) =="
sudo apt-get update
sudo apt-get install -y python3-pil python3-flask python3-requests python3-gpiozero python3-lgpio python3-spidev dnsmasq-base

echo "== Turning on SPI =="
sudo raspi-config nonint do_spi 0

echo "== Letting the service change Wi-Fi =="
# The hotspot and "join network" steps run nmcli through sudo without a password prompt.
NMCLI="$(command -v nmcli)"
echo "${USER_NAME} ALL=(root) NOPASSWD: ${NMCLI}" | sudo tee /etc/sudoers.d/vista-nmcli.tmp >/dev/null
sudo chmod 440 /etc/sudoers.d/vista-nmcli.tmp
if sudo visudo -cf /etc/sudoers.d/vista-nmcli.tmp >/dev/null; then
    sudo mv /etc/sudoers.d/vista-nmcli.tmp /etc/sudoers.d/vista-nmcli
else
    sudo rm -f /etc/sudoers.d/vista-nmcli.tmp
    echo "Could not install the sudo rule; Wi-Fi setup from the station may not work."
fi

echo "== Installing the update guard =="
# Runs before each start and puts the previous version back if an update will not start.
sudo install -D -m 755 tools/update_guard.sh /usr/local/lib/vista/update_guard.sh

echo "== Installing the service =="
sudo tee /etc/systemd/system/vista.service >/dev/null <<UNIT
[Unit]
Description=Vista weather station
After=network.target NetworkManager.service

[Service]
User=${USER_NAME}
SupplementaryGroups=spi gpio systemd-journal
WorkingDirectory=${DIR}
ExecStartPre=-/usr/local/lib/vista/update_guard.sh ${DIR}
ExecStart=/usr/bin/python3 -m vista
Environment=PYTHONUNBUFFERED=1
AmbientCapabilities=CAP_NET_BIND_SERVICE
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
UNIT
sudo systemctl daemon-reload
sudo systemctl enable vista.service
sudo systemctl restart vista.service

echo
echo "Done. The screen should light up in a few seconds."
echo "Settings page:  http://$(hostname).local   or   http://$(hostname -I | awk '{print $1}')"
echo "Logs:           journalctl -u vista -f"
echo "Bench test:     sudo systemctl stop vista && python3 tools/hardware_test.py"
