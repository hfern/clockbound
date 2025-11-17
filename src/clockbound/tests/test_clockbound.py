from unittest import TestCase
import tempfile
from pathlib import Path
from unittest import mock
from datetime import timedelta
import time
import sys

import clockbound
from clockbound import Clockbound, Snapshot, TimeBound, errors
from clockbound.clockbound import F_GEN, F_ASOF_NS, CLOCK_UNKNOWN, F_STAT, F_VOIDA_S


GOOD_SNAP1 = b'NZMA\x00\x02BCP\x00\x00\x00\x02\x00\xf6\xd2.\x9c\x00\x00\x00\x00\x00\x00"c\xa5\x14\x00\x00\x00\x00\x16\xa0\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\xbd@\x10\x02\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\xe8\x03\x00\x00\x01\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00'
GOOD_REAL = 1763361059285971605
GOOD_MONO = 39982374984970
GOOD_TS = (1763361059251351996, 1763361059320591214)


BO = {"byteorder": sys.byteorder}


class BaseTest(TestCase):
    def setUp(self):
        super().setUp()
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.td = Path(td.name)
        self.td_shm = self.td / "clockbound_shm"
        self.td_shm.write_bytes(GOOD_SNAP1)

    def patch_clock_gettime_ns(self, real=None, mono=None):
        def get_ns(clock_source):
            if clock_source == time.CLOCK_REALTIME:
                return real or GOOD_REAL
            elif clock_source == time.CLOCK_MONOTONIC:
                return mono or GOOD_MONO

        return mock.patch("time.clock_gettime_ns", side_effect=get_ns)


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

    def test_context_manager_cleanup(self):
        # No error is good
        with Clockbound(str(self.td_shm)):
            pass


class ClockboundSnapshotTest(BaseTest):
    def test_writing(self):
        """Verify works even if first few snapshots are in the middle of writes."""
        snap_midwrite = bytearray(GOOD_SNAP1)
        snap_midwrite[F_GEN] = (1033).to_bytes(2, **BO)  # odd generation (in write)
        snap_midwrite[F_ASOF_NS] = (123).to_bytes(4, **BO)  # random data

        mid = Snapshot(bytes(snap_midwrite))
        good = Snapshot(GOOD_SNAP1)

        cb = Clockbound(str(self.td_shm))
        self.addCleanup(cb.close)

        with mock.patch.object(cb, "_snapshot", side_effect=[mid, mid, mid, mid, good, good]):
            with self.patch_clock_gettime_ns():
                tb = cb.now()

        # Should have skipped the mid-write snapshots and returned good
        self.assertEqual(tb.earliest, GOOD_TS[0])
        self.assertEqual(tb.latest, GOOD_TS[1])

    def test_wait_stable(self):
        """Verify waits until snapshots have a stable generation."""
        snap1 = bytearray(GOOD_SNAP1)
        snap1[F_GEN] = (2002).to_bytes(2, **BO)  # even generation

        snap2 = bytearray(GOOD_SNAP1)
        snap2[F_GEN] = (2003).to_bytes(2, **BO)  # odd generation

        snap3 = bytearray(GOOD_SNAP1)
        snap3[F_GEN] = (2004).to_bytes(2, **BO)  # even generation

        s1 = Snapshot(bytes(snap1))
        s2 = Snapshot(bytes(snap2))
        s3 = Snapshot(bytes(snap3))

        cb = Clockbound(str(self.td_shm))
        self.addCleanup(cb.close)

        with mock.patch.object(cb, "_snapshot", side_effect=[s1, s2, s3, s3]):
            with self.patch_clock_gettime_ns():
                tb = cb.now()

        # Should have returned the last stable snapshot
        self.assertEqual(tb.earliest, GOOD_TS[0])
        self.assertEqual(tb.latest, GOOD_TS[1])

    def test_timeout(self):
        """Verify errors out if cannot get stable snapshot."""
        snap = bytearray(GOOD_SNAP1)
        snap[F_GEN] = (3001).to_bytes(2, **BO)  # odd generation

        mid = Snapshot(bytes(snap))

        cb = Clockbound(str(self.td_shm))
        self.addCleanup(cb.close)

        with mock.patch.object(cb, "_snapshot", side_effect=[mid] * 20000):
            with self.assertRaises(errors.ReadError) as exc:
                cb.now()

        self.assertIn("Failed to get consistent snapshot from clockbound shm", str(exc.exception))


