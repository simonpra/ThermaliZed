import logging
import threading
import time
import objc
import dispatch
import AVFoundation as AVF
import CoreMedia as CM
from Quartz import CoreVideo as CV

from src.core.device.platforms.macos_delegate import FrameDelegate
from src.core.device.base import BaseDeviceBackend, CaptureError

logger = logging.getLogger(__name__)

class MacOSDeviceBackend(BaseDeviceBackend):
    """
    Manages the AVFoundation capture session and retrieves frames from the thermal camera hardware on macOS.
    """
    
    def __init__(self):
        super().__init__()
        self.devices = []

    def get_device_names(self) -> list[AVF.AVCaptureDevice]:
        """
        Request a list of available video devices from AVFoundation.
        """
        try:
            self.devices = []
            devices = AVF.AVCaptureDevice.devicesWithMediaType_(AVF.AVMediaTypeVideo)
            for d in devices :
                if not MacOSDeviceBackend.filter_devices(d):
                    continue
                self.devices.append(d)
                dId = d.uniqueID()
                dModelId = d.modelID()
                dName = d.localizedName()
                dManufacturer = d.manufacturer()
                dFormat = d.formats()
                logger.debug("Device %s, model %s, name %s, manufacturer %s, formats %s",
                             dId, dModelId, dName, dManufacturer, dFormat)
                
            return self.devices
        except Exception:
            logger.exception("Could not list the cameras")
            return []
    
    @staticmethod
    def filter_devices(device: AVF.AVCaptureDevice):
        """
        Filter out devices that are simple webcam.
        Using the resolution ratio to filter out devices.
        TC001 256x384 mode has a height/width ratio of 1.5 (384/256): two stacked
        256x192 (4:3) buffers — the onboard ISP YUY2 thermal preview on top and
        the 14-in-16-bit radiometric temperature array on the bottom.
        Webcam resolution ratio is 16/9 (1.777...) or 4/3 (1.333...).
        """
        for fmt in device.formats():
            desc = fmt.formatDescription()
            dims = CM.CMVideoFormatDescriptionGetDimensions(desc)
            if dims.width and dims.height / dims.width == 1.5:
                return True  # TC001 signature found
        return False

    def _ensure_camera_access(self, stop_event) -> None:
        """Ask for the camera permission if needed; raise if it is refused."""
        media = AVF.AVMediaTypeVideo
        if AVF.AVCaptureDevice.authorizationStatusForMediaType_(media) == AVF.AVAuthorizationStatusNotDetermined:
            answered = threading.Event()
            AVF.AVCaptureDevice.requestAccessForMediaType_completionHandler_(
                media, lambda _granted: answered.set()
            )
            while not answered.wait(0.1) and not stop_event.is_set():
                self._last_activity = time.monotonic()  # the user may take a while to answer
        if stop_event.is_set():
            return
        if AVF.AVCaptureDevice.authorizationStatusForMediaType_(media) != AVF.AVAuthorizationStatusAuthorized:
            raise CaptureError(
                "Camera access refused. Allow it in System Settings > Privacy & Security > Camera"
            )

    def _capture_loop(self, device_index, stop_event):
        if not 0 <= device_index < len(self.devices):
            raise CaptureError("Unknown device, refresh the list")
        device = self.devices[device_index]

        self._ensure_camera_access(stop_event)
        if stop_event.is_set():
            return

        target_format = None
        for fmt in device.formats():
            dims = CM.CMVideoFormatDescriptionGetDimensions(fmt.formatDescription())
            if dims.width == 256 and dims.height == 384:
                target_format = fmt
                break
        if target_format is None:
            raise CaptureError("This device has no 256x384 thermal format")

        delegate = FrameDelegate.alloc().initWithCallback_(
            lambda frame, width, height, stride: self._publish_frame(
                stop_event, frame, width, height, stride
            )
        )
        session = AVF.AVCaptureSession.alloc().init()
        try:
            session.beginConfiguration()

            locked, error = device.lockForConfiguration_(None)
            if not locked:
                raise CaptureError(f"The camera is locked by another application ({error})")
            device.setActiveFormat_(target_format)
            device.setActiveVideoMinFrameDuration_(CM.CMTimeMake(1, 25))
            device.setActiveVideoMaxFrameDuration_(CM.CMTimeMake(1, 25))
            device.unlockForConfiguration()

            device_input, error = AVF.AVCaptureDeviceInput.deviceInputWithDevice_error_(device, None)
            if device_input is None:
                detail = error.localizedDescription() if error is not None else "unknown error"
                raise CaptureError(f"Cannot open the camera: {detail}")
            if not session.canAddInput_(device_input):
                raise CaptureError("Cannot open the camera: it may be used by another application")
            session.addInput_(device_input)

            video_output = AVF.AVCaptureVideoDataOutput.alloc().init()
            video_output.setVideoSettings_({CV.kCVPixelBufferPixelFormatTypeKey: 2037741171})  # 'yuvs'
            video_output.setAlwaysDiscardsLateVideoFrames_(True)
            queue = dispatch.dispatch_queue_create(b"thermal_queue", dispatch.DISPATCH_QUEUE_SERIAL)
            video_output.setSampleBufferDelegate_queue_(delegate, queue)
            if not session.canAddOutput_(video_output):
                raise CaptureError("Cannot read video from this camera")
            session.addOutput_(video_output)

            session.commitConfiguration()
            session.startRunning()

            while not stop_event.wait(0.1):
                if not device.isConnected():
                    raise CaptureError("The camera was unplugged")
        finally:
            if session.isRunning():
                session.stopRunning()
