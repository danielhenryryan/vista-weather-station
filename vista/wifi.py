"""Wi-Fi helpers built on NetworkManager's nmcli (standard on Raspberry Pi OS Bookworm and later)."""
import shutil
import socket
import subprocess
import time

IFACE = "wlan0"
AP_NAME = "vista-setup"          # NetworkManager connection name
AP_SSID = "Vista-Setup"
AP_PASS = "vistasetup"           # WPA2 needs 8+ characters
AP_ADDR = "10.42.0.1"            # NetworkManager's hotspot address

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


def hotspot_start():
    _run(["connection", "delete", AP_NAME], sudo=True)
    code, out = _run(["device", "wifi", "hotspot", "ifname", IFACE, "con-name", AP_NAME,
                      "ssid", AP_SSID, "password", AP_PASS], sudo=True)
    if code == 0:   # never come back up as a hotspot by itself after a reboot
        _run(["connection", "modify", AP_NAME, "connection.autoconnect", "no"], sudo=True)
    return code == 0, out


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


def saved():
    """{ssid: connection name} for every stored Wi-Fi network except the setup hotspot."""
    out = {}
    code, text = _run(["-t", "-f", "NAME,TYPE", "connection", "show"], sudo=True)
    if code != 0:
        return out
    for line in text.splitlines():
        f = _split(line)
        if len(f) >= 2 and f[1] == "802-11-wireless" and f[0] != AP_NAME:
            code, ssid = _run(["-g", "802-11-wireless.ssid", "connection", "show", f[0]], sudo=True)
            if code == 0 and ssid.strip():
                out[ssid.strip()] = f[0]
    return out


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


def join(ssid, password):
    """Join a network. Returns (ok, message)."""
    hotspot_stop()
    _wait_visible(ssid)        # try anyway if it never shows up: nmcli gives the error message
    # an old profile with the same name (say, after a password change) makes nmcli reuse stale settings
    _run(["connection", "delete", "id", ssid], sudo=True)
    args = ["device", "wifi", "connect", ssid, "ifname", IFACE]
    if password:
        args += ["password", password]
    code, out = _run(args, sudo=True, timeout=75)
    if code != 0:
        _run(["connection", "delete", "id", ssid], sudo=True)   # do not keep a profile that failed
    return code == 0, out[-200:]
