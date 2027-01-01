"""One performed procedure step per worklist study. Never infer a study from the current patient."""

import logging

from pydicom.uid import UID

SCHEMA = """
CREATE TABLE IF NOT EXISTS mpps (
  study TEXT PRIMARY KEY REFERENCES orders(study), uid TEXT UNIQUE,
  peer TEXT, started REAL, status TEXT, ended REAL, drained INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS mpps_waiting ON mpps(ended) WHERE drained=0 AND ended IS NOT NULL;
CREATE TABLE IF NOT EXISTS mpps_refs (
  study TEXT NOT NULL REFERENCES mpps(study), sop TEXT NOT NULL, PRIMARY KEY(study,sop)
);
"""
FINAL = ("COMPLETED", "DISCONTINUED")


def identifier(value):
    uid = str(value or "").strip()
    if not uid or not UID(uid).is_valid:
        raise ValueError("Ungültige UID")
    return uid


def update(db, uid, ds, peer, create, now, matches_order):
    """Validate the entire request before mutating state. Return a DIMSE status."""
    uid = identifier(uid)
    state = str(ds.get("PerformedProcedureStepStatus", "")).strip()
    steps = ds.get("ScheduledStepAttributesSequence", [])
    previous = None
    if create:
        if state != "IN PROGRESS" or len(steps) != 1:
            return 0x0106
        study = identifier(steps[0].get("StudyInstanceUID"))
        if db.execute("SELECT 1 FROM mpps WHERE uid=?", (uid,)).fetchone():
            return 0x0111
    else:
        row = db.execute("SELECT * FROM mpps WHERE uid=?", (uid,)).fetchone()
        if not row:
            return 0x0112
        if row["peer"] != peer:
            return 0x0124
        study, previous = row["study"], row["status"]
        if "PerformedProcedureStepStatus" in ds and state not in ("IN PROGRESS", *FINAL):
            return 0x0106
    order = db.execute("SELECT * FROM orders WHERE study=?", (study,)).fetchone()
    if not order or order["mode"] != "mpps" or len(steps) > 1:
        return 0x0106
    for item in (ds, *steps):
        if item.get("StudyInstanceUID") and identifier(item.StudyInstanceUID) != study:
            return 0x0106
        if not matches_order(order, item, require_id=create and item is ds):
            return 0x0106
        for key in ("RequestedProcedureID", "ScheduledProcedureStepID"):
            if item.get(key) and str(item.get(key)).strip() != order["accession"]:
                return 0x0106
    if previous in FINAL:
        # A retry after a lost response must never move the deadline or queue twice.
        return 0 if state == previous else 0x0110
    refs = {
        identifier(ref.get("ReferencedSOPInstanceUID"))
        for series in ds.get("PerformedSeriesSequence", [])
        for ref in series.get("ReferencedImageSequence", [])
    }
    if create:
        changed = db.execute(
            """UPDATE mpps SET uid=?,peer=?,started=?,status=?
               WHERE study=? AND uid IS NULL AND drained=0""",
            (uid, peer, now, state, study),
        )
        if not changed.rowcount:
            return 0x0111
    elif state in FINAL:
        db.execute("UPDATE mpps SET status=?,ended=? WHERE study=?", (state, now, study))
        db.execute("UPDATE orders SET closed=? WHERE study=? AND closed IS NULL", (now, study))
        if state == "DISCONTINUED":
            logging.warning("MPPS abgebrochen · vorhandene Aufnahmen werden gebündelt")
    # Partial N-SETs may contain references that are omitted at completion.
    db.executemany("INSERT OR IGNORE INTO mpps_refs VALUES (?,?)", ((study, s) for s in refs))
    return 0


def ready(db, cfg, now, busy):
    """The worklist closes immediately. The corresponding outbox may still be waiting."""
    rows = db.execute(
        """SELECT o.*,m.ended FROM mpps m JOIN orders o USING(study)
           WHERE m.drained=0 AND m.ended IS NOT NULL
           AND m.ended<=? AND (o.last_image IS NULL OR o.last_image<=?)
           ORDER BY m.ended,o.created""",
        (now - cfg.mpps_grace, now - cfg.mpps_grace),
    ).fetchall()
    for order in rows:
        study = order["study"]
        if busy(study):
            continue
        missing = db.execute(
            """SELECT count(*) FROM mpps_refs r WHERE r.study=? AND NOT EXISTS
               (SELECT 1 FROM images i WHERE i.sop=r.sop AND i.study=r.study)""",
            (study,),
        ).fetchone()[0]
        if missing:
            if now < order["ended"] + cfg.mpps_reference_timeout:
                continue
            logging.warning(
                "MPPS · %d Aufnahmen fehlen nach Wartefrist · Übergabe des Bestands", missing
            )
        db.execute("UPDATE mpps SET drained=1 WHERE study=?", (study,))
        if order["last_image"] is not None:
            yield order
        else:
            logging.info("MPPS · keine Aufnahmen, keine GDT-Ausgabe")
