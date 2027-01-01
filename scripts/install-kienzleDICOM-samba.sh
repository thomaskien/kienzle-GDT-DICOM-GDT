#!/bin/bash
# Linux-Server, Debian/Ubuntu. Keine interaktive Einrichtung.
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C.UTF-8
umask 022
app=kienzle-gdt-dicom-gdt
usage() {
    cat <<'HELP'
sudo kienzle-dicom-samba
Installiert Samba und richtet \\SERVER\kienzleDICOM mit export und import ein.
Im Debian-Paket enthalten. Für die einmalige Einrichtung nach der Paketinstallation.
Alle erreichbaren Gäste können die Austauschdateien lesen, ändern und löschen.
Die Freigabe setzt keinen Netzfilter. DICOM und Firewall bleiben unverändert.
Nur auf einem abgeschotteten Server einsetzen.
HELP
}
fail() { printf 'Fehler: %s\n' "$*" >&2; exit 1; }
if (($#)); then
    usage
    [[ $# == 1 && ( $1 == --help || $1 == -h ) ]] && exit 0
    exit 2
fi
((EUID == 0)) || fail "Auf dem Linux-Server mit sudo kienzle-dicom-samba ausführen."
[[ -d /run/systemd/system ]] || fail "Ein laufendes systemd wird benötigt."
command -v apt-get >/dev/null || fail "Debian bzw. Ubuntu erforderlich."
exec 9>/run/kienzle-dicom-samba-install.lock
flock -n 9 || fail "Das Skript wird bereits ausgeführt."
printf '%s\n' 'Achtung: SMB-Gäste aus allen erreichbaren Netzen können lesen, ändern und löschen.' >&2
packages=()
[[ -x /usr/bin/$app ]] || fail "Zuerst das Paket $app installieren."
for p in samba samba-common-bin smbclient; do
    [[ $(dpkg-query -W -f='${db:Status-Status}' "$p" 2>/dev/null || :) == installed ]] || packages+=("$p")
done
if ((${#packages[@]})); then
    export DEBIAN_FRONTEND=noninteractive
    apt-get update
    apt-get install -y --no-install-recommends --no-remove "${packages[@]}"
fi
umask 077
/usr/bin/python3 -I - <<'PY'
from pathlib import Path
import json
import os
import pwd
import re
import shutil
import stat
import subprocess as sp
import sys
import tempfile
try:
    import tomllib
except ImportError:
    import tomli as tomllib

APP = "kienzle-gdt-dicom-gdt"
SHARE = "kienzleDICOM"
ROOT = Path("/srv/samba") / SHARE
CONF = Path("/etc/samba/smb.conf")
TOML = Path("/etc") / APP / "config.toml"
BEGIN, END = "# BEGIN kienzleDICOM managed", "# END kienzleDICOM managed"
svc = pwd.getpwnam(APP)
if not svc.pw_uid or not svc.pw_gid:
    sys.exit("Kein geeignetes Systemkonto für den GDT-Dienst.")
perms = dict(user=svc.pw_uid, group=svc.pw_gid, extra_groups=[])

def run(*cmd, **kw):
    return sp.run(cmd, check=True, **kw)

def active(unit):
    return sp.run(["systemctl", "is-active", "--quiet", unit]).returncode == 0

def param(path, key, section=None):
    cmd = ["testparm", "-s", "--parameter-name="+key]
    if section:
        cmd.append("--section-name="+section)
    return run(*cmd, str(path), stdout=sp.PIPE, stderr=sp.PIPE, text=True).stdout.strip()

def apply(path, raw):
    fd, name = tempfile.mkstemp(prefix=".kienzle-", dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as file:
            file.write(raw)
            file.flush()
            os.fsync(file.fileno())
        old = path.stat()
        os.chown(name,old.st_uid,old.st_gid)
        os.chmod(name,stat.S_IMODE(old.st_mode))
        os.replace(name,path)
    finally:
        Path(name).unlink(missing_ok=True)

def adjust(text):
    # Nur die drei Pfade in [gdt] ändern. Weitere Einstellungen bleiben erhalten.
    text = text.replace(
        "# Linux-Pfade auf einem bereits eingerichteten SMB-Mount, aus Sicht des Dienstes.",
        "# Lokale Ordner der Samba-Freigabe kienzleDICOM. Kein zusätzlicher SMB-Mount.")
    section = re.search(r"(?m)^[ \t]*\[gdt\][ \t]*(?:#.*)?\r?\n",text)
    if not section:
        sys.exit("Abschnitt [gdt] in der TOML fehlt.")
    part = text[section.end():]
    next_table = re.search(r"(?m)^[ \t]*\[",part)
    body = part[:next_table.start()] if next_table else part
    rest = part[len(body):]
    for key, value in (("mountpoint",""), ("input_directory",str(ROOT/"export")),
                       ("output_directory",str(ROOT/"import"))):
        replacement = key+" = "+json.dumps(value)
        regex = r"(?m)^[ \t]*"+key+r"[ \t]*=[^\n]*"
        def keep_comment(match):
            line = match.group()
            inline = re.search(r"""["']([ \t]+#[^\r\n]*)\r?$""", line)
            return replacement + (inline[1] if inline else "") + ("\r" if line.endswith("\r") else "")
        body, count = re.subn(regex,keep_comment,body)
        if not count:
            body = replacement+"\n"+body
    return text[:section.end()]+body+rest

def validate_share_root():
    for path in (Path("/srv"), ROOT.parent, ROOT):
        if not os.path.lexists(path):
            path.mkdir(mode=0o755)
            path.chmod(0o755)
        st = path.lstat()
        if not stat.S_ISDIR(st.st_mode) or st.st_uid or st.st_mode & 0o022:
            sys.exit(f"Unsicheres oder fremdes Basisverzeichnis: {path}")
    if any(p.name not in ("import","export") for p in ROOT.iterdir()):
        sys.exit("Freigabe enthält weitere Daten. Keine automatische Freigabe.")
    for name in ("export","import"):
        path = ROOT/name
        if not os.path.lexists(path):
            path.mkdir(mode=0o700)
            os.chown(path,svc.pw_uid,svc.pw_gid)
        st = path.lstat()
        if (not stat.S_ISDIR(st.st_mode) or st.st_uid != svc.pw_uid or
                st.st_gid != svc.pw_gid or st.st_mode & 0o077 or path.is_mount()):
            sys.exit(f"Geschützter lokaler Ordner mit Dienstkonto als Eigentümer erwartet: {path}")
        if not managed and any(path.iterdir()):
            sys.exit("Fremde Bestandsdaten werden nicht als Gastfreigabe veröffentlicht.")

for path in (TOML, CONF):
    st = path.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_uid or st.st_mode & 0o022:
        sys.exit(f"Nur reguläre, durch root geschützte Konfigurationen verwenden: {path}")
original = {p:p.read_bytes() for p in (CONF,TOML)}
smb = original[CONF].decode()
toml = original[TOML].decode()
settings = tomllib.loads(toml)
updated = adjust(toml)
cfg = tomllib.loads(updated)
expected = tomllib.loads(toml)
expected["gdt"].update(mountpoint="",input_directory=str(ROOT/"export"),output_directory=str(ROOT/"import"))
if cfg != expected:
    sys.exit("TOML konnte nicht eindeutig angepasst werden.")
state = Path(settings.get("service",{}).get("state_directory","/var/lib/"+APP))
archive = Path(settings.get("archive",{}).get("directory","/var/lib/"+APP+"/archive"))
for private in (state,archive):
    if private.resolve().is_relative_to(ROOT.resolve()) or ROOT.resolve().is_relative_to(private.resolve()):
        sys.exit("Zustand und Archiv müssen außerhalb der Freigabe liegen.")
managed = BEGIN in smb
if smb.count(BEGIN)!=smb.count(END) or smb.count(BEGIN)>1:
    sys.exit("Uneindeutige Samba-Markierungen.")
if managed:
    smb, count = re.subn(r"(?ms)^"+re.escape(BEGIN)+r"\r?\n.*?^"+re.escape(END)+r"\r?\n?", "", smb)
    if count!=1:
        sys.exit("Ungültiger Samba-Block.")
if re.search(r"(?im)^\s*\[\s*kienzledicom\s*\]",smb):
    sys.exit("Es existiert bereits eine fremde Freigabe mit diesem Namen.")
with tempfile.TemporaryDirectory(prefix="kienzle-samba-") as directory:
    base=Path(directory)/"smb.conf"
    base.write_text(smb)
    normalized = run("testparm","-s",base,stdout=sp.PIPE,text=True).stdout
    if re.search(r"(?im)^\[kienzledicom\]",normalized):
        sys.exit("Freigabe ist bereits über eine andere Konfiguration eingetragen.")
    if param(base,"server role").lower() != "standalone server":
        sys.exit("Dieses Skript ist für eigenständige Samba-Server bestimmt.")
    extra=""
    if param(base,"map to guest").lower() != "bad user":
        if re.search(r"(?im)^\s*guest ok\s*=\s*yes",normalized):
            sys.exit("Bestehende Gastfreigaben gefunden. Globale Zuordnung vorab prüfen.")
        extra="[global]\n    map to guest = Bad User\n"
    block=f"""{BEGIN}
{extra}[{SHARE}]
    comment = GDT Sonographie
    path = {ROOT}
    browseable = yes
    guest ok = yes
    guest only = yes
    read only = no
    force user = {APP}
    force group = {APP}
    create mask = 0600
    force create mode = 0600
    directory mask = 0700
    force directory mode = 0700
    follow symlinks = no
    wide links = no
    nt acl support = no
    veto files = /.kg-*.part/.*.pending/
{END}
"""
    candidate=smb.rstrip()+"\n\n"+block
    base.write_text(candidate)
    run("testparm","-s",base,stdout=sp.DEVNULL)
    for k,v in (("path",str(ROOT)),("guest ok","yes"),("guest only","yes"),
                ("read only","no"),("force user",APP)):
        if param(base,k,SHARE).casefold()!=v.casefold():
            sys.exit("testparm meldet einen abweichenden Freigabeparameter: "+k)
    validate_share_root()

new = {CONF:candidate.encode(),TOML:updated.encode()}
changes=[p for p in original if original[p]!=new[p]]
if changes:
    Path("/var/backups").mkdir(mode=0o755,exist_ok=True)
    backup=Path(tempfile.mkdtemp(prefix="kienzleDICOM-",dir="/var/backups"))
    for p in original:
        shutil.copy2(p,backup/p.name)
    print("Sicherung:",backup,flush=True)
changed=[]
running=active(APP)
stopped=False
try:
    if TOML in changes and running:
        run("systemctl","stop",APP)
        stopped=True
    if TOML in changes and (state/"state.sqlite3").exists():
        status=json.loads(run("/usr/bin/"+APP,"--status",stdout=sp.PIPE,**perms).stdout)
        if status["active"] or status["buffered"] or status["packets"] or status.get("mpps_waiting"):
            sys.exit("Offener GDT-Auftrag oder ausstehende Rückgabe. Erst abschließen lassen.")
    for path in changes:
        if path.read_bytes()!=original[path]:
            sys.exit("Konfiguration wurde gleichzeitig geändert.")
        apply(path,new[path])
        changed.append(path)
    run("/usr/bin/"+APP,"--check",**perms)
    run("testparm","-s",CONF,stdout=sp.DEVNULL)
    was_active=active("smbd")
    run("systemctl","enable","--now","smbd")
    if was_active and CONF in changes:
        run("systemctl","reload","smbd")
    if stopped:
        run("systemctl","start",APP)
        stopped=False
except BaseException:
    for path in reversed(changed):
        apply(path,original[path])
    if CONF in changed and active("smbd"):
        sp.run(["systemctl","reload","smbd"])
    if stopped:
        sp.run(["systemctl","start",APP])
    raise
print("SMB-Gastzugriff ohne eigenen Netzfilter. DICOM-Einstellungen unverändert.")
print(r"Export aus T2med: \\SERVER\kienzleDICOM\export")
print(r"Import in T2med:  \\SERVER\kienzleDICOM\import")
print("SERVER durch den Namen oder die IP des Linux-Servers ersetzen.")
if not running:
    print("GDT-Dienst ist noch aus. Nach Prüfung der DICOM-Einstellungen starten:")
    print("sudo systemctl enable --now "+APP)
PY
