"""Wi-Fi helpers built on NetworkManager's nmcli (standard on Raspberry Pi OS Bookworm and later)."""
import os
import secrets
import shutil
import socket
import subprocess
import time

IFACE = "wlan0"
AP_NAME = "vista-setup"          # NetworkManager connection name
AP_SSID = "Vista-Setup"
AP_PASS = ""                     # set by hotspot_start, shown on the station's screen
AP_LETTERS = "abcdefghjknprstuvxyz"      # no look-alikes (i l o q) or wide letters (m w)
AP_ADDR = "10.42.0.1"            # NetworkManager's hotspot address
AP_CHANNEL = "6"                 # 2.4 GHz, allowed in every country

HAVE_NM = shutil.which("nmcli") is not None


def _run(args, sudo=False, timeout=45):
    if not HAVE_NM:
        return 1, ""
    cmd = (["sudo", "-n"] if sudo else []) + ["nmcli"] + list(args)
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout + p.stderr).strip()
    except Exception as e:
        return 1, str(e)


def _split(line):
    """Split one line of `nmcli -t` output on unescaped colons."""
    out, cur, esc = [], "", False
    for ch in line:
        if esc:
            cur += ch; esc = False
        elif ch == "\\":
            esc = True
        elif ch == ":":
            out.append(cur); cur = ""
        else:
            cur += ch
    out.append(cur)
    return out


def hostname():
    """The name this Pi answers to on the home network, e.g. vista.local."""
    return socket.gethostname().split(".")[0] + ".local"


def ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        addr = s.getsockname()[0]
        s.close()
        return addr
    except Exception:
        return None


def _device():
    """(state number, connection name) of the Wi-Fi interface. 100 = fully connected."""
    code, out = _run(["-t", "-f", "GENERAL.STATE,GENERAL.CONNECTION", "device", "show", IFACE])
    state, name = 0, None
    if code == 0:
        for line in out.splitlines():
            key, _, val = line.partition(":")
            val = val.strip()
            if key == "GENERAL.STATE":
                try:
                    state = int(val.split()[0])
                except (ValueError, IndexError):
                    pass
            elif key == "GENERAL.CONNECTION" and val and val != "--":
                name = val
    return state, name


def current():
    """Name of the Wi-Fi connection in use, or None."""
    return _device()[1]


def connected():
    """True when joined to a real network (still trying, or the setup hotspot, does not count)."""
    state, name = _device()
    return state == 100 and bool(name) and name != AP_NAME


def scan(rescan=True):
    code, out = _run(["-t", "-f", "SSID,SIGNAL,SECURITY", "device", "wifi", "list", "ifname", IFACE,
                      "--rescan", "yes" if rescan else "no"], sudo=True)
    best = {}
    if code == 0:
        for line in out.splitlines():
            f = _split(line)
            if len(f) >= 3 and f[0] and f[0] != AP_SSID:
                sig = int(f[1] or 0)
                if sig > best.get(f[0], (-1, False))[0]:
                    best[f[0]] = (sig, f[2] not in ("", "--"))
    return [{"ssid": k, "signal": v[0], "secure": v[1]}
            for k, v in sorted(best.items(), key=lambda kv: -kv[1][0])][:15]


def hotspot_start(keep_password=False):
    """Start the setup hotspot. Returns (ok, message).

    Each start gets a new random password in AP_PASS. keep_password reuses the last one, so a phone
    that was just on the hotspot can come back to it after a failed join.

    The profile is spelled out instead of using `nmcli device wifi hotspot`: that shortcut leaves
    the security settings to NetworkManager's defaults, and phones (iPhones above all) often
    refuse to join the result. This is plain WPA2: AES only, protected management frames off,
    no WPS, on a fixed 2.4 GHz channel."""
    global AP_PASS
    if not (keep_password and AP_PASS):
        AP_PASS = "".join(secrets.choice(AP_LETTERS) for _ in range(10))
    _run(["connection", "delete", AP_NAME], sudo=True)
    code, out = _run(["connection", "add", "type", "wifi", "ifname", IFACE, "con-name", AP_NAME,
                      "autoconnect", "no",      # never come back up as a hotspot after a reboot
                      "ssid", AP_SSID,
                      "802-11-wireless.mode", "ap",
                      "802-11-wireless.band", "bg",
                      "802-11-wireless.channel", AP_CHANNEL,
                      "802-11-wireless-security.key-mgmt", "wpa-psk",
                      "802-11-wireless-security.proto", "rsn",
                      "802-11-wireless-security.pairwise", "ccmp",
                      "802-11-wireless-security.group", "ccmp",
                      "802-11-wireless-security.pmf", "disable",
                      "802-11-wireless-security.wps-method", "disabled",
                      "802-11-wireless-security.psk", AP_PASS,
                      "ipv4.method", "shared",
                      "ipv6.method", "disabled"], sudo=True)
    if code == 0:
        code, out = _run(["connection", "up", AP_NAME, "ifname", IFACE], sudo=True, timeout=60)
    if code != 0:
        # an older NetworkManager may not know one of the settings above: fall back to its own hotspot
        _run(["connection", "delete", AP_NAME], sudo=True)
        code, out2 = _run(["device", "wifi", "hotspot", "ifname", IFACE, "con-name", AP_NAME,
                           "ssid", AP_SSID, "password", AP_PASS], sudo=True)
        if code == 0:
            _run(["connection", "modify", AP_NAME, "connection.autoconnect", "no",
                  "802-11-wireless-security.pmf", "disable"], sudo=True)
        else:
            out = out2 or out
    return code == 0, out


