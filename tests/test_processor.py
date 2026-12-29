import unittest

import numpy as np

from src.core.events import EventBus
from src.core.processor import process_thermal_frame


class ThermalProcessorTests(unittest.TestCase):
    def test_calibration_placeholder_is_not_rendered(self):
        frame = np.zeros((384, 256, 2), dtype=np.uint8)
        frame[192:, :, 1] = 0x80

        image, thermal_info, debug_info = process_thermal_frame(
            frame.reshape(-1),
            width=256,
            height=384,
            stride=512,
            params={},
        )

        self.assertIsNone(image)
        self.assertEqual(thermal_info, {})
        self.assertEqual(debug_info, {'frame_status': 'calibrating'})

    def test_apply_calibration_false_skips_only_calibration_pipeline(self):
        frame = np.zeros((4, 4, 2), dtype=np.uint8)
        frame[2:, :, 1] = 0x4B
        bus = EventBus()
        fired = []
        for name in ('CALIBRATION_PIPELINE', 'RAW_FRAME_PIPELINE', 'IMAGE_PIPELINE'):
            bus.subscribe(name, lambda data, raw=None, name=name: fired.append(name))

        for apply_calibration, expected in (
            (True, ['CALIBRATION_PIPELINE', 'RAW_FRAME_PIPELINE', 'IMAGE_PIPELINE']),
            (False, ['RAW_FRAME_PIPELINE', 'IMAGE_PIPELINE']),
        ):
            fired.clear()
            process_thermal_frame(
                frame.reshape(-1), width=4, height=4, stride=8, params={},
                event_bus=bus, apply_calibration=apply_calibration,
            )
            self.assertEqual(fired, expected)


if __name__ == "__main__":
    unittest.main()
