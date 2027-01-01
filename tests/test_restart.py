"""Restart and MPPS signalling with synthetic orders and local DICOM associations."""

import contextlib
import io
import sqlite3
from unittest.mock import patch

from pydicom.uid import generate_uid

from kienzle import cli
from kienzle.config import Config
from kienzle.dicom import MPPS, Services
from test_bridge import Case, connection, image, ports
from test_mpps import PEER, finish, mpps_connection, start


class Startup(Case):
    def setUp(self):
        super().setUp()
        self.restart(transfer_mode="mpps")

    def launch(self):
        self.restart()
        self.store.finish_on_startup()
        self.out.poll()

    def test_seven_images_without_end_restart_twice(self):
        item = self.put()
        for count in (3, 3, 1):
            self.assertEqual(self.store.procedure_step(generate_uid(), start(item), PEER, True), 0)
            for _ in range(count):
                self.send(image(item))
        self.launch()
        self.assertFalse(self.store.active())
        self.verify_packet("00123", 7)
        packet = self.store.head()["id"]
        self.launch()
        self.assertEqual(self.store.head()["id"], packet)
        self.assertEqual(self.store.status()["mpps_waiting"], 0)
        self.collected()
        self.launch()
        self.assertIsNone(self.store.head())
        self.assertFalse(self.output.exists())

    def test_empty_and_immediate_orders_not_resent(self):
        self.put()
        self.launch()
        self.assertFalse(self.store.active())
        self.assertIsNone(self.store.head())
        self.restart(transfer_mode="immediate")
        self.send(image(self.put()))
        self.out.poll()
        self.collected()
        self.launch()
        self.assertFalse(self.store.active())
        self.assertIsNone(self.store.head())
        self.assertFalse(self.output.exists())

    def test_drain_grace_before_current_and_preserve_occupied_output(self):
        self.send(image(self.put()))
        self.send(image(self.put("456")))
        self.output.write_bytes(b"busy")
        self.launch()
        self.assertFalse(self.store.active())
        self.assertEqual(self.output.read_bytes(), b"busy")
        self.assertEqual(len(self.store.status()["packets"]), 2)
        self.output.unlink()
        self.out.poll()
        self.verify_packet("00123", 1)
        self.collected()
        self.launch()
        self.verify_packet("456", 1)
        self.collected()
        self.assertIsNone(self.store.head())

    def test_failure_does_not_close_or_lose_order(self):
        self.send(image(self.put()))
        with patch("kienzle.gdt.result", side_effect=ValueError("test")):
            with self.assertRaises(ValueError):
                self.store.finish_on_startup()
        self.assertTrue(self.store.active())
        self.assertIsNone(self.store.head())
        self.launch()
        self.verify_packet("00123", 1)

    def test_real_entry_point_only_not_check_or_status(self):
        self.restart(transfer_mode="end_exam")
        self.send(image(self.put()))
        config = self.root / "startup.toml"
        config.write_text(self.cfg.commented())
        argv = ["kienzle-gdt-dicom-gdt", "--config", str(config)]
        for flag in ("--check", "--check-config", "--status", "--print-config"):
            with patch("sys.argv", argv + [flag]), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(cli.main(), 0)
            self.assertEqual(self.store.status()["active"], 1)
            self.assertIsNone(self.store.head())
        with (patch("sys.argv", argv), patch("kienzle.cli.Services"),
              patch("kienzle.cli.signal.signal"), patch("kienzle.cli.run")):
            self.assertEqual(cli.main(), 0)
        self.assertFalse(self.store.active())
        self.out.poll()
        self.verify_packet("00123", 1)

    def test_monitor_only_tails_service_journal(self):
        p = self.root / "monitor.toml"
        p.write_text('[gdt]\npractice_timezone="Europe/Berlin"\n')
        with (patch("sys.argv", ["tool", "--monitor", "--config", str(p)]),
              patch("kienzle.cli.Store") as store,
              patch("kienzle.cli.subprocess.call", return_value=0) as follow):
            self.assertEqual(cli.main(), 0)
            store.assert_not_called()
            self.assertEqual(follow.call_args.kwargs["env"]["TZ"], "Europe/Berlin")
            args = follow.call_args.args[0]
            self.assertIn("--follow", args)
            self.assertIn("--unit=kienzle-gdt-dicom-gdt.service", args)


