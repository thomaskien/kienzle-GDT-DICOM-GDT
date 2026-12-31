"""Version 1.1 regression fixtures. All DICOM data is synthetic and local."""

import datetime
import sqlite3
from dataclasses import replace
from fractions import Fraction
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import av
from PIL import Image
from pydicom.encaps import encapsulate
from pydicom.uid import ExplicitVRLittleEndian, JPEGBaseline8Bit, RLELossless
from pynetdicom import AE
from pynetdicom.sop_class import SecondaryCaptureImageStorage, Verification

from kienzle import gdt
from kienzle.cine import check_codec, cine_mp4, timing
from kienzle.config import Config
from kienzle.dicom import Services, US, US_MULTI
from kienzle.store import SCHEMA
from test_bridge import Case, ROOT, connection, image, ports


def sequence(item, n=5, color=True):
    ds = image(item, color)
    ds.SOPClassUID = US_MULTI
    ds.NumberOfFrames = n
    ds.FrameTime = 40
    ds.FrameIncrementPointer = 0x00181063
    ds.PixelData = b"".join(bytes([20 + i % 6 * 35]) * len(ds.PixelData) for i in range(n))
    return ds


def read_clip(data):
    with av.open(BytesIO(data), mode="r", format="mp4") as c:
        (v,) = c.streams.video
        assert v.codec_context.name == "h264" and not c.streams.audio
        result = []
        for f in c.decode(video=0):
            result.append((f.pts * f.time_base, int(f.to_ndarray(format="rgb24").mean())))
        return result


class Cine(Case):
    def test_video_codecs(self):
        check_codec()

    def test_mp4_uses_h264_baseline(self):
        ds = sequence(self.put(), 3)
        data = cine_mp4(ds, ExplicitVRLittleEndian, 25)
        with av.open(BytesIO(data), mode="r", format="mp4") as clip:
            self.assertEqual(sum(1 for _ in clip.decode(video=0)), 3)
            codec = clip.streams.video[0].codec_context
            self.assertEqual(codec.name, "h264")
            self.assertIn(codec.profile, ("Baseline", "Constrained Baseline"))

    def test_existing_toml_and_limits(self):
        self.assertEqual(Config.load(ROOT / "packaging/config-1.0.toml"), Config())
        self.assertEqual(Config.load(ROOT / "config/config.samba.example.toml").mountpoint, "")
        for args in (
            {"max_cine_mib": 0},
            {"max_cine_mib": 513},
            {"cine_fps": 0},
            {"cine_fps": 241},
        ):
            with self.assertRaises(ValueError):
                replace(self.cfg, **args)

    def test_variable_rate_and_padding(self):
        ds = sequence(self.put(), 4, color=False)
        ds.Rows, ds.Columns = 31, 33
        ds.PixelData = b"".join(bytes([level]) * (31 * 33) for level in (20, 50, 90, 180))
        ds.FrameIncrementPointer = 0x00181065
        ds.FrameTimeVector = [0, 40, 35, 65]
        data = cine_mp4(ds, ExplicitVRLittleEndian, 25)
        with av.open(BytesIO(data), mode="r", format="mp4") as c:
            self.assertEqual((c.streams.video[0].width, c.streams.video[0].height), (34, 32))
        self.assertEqual([x[0] * 1000 for x in read_clip(data)], [0, 40, 75, 140])

    def test_rate_fallbacks(self):
        ds = sequence(self.put(), 3)
        del ds.FrameTime
        for tag, rate in ((None, 24), ("RecommendedDisplayFrameRate", 30), ("CineRate", 20)):
            if tag:
                setattr(ds, tag, rate)
            self.assertEqual(timing(ds, 3, 24)[1], rate)
        ds.FrameTime = 50.5
        self.assertEqual(timing(ds, 3, 25)[0], [0, 50500, 101000])

    def test_jpeg_and_rle_cine(self):
        ds = sequence(self.put(), 3, color=False)
        ds.compress(RLELossless)
        self.assertEqual(len(read_clip(cine_mp4(ds, RLELossless, 25))), 3)
        ds = sequence(self.put(), 3)
        jpgs = []
        for level in [20, 100, 180]:
            buf = BytesIO()
            Image.new("RGB", (32, 24), (level, 30, 40)).save(buf, "JPEG")
            jpgs.append(buf.getvalue())
        ds.PixelData = encapsulate(jpgs)
        self.assertEqual(len(read_clip(cine_mp4(ds, JPEGBaseline8Bit, 25))), 3)
        ds.PixelData = encapsulate(jpgs[:2])
        with self.assertRaises(ValueError):
            cine_mp4(ds, JPEGBaseline8Bit, 25)

    def test_bad_timing_and_frame_counts(self):
        ds = sequence(self.put(), 3)
        for vector in ([0, 20], [2, 20, 20], [0, 0, 20], [0, 20, -40]):
            ds.FrameTimeVector = vector
            with self.assertRaises(ValueError):
                cine_mp4(ds, ExplicitVRLittleEndian, 25)
        del ds.FrameTimeVector
        ds.NumberOfFrames = 4097
        with self.assertRaises(ValueError):
            cine_mp4(ds, ExplicitVRLittleEndian, 25)

    def test_legacy_queue(self):
        # Build a real 1.0 table with no MP4 column and open it twice.
        dbpath = self.root / "legacy"
        dbpath.mkdir()
        with sqlite3.connect(dbpath / "state.sqlite3") as db:
            db.executescript(SCHEMA)
            self.assertNotIn("mp4", {r[1] for r in db.execute("PRAGMA table_info(images)")})
            db.execute("INSERT INTO packets(state,gdt,created) VALUES('waiting',?,0)", (b"old",))
        self.restart(state_directory=str(dbpath))
        self.restart()
        self.assertEqual(self.store.head()["gdt"], b"old")
        with self.store.session() as db:
            self.assertEqual(
                [r[1] for r in db.execute("PRAGMA table_info(images)")].count("mp4"), 1
            )

    def test_mixed_gdt(self):
        result = gdt.result(self.cfg, "123", datetime.datetime.now(), ["1.png", "2.mp4"])
        self.assertEqual(
            [x[7:] for x in result.splitlines() if x[3:7] == b"6303"], [b"PNG", b"MP4"]
        )
        with self.assertRaises(ValueError):
            gdt.result(self.cfg, "123", datetime.datetime.now(), ["../1.mp4"])


