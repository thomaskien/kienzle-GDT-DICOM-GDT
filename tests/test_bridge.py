"""Synthetic fixtures only. No shares, no medical devices, no installed service."""

import logging
import socket
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from pydicom import dcmread
from pydicom.dataset import Dataset, FileMetaDataset
from pydicom.uid import ExplicitVRLittleEndian, generate_uid
from pynetdicom import AE
from pynetdicom.sop_class import UltrasoundMultiFrameImageStorage, Verification

from kienzle.config import Config
from kienzle.dicom import MWL, US, Services, work_item
from kienzle.exchange import Intake, Output
from kienzle.files import exclusive, publish
from kienzle.gdt import Rejected, encode, parse
from kienzle.images import convert_bmp, single_frame
from kienzle.store import Conflict, Store

ROOT = Path(__file__).resolve().parents[1]
logging.disable(logging.CRITICAL)


def request(pid="00123", kind=6302, **extra):
    fields = {
        "8000": str(kind),
        "8100": "00000",
        "8315": "DS_ID",
        "8316": "T2MED_PX",
        "9206": "2",
        "9218": "02.10",
        "3000": pid,
        "3101": "Prüfung",
        "3102": "Mira",
        "3103": "01021990",
        "3110": "2",
        "8402": "SONO00",
    }
    if kind == 6311:
        fields.update({"6200": "01012020", "6201": "101112", "8432": "01012020", "8439": "101112"})
    fields.update(extra)
    return encode(fields.items())


def image(item, color=True):
    ds = Dataset()
    ds.file_meta = FileMetaDataset()
    ds.file_meta.TransferSyntaxUID = ExplicitVRLittleEndian
    ds.SOPClassUID = US
    ds.SOPInstanceUID = generate_uid(prefix=None)
    ds.SeriesInstanceUID = generate_uid(prefix=None)
    ds.SpecificCharacterSet = "ISO_IR 192"
    for attr in (
        "PatientID",
        "PatientName",
        "AccessionNumber",
        "StudyInstanceUID",
        "PatientBirthDate",
        "PatientSex",
    ):
        setattr(ds, attr, getattr(item, attr))
    ds.Modality = "US"
    ds.StudyDate, ds.StudyTime = "20260401", "091234.02"
    ds.Rows, ds.Columns = 24, 32
    ds.BitsStored = ds.BitsAllocated = 8
    ds.HighBit, ds.PixelRepresentation = 7, 0
    ds.SamplesPerPixel = 3 if color else 1
    ds.PhotometricInterpretation = "RGB" if color else "MONOCHROME2"
    if color:
        ds.PlanarConfiguration = 0
    ds.PixelData = bytes(range(256)) * 3 * ds.SamplesPerPixel
    return ds


def ports(count=2):
    with ExitStack() as stack:
        socks = [stack.enter_context(socket.socket()) for _ in range(count)]
        for sock in socks:
            sock.bind(("127.0.0.1", 0))
        return [s.getsockname()[1] for s in socks]


@contextmanager
def connection(cfg, wl=False, called=None, calling="M10"):
    ae = AE(ae_title=calling)
    ae.acse_timeout, ae.dimse_timeout, ae.network_timeout = 4, 6, 6
    ae.add_requested_context(Verification)
    if wl:
        ae.add_requested_context(MWL)
    else:
        ae.add_requested_context(US, [ExplicitVRLittleEndian])
        ae.add_requested_context(UltrasoundMultiFrameImageStorage)
    assoc = ae.associate(
        "127.0.0.1",
        cfg.worklist_port if wl else cfg.store_port,
        ae_title=called or (cfg.worklist_aet if wl else cfg.store_aet),
    )
    try:
        yield assoc
    finally:
        if assoc.is_established:
            assoc.release()


def find(assoc, pid="", station="M10"):
    q = Dataset()
    q.SpecificCharacterSet = "ISO_IR 192"
    q.PatientID = pid
    for field in (
        "PatientName",
        "AccessionNumber",
        "StudyInstanceUID",
        "PatientBirthDate",
        "PatientSex",
    ):
        setattr(q, field, "")
    step = Dataset()
    step.ScheduledStationAETitle = station
    step.ScheduledProcedureStepID = ""
    step.Modality = "US"
    q.ScheduledProcedureStepSequence = [step]
    results = []
    for status, row in assoc.send_c_find(q, MWL):
        if status.Status in (0xFF00, 0xFF01):
            results.append(row)
        elif status.Status == 0:
            return results
        else:
            raise RuntimeError("C-FIND failed")
    raise RuntimeError("C-FIND incomplete")


