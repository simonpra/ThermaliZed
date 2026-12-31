import os
import struct
import tempfile
import threading
import time
import unittest
import zlib

import numpy as np

from src.core.components.recorder.player import RecordingPlayer
from src.core.processor import process_thermal_frame


class _FakeEventBus:
    def __init__(self):
        self._lock = threading.Lock()
        self.messages = []

    def publish(self, event_name, data=None):
        with self._lock:
            self.messages.append((event_name, data))


class _FakeContext:
    def __init__(self):
        self.root = None
        self.state = {}
        self.event_bus = _FakeEventBus()
        self.post = self.event_bus.publish


def _make_frame(width=256, height=384, raw_temp=19000):
    thermal_h = height // 2
    packed = np.zeros((height, width, 2), dtype=np.uint8)
    th = np.full((thermal_h, width), raw_temp, dtype='<u2')
    th[0, 0] = raw_temp + 32
    packed[thermal_h:, :, :] = th.view(np.uint8).reshape(thermal_h, width, 2)
    return packed.reshape(-1)


def _write_trv(path, frames, width=256, height=384, fps=30.0, timestamps=None):
    with open(path, 'wb') as f:
        f.write(struct.pack('<4sIIf', b'TRV1', width, height, fps))
        for i, buf in enumerate(frames):
            ts = timestamps[i] if timestamps is not None else float(i) * (1.0 / 30.0)
            compressed = zlib.compress(buf.tobytes(), level=1)
            f.write(struct.pack('<4sdI', b'FRME', ts, len(compressed)))
            f.write(compressed)