def save_log(path, note=""):
    """Write this boot's Wi-Fi log lines to a file. The system journal is kept in memory on
    current Raspberry Pi OS and SSH drops while the hotspot is up, so this is the only record
    left after a power cycle. Read it with tools/wifi_log.sh."""
    parts = ["Vista Wi-Fi log, saved " + time.strftime("%Y-%m-%d %H:%M:%S") + (" (" + note + ")" if note else "")]
    for title, cmd in (
        ("Wi-Fi device", ["nmcli", "-f", "GENERAL,IP4", "device", "show", IFACE]),
        ("Hotspot profile", ["sudo", "-n", "nmcli", "-f",
                             "802-11-wireless,802-11-wireless-security,ipv4.method", "connection", "show", AP_NAME]),
        ("NetworkManager, wpa_supplicant and kernel", ["journalctl", "-b", "--no-pager", "-o", "short-precise",
                                                       "-n", "600", "_COMM=NetworkManager", "+",
                                                       "_COMM=wpa_supplicant", "+", "_COMM=dnsmasq", "+",
                                                       "_TRANSPORT=kernel"]),
    ):
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
            text = (p.stdout + p.stderr).strip()
        except Exception as e:
            text = "could not run: " + str(e)
        parts.append("\n== " + title + " ==\n" + (text or "(nothing)"))
    try:
        with open(path, "w") as f:
            f.write("\n".join(parts) + "\n")
            f.flush()
            os.fsync(f.fileno())
        return True
    except OSError:
        return False


def hotspot_stop():
    _run(["connection", "down", AP_NAME], sudo=True)


def _wait_visible(ssid, seconds=20):
    """After leaving hotspot mode the radio needs a few seconds before it lists networks again."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        _run(["device", "wifi", "rescan", "ifname", IFACE], sudo=True, timeout=20)
        time.sleep(3)
        if any(n["ssid"] == ssid for n in scan(rescan=False)):
            return True
    return False


def _profiles():
    """[(connection name, ssid)] for every stored Wi-Fi network except the setup hotspot.
    The name is not always the network name: a network set up when the card was written can be
    stored as "preconfigured" or "netplan-wlan0-<name>"."""
    out = []
    code, text = _run(["-t", "-f", "NAME,TYPE", "connection", "show"], sudo=True)
    if code != 0:
        return out
    for line in text.splitlines():
        f = _split(line)
        if len(f) >= 2 and f[1] == "802-11-wireless" and f[0] != AP_NAME:
            code, ssid = _run(["-g", "802-11-wireless.ssid", "connection", "show", f[0]], sudo=True)
            if code == 0 and ssid.strip():
                out.append((f[0], ssid.strip()))
    return out


def saved():
    """{ssid: connection name} for every stored Wi-Fi network except the setup hotspot."""
    return {ssid: name for name, ssid in reversed(_profiles())}


def rejoin_saved():
    """While the hotspot is up: if a stored network is back in range, return to it.
    Returns True when connected. Leaves the hotspot alone when nothing known is in range."""
    known = saved()
    if not known:
        return False
    seen = [n["ssid"] for n in scan()]
    for ssid in seen:
        if ssid in known:
            hotspot_stop()
            code, _ = _run(["connection", "up", known[ssid], "ifname", IFACE], sudo=True, timeout=60)
            if code == 0:
                return True
            _run(["connection", "up", AP_NAME], sudo=True)      # back to setup mode
            return False
    return False


def _why(out):
    """A short reason, for the 128 pixel screen, from nmcli's error text."""
    low = out.lower()
    if "secrets were required" in low or "psk" in low or "password" in low or "(7)" in low:
        return "Wrong password?"
    if "no network with ssid" in low or "not found" in low or "(53)" in low:
        return "Network not found"
    if "timeout" in low or "timed out" in low:
        return "Took too long"
    return "Could not join"