class ClockboundNowTest(BaseTest):
    def test_now_happy(self):
        snap = Snapshot(GOOD_SNAP1)
        cb = Clockbound(str(self.td_shm))
        self.addCleanup(cb.close)

        with mock.patch.object(cb, "_snapshot", return_value=snap):
            with self.patch_clock_gettime_ns():
                tb = cb.now()

        self.assertEqual(tb.earliest, GOOD_TS[0])
        self.assertEqual(tb.latest, GOOD_TS[1])

    def test_unsynced_clock(self):
        snap_bad = bytearray(GOOD_SNAP1)
        snap_bad[F_STAT] = (CLOCK_UNKNOWN).to_bytes(4, **BO)
        snap = Snapshot(bytes(snap_bad))

        cb = Clockbound(str(self.td_shm))
        self.addCleanup(cb.close)

        with mock.patch.object(cb, "_snapshot", return_value=snap):
            with self.patch_clock_gettime_ns():
                with self.assertRaises(errors.ClockStatusError) as exc:
                    cb.now()

        self.assertIn("Clock is not synchronized; time bounds cannot be guaranteed.", str(exc.exception))

    def test_time_voided(self):
        """Verify respect void-after time."""
        snap_bad = bytearray(GOOD_SNAP1)
        # Set void_after to be before GOOD_MONO
        snap_bad[F_VOIDA_S] = ((GOOD_MONO // 1_000_000_000) - 100).to_bytes(8, **BO)
        snap = Snapshot(bytes(snap_bad))

        cb = Clockbound(str(self.td_shm))
        self.addCleanup(cb.close)

        with mock.patch.object(cb, "_snapshot", return_value=snap):
            with self.patch_clock_gettime_ns():
                with self.assertRaises(errors.TimeVoidedError) as exc:
                    cb.now()

        self.assertIn("Requested time is voided (past the void_after time).", str(exc.exception))


class TimeboundTest(TestCase):
    def test_timebound_props(self):
        tb = TimeBound(*GOOD_TS)

        self.assertEqual(tb.earliest, GOOD_TS[0])
        self.assertEqual(tb.latest, GOOD_TS[1])

        self.assertEqual("2025-11-17T06:30:59.251351+00:00", tb.earliest_dt.isoformat())
        self.assertEqual("2025-11-17T06:30:59.320592+00:00", tb.latest_dt.isoformat())

        self.assertEqual(34619609, tb.error_ns)
        self.assertEqual(timedelta(microseconds=34620), tb.error_td)

    def test_string(self):
        tb = TimeBound(*GOOD_TS)
        self.assertEqual("2025-11-17T06:30:59.285971+00:00 ± 34 ms", str(tb))

        tb.earliest += 33_500_000
        tb.latest -= 34_500_000
        self.assertEqual("2025-11-17T06:30:59.285471+00:00 ± 619 µs", str(tb))

        # Impossibly small error
        tb.latest = tb.earliest + 500
        self.assertEqual("2025-11-17T06:30:59.284852+00:00 ± 250 ns", str(tb))


class InitApiTest(BaseTest):
    def setUp(self):
        super().setUp()
        if clockbound._cb:
            clockbound._cb.close()
            clockbound._cb = None

    def tearDown(self):
        if clockbound._cb:
            clockbound._cb.close()
            clockbound._cb = None
        super().tearDown()

    def test_proxy_now(self):
        with mock.patch("clockbound.Clockbound") as mock_cb:
            ret = clockbound.now()

            self.assertEqual(1, mock_cb.call_count)
            self.assertEqual(1, mock_cb.return_value.now.call_count)
            self.assertIs(ret, mock_cb.return_value.now.return_value)

            # Followup call now uses cached Clockbound instance,
            # Does not increment Clockbound constructor call count
            clockbound.now()
            self.assertEqual(1, mock_cb.call_count)
            self.assertEqual(2, mock_cb.return_value.now.call_count)