def _wait_until(predicate, timeout=2.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return False


class RecordingPlayerTests(unittest.TestCase):
    def test_playback_populates_writable_frame_and_renders(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "play.trv")
            frames = [_make_frame(raw_temp=18800 + i * 200) for i in range(3)]
            _write_trv(path, frames, fps=60.0, timestamps=[0.0, 0.01, 0.02])

            ctx = _FakeContext()
            player = RecordingPlayer(path, ctx)
            self.addCleanup(player.stop_playback)
            self.assertEqual(len(player.frame_offsets), 3)
            player.start()

            self.assertTrue(_wait_until(lambda: player.is_paused and player.current_frame_idx == 2))
            frozen = ctx.state.get('frozen_frame_data')
            self.assertIsNotNone(frozen)
            self.assertEqual(frozen['source'], 'playback')
            self.assertEqual(frozen['frame_index'], 2)
            self.assertTrue(frozen['frame'].flags['WRITEABLE'])

            heatmap, info, _ = process_thermal_frame(
                frozen['frame'], frozen['width'], frozen['height'], frozen['stride'], {}
            )
            self.assertIsNotNone(heatmap)
            self.assertIn('max_c', info)

            # Resuming from EOF rewinds to frame 0 and plays through again
            player.toggle_pause()
            self.assertTrue(_wait_until(lambda: player.current_frame_idx == 2 and player.is_paused))

            self.assertTrue(player.stop_playback())

    def test_step_and_seek_controls(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "controls.trv")
            frames = [_make_frame(width=16, height=8, raw_temp=18000 + i * 100) for i in range(5)]
            _write_trv(path, frames, width=16, height=8, fps=10.0)

            ctx = _FakeContext()
            player = RecordingPlayer(path, ctx)
            self.addCleanup(player.stop_playback)
            player.is_paused = True
            player.start()
            self.assertTrue(_wait_until(lambda: ctx.state.get('frozen_frame_data') is not None))

            # Rapid consecutive steps accumulate (+2)
            player.step_frame(1)
            player.step_frame(1)
            self.assertTrue(_wait_until(lambda: ctx.state['frozen_frame_data']['frame_index'] == 2))

            # Step clamps at upper bound
            player.step_frame(10)
            self.assertTrue(_wait_until(lambda: ctx.state['frozen_frame_data']['frame_index'] == 4))

            # Step clamps at lower bound
            player.step_frame(-10)
            self.assertTrue(_wait_until(lambda: ctx.state['frozen_frame_data']['frame_index'] == 0))

            # Seek in-bounds and ignore out-of-bounds
            player.seek_frame(3)
            self.assertTrue(_wait_until(lambda: ctx.state['frozen_frame_data']['frame_index'] == 3))
            player.seek_frame(-1)
            player.seek_frame(99)
            self.assertEqual(player.current_frame_idx, 3)

            # Step auto-pauses when playing
            player.toggle_pause()
            self.assertFalse(player.is_paused)
            player.step_frame(1)
            self.assertTrue(player.is_paused)

            self.assertTrue(player.stop_playback())

    def test_stop_playback_joins_prevents_overwrite_and_releases_file(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "stop.trv")
            frames = [_make_frame(width=16, height=8, raw_temp=19000 + i) for i in range(50)]
            _write_trv(path, frames, width=16, height=8, fps=60.0)

            ctx = _FakeContext()
            player = RecordingPlayer(path, ctx)
            player.start()
            self.assertTrue(_wait_until(lambda: ctx.state.get('frozen_frame_data') is not None))

            self.assertTrue(player.stop_playback())
            self.assertFalse(player.is_alive())
            ctx.state['frozen_frame_data'] = None
            time.sleep(0.05)
            self.assertIsNone(ctx.state['frozen_frame_data'])

            os.remove(path)
            self.assertFalse(os.path.exists(path))

    def test_corrupt_and_edge_case_files(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            ctx = _FakeContext()

            # Missing file
            missing = RecordingPlayer(os.path.join(tmpdir, "missing.trv"), ctx)
            self.assertEqual(missing.frame_offsets, [])

            # Short header
            short_path = os.path.join(tmpdir, "short.trv")
            with open(short_path, 'wb') as f:
                f.write(b'TRV1')
            self.assertEqual(RecordingPlayer(short_path, ctx).frame_offsets, [])

            # Bad magic
            bad_magic = os.path.join(tmpdir, "bad_magic.trv")
            with open(bad_magic, 'wb') as f:
                f.write(struct.pack('<4sIIf', b'XXXX', 16, 8, 30.0))
            self.assertEqual(RecordingPlayer(bad_magic, ctx).frame_offsets, [])

            # Bad frame marker
            bad_marker = os.path.join(tmpdir, "bad_marker.trv")
            with open(bad_marker, 'wb') as f:
                f.write(struct.pack('<4sIIf', b'TRV1', 16, 8, 30.0))
                f.write(struct.pack('<4sdI', b'NOPE', 0.0, 4))
                f.write(b'1234')
            self.assertEqual(RecordingPlayer(bad_marker, ctx).frame_offsets, [])

            # 0-frame valid header
            empty = os.path.join(tmpdir, "empty.trv")
            _write_trv(empty, [], width=16, height=8, fps=30.0)
            p_empty = RecordingPlayer(empty, ctx)
            self.assertEqual(p_empty.frame_offsets, [])
            p_empty.start()
            p_empty.join(timeout=1.0)
            self.assertFalse(p_empty.is_playing)

            # Truncated trailing frame is not indexed
            trunc = os.path.join(tmpdir, "trunc.trv")
            frame = _make_frame(width=16, height=8)
            _write_trv(trunc, [frame], width=16, height=8, fps=30.0)
            with open(trunc, 'ab') as f:
                f.write(struct.pack('<4sdI', b'FRME', 1.0, 100))
                f.write(b'partial')
            self.assertEqual(len(RecordingPlayer(trunc, ctx).frame_offsets), 1)

            # Absurd payload_size = 0xFFFFFFFF does not OOM or index
            huge = os.path.join(tmpdir, "huge.trv")
            with open(huge, 'wb') as f:
                f.write(struct.pack('<4sIIf', b'TRV1', 16, 8, 30.0))
                f.write(struct.pack('<4sdI', b'FRME', 0.0, 0xFFFFFFFF))
            self.assertEqual(RecordingPlayer(huge, ctx).frame_offsets, [])

            # Corrupt zlib payload logs error, does not crash, and auto-pauses cleanly
            bad_zlib = os.path.join(tmpdir, "bad_zlib.trv")
            with open(bad_zlib, 'wb') as f:
                f.write(struct.pack('<4sIIf', b'TRV1', 16, 8, 30.0))
                f.write(struct.pack('<4sdI', b'FRME', 0.0, 8))
                f.write(b'not_zlib')
            p_bad = RecordingPlayer(bad_zlib, ctx)
            self.addCleanup(p_bad.stop_playback)
            self.assertEqual(len(p_bad.frame_offsets), 1)
            p_bad.start()
            self.assertTrue(_wait_until(lambda: any("decompressing" in str(m) for _, m in ctx.event_bus.messages)))
            self.assertIsNone(ctx.state.get('frozen_frame_data'))
            self.assertTrue(p_bad.stop_playback())
            self.assertFalse(p_bad.is_playing)

            # Invalid FPS values fall back to 30.0
            for bad_fps in (0.0, -5.0, float('inf'), float('nan')):
                fps_path = os.path.join(tmpdir, f"fps_{abs(hash(str(bad_fps)))}.trv")
                with open(fps_path, 'wb') as f:
                    f.write(struct.pack('<4sIIf', b'TRV1', 16, 8, bad_fps))
                self.assertEqual(RecordingPlayer(fps_path, ctx).fps, 30.0)


class TimelapsePlaybackTests(unittest.TestCase):
    def _player(self, timestamps):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = os.path.join(folder.name, "x.trv")
        frames = [_make_frame(16, 8)] * len(timestamps)
        _write_trv(path, frames, width=16, height=8, fps=25.0, timestamps=timestamps)
        player = RecordingPlayer(path, _FakeContext())
        self.addCleanup(player.stop_playback)
        return player

    def test_detection_uses_the_usual_gap(self):
        for interval in (1.0, 60.0):
            player = self._player([interval * i for i in range(5)])
            self.assertTrue(player.is_timelapse)
            self.assertEqual(player.frame_interval, interval)
            self.assertEqual(player.playback_fps, 10.0)

        normal_with_a_long_gap = [0.0, 0.04, 0.08, 300.0, 300.04, 300.08]
        for stamps in (normal_with_a_long_gap, [0.0], [], [float('nan')] * 3):
            player = self._player(stamps)
            self.assertFalse(player.is_timelapse)
            self.assertIsNone(player.playback_fps)

    def test_speed_is_fixed_and_can_change_while_playing(self):
        player = self._player([1.0 * i for i in range(400)])
        player.start()  # 1 s apart: following the recorded timing would show one frame
        self.assertTrue(_wait_until(lambda: player.current_frame_idx >= 3))
        player.set_playback_fps(200)
        self.assertTrue(_wait_until(lambda: player.current_frame_idx >= 60, timeout=3.0))

    def test_invalid_speed_is_refused(self):
        player = self._player([0.0, 1.0])
        for fps in (0, -5, float('nan'), float('inf')):
            with self.assertRaises(ValueError):
                player.set_playback_fps(fps)
        self.assertEqual(player.playback_fps, 10.0)


if __name__ == "__main__":
    unittest.main()