class Notifications(Case):
    def servers(self, **kw):
        a, b, c = ports(3)
        self.restart(transfer_mode="mpps", worklist_port=a, store_port=b, mpps_port=c, **kw)
        return Services(self.cfg, self.store)

    def test_m10_reopens_same_order_end_with_new_uid(self):
        with self.servers(), mpps_connection(self.cfg) as assoc, connection(self.cfg) as storage:
            item = self.put()
            for count in (3, 3, 1):
                uid = generate_uid()
                self.assertEqual(assoc.send_n_create(start(item), MPPS, uid)[0].Status, 0)
                for _ in range(count):
                    self.assertEqual(storage.send_c_store(image(item)).Status, 0)
            self.assertEqual(self.store.status()["buffered"], 7)
            self.assertEqual(assoc.send_n_set(finish(), MPPS, uid)[0].Status, 0)
            self.assertFalse(self.store.active())
            self.clock += 10
            self.store.expire()
            self.out.poll()
            self.verify_packet("00123", 7)

    def test_alias_cannot_close_a_successor_or_change_owner(self):
        with self.servers(), mpps_connection(self.cfg) as assoc:
            item = self.put()
            for _ in range(2):
                uid = generate_uid()
                self.assertEqual(assoc.send_n_create(start(item), MPPS, uid)[0].Status, 0)
            new = self.put("456")
            self.assertEqual(assoc.send_n_create(start(new), MPPS, uid)[0].Status, 0)
            self.assertEqual(assoc.send_n_set(finish(), MPPS, uid)[0].Status, 0)
            self.assertEqual(self.store.active()[0]["study"], new.StudyInstanceUID)

    def test_configured_final_values_and_unrelated_status(self):
        with self.servers(mpps_end_statuses=("FINISHED", "END EXAM")), mpps_connection(self.cfg) as assoc:
            for status in ("FINISHED", "END EXAM"):
                item = self.put()
                uid = generate_uid()
                self.assertEqual(assoc.send_n_create(start(item), MPPS, uid)[0].Status, 0)
                for other in ("IN PROGRESS", "COMPLETED", "DISCONTINUED", "CUSTOM", None):
                    self.assertEqual(assoc.send_n_set(finish(status=other), MPPS, uid)[0].Status, 0)
                    self.assertTrue(self.store.active())
                self.assertEqual(assoc.send_n_set(finish(status=status), MPPS, uid)[0].Status, 0)
                self.assertFalse(self.store.active())

    def test_empty_list_and_validation(self):
        p = self.root / "test.toml"
        p.write_text('[mpps]\nend_statuses = []\n')
        self.assertEqual(Config.load(p).mpps_end_statuses, ())
        for bad in ('"COMPLETED"', '[12]', '[""]', '["IN PROGRESS"]', '["A" , "B!"]'):
            p.write_text("[mpps]\nend_statuses = " + bad)
            with self.assertRaises(ValueError):
                Config.load(p)

    def test_even_local_failure_acknowledged_and_logged_without_data(self):
        with self.servers(), mpps_connection(self.cfg) as assoc:
            item = self.put()
            uid = generate_uid()
            with (patch.object(self.store, "procedure_step", side_effect=sqlite3.Error("private")),
                  patch("kienzle.dicom.logging.error") as log):
                self.assertEqual(assoc.send_n_create(start(item), MPPS, uid)[0].Status, 0)
                self.assertEqual(assoc.send_n_set(finish(), MPPS, uid)[0].Status, 0)
                self.assertEqual(log.call_count, 2)
                self.assertNotIn("private", str(log.call_args_list))
            self.assertTrue(self.store.active())

    def test_server_supplies_missing_create_uid(self):
        with self.servers(), mpps_connection(self.cfg) as assoc:
            self.assertEqual(assoc.send_n_create(start(self.put()), MPPS)[0].Status, 0)
            with self.store.session() as db:
                uid = db.execute("SELECT uid FROM mpps").fetchone()[0]
            self.assertTrue(uid)
            self.assertEqual(assoc.send_n_set(finish(), MPPS, uid)[0].Status, 0)
            self.assertFalse(self.store.active())
