"""Synthetic immediate results with one readable title per attachment."""

from datetime import datetime, timezone

from kienzle.config import Config
from test_bridge import Case, image
from test_cine import sequence


class Compact(Case):
    def title(self, expected, header=None):
        self.out.poll()
        data = self.output.read_bytes()
        rows = data.splitlines(keepends=True)
        self.assertTrue(all(int(row[:3]) == len(row) and row.endswith(b"\r\n") for row in rows))
        fields = {r[3:7].decode(): r[7:-2].decode("cp437") for r in rows}
        self.assertEqual(int(fields["8100"]), len(data))
        self.assertEqual(fields["6304"], expected)
        self.assertEqual(fields["6302"], "000001")
        self.assertEqual(fields["8000"], "6310")
        self.assertEqual(fields["8402"], self.cfg.procedure)
        self.assertEqual(fields["6200"], "01042026")
        self.assertEqual(fields["6201"], "091234")
        self.assertTrue((self.output.parent / fields["6305"]).is_file())
        self.assertTrue({"8410", "8411", "8432", "8439"}.isdisjoint(fields))
        self.assertEqual(fields.get("6220"), header)
        self.assertEqual(len(fields), len(rows))
        self.collected()

    def test_number_per_study_after_collect_restart_and_late_delivery(self):
        self.restart(transfer_mode="immediate")
        a = self.put()
        obj = image(a)
        self.send(obj)
        self.send(obj)
        self.title(
            "Sonografie 15.01.2027 09:00 Uhr Bild 1",
            "Sonografie 15.01.2027 09:00 Uhr automatischer Bildimport",
        )
        self.restart()
        self.send(image(a))
        self.title("Sonografie 15.01.2027 09:00 Uhr Bild 2")
        self.clock += 120
        b = self.put()
        self.send(image(b))
        self.title(
            "Sonografie 15.01.2027 09:02 Uhr Bild 1",
            "Sonografie 15.01.2027 09:02 Uhr automatischer Bildimport",
        )
        self.send(image(a))
        self.title("Sonografie 15.01.2027 09:00 Uhr Bild 3")
        self.send(image(b))
        self.title("Sonografie 15.01.2027 09:02 Uhr Bild 2")

    def test_mixed_and_waiting_for_collection(self):
        self.restart(transfer_mode="immediate")
        a = self.put()
        self.send(image(a))
        ds = sequence(a)
        self.store.receive(ds, b"synthetic-dicom", b"synthetic-attachment")
        self.send(image(a))
        self.title(
            "Sonografie 15.01.2027 09:00 Uhr Bild 1",
            "Sonografie 15.01.2027 09:00 Uhr automatischer Bildimport",
        )
        self.title("Sonografie 15.01.2027 09:00 Uhr Loop 2")
        self.title("Sonografie 15.01.2027 09:00 Uhr Bild 3")

    def test_repeat_and_summer_time(self):
        self.restart(transfer_mode="immediate", immediate_text="each")
        self.clock = datetime(2026, 6, 30, 22, 12, 45, tzinfo=timezone.utc).timestamp()
        item = self.put()
        for number in (1, 2):
            self.clock += 70
            self.send(image(item))
            self.title(
                f"Sonografie 01.07.2026 00:12 Uhr Bild {number}",
                "Sonografie 01.07.2026 00:12 Uhr automatischer Bildimport",
            )

    def test_each_keeps_start_and_title_through_image_23(self):
        self.restart(transfer_mode="immediate", immediate_text="each")
        self.clock = datetime(2026, 12, 30, 16, 4, 11, tzinfo=timezone.utc).timestamp()
        item = self.put()
        for number in range(1, 24):
            self.clock += 55
            self.send(image(item))
            self.title(
                f"Sonografie 30.12.2026 17:04 Uhr Bild {number}",
                "Sonografie 30.12.2026 17:04 Uhr automatischer Bildimport",
            )
            if number == 16:
                self.restart()

    def test_original_profile_and_toml(self):
        p = self.root / "settings.toml"
        p.write_text('[gdt]\nimmediate_text = "classic"\npractice_timezone = "Europe/Berlin"\n')
        self.assertEqual(Config.load(p).immediate_text, "classic")
        for bad in (
            'immediate_text = "all"',
            'practice_timezone = "bad-zone"',
            "immediate_text = true",
        ):
            p.write_text("[gdt]\n" + bad + "\n")
            with self.assertRaises(ValueError):
                Config.load(p)
        self.restart(transfer_mode="immediate", immediate_text="classic")
        item = self.put()
        self.send(image(item))
        self.restart(immediate_text="first")
        self.out.poll()
        old = self.output.read_bytes()
        self.assertIn(b"6220Sonographie vom 01.04.2026 - 1 Bild", old)
        self.assertIn(b"6304Sonographie 01.04.2026 - Bild 1 von 1", old)
        self.assertIn(b"8411Sonographie", old)
        self.collected()
        self.send(image(item))
        self.title("Sonografie 15.01.2027 09:00 Uhr Bild 2")
