"""Poll a mounted share. No inotify dependency and exactly one GDT in flight."""

import logging
import re
import secrets
import stat
import time

from . import gdt
from .files import digest, move_new, present, publish, read, sync_dir


class Intake:
    def __init__(self, store):
        self.store, self.cfg = store, store.cfg
        self.last = None

    def poll(self):
        folder = self.cfg.exchange(True)
        prefix = "." + self.cfg.input_filename + "."
        # Resume an interrupted claim before taking the next fixed-name file.
        rx = re.compile(re.escape(prefix) + r"([0-9a-f]{32})\.pending")
        pending = sorted(p for p in folder.iterdir() if rx.fullmatch(p.name))
        source = pending[0] if pending else folder / self.cfg.input_filename
        try:
            s = source.lstat()
        except FileNotFoundError:
            self.last = None
            return
        if not stat.S_ISREG(s.st_mode) or s.st_size > 99999:
            raise OSError("Unzulässige Eingangsdatei")
        data = read(source, 99999)
        signature = (source.name, s.st_size, s.st_mtime_ns, digest(data))
        if self.last != signature:
            self.last = signature
            return
        if not pending:
            token = secrets.token_hex(16)
            claim = folder / (prefix + token + ".pending")
            move_new(source, claim)
            sync_dir(folder)
        else:
            claim, token = source, rx.fullmatch(source.name)[1]
        # Never unlink a new export which has appeared under the original name.
        if read(claim, 99999) != data:
            self.last = None
            return
        try:
            patient = gdt.parse(data, self.cfg)
        except gdt.Rejected as exc:
            publish(self.store.review / (token + ".gdt"), data, reuse=True)
            logging.warning("GDT in pruefen abgelegt · %s", exc)
        else:
            self.store.accept(token, patient)
        if read(claim, 99999) != data:
            raise OSError("Beanspruchte Datei wurde verändert")
        claim.unlink()
        self.last = None


class Output:
    def __init__(self, store):
        self.store, self.cfg = store, store.cfg
        self.missing = None

    def poll(self, *, ready_only=False):
        try:
            self._poll(ready_only)
        except Exception:
            self.missing = None
            raise

    def _poll(self, ready_only):
        head = self.store.head()
        if not head or (ready_only and head["state"] != "ready"):
            return
        folder = self.cfg.exchange(False)
        path = folder / self.cfg.output_filename
        packet, state, data = head["id"], head["state"], head["gdt"]
        if head["target"] and head["target"] != str(path):
            raise OSError("Laufende Übergabe an anderem Ziel")
        if state == "ready":
            if present(path):
                return
            for entry in self.store.attachments(packet):
                publish(folder / entry["filename"], entry["content"], reuse=True)
            if present(path):
                return
            self.store.transition(packet, "ready", "publishing", str(path))
            publish(path, data)
            self.store.transition(packet, "publishing", "waiting")
        elif present(path):
            self.missing = None
            if read(path, 99999) != data:
                raise OSError("Belegter Eingang mit fremdem Inhalt")
            if state == "publishing":
                self.store.transition(packet, "publishing", "waiting")
        elif state == "publishing":
            # A crash can happen between the final rename and the database commit.
            # Do not guess whether T2med has already taken the file.
            raise OSError("Unklare GDT-Übergabe, --status und --resolve prüfen")
        else:
            self.cfg.exchange(False)
            if self.missing == packet:
                self.store.transition(packet, "waiting", "collected")
                self.missing = None
            else:
                self.missing = packet

    def resolve(self, packet, action):
        head = self.store.head()
        if not head or head["id"] != packet or head["state"] != "publishing":
            raise ValueError("Kein entsprechendes ungeklärtes Paket")
        path = self.cfg.exchange(False) / self.cfg.output_filename
        if str(path) != head["target"] or present(path):
            raise ValueError("Ursprüngliches, freies Ziel erforderlich")
        self.store.transition(packet, "publishing", action)


def run(store, stop):
    incoming, outgoing = Intake(store), Output(store)
    problems = {}
    next_poll = 0
    regular = (
        ("Timer", store.expire),
        ("Eingang", incoming.poll),
        ("Ausgang", outgoing.poll),
    )
    # A DICOM event can publish a ready packet immediately. It must not
    # shorten either of the two-poll checks for file stability and pickup.
    expedite = (("Ausgang", lambda: outgoing.poll(ready_only=True)),)
    while not stop.is_set():
        store.output_ready.clear()
        due = time.monotonic() >= next_poll
        for label, func in regular if due else expedite:
            try:
                func()
                if due and problems.pop(label, None):
                    logging.info("%s wieder bereit", label)
            except OSError as exc:
                # Do not log paths, names, order IDs or DICOM tags.
                reason = (
                    str(exc)
                    if exc.errno is None and not exc.filename
                    else f"Dateisystemfehler {exc.errno}"
                )
                if problems.get(label) != reason:
                    logging.error("%s · %s", label, reason)
                    problems[label] = reason
        if due:
            next_poll = time.monotonic() + store.cfg.poll_interval
        if not stop.is_set():
            store.output_ready.wait(max(0, next_poll - time.monotonic()))