def _key_mgmt(ssid, password):
    """NetworkManager's key-mgmt value for a network, from what the scan says about it.
    None = open network. Raises ValueError for a kind this station cannot join."""
    sec = None
    code, out = _run(["-t", "-f", "SSID,SECURITY", "device", "wifi", "list", "ifname", IFACE,
                      "--rescan", "no"], sudo=True)
    if code == 0:
        for line in out.splitlines():
            f = _split(line)
            if len(f) >= 2 and f[0] == ssid:
                sec = f[1].strip()
                if sec not in ("", "--"):
                    break               # the same name can be listed twice; prefer a secured entry
    if sec is None:                     # not in the list (hidden, or just out of range): go by the password
        return "wpa-psk" if password else None
    if sec in ("", "--"):
        return None
    if "802.1X" in sec:
        raise ValueError("Work/school Wi-Fi")
    if "WPA3" in sec and "WPA2" not in sec and "WPA1" not in sec:
        return "sae"
    return "wpa-psk"


def _on(name, seconds=15):
    """True once the Wi-Fi device is fully connected using the profile called `name`."""
    end = time.monotonic() + seconds
    while True:
        state, cur = _device()
        if state == 100 and cur == name:
            return True
        if time.monotonic() >= end:
            return False
        time.sleep(1)


def join(ssid, password):
    """Join a network. Returns (ok, short reason, nmcli's own message).

    A network the station already knows is never thrown away before the new attempt works:
    the attempt goes into a profile of its own, and only replaces the old one on success.
    If it fails and the old profile is for the same network, the station goes back to it.

    The profile is written out with `connection add`, security type included. The shortcut
    `nmcli device wifi connect` fails on current Raspberry Pi OS with "key-mgmt: property is
    missing" when it meets an existing profile for the network."""
    profiles = _profiles()
    old = [name for name, s in profiles if s == ssid]
    taken = {name for name, _ in profiles} | {AP_NAME}
    # Disconnecting the device (not just the hotspot profile) also stops NetworkManager from
    # bringing a saved network up by itself in the middle of this.
    _run(["device", "disconnect", IFACE], sudo=True)
    _wait_visible(ssid)        # try anyway if it never shows up: nmcli gives the error message

    if old and not password:   # already known and nothing new to try: just use it
        code, out = _run(["--wait", "60", "connection", "up", "id", old[0], "ifname", IFACE], sudo=True, timeout=75)
        ok = code == 0 and _on(old[0])
        return ok, "" if ok else _why(out), out[-300:]

    try:
        km = _key_mgmt(ssid, password)
    except ValueError as e:
        if old:
            _run(["--wait", "45", "connection", "up", "id", old[0], "ifname", IFACE], sudo=True, timeout=60)
        return False, str(e), "not supported: " + str(e)
    if km and not password:
        return False, "Needs a password", "secured network, no password given"

    name = ssid
    while name in taken:
        name += " (new)"
    args = ["connection", "add", "type", "wifi", "ifname", IFACE, "con-name", name, "ssid", ssid,
            "connection.autoconnect", "yes", "connection.autoconnect-priority", "10"]
    if km:
        args += ["802-11-wireless-security.key-mgmt", km, "802-11-wireless-security.psk", password]
    code, out = _run(args, sudo=True)
    if code == 0:
        # Bringing up this exact profile means success is about the new password, not an old one.
        code, out = _run(["--wait", "60", "connection", "up", "id", name, "ifname", IFACE], sudo=True, timeout=75)
        if code == 0 and not _on(name):
            code, out = 1, "connected, but not for long: " + out
    if code != 0:
        _run(["connection", "delete", "id", name], sudo=True)   # do not keep a profile that failed
        if old:                                                 # the one that worked before is untouched
            _run(["--wait", "45", "connection", "up", "id", old[0], "ifname", IFACE], sudo=True, timeout=60)
        return False, _why(out), out[-300:]
    # It works: drop older profiles for this network. One that came from the card's first-boot
    # settings can reappear after a restart, which is why the new one has the higher priority.
    gone = [_run(["connection", "delete", "id", o], sudo=True)[0] == 0 for o in old]
    if name != ssid and all(gone):
        _run(["connection", "modify", "id", name, "connection.id", ssid], sudo=True)
    return True, "", out[-300:]
