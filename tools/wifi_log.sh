#!/bin/bash
# Shows what happened to Wi-Fi, for when the setup hotspot or joining a network goes wrong.
# Run on the Pi after it is back on your network:   bash tools/wifi_log.sh
# To send it to someone:                            bash tools/wifi_log.sh > wifi-report.txt
# Network names nearby appear in the output; Wi-Fi passwords do not.
cd "$(dirname "$0")/.."

echo "===== Saved while the hotspot was up (wifi-debug.log) ====="
if [ -f wifi-debug.log ]; then
    cat wifi-debug.log
else
    echo "No saved log yet. It is written a few seconds after the hotspot starts."
fi

echo
echo "===== Now ====="
echo "-- system --"
grep PRETTY_NAME /etc/os-release
uname -r
nmcli --version
(wpa_supplicant -v 2>/dev/null || /usr/sbin/wpa_supplicant -v 2>/dev/null) | head -1
echo "-- Wi-Fi country --"
(iw reg get 2>/dev/null || /usr/sbin/iw reg get 2>/dev/null) | head -4
echo "-- radio switches --"
(rfkill list 2>/dev/null || /usr/sbin/rfkill list 2>/dev/null)
echo "-- dnsmasq (hands out addresses on the hotspot) --"
command -v dnsmasq || ls /usr/sbin/dnsmasq 2>/dev/null || echo "dnsmasq is MISSING: run  sudo apt-get install -y dnsmasq-base"
echo "-- Wi-Fi device --"
nmcli -f GENERAL.STATE,GENERAL.CONNECTION,IP4.ADDRESS device show wlan0 2>&1
echo "-- saved connections --"
nmcli -f NAME,TYPE,AUTOCONNECT connection show 2>&1
echo "-- this boot: NetworkManager, wpa_supplicant, kernel Wi-Fi lines --"
journalctl -b --no-pager -o short-precise -n 300 _COMM=NetworkManager + _COMM=wpa_supplicant + _COMM=dnsmasq 2>&1
journalctl -b -k --no-pager -o short-precise 2>&1 | grep -iE "brcm|wlan|cfg80211|ieee80211" | tail -60
