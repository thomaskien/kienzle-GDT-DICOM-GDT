"""GDT 2.1. Lengths count bytes including CR/LF. No guessing by patient name."""

import re
from datetime import datetime


class Rejected(ValueError):
    """Only non-identifying messages are allowed in this exception."""


def parse(data, cfg):
    if not 1 <= len(data) <= 99999 or not data.endswith(b"\r\n"):
        raise Rejected("Satz unvollständig")
    selected = {}
    for line in data[:-2].split(b"\r\n"):
        if (
            len(line) < 7
            or not line[:7].isdigit()
            or int(line[:3]) != len(line) + 2
            or b"\n" in line
            or b"\r" in line
            or b"\x00" in line
        ):
            raise Rejected("Ungültige Zeilenlänge oder Zeilentrennung")
        key = line[3:7].decode("ascii")
        if key in {
            "8000",
            "8100",
            "8315",
            "8316",
            "9206",
            "9218",
            "3000",
            "3101",
            "3102",
            "3103",
            "3110",
            "8402",
        }:
            if key in selected:
                raise Rejected(f"Mehrdeutiges Feld {key}")
            selected[key] = line[7:].strip()
    if selected.get("8100") != f"{len(data):05d}".encode():
        raise Rejected("Satzlänge 8100 stimmt nicht")
    if selected.get("8000") != str(cfg.satzart).encode():
        raise Rejected("Andere Satzart als in gdt.satzart")
    if selected.get("9218") not in (b"02.10", b"02.00"):
        raise Rejected("GDT-Version 9218 prüfen")
    for key, expected in (
        ("8315", cfg.device_id),
        ("8316", cfg.practice_id),
        ("8402", cfg.procedure),
    ):
        if selected.get(key) != expected.encode("ascii"):
            raise Rejected(f"Kennung {key} fehlt oder weicht ab")
    codec = {b"1": "ascii", b"2": "cp437", b"3": "cp1252"}.get(selected.get("9206", b"2"))
    if not codec:
        raise Rejected("Zeichensatz 9206 nicht unterstützt")
    try:
        values = {k: v.decode(codec) for k, v in selected.items()}
        birth = values["3103"]
        if not re.fullmatch("[0-9]{8}", birth):
            raise ValueError()
        born = datetime.strptime(birth, "%d%m%Y").date()
        if born > datetime.now().date() or born.year < 1800:
            raise ValueError()
        pid = values["3000"]
        if not re.fullmatch(r"[0-9]{1,10}", pid) or not int(pid):
            raise ValueError()
        family, given = values["3101"], values["3102"]
        if (
            not family
            or not given
            or len(family) + len(given) > 63
            or any(not c.isprintable() or c in "^\\*?=" or ord(c) > 255 for c in family + given)
        ):
            raise ValueError()
        sex = {"": "", "0": "", "1": "M", "2": "F", "3": "O", "9": ""}[values.get("3110", "")]
    except (ValueError, KeyError):
        raise Rejected("Stammdaten unvollständig oder ungültig") from None
    return dict(patient_id=pid, family=family, given=given, birth=born.isoformat(), sex=sex)


def encode(fields):
    def line(key, text):
        b = text.encode("cp437")
        if len(b) > 60 or b"\n" in b or b"\r" in b:
            raise ValueError("GDT-Feld ungültig")
        return f"{len(b) + 9:03d}{key}".encode("ascii") + b + b"\r\n"

    rows = [line(k, v) for k, v in fields]
    n = sum(map(len, rows))
    if n > 99999:
        raise ValueError("GDT-Satz zu lang")
    rows[1] = line("8100", f"{n:05d}")
    return b"".join(rows)


def result(cfg, pid, stamp, filenames, *, first_number=None, started=None, supplement=False):
    """GDT 6310 for stills and cine loops. Timestamps are local to the examination."""
    date = stamp.strftime("%d%m%Y")
    label = stamp.strftime("%d.%m.%Y")
    clock = stamp.strftime("%H%M%S")
    n = len(filenames)
    if not n:
        raise ValueError("Keine leere Rückgabe")
    fields = [
        ("8000", "6310"),
        ("8100", "00000"),
        ("8315", cfg.practice_id),
        ("8316", cfg.device_id),
        ("9206", "2"),
        ("9218", "02.10"),
        ("3000", pid),
        ("8402", cfg.procedure),
        ("6200", date),
        ("6201", clock),
    ]
    # Compact immediate titles use the worklist start. MPPS supplements
    # keep the first packet's study timestamp in both fields and titles.
    if first_number is None:
        count = "1 Bild" if n == 1 else f"{n} Bilder"
        if any(name.endswith(".mp4") for name in filenames):
            count = "1 Cine-Loop" if n == 1 else f"{n} Anlagen"
        fields.append(("6220", f"Sonographie vom {label} - {count}"))
    else:
        prefix = f"Sonografie {started:%d.%m.%Y %H:%M} Uhr"
        if supplement:
            fields.append(("6220", f"{prefix} - Nachlieferung"))
        elif first_number == 1 or cfg.immediate_text == "each":
            fields.append(("6220", f"{prefix} automatischer Bildimport"))
    for i, name in enumerate(filenames, 1):
        if not re.fullmatch(r"[0-9_]+\.(?:png|mp4)", name):
            raise ValueError("Ungültiger Bildverweis")
        fmt = "MP4" if name.endswith(".mp4") else "PNG"
        if first_number is None:
            kind = "Cine-Loop" if fmt == "MP4" else "Bild"
            title = f"Sonographie {label} - {kind} {i} von {n}"
        else:
            kind = "Loop" if fmt == "MP4" else "Bild"
            title = f"{prefix} {kind} {first_number + i - 1}"
        fields += [
            ("6302", f"{i:06d}"),
            ("6303", fmt),
            ("6304", title),
            ("6305", name),
        ]
    if first_number is None or supplement:
        fields += [
            ("8410", cfg.procedure),
            ("8411", "Sonographie"),
            ("8432", date),
            ("8439", clock),
        ]
    return encode(fields)
