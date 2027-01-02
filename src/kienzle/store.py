"""One current worklist entry, persistent history and a transactional outbox."""

import logging
import secrets
import sqlite3
import time
from collections import Counter
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path
from threading import Event, Lock
from zoneinfo import ZoneInfo

from pydicom.uid import generate_uid

from . import gdt, mpps
from .files import digest, publish

SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
  study TEXT PRIMARY KEY, accession TEXT UNIQUE NOT NULL, token TEXT UNIQUE NOT NULL,
  patient_id TEXT NOT NULL, family TEXT NOT NULL, given TEXT NOT NULL, birth TEXT NOT NULL,
  sex TEXT NOT NULL, scheduled TEXT NOT NULL, mode TEXT NOT NULL,
  created REAL NOT NULL, last_image REAL, closed REAL
);
CREATE UNIQUE INDEX IF NOT EXISTS only_one ON orders((1)) WHERE closed IS NULL;
CREATE TABLE IF NOT EXISTS packets (
  id INTEGER PRIMARY KEY, state TEXT NOT NULL CHECK(state IN ('ready','publishing','waiting','collected')),
  gdt BLOB, target TEXT, created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS images (
  id INTEGER PRIMARY KEY, sop TEXT UNIQUE NOT NULL, study TEXT NOT NULL REFERENCES orders(study),
  hash TEXT NOT NULL, received REAL NOT NULL, stamp TEXT NOT NULL,
  filename TEXT UNIQUE, packet INTEGER REFERENCES packets(id), original BLOB, png BLOB
);
CREATE INDEX IF NOT EXISTS by_study ON images(study,packet);
CREATE INDEX IF NOT EXISTS by_packet ON images(packet);
CREATE INDEX IF NOT EXISTS outstanding ON packets(id) WHERE state <> 'collected';
"""


class Conflict(Exception):
    pass


def matches_order(order, ds, require_id=True):
    pid = str(ds.get("PatientID", "")).strip()
    if not order or ((require_id or pid) and pid != order["patient_id"]):
        return False
    for key, expected in (
        ("AccessionNumber", order["accession"]),
        ("PatientName", order["family"] + "^" + order["given"]),
        ("PatientSex", order["sex"]),
        ("PatientBirthDate", order["birth"].replace("-", "")),
    ):
        actual = str(ds.get(key, "")).strip()
        if key == "PatientName":
            actual, expected = actual.rstrip("^").casefold(), expected.casefold()
        if actual and expected and actual != expected:
            return False
    for item in ds.get("RequestAttributesSequence", []):
        for key in ("RequestedProcedureID", "ScheduledProcedureStepID", "AccessionNumber"):
            if item.get(key) and str(item.get(key)).strip() != order["accession"]:
                return False
    return True


def study_stamp(ds, received):
    date = str(ds.get("StudyDate", ""))
    clock = str(ds.get("StudyTime", "")).split(".")[0]
    if len(date) == 8 and len(clock) == 6:
        try:
            return datetime.strptime(date + clock, "%Y%m%d%H%M%S")
        except ValueError:
            pass
    return datetime.fromtimestamp(received)


class Store:
    def __init__(self, cfg, now=time.time):
        self.cfg, self.now = cfg, now
        self._conversions = Counter()
        self._lock = Lock()
        self.output_ready = Event()
        self.base = Path(cfg.state_directory)
        self.base.mkdir(mode=0o700, exist_ok=True, parents=True)
        self.db = self.base / "state.sqlite3"
        self.review = self.base / "pruefen"
        self.review.mkdir(mode=0o700, exist_ok=True)
        if cfg.archive:
            Path(cfg.archive_directory).mkdir(mode=0o700, exist_ok=True, parents=True)
        with self.session() as db:
            db.executescript(SCHEMA + mpps.SCHEMA)
        # 1.0 databases and new databases use the same additive, atomic migration.
        # Neither existing BLOBs nor already prepared GDT packets are rewritten.
        with self.session(True) as db:
            if "mp4" not in {r["name"] for r in db.execute("PRAGMA table_info(images)")}:
                db.execute("ALTER TABLE images ADD COLUMN mp4 BLOB")

    @contextmanager
    def session(self, write=False):
        with closing(sqlite3.connect(self.db, timeout=30)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA synchronous=FULL")
            db.execute("PRAGMA secure_delete=ON")
            with db:
                if write:
                    db.execute("BEGIN IMMEDIATE")
                yield db

    def _scheduled(self, timestamp):
        return datetime.fromtimestamp(timestamp, ZoneInfo(self.cfg.practice_timezone)).isoformat()

    def accept(self, token, patient):
        with self.session(True) as db:
            if db.execute("SELECT 1 FROM orders WHERE token=?", (token,)).fetchone():
                return False
            now = self.now()
            current = db.execute("SELECT * FROM orders WHERE closed IS NULL").fetchone()
            if current:
                self._finish(db, current, now)
                if current["mode"] == "mpps" and self.cfg.mpps_grace == 0:
                    self._drain_mpps(db, now)
            row = dict(
                patient,
                token=token,
                study=str(generate_uid(prefix=None)),
                accession="US" + secrets.token_hex(6).upper(),
                created=now,
                mode=self.cfg.transfer_mode,
                scheduled=self._scheduled(now),
            )
            db.execute(
                """INSERT INTO orders(study,accession,token,patient_id,family,given,birth,sex,
                          scheduled,mode,created) VALUES (:study,:accession,:token,:patient_id,:family,
                          :given,:birth,:sex,:scheduled,:mode,:created)""",
                row,
            )
            if row["mode"] == "mpps":
                db.execute("INSERT INTO mpps(study) VALUES (?)", (row["study"],))
        logging.info("GDT angenommen, Worklist ersetzt")
        return True

    def active(self):
        self.expire()
        with self.session() as db:
            # 1.2 stored a server-local wall clock. Recompute from the original
            # instant so an open order also has the correct date after upgrading.
            return [
                dict(row, scheduled=self._scheduled(row["created"]))
                for row in db.execute("SELECT * FROM orders WHERE closed IS NULL")
            ]

    def finish_on_startup(self):
        """Under the service lock, before accepting any new DICOM or GDT traffic."""
        with self.session(True) as db:
            now = self.now()
            order = db.execute("SELECT * FROM orders WHERE closed IS NULL").fetchone()
            if order:
                self._finish(db, order, now)
            # Also drain orders already in MPPS grace. Queue creation, packet
            # assignment and closure commit together. Output handles retries.
            pending = 0
            for waiting in mpps.ready(db, self.cfg, now, self._busy, flush=True):
                self._queue(db, waiting, now)
                pending += 1
        if order or pending:
            logging.info("Neustart · Worklist geleert · vorhandene Pakete werden weiter übergeben")

    def expire(self):
        with self.session(True) as db:
            self._expire(db, self.now())

    @contextmanager
    def converting(self, study):
        """Keep a study open during slow MP4 encoding, without blocking other studies."""
        with self._lock:
            self._conversions[study] += 1
        try:
            yield
        finally:
            with self._lock:
                self._conversions[study] -= 1
                if not self._conversions[study]:
                    del self._conversions[study]

    def _busy(self, study):
        with self._lock:
            return self._conversions[study] > 0

    def procedure_step(self, uid, ds, peer, create):
        with self.session(True) as db:
            now = self.now()
            self._expire(db, now)
            result = mpps.update(db, uid, ds, peer, create, now, matches_order,
                                 self.cfg.mpps_end_statuses)
        if (result == 0 and not create and self.cfg.mpps_grace == 0
                and mpps.status_text(ds) in self.cfg.mpps_end_statuses):
            # Persist the end signal first. If packaging fails the normal
            # timer can retry, even though MPPS is always acknowledged.
            self.expire()
            self.output_ready.set()
        return result

    def _expire(self, db, now):
        order = db.execute("SELECT * FROM orders WHERE closed IS NULL").fetchone()
        if order:
            self._check_timeout(db, order, now)
        self._drain_mpps(db, now)

    def _drain_mpps(self, db, now):
        for waiting in mpps.ready(db, self.cfg, now, self._busy):
            self._queue(db, waiting, now)

    def _check_timeout(self, db, order, now):
        if order["mode"] == "mpps":
            if self._busy(order["study"]):
                return
            last = order["last_image"] or order["created"]
            deadline = last + self.cfg.mpps_timeout
        elif order["last_image"] is None:
            deadline = order["created"] + self.cfg.pending_timeout
        else:
            seconds = (
                self.cfg.end_exam_timeout
                if order["mode"] == "end_exam"
                else self.cfg.immediate_timeout
            )
            deadline = order["last_image"] + seconds
        if now >= deadline:
            self._finish(db, order, now)
            logging.info("Worklist nach Timeout geleert")

    def _finish(self, db, order, now):
        db.execute("UPDATE orders SET closed=? WHERE study=?", (now, order["study"]))
        if order["mode"] == "mpps":
            db.execute("UPDATE mpps SET ended=? WHERE study=?", (now, order["study"]))
        else:
            self._queue(db, order, now)

    def _queue(self, db, order, now, *, supplement_stamp=None):
        # Split very large studies before the five-digit GDT length can overflow.
        rows = db.execute(
            """SELECT id,stamp,mp4 IS NOT NULL AS cine FROM images WHERE study=? AND packet IS NULL
                             ORDER BY id""",
            (order["study"],),
        ).fetchall()
        # The attachment index starts at 1 in every GDT packet. Keep the
        # visible number separate and scoped to the study. Collected rows
        # retain their packet references even after their BLOBs are released.
        previous = None
        started = supplement_stamp
        compact = order["mode"] == "immediate" and self.cfg.immediate_text != "classic"
        if rows and (compact or supplement_stamp is not None):
            previous = db.execute(
                "SELECT COUNT(*) FROM images WHERE study=? AND packet IS NOT NULL",
                (order["study"],),
            ).fetchone()[0]
            if compact:
                started = datetime.fromtimestamp(order["created"], ZoneInfo(self.cfg.practice_timezone))
        for start in range(0, len(rows), 500):
            group = rows[start : start + 500]
            stamp = supplement_stamp or datetime.fromisoformat(group[0]["stamp"])
            packet = db.execute(
                "INSERT INTO packets(state,created) VALUES ('ready',?)", (now,)
            ).lastrowid
            names = []
            for n, img in enumerate(group, 1):
                prefix = f"{order['patient_id']}_{stamp:%Y%m%d_%H%M%S}_"
                suffix = "mp4" if img["cine"] else "png"
                name = f"{prefix}{n:03d}.{suffix}"
                if db.execute("SELECT 1 FROM images WHERE filename=?", (name,)).fetchone():
                    name = f"{prefix}{img['id']:09d}.{suffix}"
                db.execute(
                    "UPDATE images SET packet=?,filename=? WHERE id=?", (packet, name, img["id"])
                )
                names.append(name)
            first = None if previous is None else previous + start + 1
            content = gdt.result(
                self.cfg, order["patient_id"], stamp, names,
                first_number=first, started=started, supplement=supplement_stamp is not None,
            )
            db.execute("UPDATE packets SET gdt=? WHERE id=?", (content, packet))

    def receive(self, ds, raw, content):
        """Return success only after durable local storage or a verified duplicate."""
        loop = int(ds.get("NumberOfFrames", 1)) > 1
        fingerprint = digest(raw)
        sop, study = str(ds.SOPInstanceUID), str(ds.StudyInstanceUID)
        with self.session(True) as db:
            now = self.now()
            self._expire(db, now)
            old = db.execute("SELECT hash FROM images WHERE sop=?", (sop,)).fetchone()
            if old:
                if old["hash"] != fingerprint:
                    raise Conflict()
                return "Duplikat bereits gespeichert"
            order = db.execute("SELECT * FROM orders WHERE study=?", (study,)).fetchone()
            if not matches_order(order, ds):
                publish(self.review / (fingerprint + ".dcm"), raw, reuse=True)
                logging.warning("DICOM ohne eindeutige Zuordnung in pruefen abgelegt")
                return "Prüfung erforderlich"
            supplement_stamp = None
            after_mpps = order["mode"] == "mpps" and order["closed"] is not None
            if after_mpps:
                step = db.execute("SELECT drained FROM mpps WHERE study=?", (study,)).fetchone()
                if step["drained"]:
                    # The first packet's timestamp survives collection. A late
                    # instance may lack StudyTime or arrive on a different day.
                    original = db.execute(
                        "SELECT stamp FROM images WHERE study=? AND packet IS NOT NULL ORDER BY id LIMIT 1",
                        (study,),
                    ).fetchone()
                    if original:
                        supplement_stamp = datetime.fromisoformat(original["stamp"])
                    elif self.cfg.mpps_grace:
                        # No first packet yet. Give the first batch its normal grace.
                        db.execute("UPDATE mpps SET drained=0,ended=? WHERE study=?", (now, study))
            if self.cfg.archive:
                publish(Path(self.cfg.archive_directory) / (fingerprint + ".dcm"), raw, reuse=True)
            db.execute(
                """INSERT INTO images(sop,study,hash,received,stamp,original,png,mp4)
                          VALUES (?,?,?,?,?,?,?,?)""",
                (
                    sop,
                    study,
                    fingerprint,
                    now,
                    study_stamp(ds, now).isoformat(),
                    raw,
                    None if loop else content,
                    content if loop else None,
                ),
            )
            if order["closed"] is None or order["mode"] == "mpps":
                db.execute("UPDATE orders SET last_image=? WHERE study=?", (now, study))
            in_grace = after_mpps and self.cfg.mpps_grace > 0 and supplement_stamp is None
            if order["mode"] == "immediate" or (order["closed"] is not None and not in_grace):
                self._queue(db, order, now, supplement_stamp=supplement_stamp)
        if after_mpps and not in_grace:
            self.output_ready.set()
        if supplement_stamp is not None:
            return "MPPS · Nachlieferung als eigenes GDT-Paket eingereiht"
        if in_grace:
            return "MPPS · Aufnahme im Nachlauf gespeichert"
        if after_mpps:
            return "MPPS · Erste Aufnahme nach Abschluss als GDT-Paket eingereiht"
        if order["closed"] is not None:
            return "Nachlieferung gespeichert"
        return "Cine-Loop gespeichert" if loop else "Einzelbild gespeichert"

    def head(self):
        with self.session() as db:
            return db.execute(
                "SELECT * FROM packets WHERE state<>'collected' ORDER BY id LIMIT 1"
            ).fetchone()

    def attachments(self, packet):
        with self.session() as db:
            ids = db.execute(
                "SELECT id FROM images WHERE packet=? ORDER BY id", (packet,)
            ).fetchall()
            for item in ids:
                yield db.execute(
                    "SELECT filename,COALESCE(png,mp4) AS content FROM images WHERE id=?",
                    (item["id"],),
                ).fetchone()

    def transition(self, packet, before, after, target=None):
        with self.session(True) as db:
            cur = db.execute(
                """UPDATE packets SET state=?,target=coalesce(?,target)
                              WHERE id=? AND state=?""",
                (after, target, packet, before),
            )
            if not cur.rowcount:
                raise ValueError("Paketstatus hat sich geändert")
            if after == "collected":
                db.execute(
                    "UPDATE images SET original=NULL,png=NULL,mp4=NULL WHERE packet=?", (packet,)
                )
                db.execute("UPDATE packets SET gdt=NULL WHERE id=?", (packet,))
        logging.info("Paket %d · %s", packet, after)

    def status(self):
        with self.session() as db:
            return dict(
                active=db.execute("SELECT count(*) FROM orders WHERE closed IS NULL").fetchone()[0],
                mpps_waiting=db.execute(
                    "SELECT count(*) FROM mpps WHERE ended IS NOT NULL AND drained=0"
                ).fetchone()[0],
                buffered=db.execute(
                    "SELECT count(*) FROM images WHERE png IS NOT NULL OR mp4 IS NOT NULL"
                ).fetchone()[0],
                packets=[
                    dict(r)
                    for r in db.execute(
                        "SELECT id,state FROM packets WHERE state<>'collected' ORDER BY id"
                    )
                ],
                review=sum(1 for _ in self.review.iterdir()),
            )