class DicomCine(Case):
    def service(self, **kw):
        first, second = ports()
        self.restart(worklist_port=first, store_port=second, store_aet="KIENZLE_ST", **kw)
        return Services(self.cfg, self.store)

    def test_m10_association_and_actual_transfer(self):
        with self.service(archive=True):
            item = self.put()
            ds = sequence(item)
            ae = AE(ae_title="AE")
            uids = (Verification, US, US_MULTI, SecondaryCaptureImageStorage)
            for uid in uids:
                ae.add_requested_context(uid, [ExplicitVRLittleEndian])
            client = ae.associate("127.0.0.1", self.cfg.store_port, ae_title=self.cfg.store_aet)
            try:
                self.assertTrue(client.is_established)
                self.assertEqual(
                    {ctx.abstract_syntax for ctx in client.accepted_contexts}, set(uids)
                )
                self.assertEqual(client.send_c_echo().Status, 0)
                for obj in (image(item), ds, ds):
                    self.assertEqual(client.send_c_store(obj).Status, 0)
            finally:
                client.release()
                ae.shutdown()
        self.assertEqual(len(list(Path(self.cfg.archive_directory).glob("*.dcm"))), 2)
        self.assertEqual(self.store.status()["buffered"], 2)
        self.restart()
        self.clock += self.cfg.end_exam_timeout
        self.store.expire()
        self.out.poll()
        data = self.output.read_bytes()
        rows = data.splitlines(keepends=True)
        self.assertEqual(int(rows[1][7:-2]), len(data))
        self.assertTrue(all(int(r[:3]) == len(r) and r.endswith(b"\r\n") for r in rows))
        self.assertEqual([r[7:-2] for r in rows if r[3:7] == b"6303"], [b"PNG", b"MP4"])
        still, cine = [self.output.parent / r[7:-2].decode() for r in rows if r[3:7] == b"6305"]
        with Image.open(still) as photo:
            photo.verify()
        frames = read_clip(cine.read_bytes())
        self.assertEqual([p for p, _ in frames], [Fraction(i, 25) for i in range(5)])
        for i, (_, level) in enumerate(frames):
            self.assertLessEqual(abs(level - (20 + i * 35)), 5)
        self.collected()
        self.assertEqual(self.store.status()["buffered"], 0)

    def test_immediate_and_single_frame_in_multiframe_class(self):
        with self.service(transfer_mode="immediate"):
            item = self.put()
            with connection(self.cfg) as sc:
                for n, ext in ((3, "mp4"), (1, "png")):
                    ds = sequence(item, n)
                    self.assertEqual(sc.send_c_store(ds).Status, 0)
                    self.out.poll()
                    output = self.output.read_bytes()
                    self.assertIn(("6303" + ext.upper()).encode(), output)
                    if n > 1:
                        self.assertIn(b"6304Sonografie 15.01.2027 09:00 Uhr Loop 1", output)
                        self.assertIn(
                            b"6220Sonografie 15.01.2027 09:00 Uhr automatischer Bildimport", output
                        )
                    else:
                        self.assertIn(b"6304Sonografie 15.01.2027 09:00 Uhr Bild 2", output)
                        self.assertFalse(any(line[3:7] == b"6220" for line in output.splitlines()))
                    self.assertEqual(len(list(self.output.parent.glob("*." + ext))), 1)
                    self.collected()

    def test_no_acknowledgement_for_broken_clips(self):
        with self.service():
            ds = sequence(self.put())
            with connection(self.cfg) as sc:
                with patch("kienzle.cine._verify", side_effect=ValueError("test")):
                    self.assertEqual(sc.send_c_store(ds).Status, 0xC210)
                ds.PixelData = ds.PixelData[:-100]
                self.assertEqual(sc.send_c_store(ds).Status, 0xC210)
                del ds.NumberOfFrames
                self.assertEqual(sc.send_c_store(ds).Status, 0xC210)
        self.assertEqual(self.store.status()["buffered"], 0)
        self.assertIsNone(self.store.active()[0]["last_image"])

    def test_still_in_multiframe_class_uses_image_limit(self):
        with self.service(max_cine_mib=1, max_file_mib=2):
            ds = sequence(self.put(), 1)
            ds.Rows = ds.Columns = 640
            ds.PixelData = bytes(640 * 640 * 3)
            with connection(self.cfg) as sc:
                self.assertEqual(sc.send_c_store(ds).Status, 0)
        self.assertEqual(self.store.status()["buffered"], 1)

    def test_cine_limit(self):
        with self.service(max_cine_mib=1):
            ds = sequence(self.put(), 2)
            ds.Rows = ds.Columns = 512
            ds.PixelData = bytes(512 * 512 * 3 * 2)
            with connection(self.cfg) as sc:
                self.assertEqual(sc.send_c_store(ds).Status, 0xA700)
        self.assertEqual(self.store.status()["buffered"], 0)