class Case(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.clock = 1800000000
        self.input = self.root / "export" / "sonoexpo.gdt"
        self.output = self.root / "import" / "sonoimpo.gdt"
        self.input.parent.mkdir()
        self.output.parent.mkdir()
        self.cfg = Config(
            mountpoint="",
            input_directory=str(self.input.parent),
            output_directory=str(self.output.parent),
            state_directory=str(self.root / "state"),
            archive_directory=str(self.root / "archive"),
        )
        self.restart()

    def restart(self, **changes):
        self.cfg = replace(self.cfg, **changes)
        self.store = Store(self.cfg, lambda: self.clock)
        self.incoming = Intake(self.store)
        self.out = Output(self.store)

    def put(self, pid="00123", kind=6302):
        self.input.write_bytes(request(pid, kind))
        self.incoming.poll()
        self.incoming.poll()
        self.assertFalse(self.input.exists())
        current = self.store.active()
        self.assertEqual(len(current), 1)
        return work_item(current[0], "M10")

    def send(self, img):
        return self.store.receive(
            img,
            bytes(str(img.SOPInstanceUID), "ascii") + img.PixelData,
            single_frame(img, img.file_meta.TransferSyntaxUID),
        )

    def collected(self):
        self.output.unlink()
        self.out.poll()
        self.out.poll()

    def verify_packet(self, pid, count):
        data = self.output.read_bytes()
        rows = data.splitlines(keepends=True)
        for line in rows:
            self.assertTrue(line.endswith(b"\r\n"))
            self.assertEqual(int(line[:3]), len(line))
        keys = [line[3:7].decode() for line in rows]
        compact = self.cfg.transfer_mode == "immediate" and self.cfg.immediate_text != "classic"
        expected = "8000 8100 8315 8316 9206 9218 3000 8402 6200 6201".split()
        if not compact or "6220" in keys:
            expected.append("6220")
        expected += ["6302", "6303", "6304", "6305"] * count
        if not compact:
            expected += ["8410", "8411", "8432", "8439"]
        self.assertEqual(keys, expected)
        values = {row[3:7]: row[7:-2] for row in rows}
        self.assertEqual(values[b"8000"], b"6310")
        self.assertEqual(int(values[b"8100"]), len(data))
        self.assertEqual(values[b"8315"], b"T2MED_PX")
        self.assertEqual(values[b"8316"], b"DS_ID")
        self.assertEqual(values[b"3000"], pid.encode())
        self.assertEqual(values[b"6200"], b"01042026")
        self.assertEqual(values[b"6201"], b"091234")
        if not compact:
            self.assertEqual(values[b"8439"], b"091234")
        names = [row[7:-2].decode() for row in rows if row[3:7] == b"6305"]
        self.assertEqual(len(set(names)), count)
        for name in names:
            self.assertRegex(name, r"^" + pid + r"_20260401_091234_[0-9]{3,}\.png$")
            with Image.open(self.output.parent / name) as img:
                img.verify()
        return names


class Workflow(Case):
    def test_toml(self):
        cfg = Config.load(ROOT / "config/config.example.toml")
        self.assertEqual(cfg, Config())
        self.assertEqual([cfg.worklist_aet, cfg.store_aet], ["KIENZLE_WL", "KIENZLE_STORE"])
        self.assertTrue(cfg.accepts("127.0.0.1"))
        self.assertFalse(cfg.accepts("192.168.10.1"))
        f = self.root / "test.toml"
        f.write_text("[gdt]\nsatzart = 6311\n")
        self.assertEqual(Config.load(f).satzart, 6311)
        for s in (
            '[gdt]\nsatzart="6302"',
            "[gdt]\nsatzart=6301",
            "[gdt]\nsatzart=6310",
            "[gdt]\nsaztart=6302",
            '[storage]\ntransfer_mode="wait"',
            "[storage]\nport=11112",
            '[gdt]\ninput_filename="../order"',
            '[archive]\nenabled="false"',
            '[worklist]\nae_title="X\\\\A"',
        ):
            f.write_text(s)
            with self.assertRaises(ValueError):
                Config.load(f)

    def test_reject_invalid_order(self):
        for data in (
            request()[:-2],
            request().replace(b"00000", b"1234")[:-3],
            request("000"),
            request("X"),
            request(kind=6311),
            request(kind=6301),
            request(**{"8402": "EKG01"}),
            request(**{"3103": "31029999"}),
            request(**{"8315": "OTHER"}),
            request().replace(b"0138000", b"0148000"),
            request().replace(b"81000", b"81009"),
            request(**{"3101": "X^Etc"}),
        ):
            with self.assertRaises(Rejected):
                parse(data, self.cfg)

    def test_satzart_6311_and_incomplete(self):
        self.restart(satzart=6311)
        self.input.write_bytes(request(kind=6311)[:45])
        self.incoming.poll()
        self.assertFalse(self.store.active())
        self.input.write_bytes(request(kind=6311))
        self.incoming.poll()
        self.assertFalse(self.store.active())
        self.incoming.poll()
        (old,) = self.store.active()
        self.assertEqual(old["family"], "Prüfung")
        self.assertEqual(old["birth"], "1990-02-01")
        self.assertEqual(old["sex"], "F")
        self.clock += 1799
        self.put("222", 6302)
        self.assertEqual(self.store.active(), [old])
        self.clock += 1
        self.assertFalse(self.store.active())
        self.assertEqual(self.store.status()["review"], 1)
        self.assertIsNone(self.store.head())

    def test_claim_after_crash(self):
        self.input.write_bytes(request())
        self.incoming.poll()
        real = Path.unlink

        def fail(p, *a, **kw):
            if p.suffix == ".pending":
                raise OSError("test")
            return real(p, *a, **kw)

        with patch.object(Path, "unlink", fail), self.assertRaises(OSError):
            self.incoming.poll()
        (first,) = self.store.active()
        self.restart()
        self.incoming.poll()
        self.incoming.poll()
        self.assertEqual([first], self.store.active())
        self.assertEqual(list(self.input.parent.iterdir()), [])

    def test_end_exam_timer_restart_and_duplicate(self):
        item = self.put()
        a = image(item)
        self.send(a)
        self.clock += 119
        self.assertEqual(len(self.store.active()), 1)
        self.send(image(item, False))
        self.restart()
        self.clock += 119
        self.send(a)
        self.assertEqual(len(self.store.active()), 1)
        self.assertIsNone(self.store.head())
        self.clock += 1
        self.assertFalse(self.store.active())
        self.out.poll()
        names = self.verify_packet("00123", 2)
        with Image.open(self.output.parent / names[0]) as converted:
            self.assertEqual(converted.tobytes(), a.PixelData)
        self.assertFalse(Path(self.cfg.archive_directory).exists())
        self.assertEqual(self.store.status()["buffered"], 2)
        self.collected()
        self.assertEqual(self.store.status()["buffered"], 0)
        self.send(a)
        self.assertIsNone(self.store.head())
        with self.store.session() as db:
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM images WHERE original IS NOT NULL").fetchone()[0],
                0,
            )

    def test_new_patient_late_image(self):
        first = self.put()
        self.send(image(first))
        self.clock += 1
        second = self.put("456")
        self.out.poll()
        self.verify_packet("00123", 1)
        self.clock += 1799
        self.send(image(first))
        self.collected()
        self.out.poll()
        self.verify_packet("00123", 1)
        self.assertEqual(self.store.active()[0]["study"], second.StudyInstanceUID)
        self.clock += 1
        self.assertFalse(self.store.active())
        self.collected()
        self.assertIsNone(self.store.head())

    def test_immediate_serialized_even_in_same_second(self):
        self.restart(transfer_mode="immediate")
        item = self.put()
        for _ in range(2):
            self.send(image(item))
        self.out.poll()
        one = self.verify_packet("00123", 1)
        self.out.poll()
        self.assertEqual(one, self.verify_packet("00123", 1))
        self.output.unlink()
        self.out.poll()
        self.assertFalse(self.output.exists())
        self.out.poll()
        self.out.poll()
        self.assertNotEqual(one, self.verify_packet("00123", 1))
        self.collected()
        self.clock += 899
        self.assertTrue(self.store.active())
        self.clock += 1
        self.assertFalse(self.store.active())
        self.assertIsNone(self.store.head())

    def test_never_overwrite_and_ambiguous_recovery(self):
        self.restart(transfer_mode="immediate")
        self.send(image(self.put()))
        self.output.write_bytes(b"busy")
        self.out.poll()
        self.assertEqual(self.output.read_bytes(), b"busy")
        self.output.unlink()
        self.store.transition(1, "ready", "publishing", str(self.output))
        self.restart()
        with self.assertRaises(OSError):
            self.out.poll()
        self.assertFalse(self.output.exists())
        self.out.resolve(1, "ready")
        self.out.poll()
        self.verify_packet("00123", 1)
        self.restart()
        self.out.poll()
        self.collected()
        self.assertIsNone(self.store.head())

    def test_publication_order_and_failed_writes(self):
        self.restart(transfer_mode="immediate")
        img = image(self.put())
        self.send(img)
        with (
            patch("kienzle.exchange.publish", side_effect=OSError("test")),
            self.assertRaises(OSError),
        ):
            self.out.poll()
        self.assertEqual(self.store.head()["state"], "ready")
        self.assertFalse(self.output.exists())
        with patch("kienzle.exchange.publish", wraps=publish) as put:
            self.out.poll()
            self.assertEqual([a.args[0].suffix for a in put.call_args_list], [".png", ".gdt"])
        self.output.unlink()
        self.out.poll()
        folder = self.output.parent
        folder.rename(self.root / "offline")
        with self.assertRaises(OSError):
            self.out.poll()
        self.assertFalse(folder.exists())
        (self.root / "offline").rename(folder)
        self.out.poll()
        self.assertIsNotNone(self.store.head())
        self.out.poll()
        self.assertIsNone(self.store.head())

    def test_wrong_patient_unknown_study_same_patient_two_exams(self):
        a, b = self.put(), self.put()
        self.assertNotEqual(a.StudyInstanceUID, b.StudyInstanceUID)
        for key, bad in [
            ("PatientID", "222"),
            ("AccessionNumber", a.AccessionNumber),
            ("PatientName", "Other"),
            ("StudyInstanceUID", generate_uid()),
            ("PatientBirthDate", "19850303"),
            ("PatientSex", "M"),
        ]:
            ds = image(b)
            setattr(ds, key, bad)
            self.send(ds)
        self.assertEqual(self.store.status()["review"], 6)
        self.assertIsNone(self.store.head())
        self.assertIsNone(self.store.active()[0]["last_image"])
        self.send(image(a))
        self.assertIsNone(self.store.active()[0]["last_image"])
        self.assertIsNotNone(self.store.head())

    def test_duplicate_sop_conflict(self):
        ds = image(self.put())
        self.send(ds)
        ds.PixelData = bytes(len(ds.PixelData))
        with self.assertRaises(Conflict):
            self.send(ds)
        self.assertEqual(self.store.status()["buffered"], 1)

    def test_concurrent_single_active(self):
        def new(i):
            self.store.accept(str(i), parse(request(str(i + 1)), self.cfg))

        with ThreadPoolExecutor(max_workers=4) as threads:
            list(threads.map(new, range(8)))
        self.assertEqual(len(self.store.active()), 1)
        self.assertIsNone(self.store.head())

    def test_lock_share_guard_symlink(self):
        with exclusive(self.root), self.assertRaises(BlockingIOError):
            with exclusive(self.root):
                self.fail()
        self.input.symlink_to(ROOT / "config/config.example.toml")
        with self.assertRaises(OSError):
            self.incoming.poll()
        self.assertTrue(self.input.is_symlink())
        cfg = replace(self.cfg, mountpoint=str(self.root), state_directory="/var/lib/testdata")
        with self.assertRaises(OSError):
            cfg.exchange(False)

    def test_jpeg_and_rle(self):
        from io import BytesIO

        from pydicom.encaps import encapsulate
        from pydicom.uid import JPEGBaseline8Bit, RLELossless

        ds = image(self.put(), False)
        original = ds.PixelData
        ds.compress(RLELossless)
        with Image.open(BytesIO(single_frame(ds, RLELossless))) as decoded:
            self.assertEqual(decoded.tobytes(), original)
        jpg = BytesIO()
        Image.frombytes("L", (ds.Columns, ds.Rows), original).save(jpg, "JPEG")
        ds.PixelData = encapsulate([jpg.getvalue()])
        with (
            Image.open(BytesIO(single_frame(ds, JPEGBaseline8Bit))) as result,
            Image.open(jpg) as ref,
        ):
            self.assertEqual(result.tobytes(), ref.tobytes())

    def test_replacement_during_claim_and_bad_gdt(self):
        self.input.write_bytes(request())
        self.incoming.poll()
        real = self.store.accept

        def during(token, patient):
            self.input.write_bytes(request("0077"))
            return real(token, patient)

        with patch.object(self.store, "accept", side_effect=during):
            self.incoming.poll()
        self.assertEqual(self.input.read_bytes(), request("0077"))
        self.incoming.poll()
        self.incoming.poll()
        self.assertEqual(self.store.active()[0]["patient_id"], "0077")
        self.input.write_bytes(b"not GDT")
        self.incoming.poll()
        self.incoming.poll()
        self.assertEqual(self.store.active()[0]["patient_id"], "0077")
        self.assertEqual(self.store.status()["review"], 1)

    def test_bmp_conversion(self):
        src = self.root / "test.bmp"
        dst = self.root / "test.png"
        bitmap = Image.new("RGB", (137, 95), (190, 52, 10))
        bitmap.save(src)
        convert_bmp(src, dst)
        with Image.open(dst) as result:
            self.assertEqual(result.tobytes(), bitmap.tobytes())
        with self.assertRaises(FileExistsError):
            convert_bmp(src, dst)
        self.assertTrue(src.exists())


