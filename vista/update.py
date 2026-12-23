"""Install a newer version, keeping the old one to fall back on.

A new version is the latest release of the public GitHub repository (check, fetch). There is no
way to upload one from the settings page: testing a version runs its code, so it must only ever
come from the repository. The steps:

    stage(file)   unpack into .update/staging and test it there (nothing live changes)
    install()     move the live code to .update/previous and the staged code into place
    confirm()     called once the new version has run for a while: the update is final

If the new version cannot start, the small guard script that systemd runs before every start
(tools/update_guard.sh, installed outside this folder by install.sh) counts the failed starts
and puts .update/previous back. An update replaces code only: it cannot add apt packages or
change the service file. For those, copy the folder over and run install.sh again.
"""
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import zipfile

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))     # the install folder
ITEMS = ["vista", "tools", "README.md", "install.sh", "VERSION"]       # keep in step with update_guard.sh
STATE = os.path.join(ROOT, ".update")
STAGING, PREVIOUS = os.path.join(STATE, "staging"), os.path.join(STATE, "previous")
PENDING, STARTS, FAILED = (os.path.join(STATE, n) for n in ("pending", "starts", "failed"))
MAX_BYTES, MAX_FILES = 40 * 1024 * 1024, 600
REPO = "danielhenryryan/vista-weather-station"                          # releases here are the updates
LATEST = "https://api.github.com/repos/%s/releases/latest" % REPO
AGENT = {"User-Agent": "vista-weather-station", "Accept": "application/vnd.github+json"}


class UpdateError(Exception):
    pass


def version(root=ROOT):
    try:
        with open(os.path.join(root, "VERSION")) as f:
            return f.read().strip()[:20] or "dev"
    except OSError:
        return "dev"


def _num(v):
    return tuple(int(n) for n in re.findall(r"\d+", str(v))[:4])


def check():
    """Look up the latest release. Returns {"version", "newer", "zip"}, or None if there is none."""
    r = requests.get(LATEST, headers=AGENT, timeout=15)
    if r.status_code == 404:
        return None
    r.raise_for_status()
    j = r.json()
    tag = str(j.get("tag_name") or "").lstrip("vV")[:20]
    if not tag or not j.get("zipball_url"):
        return None
    return {"version": tag, "newer": _num(tag) > _num(version()), "zip": j["zipball_url"]}


def fetch(url):
    """Download a release zip and stage it. Returns its version."""
    if not url.startswith("https://api.github.com/repos/%s/" % REPO):
        raise UpdateError("Unexpected download address")
    os.makedirs(STATE, exist_ok=True)
    path = os.path.join(STATE, "download.zip")
    try:
        with requests.get(url, headers=AGENT, timeout=30, stream=True) as r:
            r.raise_for_status()
            size = 0
            with open(path, "wb") as f:
                for chunk in r.iter_content(65536):
                    size += len(chunk)
                    if size > MAX_BYTES:
                        raise UpdateError("The download is too large")
                    f.write(chunk)
        with open(path, "rb") as f:
            return stage(f)
    finally:
        if os.path.exists(path):
            os.remove(path)


def _unpack(fileobj, dest):
    try:
        z = zipfile.ZipFile(fileobj)
    except zipfile.BadZipFile:
        raise UpdateError("That is not a zip file")
    infos = [i for i in z.infolist() if not i.is_dir()]
    if len(infos) > MAX_FILES or sum(i.file_size for i in infos) > MAX_BYTES:
        raise UpdateError("The zip is too large")
    names = [i.filename.replace("\\", "/") for i in infos]
    # zips made by GitHub or Finder wrap everything in one folder: look inside it
    prefix = ""
    if "vista/__main__.py" not in names:
        tops = {n.split("/", 1)[0] for n in names}
        if len(tops) == 1 and (tops.pop() + "/vista/__main__.py") in names:
            prefix = names[0].split("/", 1)[0] + "/"
    for info, name in zip(infos, names):
        if not name.startswith(prefix):
            continue
        rel = name[len(prefix):]
        parts = rel.split("/")
        if not rel or rel.startswith("/") or ".." in parts or ":" in parts[0]:
            raise UpdateError("The zip has an unsafe path")
        if stat.S_ISLNK(info.external_attr >> 16):
            raise UpdateError("The zip has a link in it")
        if parts[0] not in ITEMS:
            continue                        # only the files a release is made of
        target = os.path.join(dest, *parts)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with z.open(info) as src, open(target, "wb") as out:
            shutil.copyfileobj(src, out)


def stage(fileobj):
    """Unpack and test an update. Returns its version. Raises UpdateError with a short reason."""
    shutil.rmtree(STAGING, ignore_errors=True)
    os.makedirs(STAGING)
    try:
        _unpack(fileobj, STAGING)
        for need in ("vista/__main__.py", "vista/app.py", "VERSION"):
            if not os.path.isfile(os.path.join(STAGING, need)):
                raise UpdateError("Not a Vista update (no %s)" % need)
        try:
            p = subprocess.run([sys.executable, "-m", "vista", "--selfcheck"], cwd=STAGING,
                               capture_output=True, text=True, timeout=180)
        except subprocess.TimeoutExpired:
            raise UpdateError("The new version did not finish its self-check")
        if p.returncode != 0:
            print("Update self-check failed:\n" + p.stdout + p.stderr)
            raise UpdateError("The new version failed its self-check")
        return version(STAGING)
    except Exception:
        shutil.rmtree(STAGING, ignore_errors=True)
        raise


def staged():
    return version(STAGING) if os.path.isfile(os.path.join(STAGING, "vista", "__main__.py")) else None


def discard():
    shutil.rmtree(STAGING, ignore_errors=True)


def install():
    """Swap the staged version in. The caller must then exit so the service restarts."""
    new = staged()
    if not new:
        raise UpdateError("No update is waiting")
    old = version()
    shutil.rmtree(PREVIOUS, ignore_errors=True)
    os.makedirs(PREVIOUS)
    for name in (STARTS, FAILED):
        if os.path.exists(name):
            os.remove(name)
    with open(PENDING, "w") as f:           # written first: from here on the guard can undo it
        json.dump({"from": old, "to": new}, f)
    for item in ITEMS:
        live, keep, fresh = os.path.join(ROOT, item), os.path.join(PREVIOUS, item), os.path.join(STAGING, item)
        if os.path.exists(live):
            os.rename(live, keep)
        if os.path.exists(fresh):
            os.rename(fresh, live)
    for script in ("install.sh",):
        path = os.path.join(ROOT, script)
        if os.path.exists(path):
            os.chmod(path, 0o755)
    shutil.rmtree(STAGING, ignore_errors=True)
    return old, new


def pending():
    return os.path.exists(PENDING)


def confirm():
    """The running version is healthy: make a pending update final."""
    for name in (PENDING, STARTS):
        try:
            os.remove(name)
        except OSError:
            pass


def failed():
    """Text left by the guard when it had to go back to the previous version, else None."""
    try:
        with open(FAILED) as f:
            return f.read().strip()[:120] or None
    except OSError:
        return None
