#!/usr/bin/python3
"""Build a self-contained pure-Python application directory and native .deb offline."""

import gzip
import hashlib
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
P = ROOT / "packaging"
NAME = "kienzle-gdt-dicom-gdt"
VERSION = "1.2.3-1"
OUT = ROOT / "release"
EPOCH = int(os.environ.get("SOURCE_DATE_EPOCH", "1798849380"))


def dependencies(dest):
    for line in (ROOT / "requirements-build.txt").read_text().splitlines():
        spec, checksum = line.split(" --hash=sha256:")
        name, version = spec.split("==")
        wheel = ROOT / "vendor" / f"{name}-{version}-py3-none-any.whl"
        if not wheel.exists() or hashlib.sha256(wheel.read_bytes()).hexdigest() != checksum:
            raise SystemExit(f"{wheel.name} fehlt oder Prüfsumme falsch. Siehe README.md")
        with zipfile.ZipFile(wheel) as z:
            for file in z.namelist():
                parts = Path(file).parts
                if (
                    "tests" in parts
                    or "apps" in parts
                    or ".." in parts
                    or not (
                        parts[0] == name
                        and file.endswith((".py", ".json"))
                        or parts[0].endswith(".dist-info")
                        and parts[-1] == "METADATA"
                    )
                ):
                    continue
                z.extract(file, dest)


def put(dest, data, mode=0o644):
    dest.parent.mkdir(exist_ok=True, parents=True)
    dest.write_bytes(data.encode() if isinstance(data, str) else data)
    dest.chmod(mode)


def build(stage):
    lib = stage / "usr/lib" / NAME
    dependencies(lib)
    for path in (ROOT / "src/kienzle").glob("*.py"):
        put(lib / "kienzle" / path.name, path.read_bytes())
    doc = stage / "usr/share/doc" / NAME
    for docname in (
        "README.md",
        "CHANGELOG.md",
        "docs/zimmer-m10.md",
        "docs/t2med.md",
        "docs/samba.md",
    ):
        target = "changelog.gz" if docname == "CHANGELOG.md" else docname + ".gz"
        put(doc / target, gzip.compress((ROOT / docname).read_bytes(), mtime=0))
    screenshot = "docs/screenshots/t2med/sofortversand.png"
    put(doc / screenshot, (ROOT / screenshot).read_bytes())
    put(
        stage / "usr/share/man/man1" / (NAME + ".1.gz"),
        gzip.compress((P / (NAME + ".1")).read_bytes(), mtime=0),
    )
    put(
        doc / "copyright",
        f"{NAME}\n\n"
        + (ROOT / "LICENSE").read_text().rstrip()
        + "\n\n"
        + (ROOT / "THIRD_PARTY.txt").read_text(),
    )
    put(doc / "changelog.Debian.gz", gzip.compress((P / "changelog").read_bytes(), mtime=0))
    put(stage / "usr/bin" / NAME, (P / "launcher").read_bytes(), 0o755)
    put(
        stage / "usr/lib/systemd/system" / (NAME + ".service"),
        (P / (NAME + ".service")).read_bytes(),
    )
    put(
        stage / "usr/lib/sysusers.d" / (NAME + ".conf"),
        f'u {NAME} - "GDT DICOM service" /var/lib/{NAME} /usr/sbin/nologin\n',
    )
    config = f"etc/{NAME}/config.toml"
    template = (ROOT / "config/config.example.toml").read_bytes()
    put(stage / config, template)
    # --print-config must work even when Debian excludes /usr/share/doc.
    put(lib / "kienzle/config.example.toml", template)
    for example in ("config.example.toml", "config.samba.example.toml"):
        put(doc / "examples" / example, (ROOT / "config" / example).read_bytes())
    put(
        stage / "usr/sbin/kienzle-dicom-samba",
        (ROOT / "scripts/install-kienzleDICOM-samba.sh").read_bytes(),
        0o755,
    )
    put(
        stage / "usr/share/man/man8/kienzle-dicom-samba.8.gz",
        gzip.compress((P / "kienzle-dicom-samba.8").read_bytes(), mtime=0),
    )
    put(stage / "DEBIAN/conffiles", f"/{config}\n")
    for name in ("postinst", "prerm", "postrm"):
        put(stage / "DEBIAN" / name, (P / name).read_bytes(), 0o755)
    sums = []
    size = 0
    for src in sorted(stage.rglob("*")):
        if src.is_dir():
            src.chmod(0o755)
        elif src.is_file() and "DEBIAN" not in src.parts:
            size += (src.stat().st_size + 1023) // 1024
            if str(src.relative_to(stage)) != config:
                sums.append(
                    hashlib.md5(src.read_bytes(), usedforsecurity=False).hexdigest()
                    + "  "
                    + str(src.relative_to(stage))
                    + "\n"
                )
    put(stage / "DEBIAN/md5sums", "".join(sums))
    put(stage / "DEBIAN/control", (P / "control").read_text() + f"Installed-Size: {size}\n")
    stage.chmod(0o755)
    dest = OUT / f"{NAME}_{VERSION}_all.deb"
    subprocess.run(
        ["dpkg-deb", "--root-owner-group", "-Zxz", "-z6", "--build", stage, dest],
        check=True,
        env={**os.environ, "SOURCE_DATE_EPOCH": str(EPOCH)},
    )
    (OUT / "SHA256SUMS").write_text(
        hashlib.sha256(dest.read_bytes()).hexdigest() + "  " + dest.name + "\n"
    )


if __name__ == "__main__":
    os.umask(0o022)
    work = ROOT / "work"
    work.mkdir(exist_ok=True)
    if sys.argv[1:] == ["--deps"]:
        dependencies(work / "lib")
    elif not sys.argv[1:]:
        OUT.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=work) as folder:
            build(Path(folder))
    else:
        raise SystemExit("build.py [--deps]")
