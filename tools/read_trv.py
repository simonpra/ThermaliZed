#!/usr/bin/env python3
import argparse
import os
import statistics
import struct
import sys
import zlib

import numpy as np

MAX_PAYLOAD_SIZE = 32 * 1024 * 1024


def read_trv(filepath, export_dir=None):
    if not os.path.isfile(filepath):
        print(f"Error: File not found: {filepath}")
        return False

    print(f"Reading {filepath}...")

    try:
        with open(filepath, 'rb') as f:
            header_data = f.read(16)
            if len(header_data) < 16:
                print("Error: File too short to contain header.")
                return False

            magic, width, height, fps = struct.unpack('<4sIIf', header_data)
            if magic != b'TRV1':
                print("Error: Invalid magic number. Not a TRV1 file.")
                return False
            if width <= 0 or height <= 0:
                print(f"Error: Invalid frame dimensions in header ({width}x{height}).")
                return False

            print("-" * 30)
            print("TRV Header Metadata:")
            print(f"  Width:  {width}")
            print(f"  Height: {height}")
            print(f"  FPS:    {fps:.2f}")
            print("-" * 30)

            if export_dir:
                os.makedirs(export_dir, exist_ok=True)

            expected_raw_size = height * width * 2
            frame_count = 0
            total_uncompressed_bytes = 0
            timestamps = []

            while True:
                block_header_data = f.read(16)
                if not block_header_data:
                    break  # Clean EOF

                if len(block_header_data) < 16:
                    print("Warning: Incomplete block header at end of file.")
                    return False

                marker, timestamp, payload_size = struct.unpack('<4sdI', block_header_data)
                if marker != b'FRME':
                    print(f"Warning: Expected FRME marker, got {marker}. Stopping read.")
                    return False

                if payload_size == 0 or payload_size > MAX_PAYLOAD_SIZE:
                    print(
                        f"Error: Invalid payload size ({payload_size}) "
                        f"at frame {frame_count + 1}."
                    )
                    return False

                compressed_payload = f.read(payload_size)
                if len(compressed_payload) < payload_size:
                    print(f"Warning: Incomplete payload at frame {frame_count + 1}.")
                    return False

                try:
                    raw_buffer = zlib.decompress(compressed_payload)
                except zlib.error as e:
                    print(f"Error decompressing frame {frame_count + 1}: {e}")
                    return False

                if len(raw_buffer) != expected_raw_size:
                    print(
                        f"Error: Unexpected uncompressed size at frame {frame_count + 1} "
                        f"({len(raw_buffer)} != {expected_raw_size})."
                    )
                    return False

                total_uncompressed_bytes += len(raw_buffer)
                frame_count += 1
                timestamps.append(timestamp)

                if export_dir:
                    frame_array = np.frombuffer(raw_buffer, dtype=np.uint8)
                    out_path = os.path.join(export_dir, f"frame_{frame_count:05d}.npz")
                    np.savez_compressed(
                        out_path,
                        frame=frame_array,
                        width=width,
                        height=height,
                        stride=width * 2,
                        timestamp=timestamp,
                    )

            print(f"Successfully read {frame_count} frames.")
            print(f"Total uncompressed data: {total_uncompressed_bytes / (1024 * 1024):.2f} MB")
            if len(timestamps) > 1:
                gaps = [b - a for a, b in zip(timestamps, timestamps[1:])]
                print(f"Time span: {timestamps[-1] - timestamps[0]:.1f} s")
                print(f"Median interval: {statistics.median(gaps):.2f} s")

            if export_dir:
                print(f"Frames exported to {export_dir}")

            return True
    except (OSError, struct.error) as e:
        print(f"Error reading {filepath}: {e}")
        return False


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Read and extract data from .trv (Thermal Raw Video) files."
    )
    parser.add_argument("file", help="Path to the .trv file")
    parser.add_argument(
        "--export",
        "-e",
        help="Directory to export individual frames as .npz files",
        default=None,
    )

    args = parser.parse_args()
    ok = read_trv(args.file, args.export)
    sys.exit(0 if ok else 1)
