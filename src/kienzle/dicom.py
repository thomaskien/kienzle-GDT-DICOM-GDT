"""DICOM SCPs for one station. Worklist, Storage, MPPS and Verification."""

import fnmatch
import logging
import sqlite3
from datetime import datetime
from threading import Thread

from pydicom.dataset import Dataset
from pydicom.uid import (
    UID,
    generate_uid,
    ExplicitVRBigEndian,
    ExplicitVRLittleEndian,
    ImplicitVRLittleEndian,
)
from pynetdicom import AE, evt
from pynetdicom import sop_class as sop
from pynetdicom.transport import ThreadedAssociationServer

from . import mpps
from .cine import cine_mp4
from .images import single_frame
from .store import Conflict

MPPS = sop.ModalityPerformedProcedureStep
MWL = sop.ModalityWorklistInformationFind
US = sop.UltrasoundImageStorage
US_MULTI = sop.UltrasoundMultiFrameImageStorage
STORAGE = [US, US_MULTI, sop.SecondaryCaptureImageStorage]
SYNTAXES = [
    ExplicitVRLittleEndian,
    ImplicitVRLittleEndian,
    ExplicitVRBigEndian,
    "1.2.840.10008.1.2.4.50",
    "1.2.840.10008.1.2.5",
]


def work_item(row, station, charset="ISO_IR 100"):
    ds = Dataset()
    ds.SpecificCharacterSet = charset
    ds.PatientName = row["family"] + "^" + row["given"]
    ds.PatientID = row["patient_id"]
    ds.PatientBirthDate = row["birth"].replace("-", "")
    ds.PatientSex = row["sex"]
    ds.AccessionNumber = row["accession"]
    ds.StudyInstanceUID = row["study"]
    ds.RequestedProcedureID = row["accession"]
    ds.RequestedProcedureDescription = "Sonographie"
    ds.RequestedProcedureCodeSequence = []
    ds.RequestedProcedurePriority = ""
    ds.ReferringPhysicianName = ""
    ds.ReferencedStudySequence = []
    ds.ReferencedPatientSequence = []
    ds.PatientWeight = ""
    ds.MedicalAlerts = ""
    ds.Allergies = ""
    ds.PregnancyStatus = 4
    ds.SpecialNeeds = ""
    ds.PatientState = ""
    ds.AdmissionID = ""
    ds.IssuerOfPatientID = ""
    step = Dataset()
    when = datetime.fromisoformat(row["scheduled"])
    step.ScheduledStationAETitle = station
    step.ScheduledStationName = station
    step.ScheduledProcedureStepStartDate = when.strftime("%Y%m%d")
    step.ScheduledProcedureStepStartTime = when.strftime("%H%M%S")
    step.Modality = "US"
    step.ScheduledPerformingPhysicianName = ""
    step.ScheduledProcedureStepID = row["accession"]
    step.ScheduledProcedureStepDescription = "Sonographie"
    step.ScheduledProcedureStepLocation = ""
    step.ScheduledProtocolCodeSequence = []
    step.PreMedication = ""
    step.RequestedContrastAgent = ""
    step.ScheduledProcedureStepStatus = "SCHEDULED"
    ds.ScheduledProcedureStepSequence = [step]
    return ds


def match_value(val, query, vr):
    if not query or query == "*":
        return True
    if vr in ("DA", "TM"):
        if "-" in query:
            start, end = query.split("-", 1)
            if vr == "TM":
                end = end.ljust(6, "9")
                start = start.ljust(6, "0")
            return bool(val) and (not start or val >= start) and (not end or val <= end)
        if vr == "TM":
            return val.startswith(query)
        return val == query
    if vr == "PN":
        val, query = val.casefold().rstrip("^"), query.casefold().rstrip("^")
    # fnmatch also implements character classes, which DICOM doesn't support.
    pattern = query.replace("[", "[[]")
    return fnmatch.fnmatchcase(val, pattern)


def matches(ds, query):
    for elem in query:
        if elem.is_empty or elem.keyword in (
            "SpecificCharacterSet",
            "QueryRetrieveLevel",
            "TimezoneOffsetFromUTC",
        ):
            continue
        if elem.VR == "SQ":
            if elem.keyword == "ScheduledProcedureStepSequence":
                if len(elem.value) != 1 or not matches(
                    ds.ScheduledProcedureStepSequence[0], elem.value[0]
                ):
                    return False
            elif any(not f.is_empty for item in elem.value for f in item):
                return False
            continue
        if elem.tag not in ds:
            if str(elem.value).strip() in ("", "*"):
                continue
            return False
        actual = str(ds[elem.tag].value).strip()
        filters = elem.value if elem.VM > 1 else [elem.value]
        if not any(match_value(actual, str(x).strip(), elem.VR) for x in filters):
            return False
    return True


