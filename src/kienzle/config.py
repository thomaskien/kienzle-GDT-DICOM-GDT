import json
import os
import re
from dataclasses import dataclass, fields
from ipaddress import IPv4Address, IPv4Network
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

try:
    import tomllib
except ImportError:
    import tomli as tomllib


KEYS = {
    "worklist.ae_title": "worklist_aet",
    "worklist.port": "worklist_port",
    "storage.ae_title": "store_aet",
    "storage.port": "store_port",
    "mpps.ae_title": "mpps_aet",
    "mpps.port": "mpps_port",
    "mpps.end_statuses": "mpps_end_statuses",
    "mpps.timeout": "mpps_timeout",
    "mpps.grace_period": "mpps_grace",
    "mpps.reference_timeout": "mpps_reference_timeout",
    "archive.enabled": "archive",
    "archive.directory": "archive_directory",
}


@dataclass(frozen=True)
class Config:
    mountpoint: str = "/mnt/gdt"
    input_directory: str = "/mnt/gdt/export"
    output_directory: str = "/mnt/gdt/import"
    input_filename: str = "sonoexpo.gdt"
    output_filename: str = "sonoimpo.gdt"
    satzart: int = 6302
    immediate_text: str = "first"
    practice_timezone: str = "Europe/Berlin"
    device_id: str = "DS_ID"
    practice_id: str = "T2MED_PX"
    procedure: str = "SONO00"
    poll_interval: int = 1
    bind_ip: str = "127.0.0.1"
    allowed_network: str = "127.0.0.1/32"
    device_ae: str = ""
    max_file_mib: int = 32
    max_cine_mib: int = 256
    cine_fps: int = 25
    worklist_aet: str = "KIENZLE_WL"
    worklist_port: int = 11112
    store_aet: str = "KIENZLE_STORE"
    store_port: int = 11113
    transfer_mode: str = "end_exam"
    end_exam_timeout: int = 120
    immediate_timeout: int = 900
    pending_timeout: int = 1800
    mpps_aet: str = "KIENZLE_MPPS"
    mpps_port: int = 11114
    mpps_end_statuses: tuple = ("COMPLETED", "DISCONTINUED")
    mpps_timeout: int = 1800
    mpps_grace: int = 0
    mpps_reference_timeout: int = 120  # Read and round-trip legacy 1.2 TOML only.
    archive: bool = False
    archive_directory: str = "/var/lib/kienzle-gdt-dicom-gdt/archive"
    state_directory: str = "/var/lib/kienzle-gdt-dicom-gdt"
    log_level: str = "INFO"

    @classmethod
    def load(cls, filename):
        with open(filename, "rb") as f:
            data = tomllib.load(f)
        groups = {
            "gdt": "mountpoint input_directory output_directory input_filename output_filename "
            "satzart immediate_text practice_timezone device_id practice_id procedure poll_interval",
            "dicom": "bind_ip allowed_network device_ae max_file_mib max_cine_mib cine_fps",
            "worklist": "ae_title port",
            "storage": "ae_title port transfer_mode end_exam_timeout immediate_timeout pending_timeout",
            "mpps": "ae_title port end_statuses timeout grace_period reference_timeout",
            "archive": "enabled directory",
            "service": "state_directory log_level",
        }
        opts = {}
        for group, values in data.items():
            if group not in groups or not isinstance(values, dict):
                raise ValueError(f"Unbekannter TOML-Abschnitt [{group}]")
            for key, value in values.items():
                if key not in groups[group].split():
                    raise ValueError(f"Unbekannter Schlüssel {group}.{key}")
                opts[KEYS.get(f"{group}.{key}", key)] = value
        if isinstance(opts.get("mpps_end_statuses"), list):
            opts["mpps_end_statuses"] = tuple(opts["mpps_end_statuses"])
        return cls(**opts)

    def commented(self):
        """Expand effective settings into the shipped template, without modifying a file."""
        template = Path(__file__).with_name("config.example.toml")
        if not template.is_file():
            template = Path(__file__).resolve().parents[2] / "config/config.example.toml"
        lines = []
        section = ""
        for line in template.read_text(encoding="utf-8").splitlines():
            if line.startswith("["):
                section = line[1:-1]
            elif line and not line.startswith("#"):
                key = line.split("=", 1)[0].strip()
                value = getattr(self, KEYS.get(f"{section}.{key}", key))
                encoded = json.dumps(value, ensure_ascii=False).replace("\x7f", "\\u007f")
                line = f"{key} = {encoded}"
            lines.append(line)
        return "\n".join(lines) + "\n"

    def __post_init__(self):
        for f in fields(self):
            if type(getattr(self, f.name)) is not f.type:
                raise ValueError(f"Falscher TOML-Datentyp für {f.name}")
        for status in self.mpps_end_statuses:
            if (not isinstance(status, str) or not re.fullmatch(r"[A-Z0-9_ ]{1,16}", status)
                    or status != status.strip() or status == "IN PROGRESS"):
                raise ValueError("mpps.end_statuses erwartet DICOM-Statuswerte außer IN PROGRESS")
        if self.satzart not in (6302, 6311):
            raise ValueError("gdt.satzart muss die Zahl 6302 oder 6311 sein")
        if self.immediate_text not in ("first", "each", "classic"):
            raise ValueError("gdt.immediate_text muss first, each oder classic sein")
        try:
            ZoneInfo(self.practice_timezone)
        except (ValueError, ZoneInfoNotFoundError):
            raise ValueError("gdt.practice_timezone oder tzdata prüfen") from None
        if self.transfer_mode not in ("end_exam", "immediate", "mpps"):
            raise ValueError("storage.transfer_mode muss end_exam, immediate oder mpps sein")
        if self.log_level not in ("INFO", "WARNING", "ERROR"):
            raise ValueError("Ungültiges log_level")
        if not (1 <= self.max_file_mib <= 128 and 1 <= self.poll_interval <= 60):
            raise ValueError("max_file_mib (1–128) und poll_interval (1–60) prüfen")
        if not (1 <= self.max_cine_mib <= 512 and 1 <= self.cine_fps <= 240):
            raise ValueError("max_cine_mib (1–512) und cine_fps (1–240) prüfen")
        timeouts = (
            self.end_exam_timeout, self.immediate_timeout, self.pending_timeout,
            self.mpps_timeout,
        )
        if min(timeouts) < 1:
            raise ValueError("Timeouts müssen positiv sein")
        if self.mpps_grace < 0:
            raise ValueError("mpps.grace_period muss 0 oder größer sein")
        IPv4Address(self.bind_ip)
        IPv4Network(self.allowed_network)
        ports = [self.store_port, self.worklist_port, self.mpps_port]
        active = ports if self.transfer_mode == "mpps" else ports[:2]
        if len(set(active)) != len(active) or not all(1024 <= p <= 65535 for p in ports):
            raise ValueError("Verschiedene Ports im Bereich 1024–65535 verwenden")
        for ae in [self.store_aet, self.worklist_aet, self.mpps_aet] + (
            [self.device_ae] if self.device_ae else []
        ):
            if not re.fullmatch(r"[A-Za-z0-9._ -]{1,16}", ae) or ae != ae.strip():
                raise ValueError("Ungültiger AE-Titel")
        for value, n in [(self.device_id, 8), (self.practice_id, 8), (self.procedure, 6)]:
            if not re.fullmatch(r"[A-Za-z0-9_-]+", value) or len(value) > n:
                raise ValueError("Gerätekennung, PVS-Kennung oder Verfahren ungültig")
        for name in (self.input_filename, self.output_filename):
            if not re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9_.-]{0,90}", name):
                raise ValueError("Einfache GDT-Dateinamen ohne Pfad angeben")
        if self.input_filename.lower() == self.output_filename.lower():
            raise ValueError("GDT-Dateinamen müssen sich unterscheiden")
        folders = [
            self.input_directory,
            self.output_directory,
            self.state_directory,
            self.archive_directory,
        ] + ([self.mountpoint] if self.mountpoint else [])
        for folder in folders:
            p = Path(folder)
            if not p.is_absolute() or p == Path("/") or ".." in p.parts:
                raise ValueError("Absolute Verzeichnisse ohne .. angeben")
        for d in [self.input_directory, self.output_directory]:
            if self.mountpoint and not Path(d).is_relative_to(self.mountpoint):
                raise ValueError("GDT-Pfad liegt außerhalb des Mountpoints")
            for other in [self.state_directory, self.archive_directory]:
                if Path(other).is_relative_to(d) or Path(d).is_relative_to(other):
                    raise ValueError("GDT-Verzeichnisse von Zustand und Archiv trennen")
        if self.mountpoint and Path(self.state_directory).is_relative_to(self.mountpoint):
            raise ValueError("Die Zustandsdatenbank muss lokal liegen")

    def accepts(self, ip):
        return IPv4Address(ip) in IPv4Network(self.allowed_network)

    def exchange(self, incoming):
        """Never create an exchange directory under a disconnected share."""
        path = Path(self.input_directory if incoming else self.output_directory)
        if self.mountpoint:
            root = Path(self.mountpoint)
            if not root.is_mount() or not path.resolve(strict=True).is_relative_to(
                root.resolve(strict=True)
            ):
                raise OSError("GDT-Mount fehlt")
        if not path.is_dir() or not os.access(path, os.R_OK | os.W_OK | os.X_OK):
            raise OSError("GDT-Verzeichnis nicht zugänglich")
        return path
