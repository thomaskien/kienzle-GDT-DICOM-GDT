"""Synthetic MPPS, C-STORE and GDT scenarios, including real loopback associations."""

import socket
import threading
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timezone
from unittest.mock import patch

from pydicom.dataset import Dataset
from pydicom.uid import generate_uid
from pynetdicom import AE
from pynetdicom.sop_class import Verification

from kienzle.config import Config
from kienzle.dicom import MPPS, MWL, Services
from kienzle.exchange import Output, run
from kienzle.store import Conflict
from test_bridge import Case, ROOT, connection, image, ports, request
from test_cine import read_clip, sequence

PEER = "127.0.0.1/M10"


def start(item):
    ds = Dataset()
    ds.PerformedProcedureStepStatus = "IN PROGRESS"
    ds.PatientID = item.PatientID
    step = Dataset()
    step.StudyInstanceUID = item.StudyInstanceUID
    step.AccessionNumber = item.AccessionNumber
    step.RequestedProcedureID = item.AccessionNumber
    step.ScheduledProcedureStepID = item.AccessionNumber
    ds.ScheduledStepAttributesSequence = [step]
    return ds


def finish(*images, status="COMPLETED"):
    ds = Dataset()
    if status:
        ds.PerformedProcedureStepStatus = status
    ds.PerformedSeriesSequence = []
    for img in images:
        series, ref = Dataset(), Dataset()
        series.SeriesInstanceUID = img.SeriesInstanceUID
        ref.ReferencedSOPClassUID = img.SOPClassUID
        ref.ReferencedSOPInstanceUID = img.SOPInstanceUID
        series.ReferencedImageSequence = [ref]
        ds.PerformedSeriesSequence.append(series)
    return ds


@contextmanager
def mpps_connection(cfg, calling="M10", called=None):
    ae = AE(ae_title=calling)
    ae.acse_timeout, ae.dimse_timeout, ae.network_timeout = 4, 6, 6
    ae.add_requested_context(Verification)
    ae.add_requested_context(MPPS)
    assoc = ae.associate("127.0.0.1", cfg.mpps_port, ae_title=called or cfg.mpps_aet)
    try:
        yield assoc
    finally:
        if assoc.is_established:
            assoc.release()


