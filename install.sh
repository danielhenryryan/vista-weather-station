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
sudo apt-get install -y python3-pil python3-flask python3-requests python3-gpiozero python3-lgpio python3-spidev dnsmasq-base unattended-upgrades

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

echo "== Turning on automatic security updates =="
# Debian's security and stable fixes only. Raspberry Pi's own packages (kernel, firmware, boot files)
# are left alone: they mix fixes with new features, and a power cut in the middle of one could leave
# the Pi unable to start. "Raspbian" is where the 32-bit system gets the same fixes from.
sudo tee /etc/apt/apt.conf.d/60vista-updates >/dev/null <<'APT'
APT::Periodic::Enable "1";
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
APT::Periodic::AutocleanInterval "7";

#clear Unattended-Upgrade::Allowed-Origins;
#clear Unattended-Upgrade::Origins-Pattern;
Unattended-Upgrade::Origins-Pattern {
    "origin=Debian,codename=${distro_codename},label=Debian";
    "origin=Debian,codename=${distro_codename}-security,label=Debian-Security";
    "origin=Raspbian,codename=${distro_codename},label=Raspbian";
};

// Nobody is there to answer a question about a changed settings file: keep the one in use.
Dpkg::Options { "--force-confdef"; "--force-confold"; };

// A fix only takes effect once the programs using it restart, so after any update restart the
// Pi, at night. Unplugging it before then does the same job: the mark is gone after a restart.
DPkg::Post-Invoke { "touch /run/reboot-required || true"; };
Unattended-Upgrade::Automatic-Reboot "true";
Unattended-Upgrade::Automatic-Reboot-Time "04:30";
APT
# Download and install at night too. A time missed while unplugged is made up after the next start.
for timer in "apt-daily 01:00" "apt-daily-upgrade 02:30"; do
    set -- $timer
    sudo mkdir -p "/etc/systemd/system/$1.timer.d"
    sudo tee "/etc/systemd/system/$1.timer.d/vista.conf" >/dev/null <<TIMER
[Timer]
OnCalendar=
OnCalendar=*-*-* $2
RandomizedDelaySec=30min
Persistent=true
TIMER
done

echo "== Installing the update guard =="
# Runs before each start and puts the previous version back if an update will not start.
sudo install -D -m 755 tools/update_guard.sh /usr/local/lib/vista/update_guard.sh

echo "== Installing the power-on animation =="
# Plays from early in the Pi's own boot until Vista is ready. It runs as root, before the card is
# writable, so it is a separate copy that updates cannot replace, with its pictures drawn in advance.
FRAMES="$(mktemp)"
python3 -m vista.splash "$FRAMES"
sudo install -D -m 755 tools/boot_splash.py /usr/local/lib/vista/boot_splash.py
sudo install -m 644 "$FRAMES" /usr/local/lib/vista/boot_splash.bin
rm -f "$FRAMES"
sudo tee /etc/systemd/system/vista-splash.service >/dev/null <<UNIT
[Unit]
Description=Vista power-on animation
DefaultDependencies=no
Conflicts=shutdown.target
Before=shutdown.target

[Service]
ExecStartPre=-/sbin/modprobe -a spi_bcm2835 spidev
ExecStart=/usr/bin/python3 -I -S -B /usr/local/lib/vista/boot_splash.py

[Install]
WantedBy=sysinit.target
UNIT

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
sudo systemctl enable vista.service vista-splash.service
sudo systemctl enable apt-daily.timer apt-daily-upgrade.timer
sudo systemctl restart apt-daily.timer apt-daily-upgrade.timer
sudo systemctl restart vista.service

echo
echo "Done. The screen should light up in a few seconds."
echo "Settings page:  http://$(hostname).local   or   http://$(hostname -I | awk '{print $1}')"
echo "Night updates:  between 1:00 and 4:30 on the Pi's own clock, now $(date '+%H:%M %Z')"
echo "Logs:           journalctl -u vista -f"
echo "Bench test:     sudo systemctl stop vista && python3 tools/hardware_test.py"
