#!/bin/bash
# Optional: DS3231 real-time clock, so the time is right at power-on with no Wi-Fi.
# Vista runs fine without it. Run once on the Pi after wiring the module:  bash tools/setup_rtc.sh
#
# Wiring (physical pins): VCC -> 17 (3.3V), GND -> 9, SDA -> 3 (GPIO2), SCL -> 5 (GPIO3).
# Power it from 3.3V, not 5V: the common ZS-042 board trickle-charges its coin cell from VCC,
# which is only safe for a plain CR2032 at 3.3V.
set -e
CONFIG=/boot/firmware/config.txt
[ -f "$CONFIG" ] || CONFIG=/boot/config.txt

echo "== Packages =="
sudo apt-get update
sudo apt-get install -y util-linux-extra i2c-tools

echo "== Turning on I2C and the DS3231 driver =="
sudo raspi-config nonint do_i2c 0
if ! grep -q "^dtoverlay=i2c-rtc,ds3231" "$CONFIG"; then
    echo "dtoverlay=i2c-rtc,ds3231" | sudo tee -a "$CONFIG" >/dev/null
fi

echo "== Boot and shutdown hooks =="
# At boot: take the time from the clock chip, but only if it is ahead of what the Pi already
# believes (a chip that was never set says the year 2000). At shutdown: store the time in it.
sudo tee /usr/local/sbin/vista-rtc >/dev/null <<'SCRIPT'
#!/bin/sh
[ -e /dev/rtc0 ] || exit 0
case "$1" in
    load)
        rtc=$(date -d "$(hwclock --get 2>/dev/null)" +%s 2>/dev/null) || exit 0
        [ "$rtc" -gt "$(date +%s)" ] && hwclock --hctosys
        ;;
    save)
        # only store a time that came from the internet, or one that is later than the chip's
        rtc=$(date -d "$(hwclock --get 2>/dev/null)" +%s 2>/dev/null) || rtc=0
        if timedatectl show -p NTPSynchronized --value 2>/dev/null | grep -q yes || [ "$(date +%s)" -gt "$rtc" ]; then
            hwclock --systohc
        fi
        ;;
esac
exit 0
SCRIPT
sudo chmod 755 /usr/local/sbin/vista-rtc
sudo tee /etc/systemd/system/vista-rtc.service >/dev/null <<'UNIT'
[Unit]
Description=Vista: keep time with the DS3231 clock
Before=vista.service

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/local/sbin/vista-rtc load
ExecStop=/usr/local/sbin/vista-rtc save

[Install]
WantedBy=multi-user.target
UNIT
sudo systemctl daemon-reload
sudo systemctl enable vista-rtc.service

echo
echo "Done. Now:  sudo reboot"
echo "After the reboot, with Wi-Fi connected so the Pi has the right time:"
echo "    sudo i2cdetect -y 1        # address 68 should show as UU"
echo "    sudo hwclock --systohc     # store the time in the clock chip (first time only)"
echo "    sudo hwclock --get         # read it back"