def project(ds, query):
    """Populate requested keys only. Unimplemented return keys get status FF01."""
    result = Dataset()
    unsupported = False
    for elem in query:
        if elem.keyword in ("SpecificCharacterSet", "QueryRetrieveLevel", "TimezoneOffsetFromUTC"):
            continue
        if elem.tag not in ds:
            unsupported = True
            continue
        if elem.keyword == "ScheduledProcedureStepSequence" and elem.value and len(elem.value[0]):
            sub, skipped = project(ds.ScheduledProcedureStepSequence[0], elem.value[0])
            result.ScheduledProcedureStepSequence = [sub]
            unsupported |= skipped
        else:
            result.add(ds[elem.tag])
    return result, unsupported


def validate(ds, request, syntax):
    for key in ("SOPClassUID", "SOPInstanceUID", "StudyInstanceUID", "SeriesInstanceUID"):
        if not ds.get(key) or not UID(str(ds.get(key))).is_valid:
            return 0xC210
    if str(ds.SOPClassUID) != str(request.AffectedSOPClassUID) or str(ds.SOPInstanceUID) != str(
        request.AffectedSOPInstanceUID
    ):
        return 0xA900
    if not ds.get("PixelData") or not ds.get("PhotometricInterpretation"):
        return 0xC210
    frames = int(ds.get("NumberOfFrames", 1))
    if frames < 1 or (frames > 1 and ds.SOPClassUID != US_MULTI):
        return 0xC210
    if ds.SOPClassUID == US_MULTI and "NumberOfFrames" not in ds:
        return 0xC210
    return 0


