import threading
import time

import numpy as np

from src.core.device.base import BaseDeviceBackend

WIDTH, HEIGHT, FPS = 256, 384, 25
NOISE_FRAMES = 8


class SimulatorBackend(BaseDeviceBackend):
    """Synthetic TC001: a warm blob moving over a 22-26 °C background, at 25 fps."""

    is_simulated = True

    def __init__(self):
        super().__init__()
        rng = np.random.default_rng(0)
        self._ys, self._xs = np.mgrid[0:HEIGHT // 2, 0:WIDTH].astype(np.float32)
        self._background = 22.0 + 4.0 * self._xs / WIDTH
        self._noise = rng.normal(0.0, 0.08, (NOISE_FRAMES, HEIGHT // 2, WIDTH)).astype(np.float32)

    def get_device_names(self) -> list[str]:
        return ["Simulated TC001"]

    def make_frame(self, index: int) -> np.ndarray:
        """Return frame ``index`` as the camera would send it (flat uint8, both halves)."""
        angle = index / FPS
        cx = WIDTH * (0.5 + 0.3 * np.cos(angle))
        cy = HEIGHT / 2 * (0.5 + 0.3 * np.sin(angle))
        blob = 15.0 * np.exp(-((self._xs - cx) ** 2 + (self._ys - cy) ** 2) / (2 * 18.0 ** 2))
        celsius = self._background + blob + self._noise[index % NOISE_FRAMES]

        # Bottom half: Kelvin * 64, with the two low bits at 0 like the sensor.
        raw = (np.rint((celsius + 273.15) * 16.0).astype('<u2') << 2).astype('<u2')
        # Top half: YUY2 preview, neutral chroma.
        preview = np.full((HEIGHT // 2, WIDTH, 2), 128, dtype=np.uint8)
        preview[:, :, 0] = np.clip((celsius - 20.0) * 10.0, 0, 255)
        return np.concatenate([preview.ravel(), raw.view(np.uint8).ravel()])

    def _capture_loop(self, device_index: int, stop_event: threading.Event) -> None:
        index = 0
        start = time.monotonic()
        while not stop_event.is_set():
            self._publish_frame(stop_event, self.make_frame(index), WIDTH, HEIGHT, WIDTH * 2)
            index += 1
            stop_event.wait(max(0.0, start + index / FPS - time.monotonic()))
