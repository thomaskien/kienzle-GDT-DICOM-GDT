"""One performed procedure step per worklist study. Never infer a study from the current patient."""

import logging

from pydicom.uid import UID

SCHEMA = """
CREATE TABLE IF NOT EXISTS mpps (
  study TEXT PRIMARY KEY REFERENCES orders(study), uid TEXT UNIQUE,
  peer TEXT, started REAL, status TEXT, ended REAL, drained INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS mpps_waiting ON mpps(ended) WHERE drained=0 AND ended IS NOT NULL;
"""
FINAL = ("COMPLETED", "DISCONTINUED")


def reject(create, status, reason):
    """Only log fixed diagnostic labels, never DICOM values, peers or exception text."""
    operation = "N-CREATE" if create else "N-SET"
    logging.warning("MPPS · %s abgewiesen · Status %04X · %s", operation, status, reason)
    return status


def update(db, uid, ds, peer, create, now, matches_order):
    """MPPS signals start and end. Only C-STORE determines the images in a study."""
    def invalid(reason):
        return reject(create, 0x0106, reason)

    uid = str(uid or "").strip()
    if not uid or not UID(uid).is_valid:
        return invalid("MPPS SOP Instance UID fehlt oder ist ungültig")
    state = str(ds.get("PerformedProcedureStepStatus", "")).strip()
    steps = ds.get("ScheduledStepAttributesSequence", [])
    previous = None
    if create:
        if state != "IN PROGRESS":
            return invalid("PerformedProcedureStepStatus muss IN PROGRESS sein")
        if len(steps) != 1:
            return invalid("ScheduledStepAttributesSequence muss genau einen Schritt enthalten")
        study = str(steps[0].get("StudyInstanceUID") or "").strip()
        if not study or not UID(study).is_valid:
            return invalid("StudyInstanceUID im geplanten Schritt fehlt oder ist ungültig")
        if db.execute("SELECT 1 FROM mpps WHERE uid=?", (uid,)).fetchone():
            return reject(create, 0x0111, "MPPS SOP Instance UID bereits vergeben")
    else:
        row = db.execute("SELECT * FROM mpps WHERE uid=?", (uid,)).fetchone()
        if not row:
            return reject(create, 0x0112, "Unbekannte MPPS-Instanz · N-CREATE prüfen")
        if row["peer"] != peer:
            return reject(create, 0x0124, "IP oder AE-Titel weicht vom Start ab")
        study, previous = row["study"], row["status"]
        if "PerformedProcedureStepStatus" in ds and state not in ("IN PROGRESS", *FINAL):
            return invalid("PerformedProcedureStepStatus ungültig")
    order = db.execute("SELECT * FROM orders WHERE study=?", (study,)).fetchone()
    if not order or order["mode"] != "mpps":
        return invalid("Kein passender Worklist-Auftrag im MPPS-Modus")
    if len(steps) > 1:
        return invalid("Mehrere geplante Schritte für einen Auftrag")
    for item in (ds, *steps):
        if item.get("StudyInstanceUID") and str(item.StudyInstanceUID).strip() != study:
            return invalid("StudyInstanceUID widerspricht dem Auftrag")
        if not matches_order(order, item, require_id=create and item is ds):
            return invalid("Patienten- oder Auftragsangaben passen nicht zur Worklist")
        for key in ("RequestedProcedureID", "ScheduledProcedureStepID"):
            if item.get(key) and str(item.get(key)).strip() != order["accession"]:
                return invalid(key + " widerspricht dem Auftrag")
    if previous in FINAL:
        # A retry after a lost response must never move the deadline or queue twice.
        if state == previous:
            return 0
        return reject(create, 0x0110, "Widersprüchliche Änderung nach Abschluss")
    # Do not traverse PerformedSeriesSequence. The M10 may include empty
    # references, and a reference alone never proves that an image arrived.
    if create:
        changed = db.execute(
            """UPDATE mpps SET uid=?,peer=?,started=?,status=?
               WHERE study=? AND uid IS NULL AND drained=0""",
            (uid, peer, now, state, study),
        )
        if not changed.rowcount:
            return reject(create, 0x0111, "Auftrag bereits gestartet oder abgearbeitet")
    elif state in FINAL:
        db.execute("UPDATE mpps SET status=?,ended=? WHERE study=?", (state, now, study))
        db.execute("UPDATE orders SET closed=? WHERE study=? AND closed IS NULL", (now, study))
        if state == "DISCONTINUED":
            logging.warning("MPPS abgebrochen · vorhandene Aufnahmen werden gebündelt")
    return 0


def ready(db, cfg, now, busy):
    """The worklist closes immediately. The corresponding outbox may still be waiting."""
    rows = db.execute(
        """SELECT o.* FROM mpps m JOIN orders o USING(study)
           WHERE m.drained=0 AND m.ended IS NOT NULL
           AND m.ended<=? AND (o.last_image IS NULL OR o.last_image<=?)
           ORDER BY m.ended,o.created""",
        (now - cfg.mpps_grace, now - cfg.mpps_grace),
    ).fetchall()
    for order in rows:
        study = order["study"]
        if busy(study):
            continue
        db.execute("UPDATE mpps SET drained=1 WHERE study=?", (study,))
        if order["last_image"] is not None:
            yield order
        else:
            logging.info("MPPS · keine Aufnahmen, keine GDT-Ausgabe")
