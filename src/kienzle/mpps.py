"""GDT owns the examination. MPPS provides optional signals for that examination."""

import logging
import re

from pydicom.uid import UID

SCHEMA = """
CREATE TABLE IF NOT EXISTS mpps (
  study TEXT PRIMARY KEY REFERENCES orders(study), uid TEXT UNIQUE,
  peer TEXT, started REAL, status TEXT, ended REAL, drained INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS mpps_waiting ON mpps(ended) WHERE drained=0 AND ended IS NOT NULL;
CREATE TABLE IF NOT EXISTS mpps_aliases (
  uid TEXT PRIMARY KEY, study TEXT NOT NULL REFERENCES mpps(study)
);
"""


def status_text(ds):
    """Expose just the bounded DICOM CS field, never an arbitrary dataset or exception."""
    state = str(ds.get("PerformedProcedureStepStatus", "")).strip()
    if not state:
        return "ohne Status"
    return state if re.fullmatch(r"[A-Z0-9_ ]{1,16}", state) else "ungültiger Status"


def update(db, uid, ds, peer, create, now, matches_order, end_statuses):
    """Return internal diagnostics only. The DICOM handler always acknowledges MPPS."""
    operation = "N-CREATE" if create else "N-SET"
    state = status_text(ds)

    def ignore(reason, code=0x0106):
        logging.warning("MPPS · %s · %s · bestätigt 0000 · ignoriert · intern %04X · %s",
                        state, operation, code, reason)
        return code

    uid = str(uid or "").strip()
    if not uid or not UID(uid).is_valid:
        return ignore("MPPS SOP Instance UID fehlt oder ist ungültig")
    steps = ds.get("ScheduledStepAttributesSequence", [])
    # Keep the original UID in the 1.2 schema. Further M10 calls can use
    # their own UIDs, but an existing binding may never change studies.
    bound = db.execute(
        """SELECT study FROM mpps WHERE uid=?
           UNION ALL SELECT study FROM mpps_aliases WHERE uid=?""", (uid, uid)
    ).fetchone()
    if create:
        if state != "IN PROGRESS":
            return ignore("N-CREATE ohne IN PROGRESS")
        if len(steps) != 1:
            return ignore("ScheduledStepAttributesSequence muss genau einen Schritt enthalten")
        study = str(steps[0].get("StudyInstanceUID") or "").strip()
        if not study or not UID(study).is_valid:
            return ignore("StudyInstanceUID im geplanten Schritt fehlt oder ist ungültig")
        if bound and bound["study"] != study:
            return ignore("MPPS-Kennung gehört zu einem anderen Auftrag", 0x0111)
    else:
        if not bound:
            return ignore("Unbekannte MPPS-Instanz · N-CREATE prüfen", 0x0112)
        study = bound["study"]
    row = db.execute("SELECT * FROM mpps WHERE study=?", (study,)).fetchone()
    order = db.execute("SELECT * FROM orders WHERE study=?", (study,)).fetchone()
    if not row or not order or order["mode"] != "mpps":
        return ignore("Kein passender Worklist-Auftrag im MPPS-Modus")
    if row["peer"] is not None and row["peer"] != peer:
        return ignore("IP oder AE-Titel weicht von der Zuordnung ab", 0x0124)
    if len(steps) > 1:
        return ignore("Mehrere geplante Schritte für einen Auftrag")
    for item in (ds, *steps):
        if item.get("StudyInstanceUID") and str(item.StudyInstanceUID).strip() != study:
            return ignore("StudyInstanceUID widerspricht dem Auftrag")
        if not matches_order(order, item, require_id=create and item is ds):
            return ignore("Patienten- oder Auftragsangaben passen nicht zur Worklist")
        for key in ("RequestedProcedureID", "ScheduledProcedureStepID"):
            if item.get(key) and str(item.get(key)).strip() != order["accession"]:
                return ignore(key + " widerspricht dem Auftrag")
    if order["closed"] is not None or row["ended"] is not None or row["drained"]:
        # A late notification must not restart grace, reopen an order or affect its successor.
        if not create and state in end_statuses and row["status"] in ("IN PROGRESS", state):
            logging.info("MPPS · %s · N-SET · bestätigt 0000 · bereits abgeschlossen", state)
            return 0
        return ignore("Auftrag bereits abgeschlossen", 0x0110)
    if create:
        if not bound:
            if row["uid"] is None:
                db.execute("UPDATE mpps SET uid=?,peer=?,started=?,status=? WHERE study=?",
                           (uid, peer, now, state, study))
            else:
                db.execute("INSERT INTO mpps_aliases(uid,study) VALUES (?,?)", (uid, study))
        return 0
    # Only C-STORE determines the images. Never inspect the MPPS image list.
    if state in end_statuses:
        db.execute("UPDATE mpps SET status=?,ended=? WHERE study=?", (state, now, study))
        db.execute("UPDATE orders SET closed=? WHERE study=? AND closed IS NULL", (now, study))
        if state == "DISCONTINUED":
            logging.warning("MPPS abgebrochen · vorhandene Aufnahmen werden gebündelt")
    elif state not in ("IN PROGRESS", "ohne Status"):
        return ignore("Kein konfigurierter Abschlusswert")
    return 0


def ready(db, cfg, now, busy, *, flush=False):
    """On service startup, release pending studies without a second grace period."""
    rows = db.execute(
        """SELECT o.* FROM mpps m JOIN orders o USING(study)
           WHERE m.drained=0 AND m.ended IS NOT NULL
           AND (? OR (m.ended<=? AND (o.last_image IS NULL OR o.last_image<=?)))
           ORDER BY m.ended,o.created""",
        (flush, now - cfg.mpps_grace, now - cfg.mpps_grace),
    ).fetchall()
    for order in rows:
        study = order["study"]
        # With zero grace, a conversion still in progress becomes a separate
        # delivery as soon as its C-STORE has completed.
        if cfg.mpps_grace and busy(study):
            continue
        db.execute("UPDATE mpps SET drained=1 WHERE study=?", (study,))
        if order["last_image"] is not None:
            yield order
        else:
            logging.info("MPPS · keine Aufnahmen, keine GDT-Ausgabe")