class Services:
    def __init__(self, config, store):
        self.cfg, self.store, self.servers = config, store, []

    def info(self, kind, message):
        level = logging.WARNING if kind == "FEHLER" else logging.INFO
        logging.log(level, "%s · %s", kind, message)

    def echo(self, event):
        self.info("ECHO", event.assoc.acceptor.ae_title + " erreichbar")
        return 0x0000

    def find(self, event):
        try:
            query = event.identifier
            cs = (
                "ISO_IR 192"
                if str(query.get("SpecificCharacterSet", "")) == "ISO_IR 192"
                else "ISO_IR 100"
            )
            station = self.cfg.device_ae or event.assoc.requestor.ae_title
            count = 0
            for row in self.store.active():
                if event.is_cancelled:
                    yield 0xFE00, None
                    return
                item = work_item(row, station, cs)
                if matches(item, query):
                    response, skipped = project(item, query)
                    response.SpecificCharacterSet = cs
                    count += 1
                    yield (0xFF01 if skipped else 0xFF00), response
            self.info("FIND", f"Worklist abgerufen · Treffer {count}")
        except Exception as error:
            self.info("FEHLER", "Worklist-Abfrage fehlgeschlagen · " + type(error).__name__)
            yield 0xC310, None

    def receive(self, event):
        try:
            # pynetdicom has already received the message in memory here.
            size = event.request.DataSet.getbuffer().nbytes
            limit = self.cfg.max_file_mib
            if event.request.AffectedSOPClassUID == US_MULTI:
                # The multi-frame SOP class may also contain a single still.
                limit = max(limit, self.cfg.max_cine_mib)
            if size > limit * 1024**2:
                self.info("FEHLER", "Bild überschreitet das Größenlimit")
                return 0xA700
            ds = event.dataset
            syntax = event.context.transfer_syntax
            status = validate(ds, event.request, syntax)
            if status:
                self.info("FEHLER", "Unvollständiges Bild oder inkonsistente UID")
                return status
            ds.file_meta = event.file_meta
            loop = int(ds.get("NumberOfFrames", 1)) > 1
            limit = self.cfg.max_cine_mib if loop else self.cfg.max_file_mib
            if size > limit * 1024**2:
                self.info("FEHLER", "Bild überschreitet das Größenlimit")
                return 0xA700
            with self.store.converting(str(ds.StudyInstanceUID)):
                try:
                    if loop:
                        content = cine_mp4(ds, syntax, self.cfg.cine_fps)
                    else:
                        content = single_frame(ds, syntax)
                except Exception as error:
                    kind = "Cine-Loop als MP4" if loop else "Einzelbild als PNG"
                    self.info("FEHLER", kind + " nicht konvertierbar · " + type(error).__name__)
                    return 0xC210
                msg = self.store.receive(ds, event.encoded_dataset(), content)
            self.info("STORE", msg)
            return 0x0000
        except Conflict:
            self.info("FEHLER", "SOP-UID bereits mit anderem Inhalt gespeichert")
            return 0x0111
        except (OSError, sqlite3.Error):
            self.info("FEHLER", "Schreibfehler · Speicher und Datenbank prüfen")
            return 0xA700
        except Exception as error:
            self.info("FEHLER", "Bild abgewiesen · " + type(error).__name__)
            return 0xC210

    def procedure_step(self, event):
        # Acknowledge receipt independently of local processing. Never apply
        # this policy to C-STORE, which must report actual storage failures.
        create = event.event == evt.EVT_N_CREATE
        operation = "N-CREATE" if create else "N-SET"
        phase = "Befehlsdaten"
        response = None
        try:
            request = event.request
            uid = request.AffectedSOPInstanceUID if create else request.RequestedSOPInstanceUID
            if create and not uid:
                # pynetdicom needs an instance UID in a successful response.
                uid = generate_uid(prefix=None)
                response = Dataset()
                response.AffectedSOPInstanceUID = uid
            cls = request.AffectedSOPClassUID if create else request.RequestedSOPClassUID
            if cls != MPPS or event.context.abstract_syntax != MPPS:
                logging.warning("MPPS · %s · bestätigt 0000 · ignoriert · SOP-Klasse", operation)
                return 0x0000, response
            phase = "AttributeList" if create else "ModificationList"
            ds = event.attribute_list if create else event.modification_list
            sender = event.assoc.requestor
            peer = f"{sender.address}/{sender.ae_title}"
            phase = "Auftragsprüfung"
            result = self.store.procedure_step(uid, ds, peer, create)
            if result == 0:
                state = mpps.status_text(ds)
                if create:
                    action = "Kennung zugeordnet"
                elif state in self.cfg.mpps_end_statuses:
                    action = "Abschluss"
                else:
                    action = "Auftrag unverändert"
                self.info("MPPS", f"{state} · {operation} · bestätigt 0000 · {action}")
        except Exception as error:
            if isinstance(error, (OSError, sqlite3.Error)):
                phase = "Speicher oder Datenbank prüfen"
            logging.error("MPPS · %s · bestätigt 0000 · Verarbeitung fehlgeschlagen · %s · %s",
                          operation, phase, type(error).__name__)
        return 0x0000, response

    def start(self):
        c = self.cfg

        class OnlyDevice(ThreadedAssociationServer):
            def verify_request(self, request, client_address):
                return c.accepts(client_address[0])

        endpoints = [
            (c.worklist_aet, c.worklist_port, "worklist"),
            (c.store_aet, c.store_port, "storage"),
        ]
        if c.transfer_mode == "mpps":
            endpoints.append((c.mpps_aet, c.mpps_port, "mpps"))
        for title, port, kind in endpoints:
            ae = AE(ae_title=title)
            ae.require_called_aet = True
            ae.require_calling_aet = [c.device_ae] if c.device_ae else []
            ae.maximum_associations = 3
            ae.acse_timeout, ae.dimse_timeout, ae.network_timeout = 10, 120, 120
            ae.add_supported_context(sop.Verification)
            handlers = [(evt.EVT_C_ECHO, self.echo)]
            if kind == "mpps":
                ae.add_supported_context(MPPS)
                handlers.extend([
                    (evt.EVT_N_CREATE, self.procedure_step),
                    (evt.EVT_N_SET, self.procedure_step),
                ])
            elif kind == "worklist":
                ae.add_supported_context(MWL)
                handlers.append((evt.EVT_C_FIND, self.find))
            else:
                for uid in STORAGE:
                    ae.add_supported_context(uid, SYNTAXES)
                handlers.append((evt.EVT_C_STORE, self.receive))
            server = ae.make_server(
                (c.bind_ip, port), server_class=OnlyDevice, evt_handlers=handlers
            )
            # Pynetdicom 3.0.4 shutdown() removes this registration.
            ae._servers.append(server)
            Thread(target=server.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True).start()
            self.servers.append(server)
        return self

    def stop(self):
        while self.servers:
            server = self.servers.pop()
            server.shutdown()

    def __enter__(self):
        try:
            return self.start()
        except BaseException:
            self.stop()
            raise

    def __exit__(self, *exc):
        self.stop()