class Network(Case):
    def setUp(self):
        super().setUp()
        a, b = ports()
        self.restart(worklist_port=a, store_port=b, device_ae="M10", archive=True)
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(Services(self.cfg, self.store))

    def test_find_store_and_archive(self):
        self.put()
        with connection(self.cfg, True) as sc:
            self.assertEqual(sc.send_c_echo().Status, 0)
            self.assertFalse(find(sc, pid="777"))
            self.assertFalse(find(sc, station="OTHER"))
            (item,) = find(sc)
            self.assertEqual(str(item.PatientName), "Prüfung^Mira")
            self.assertEqual(
                item.ScheduledProcedureStepSequence[0].ScheduledProcedureStepID,
                item.AccessionNumber,
            )
        ds = image(item)
        with connection(self.cfg) as sc:
            self.assertEqual(sc.send_c_echo().Status, 0)
            for _ in range(2):
                self.assertEqual(sc.send_c_store(ds).Status, 0)
        (saved,) = Path(self.cfg.archive_directory).glob("*.dcm")
        self.assertEqual(dcmread(saved).PixelData, ds.PixelData)
        self.clock += 120
        with connection(self.cfg, True) as sc:
            self.assertFalse(find(sc))
        self.out.poll()
        self.verify_packet("00123", 1)
        self.collected()
        self.assertTrue(saved.exists())

    def test_reject_wrong_ae_and_invalid_frame_count(self):
        for kw in [{"called": "OTHER"}, {"calling": "OTHER"}]:
            with connection(self.cfg, True, **kw) as sc:
                self.assertFalse(sc.is_established)
        ds = image(self.put())
        with connection(self.cfg) as sc:
            self.assertTrue(
                any(
                    c.abstract_syntax == UltrasoundMultiFrameImageStorage
                    for c in sc.accepted_contexts
                )
            )
            ds.NumberOfFrames = 2
            ds.PixelData *= 2
            self.assertNotEqual(sc.send_c_store(ds).Status, 0)
            ds.NumberOfFrames = 1
            ds.PixelData = b"\x00\x00"
            self.assertNotEqual(sc.send_c_store(ds).Status, 0)
        self.assertIsNone(self.store.active()[0]["last_image"])
        self.assertIsNone(self.store.head())

    def test_storage_failure_is_not_acknowledged(self):
        ds = image(self.put())
        with (
            patch("kienzle.store.publish", side_effect=OSError("test")),
            connection(self.cfg) as sc,
        ):
            self.assertEqual(sc.send_c_store(ds).Status, 0xA700)
        self.assertEqual(self.store.status()["buffered"], 0)
