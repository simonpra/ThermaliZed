import objc
from Foundation import NSObject
import CoreMedia as CM
from Quartz import CoreVideo as CV # Import via Quartz
import numpy as np
import logging

logger = logging.getLogger(__name__)

# Utility function to decode FourCC codes
def decode_fourcc(cc):
    """
    Decodes an integer FourCC pixel format code into its 4-character string representation.
    """
    try:
        int_cc = int(cc)
        return "".join([chr((int_cc >> 8 * i) & 0xFF) for i in range(4)])
    except Exception:
        return str(cc)

class FrameDelegate(NSObject):
    """
    AVFoundation delegate that receives raw video buffers on a separate thread.
    
    It copies the raw buffer and passes it, with its dimensions and stride, to a
    callback ``on_frame(frame, width, height, stride)``.
    """
    @objc.signature(b'@@:@')
    def initWithCallback_(self, on_frame):
        self = objc.super(FrameDelegate, self).init()
        if self is None: return None
        self.on_frame = on_frame
        self.frame_count_delegate = 0
        return self

    # Method called automatically by AVFoundation for each frame received
    @objc.signature(b'v@:@@@')
    def captureOutput_didOutputSampleBuffer_fromConnection_(self, output, sampleBuffer, connection):
        self.frame_count_delegate += 1
        pixelBuffer = None
        flags = 0 # Read-only lock

        try:
            # Get the CVPixelBuffer (contains the image data)
            pixelBuffer = CM.CMSampleBufferGetImageBuffer(sampleBuffer)
            if pixelBuffer is None: return

            # Lock the buffer memory to access it safely
            err = CV.CVPixelBufferLockBaseAddress(pixelBuffer, flags)
            if err != 0:
                # kCVReturnSuccess = 0
                logger.error("LockBaseAddress failed (code %s)", err)
                # Try to unlock even if the lock failed (safeguard)
                CV.CVPixelBufferUnlockBaseAddress(pixelBuffer, flags)
                return

            try:
                # Get essential buffer properties
                width = CV.CVPixelBufferGetWidth(pixelBuffer)       # Logical width (e.g., 256)
                height = CV.CVPixelBufferGetHeight(pixelBuffer)      # Logical height (e.g., 384)
                bytesPerRow = CV.CVPixelBufferGetBytesPerRow(pixelBuffer) # Actual width in bytes (stride, e.g., 512)
                is_planar = CV.CVPixelBufferIsPlanar(pixelBuffer)     # Check if planar (usually False here)
                pixelFormatCode = CV.CVPixelBufferGetPixelFormatType(pixelBuffer) # Actual format code

                # Display debug information for the first frame only
                if self.frame_count_delegate == 1:
                    logger.info("First frame: %sx%s, stride %s, format %s (%r), planar=%s",
                                width, height, bytesPerRow, pixelFormatCode,
                                decode_fourcc(pixelFormatCode), is_planar)

                # If planar, this logic is currently not meant to fully copy it
                if is_planar:
                     logger.warning("Planar pixel format is not supported")
                     # Could copy the Y plane but defaulting to None for now
                     frame_to_pass = None
                # If packed (expected behavior)
                else:
                    # Access the memory buffer directly using the discovered .as_buffer() method
                    baseAddress_varlist = CV.CVPixelBufferGetBaseAddress(pixelBuffer)
                    if not baseAddress_varlist:
                        logger.error("GetBaseAddress returned nothing")
                        return # Unlocks in finally block

                    buffer_size = bytesPerRow * height # Total byte size
                    try:
                        # Extract content directly into Python bytes
                        buffer_bytes = baseAddress_varlist.as_buffer(buffer_size)
                        # Create a NumPy array from bytes (creates a hard copy)
                        frame_to_pass = np.frombuffer(buffer_bytes, dtype=np.uint8).copy()
                    except Exception:
                        logger.exception("Could not read the pixel buffer")
                        frame_to_pass = None


                # Update shared data if the copy was successful
                if frame_to_pass is not None and frame_to_pass.size == buffer_size:
                    self.on_frame(frame_to_pass, width, height, bytesPerRow)
                elif frame_to_pass is not None:
                    logger.warning("Copied buffer size (%s) != expected (%s)", frame_to_pass.size, buffer_size)

            finally:
                # Always unlock the buffer!
                CV.CVPixelBufferUnlockBaseAddress(pixelBuffer, flags)

        except Exception:
            logger.exception("Frame callback failed")