class ProcedureStep(Case):
    def setUp(self):
        super().setUp()
        # Also cover existing 1.2.x installations with an explicit 10 s grace.
        self.restart(transfer_mode="mpps", mpps_grace=10)
        self.uid = generate_uid(prefix=None)

    def servers(self, **args):
        a, b, c = ports(3)
        self.restart(worklist_port=a, store_port=b, mpps_port=c, **args)
        return Services(self.cfg, self.store)

    def begin(self, item):
        self.assertEqual(self.store.procedure_step(self.uid, start(item), PEER, True), 0)

    def end(self, *images, status="COMPLETED"):
        ds = finish(*images, status=status)
        self.assertEqual(self.store.procedure_step(self.uid, ds, PEER, False), 0)

    def tick(self, seconds):
        self.clock += seconds
        self.store.expire()
        self.out.poll()

    def test_zero_grace_wakes_output_without_extra_intake_or_pickup_polls(self):
        self.restart(mpps_grace=0, poll_interval=60)
        item = self.put()
        self.begin(item)
        self.send(image(item))
        stop, polled = threading.Event(), threading.Event()
        original_poll = Output.poll

        def watch(output, **kwargs):
            original_poll(output, **kwargs)
            polled.set()

        with patch.object(Output, "poll", watch):
            thread = threading.Thread(target=run, args=(self.store, stop))
            thread.start()
            try:
                self.assertTrue(polled.wait(3))
                polled.clear()
                self.input.write_bytes(request("456"))
                with self.store.converting(str(item.StudyInstanceUID)):
                    self.end()
                    self.assertTrue(polled.wait(3))
                    self.verify_packet("00123", 1)
                    self.assertFalse(self.store.active())
                    self.output.unlink()
                    for _ in range(2):
                        polled.clear()
                        self.send(image(item))
                        self.assertTrue(polled.wait(3))
                self.assertTrue(self.input.exists())
                self.assertEqual(self.store.head()["state"], "waiting")
                self.assertEqual(len(self.store.status()["packets"]), 3)
                self.assertEqual(self.store.status()["mpps_waiting"], 0)
            finally:
                stop.set()
                self.store.output_ready.set()
                thread.join(3)
            self.assertFalse(thread.is_alive())

    def test_zero_grace_no_images_at_end_first_packet_then_supplement(self):
        self.restart(mpps_grace=0)
        item = self.put()
        self.begin(item)
        self.end()
        self.assertIsNone(self.store.head())
        self.assertEqual(self.store.status()["mpps_waiting"], 0)
        self.send(image(item))
        self.out.poll()
        self.verify_packet("00123", 1)
        self.assertNotIn(b"Nachlieferung", self.output.read_bytes())
        self.collected()
        self.send(image(item))
        self.out.poll()
        self.verify_packet("00123", 1)
        self.assertIn(b"Nachlieferung", self.output.read_bytes())

    def test_zero_grace_next_order_and_timeout_have_no_extra_poll(self):
        self.restart(mpps_grace=0, mpps_timeout=60)
        self.send(image(self.put()))
        new = self.put("456")
        self.out.poll()
        self.verify_packet("00123", 1)
        self.collected()
        self.send(image(new))
        self.tick(60)
        self.verify_packet("456", 1)
        self.assertFalse(self.store.active())

    def test_zero_grace_packaging_failure_does_not_lose_completion(self):
        self.restart(mpps_grace=0)
        item = self.put()
        self.begin(item)
        self.send(image(item))
        with patch("kienzle.gdt.result", side_effect=ValueError("test")):
            with self.assertRaises(ValueError):
                self.end()
        self.assertEqual(self.store.status()["active"], 0)
        self.assertEqual(self.store.status()["mpps_waiting"], 1)
        self.tick(1)
        self.verify_packet("00123", 1)

    def test_m10_empty_image_reference_one_series_three_stills(self):
        with self.servers():
            item = self.put()
            stills = [image(item) for _ in range(3)]
            for img in stills:
                img.SeriesInstanceUID = stills[0].SeriesInstanceUID
            ds = finish(*stills)
            series = ds.PerformedSeriesSequence[0]
            series.ReferencedImageSequence = [Dataset()] + [
                s.ReferencedImageSequence[0] for s in ds.PerformedSeriesSequence
            ]
            ds.PerformedSeriesSequence = [series]
            with mpps_connection(self.cfg) as assoc, connection(self.cfg) as storage:
                self.assertEqual(assoc.send_n_create(start(item), MPPS, self.uid)[0].Status, 0)
                for img in stills:
                    self.assertEqual(storage.send_c_store(img).Status, 0)
                self.assertEqual(assoc.send_n_set(ds, MPPS, self.uid)[0].Status, 0)
                self.assertFalse(self.store.active())
                self.tick(9)
                self.assertFalse(self.output.exists())
                self.assertEqual(assoc.send_n_set(ds, MPPS, self.uid)[0].Status, 0)
                self.tick(1)
                self.verify_packet("00123", 3)
                self.collected()
                self.tick(1800)
                self.assertIsNone(self.store.head())

    def test_no_wait_for_missing_images_even_in_final_message(self):
        item = self.put()
        self.begin(item)
        self.send(image(item))
        other = image(item)
        self.end(other)
        self.tick(10)
        self.verify_packet("00123", 1)
        self.collected()
        self.assertIn("Nachlieferung", self.send(other))
        self.out.poll()
        self.verify_packet("00123", 1)
        self.assertIn(b"6304Sonografie 01.04.2026 09:12 Uhr Bild 2", self.output.read_bytes())
        self.assertEqual(self.store.status()["review"], 0)

    def test_supplements_wait_behind_first_packet_and_keep_original_study(self):
        self.restart(mpps_grace=2)
        old = self.put()
        self.begin(old)
        self.send(image(old))
        self.send(image(old))
        self.end()
        self.tick(1)
        self.assertIsNone(self.store.head())
        self.tick(1)
        names = self.verify_packet("00123", 2)
        original = self.output.read_bytes()
        new = self.put("456")
        self.send(image(new))
        for _ in range(2):
            late = image(old)
            del late.StudyTime
            self.send(late)
            self.assertIn("Duplikat", self.send(late))
        self.end()
        self.tick(1)
        self.assertEqual(self.output.read_bytes(), original)
        self.assertEqual(len(self.store.status()["packets"]), 3)
        for number in (3, 4):
            self.collected()
            self.out.poll()
            names += self.verify_packet("00123", 1)
            data = self.output.read_bytes()
            self.assertIn(b"6220Sonografie 01.04.2026 09:12 Uhr - Nachlieferung", data)
            self.assertIn(f"6304Sonografie 01.04.2026 09:12 Uhr Bild {number}".encode(), data)
            self.assertIn(b"6302000001", data)
        self.assertEqual(len(set(names)), 4)
        self.collected()
        self.assertIsNone(self.store.head())
        self.assertEqual(self.store.active()[0]["study"], new.StudyInstanceUID)
        self.assertEqual(self.store.status()["buffered"], 1)

    def test_supplement_after_patient_repeat_and_conflicting_metadata(self):
        old = self.put()
        self.send(image(old))
        new = self.put()
        self.send(image(new))
        self.tick(10)
        self.collected()
        for attr, value in (("PatientID", "999"), ("AccessionNumber", new.AccessionNumber),
                            ("StudyInstanceUID", generate_uid())):
            wrong = image(old)
            setattr(wrong, attr, value)
            self.assertEqual(self.send(wrong), "Prüfung erforderlich")
        self.assertEqual(self.store.status()["review"], 3)
        self.assertIsNone(self.store.head())
        late = image(old)
        self.send(late)
        late.PixelData = bytes(len(late.PixelData))
        with self.assertRaises(Conflict):
            self.send(late)
        self.out.poll()
        self.verify_packet("00123", 1)
        self.assertIn(b"Nachlieferung", self.output.read_bytes())
        self.collected()
        self.assertIsNone(self.store.head())
        self.assertEqual(self.store.active()[0]["study"], new.StudyInstanceUID)
        self.assertEqual(self.store.status()["buffered"], 1)

    def test_network_late_cine_after_discontinued_and_collection(self):
        with self.servers(), connection(self.cfg) as storage:
            item = self.put()
            self.begin(item)
            self.assertEqual(storage.send_c_store(image(item)).Status, 0)
            self.end(status="DISCONTINUED")
            self.tick(10)
            self.collected()
            loop = sequence(item)
            for _ in range(2):
                self.assertEqual(storage.send_c_store(loop).Status, 0)
            self.out.poll()
            data = self.output.read_bytes()
            self.assertIn(b"Nachlieferung", data)
            self.assertNotIn(b"6303PNG", data)
            self.assertEqual(data.count(b"6303MP4"), 1)
            self.assertIn(b"6304Sonografie 01.04.2026 09:12 Uhr Loop 2", data)
            self.assertEqual(len(read_clip(next(self.output.parent.glob("*.mp4")).read_bytes())), 5)
            self.collected()
            self.assertIsNone(self.store.head())
            self.assertFalse(self.store.active())

    def test_rejection_reports_operation_and_reason_without_dicom_values(self):
        item = self.put()
        self.begin(item)
        ds = finish()
        ds.PatientID = "OTHER_ID"
        with patch("kienzle.mpps.logging.warning") as report:
            self.assertEqual(self.store.procedure_step(self.uid, ds, PEER, False), 0x0106)
        fmt, *values = report.call_args.args
        line = fmt % tuple(values)
        for expected in ("N-SET", "0106", "Auftragsangaben"):
            self.assertIn(expected, line)
        for secret in ("OTHER_ID", self.uid, item.PatientID, str(item.PatientName), PEER):
            self.assertNotIn(secret, line)
        self.assertTrue(self.store.active())

    def test_worklist_midnight_practice_date_and_saved_timestamp(self):
        self.clock = datetime(2027, 1, 1, 23, 5, tzinfo=timezone.utc).timestamp()
        self.restart(practice_timezone="Europe/Berlin")
        step = self.put().ScheduledProcedureStepSequence[0]
        self.assertEqual((step.ScheduledProcedureStepStartDate, step.ScheduledProcedureStepStartTime),
                         ("20270102", "000500"))
        with self.store.session(True) as db:
            db.execute("UPDATE orders SET scheduled='2027-01-01T23:05:00'")
        with self.servers(), connection(self.cfg, wl=True) as assoc:
            query, step = Dataset(), Dataset()
            step.Modality = "US"
            query.ScheduledProcedureStepSequence = [step]
            for day, expected in (("20270101", 0), ("20270102", 1)):
                step.ScheduledProcedureStepStartDate = day + "-" + day
                statuses = [st.Status for st, _ in assoc.send_c_find(query, MWL)]
                self.assertEqual(statuses, [0xFF00] * expected + [0])

    def test_worklist_summer_time_and_non_default_zone(self):
        self.clock = datetime(2027, 6, 30, 22, 30, tzinfo=timezone.utc).timestamp()
        for zone, date, clock in (("Europe/Berlin", "20270701", "003000"),
                                  ("America/New_York", "20270630", "183000")):
            self.restart(practice_timezone=zone)
            step = self.put().ScheduledProcedureStepSequence[0]
            self.assertEqual((step.ScheduledProcedureStepStartDate, step.ScheduledProcedureStepStartTime),
                             (date, clock))

    def test_network_mixed_bundle_after_end_and_restart(self):
        with self.servers(device_ae="M10"):
            item = self.put()
            still, loop = image(item), sequence(item)
            with mpps_connection(self.cfg) as assoc, connection(self.cfg) as storage:
                self.assertEqual(assoc.send_c_echo().Status, 0)
                response, _ = assoc.send_n_create(start(item), MPPS, self.uid)
                self.assertEqual(response.Status, 0)
                self.assertEqual(storage.send_c_store(still).Status, 0)
                response, _ = assoc.send_n_set(finish(still, loop), MPPS, self.uid)
                self.assertEqual(response.Status, 0)
                self.assertFalse(self.store.active())
                self.assertEqual(self.store.status()["mpps_waiting"], 1)
        self.tick(6)
        self.assertIsNone(self.store.head())
        with self.servers():
            with connection(self.cfg) as storage:
                self.assertEqual(storage.send_c_store(loop).Status, 0)
        self.tick(9)
        self.assertFalse(self.output.exists())
        self.tick(1)
        data = self.output.read_bytes()
        self.assertEqual(data.count(b"6305"), 2)
        self.assertEqual(data.count(b"6303PNG"), 1)
        self.assertEqual(data.count(b"6303MP4"), 1)
        self.assertEqual(len(read_clip(next(self.output.parent.glob("*.mp4")).read_bytes())), 5)
        self.collected()
        self.restart()
        self.tick(3600)
        self.assertIsNone(self.store.head())
        self.assertEqual(self.store.status()["buffered"], 0)

    def test_network_requires_correct_ae_and_acknowledges_bad_requests(self):
        with self.servers(device_ae="M10"):
            item = self.put()
            with mpps_connection(self.cfg, calling="OTHER") as assoc:
                self.assertFalse(assoc.is_established)
            with mpps_connection(self.cfg, called="OTHER") as assoc:
                self.assertFalse(assoc.is_established)
            with mpps_connection(self.cfg) as assoc:
                self.assertEqual(assoc.send_n_set(finish(), MPPS, self.uid)[0].Status, 0)
                ds = start(item)
                ds.PerformedProcedureStepStatus = "COMPLETED"
                self.assertEqual(assoc.send_n_create(ds, MPPS, self.uid)[0].Status, 0)
                self.assertTrue(self.store.active())
                ds = start(item)
                self.assertEqual(assoc.send_n_create(ds, MPPS, self.uid)[0].Status, 0)
                self.assertEqual(assoc.send_n_create(ds, MPPS, self.uid)[0].Status, 0)
            self.assertTrue(self.store.active())

    def test_network_separate_associations_and_reopened_database(self):
        with self.servers():
            item = self.put()
            self.send(image(item))
            with mpps_connection(self.cfg) as assoc:
                self.assertEqual(assoc.send_n_create(start(item), MPPS, self.uid)[0].Status, 0)
        with self.servers():
            with mpps_connection(self.cfg, calling="OTHER") as assoc:
                self.assertEqual(assoc.send_n_set(finish(), MPPS, self.uid)[0].Status, 0)
            self.assertTrue(self.store.active())
            with mpps_connection(self.cfg) as assoc:
                self.assertEqual(assoc.send_n_set(finish(), MPPS, self.uid)[0].Status, 0)
        self.tick(10)
        self.verify_packet("00123", 1)

    def test_late_image_inside_grace_gets_full_grace(self):
        item = self.put()
        self.begin(item)
        late = image(item)
        self.send(image(item))
        self.end(late)
        self.tick(9)
        self.send(late)
        self.tick(9)
        self.assertIsNone(self.store.head())
        self.send(late)
        self.tick(1)
        self.verify_packet("00123", 2)

    def test_disabled_has_no_third_server(self):
        with self.servers(transfer_mode="end_exam") as svc:
            self.assertEqual(len(svc.servers), 2)
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", self.cfg.mpps_port))

    def test_new_valid_order_same_patient_and_late_completion(self):
        old = self.put()
        self.begin(old)
        self.send(image(old))
        self.input.write_bytes(request(kind=6311))
        self.incoming.poll()
        self.incoming.poll()
        self.assertEqual(self.store.active()[0]["study"], old.StudyInstanceUID)
        new = self.put()
        self.assertNotEqual(old.StudyInstanceUID, new.StudyInstanceUID)
        self.send(image(new))
        self.tick(8)
        self.end()
        self.send(image(old))
        self.tick(9)
        self.assertFalse(self.output.exists())
        self.tick(1)
        self.verify_packet("00123", 2)
        self.assertEqual(self.store.active()[0]["study"], new.StudyInstanceUID)
        self.collected()
        self.assertEqual(self.store.status()["buffered"], 1)

    def test_new_patient_even_without_mpps_and_queue_busy(self):
        old = self.put()
        self.send(image(old))
        new = self.put("456")
        self.begin(new)
        self.send(image(new))
        self.tick(10)
        self.verify_packet("00123", 1)
        self.end()
        self.tick(10)
        self.verify_packet("00123", 1)
        self.collected()
        self.out.poll()
        self.verify_packet("456", 1)

    def test_timeout_without_mpps_duplicate_does_not_extend(self):
        item = self.put()
        img = image(item)
        self.send(img)
        self.tick(1799)
        self.assertTrue(self.store.active())
        self.send(img)
        self.tick(1)
        self.assertFalse(self.store.active())
        self.assertFalse(self.output.exists())
        self.restart()
        self.tick(10)
        self.verify_packet("00123", 1)

    def test_unfinished_mpps_timeout_from_gdt_no_empty_result(self):
        self.restart(mpps_timeout=60)
        item = self.put()
        self.tick(40)
        self.begin(item)
        self.tick(15)
        self.begin(item)
        self.end(status="IN PROGRESS")
        self.tick(4)
        self.assertTrue(self.store.active())
        self.tick(1)
        self.assertFalse(self.store.active())
        self.tick(10)
        self.assertEqual(self.store.status()["mpps_waiting"], 0)
        self.assertIsNone(self.store.head())
        self.send(image(item))
        self.tick(10)
        self.verify_packet("00123", 1)
        self.assertNotIn(b"Nachlieferung", self.output.read_bytes())

    def test_partial_update_missing_refs_and_restart(self):
        item = self.put()
        self.begin(item)
        self.send(image(item))
        missing = image(item)
        self.end(missing, missing, status=None)
        self.assertTrue(self.store.active())
        self.restart()
        self.end()
        self.tick(9)
        self.assertFalse(self.output.exists())
        self.end()
        self.tick(1)
        self.verify_packet("00123", 1)
        self.collected()
        self.restart()
        self.store.finish_on_startup()
        self.send(missing)
        self.restart()
        self.store.finish_on_startup()
        self.tick(120)
        self.verify_packet("00123", 1)
        self.assertIn(b"Nachlieferung", self.output.read_bytes())
        self.collected()
        self.restart()
        self.store.finish_on_startup()
        self.assertIn("Duplikat", self.send(missing))
        self.assertEqual(self.store.status()["review"], 0)
        self.assertIsNone(self.store.head())

    def test_discontinued_bundles_once(self):
        item = self.put()
        self.begin(item)
        self.send(image(item))
        self.send(image(item))
        with patch("kienzle.mpps.logging.warning") as warning:
            self.end(status="DISCONTINUED")
            warning.assert_called_once()
            self.assertIn("abgebrochen", warning.call_args.args[0])
        self.tick(10)
        self.verify_packet("00123", 2)
        self.collected()
        self.end(status="DISCONTINUED")
        self.assertNotEqual(self.store.procedure_step(self.uid, finish(), PEER, False), 0)
        self.tick(120)
        self.assertIsNone(self.store.head())

    def test_bad_identity_and_conflicting_updates_cannot_close_a_study(self):
        item = self.put()
        for key in ("AccessionNumber", "StudyInstanceUID", "ScheduledProcedureStepID",
                    "RequestedProcedureID", "PatientID"):
            ds = start(item)
            target = ds if key == "PatientID" else ds.ScheduledStepAttributesSequence[0]
            setattr(target, key, "1234")
            self.assertNotEqual(self.store.procedure_step(self.uid, ds, PEER, True), 0)
        ds = start(item)
        ds.ScheduledStepAttributesSequence.append(Dataset())
        self.assertNotEqual(self.store.procedure_step(self.uid, ds, PEER, True), 0)
        self.begin(item)
        self.assertEqual(self.store.procedure_step(generate_uid(), start(item), PEER, True), 0)
        self.assertEqual(self.store.procedure_step(generate_uid(), start(item), "other", True), 0x0124)
        self.assertEqual(self.store.procedure_step(self.uid, finish(), "127.0.0.1/X", False), 0x0124)
        ds = finish()
        ds.PatientID = "9999"
        self.assertNotEqual(self.store.procedure_step(self.uid, ds, PEER, False), 0)
        self.assertNotEqual(self.store.procedure_step(self.uid, finish(status="INVALID"), PEER, False), 0)
        self.assertTrue(self.store.active())

    def test_conversion_in_flight_postpones_final_packet(self):
        item = self.put()
        self.begin(item)
        self.send(image(item))
        with self.store.converting(str(item.StudyInstanceUID)):
            self.end()
            self.tick(150)
            self.assertIsNone(self.store.head())
            self.send(image(item))
        self.tick(10)
        self.verify_packet("00123", 2)

    def test_config_compatibility_and_limits(self):
        self.assertEqual(Config.load(ROOT / "packaging/config-1.0.toml").transfer_mode, "end_exam")
        self.assertEqual(Config(store_port=11114).store_port, 11114)
        f = self.root / "cfg.toml"
        f.write_text('[storage]\ntransfer_mode="mpps"\n[mpps]\nae_title="MPPS_TEST"\n'
                     'port=11555\ntimeout=100\ngrace_period=5\nreference_timeout=60\n')
        cfg = Config.load(f)
        self.assertEqual((cfg.mpps_aet, cfg.mpps_port, cfg.mpps_timeout, cfg.mpps_grace,
                          cfg.mpps_reference_timeout), ("MPPS_TEST", 11555, 100, 5, 60))
        # Legacy reference_timeout is accepted, but no longer constrains the grace period.
        self.assertEqual(replace(cfg, mpps_grace=180).mpps_grace, 180)
        self.assertEqual(Config().mpps_grace, 0)
        for args in ({"mpps_timeout": 0}, {"mpps_grace": -1},
                     {"mpps_port": cfg.store_port}, {"mpps_port": cfg.worklist_port},
                     {"mpps_port": 0}, {"mpps_aet": "x"*17}, {"mpps_grace": True}):
            with self.assertRaises(ValueError):
                replace(cfg, **args)

    def test_commented_templates_cover_every_option_and_keep_local_values(self):
        for name in ("config.example.toml", "config.samba.example.toml"):
            path = ROOT / "config" / name
            text = path.read_text()
            self.assertEqual(Config.load(path).commented(), text)
            options = 0
            lines = text.splitlines()
            for n, line in enumerate(lines):
                if line and line[0] not in "#[":
                    self.assertTrue(lines[n-1].startswith("# "), line)
                    options += 1
            self.assertEqual(options, len(vars(Config())))
        path = self.root / "expanded.toml"
        custom = replace(self.cfg, input_directory='/tmp/Übung "GDT" #1', device_ae="TEST-US",
                         mpps_timeout=2400, archive=True)
        path.write_text(custom.commented())
        self.assertEqual(Config.load(path), custom)
