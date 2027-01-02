"""Non-interactive commands for the service and local maintenance."""

import argparse
import json
import logging
import os
import signal
import sqlite3
import subprocess
import sys
import threading
import warnings
from pathlib import Path

from . import NAME, VERSION
from .cine import check_codec
from .config import Config
from .dicom import Services
from .exchange import Output, run
from .files import exclusive
from .images import convert_bmp
from .store import Store


def main():
    parser = argparse.ArgumentParser(prog=NAME, description="GDT 2.1 ↔ DICOM Worklist, Storage und MPPS")
    parser.add_argument("--version", action="version", version=NAME + " " + VERSION)
    parser.add_argument("--config", type=Path, default=Path("/etc") / NAME / "config.toml")
    options = parser.add_mutually_exclusive_group()
    options.add_argument(
        "--print-config", action="store_true", help="Alle wirksamen TOML-Werte mit Kommentaren ausgeben"
    )
    options.add_argument(
        "--check-config", action="store_true", help="TOML validieren, keine Verbindungen"
    )
    options.add_argument(
        "--check", action="store_true", help="TOML, Mount und Rechte auf Austauschordner prüfen"
    )
    options.add_argument(
        "--monitor", action="store_true", help="Letzte 40 Dienstmeldungen und Live-Protokoll"
    )
    options.add_argument(
        "--status", action="store_true", help="Lokale Warteschlange ohne Patientenangaben"
    )
    options.add_argument(
        "--resolve", nargs=2, metavar=("ID", "retry|collected"), help="Unklare Übergabe klären"
    )
    options.add_argument(
        "--bmp-to-png",
        nargs=2,
        type=Path,
        metavar=("BMP", "PNG"),
        help="Lokale BMP verlustfrei konvertieren",
    )
    args = parser.parse_args()
    os.umask(0o077)
    try:
        if args.monitor:
            # Follow the existing service journal only. No DB, DICOM sockets or startup hook.
            env = os.environ.copy()
            try:
                env["TZ"] = Config.load(args.config).practice_timezone
            except (OSError, ValueError):
                print("Praxiszeitzone nicht verfügbar, Anzeige in Systemzeit.", file=sys.stderr)
            try:
                return subprocess.call([
                    "journalctl", "--unit=" + NAME + ".service", "--no-pager", "--follow",
                    "--lines=40", "--output=short-iso",
                    "--grep=^(INFO|WARNING|ERROR) (MPPS|STORE|FIND|ECHO|FEHLER|GDT|Paket|"
                    "Neustart|Worklist|DICOM|Eingang|Ausgang|Timer|" + NAME + ") ",
                ], env=env)
            except KeyboardInterrupt:
                return 0
        if args.bmp_to_png:
            convert_bmp(*args.bmp_to_png)
            return 0
        cfg = Config.load(args.config)
        if args.print_config:
            print(cfg.commented(), end="")
            return 0
        if args.check_config or args.check:
            if args.check:
                check_codec()
                cfg.exchange(True)
                cfg.exchange(False)
            print(
                "OK",
                NAME,
                VERSION,
                "GDT",
                cfg.satzart,
                cfg.transfer_mode,
                cfg.worklist_aet,
                cfg.store_aet,
                *([f"{cfg.mpps_aet}:{cfg.mpps_port}"] if cfg.transfer_mode == "mpps" else []),
                *(["PNG + MP4"] if args.check else []),
            )
            return 0
        logging.basicConfig(level=cfg.log_level, format="%(levelname)s %(message)s")
        for module in ("pynetdicom", "pydicom", "PIL", "libav"):
            logging.getLogger(module).setLevel(logging.CRITICAL + 1)
        warnings.filterwarnings("ignore", module=r"(py(net)?dicom|PIL)(\.|$)")
        root = Path(cfg.state_directory)
        if args.status:
            if not (root / "state.sqlite3").is_file():
                raise ValueError("Noch keine Datenbank")
            print(json.dumps(Store(cfg).status(), indent=2))
            return 0
        with exclusive(root):
            store = Store(cfg)
            if args.resolve:
                num, result = args.resolve
                if result not in ("retry", "collected") or not num.isdecimal():
                    raise ValueError("Erwartet: --resolve ID retry oder --resolve ID collected")
                Output(store).resolve(int(num), "ready" if result == "retry" else result)
                return 0
            stop = threading.Event()

            def shutdown(*_):
                stop.set()
                store.output_ready.set()

            for sig in (signal.SIGTERM, signal.SIGINT):
                signal.signal(sig, shutdown)
            store.finish_on_startup()
            with Services(cfg, store):
                logging.info(
                    "%s %s · GDT %s · %s · %s:%d · %s:%d",
                    NAME,
                    VERSION,
                    cfg.satzart,
                    cfg.transfer_mode,
                    cfg.worklist_aet,
                    cfg.worklist_port,
                    cfg.store_aet,
                    cfg.store_port,
                )
                if cfg.transfer_mode == "mpps":
                    logging.info("MPPS · %s:%d · Abschlusswerte · %s · Nachlauf %d s",
                                 cfg.mpps_aet, cfg.mpps_port,
                                 ", ".join(cfg.mpps_end_statuses) or "keine", cfg.mpps_grace)
                run(store, stop)
        return 0
    except ValueError as exc:
        print("Eingabe prüfen:", exc, file=sys.stderr)
    except (OSError, sqlite3.Error) as exc:
        print("Betriebsfehler:", type(exc).__name__, getattr(exc, "errno", None), file=sys.stderr)
    except Exception as exc:
        print("Verarbeitung angehalten:", type(exc).__name__, file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
