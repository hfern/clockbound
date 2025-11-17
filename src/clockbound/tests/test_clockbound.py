from unittest import TestCase
import tempfile
from pathlib import Path
from unittest import mock
import time

from clockbound import Clockbound, Snapshot, errors


GOOD_SNAP1 = b'NZMA\x00\x02BCP\x00\x00\x00\x02\x00\xf6\xd2.\x9c\x00\x00\x00\x00\x00\x00"c\xa5\x14\x00\x00\x00\x00\x16\xa0\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\xbd@\x10\x02\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\xe8\x03\x00\x00\x01\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00'
GOOD_REAL = 1763361059285971605
GOOD_MONO = 39982374984970
GOOD_TS = (1763361059251351996, 1763361059320591214)


class BaseTest(TestCase):
    def setUp(self):
        super().setUp()
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.td = Path(td.name)
        self.td_shm = self.td / "clockbound_shm"
        self.td_shm.write_bytes(GOOD_SNAP1)


class SnapshotParseTest(TestCase):
    def test_snapshot_parsing(self):
        snap = Snapshot(GOOD_SNAP1)

        self.assertEqual(
            snap.as_dict(),
            {
                "magic1": 1095588430,
                "magic2": 1128399360,
                "segment_size": 80,
                "version": 2,
                "generation": 54006,
                "as_of_s": 39982,
                "as_of_ns": 346383138,
                "void_after_s": 40982,
                "void_after_ns": 0,
                "bound": 34619581,
                "disruption_marker": 0,
                "max_drift": 1000,
                "clock_status": 1,
                "disruption_support": 0,
            },
        )


class ClockboundMmapTest(BaseTest):
    def test_happy(self):
        clock = Clockbound(str(self.td_shm))
        self.addCleanup(clock.close)
        snap = clock.snapshot()

        self.assertEqual(snap._data, GOOD_SNAP1)

    def test_missing_shm(self):
        shm_path = self.td / "missing_clockbound_shm"

        with self.assertRaises(errors.ClockboundSourceError) as exc:
            Clockbound(str(shm_path))

        self.assertIn("Failed to read clockbound shm at", str(exc.exception))
        self.assertIn("No such file or directory", str(exc.exception))


class ClockboundSnapshotTest(BaseTest):
    def test_now_happy(self):
        snap = Snapshot(GOOD_SNAP1)
        cb = Clockbound(str(self.td_shm))
        self.addCleanup(cb.close)

        def get_ns(clock_source):
            if clock_source == time.CLOCK_REALTIME:
                return GOOD_REAL
            elif clock_source == time.CLOCK_MONOTONIC:
                return GOOD_MONO

        with mock.patch.object(cb, "_snapshot", side_effect=[snap, snap]):
            with mock.patch("time.clock_gettime_ns", side_effect=get_ns):
                tb = cb.now()

        self.assertEqual(tb.earliest, GOOD_TS[0])
        self.assertEqual(tb.latest, GOOD_TS[1])
