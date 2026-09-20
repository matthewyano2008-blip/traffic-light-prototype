"""
serial_link.py
Phase 2: Serial Signal Link

Drives the Arduino (traffic_light_controller.ino) in real time from a live
run of the adaptive simulation. Sends two kinds of line-based commands:

  PHASE:G / PHASE:A / PHASE:R   -> mirrors the vehicle signal each second
  MODE:NORMAL / MODE:JAM / MODE:ELDERLY -> mirrors traffic + pedestrian mode

Mode selection logic:
  - ELDERLY is manually triggered (e.g. a pedestrian button, or on a timer
    for demo purposes) and takes priority: extends the crossing window.
  - JAM is automatically set whenever the queue length is >= the adaptive
    threshold (same constant used by AdaptiveController).
  - Otherwise NORMAL.

Usage:
  python serial_link.py --port COM5          (Windows)
  python serial_link.py --port /dev/ttyUSB0  (Linux/Mac)
  python serial_link.py --port /dev/ttyUSB0 --speed 5   (5x real-time demo)

Requires: pip install pyserial
"""

import argparse
import time

try:
    import serial
except ImportError:
    serial = None

from traffic_sim import SimConfig, AdaptiveController


def run_live(port: str, baud: int = 9600, speed: float = 1.0,
             elderly_at_s: int = None, elderly_duration_s: int = 20,
             duration_s: int = 600):
    """
    speed: real-time multiplier. speed=1 means 1 simulated second = 1 real
           second. speed=5 runs 5x faster for a quick demo.
    elderly_at_s: if set, simulation time (s) at which ELDERLY mode is
           triggered for elderly_duration_s seconds (simulates a pedestrian
           push-button event). If None, ELDERLY is never auto-triggered.
    """
    if serial is None:
        raise RuntimeError("pyserial not installed. Run: pip install pyserial")

    cfg = SimConfig()
    controller = AdaptiveController(cfg)

    ser = serial.Serial(port, baud, timeout=1)
    time.sleep(2)  # allow Arduino to reset after opening the serial port

    queue_len = 0
    last_phase = None

    print(f"Connected to {port}. Streaming simulation at {speed}x real time...")
    try:
        for t in range(duration_s):
            # --- simple synthetic queue dynamics for the live demo ---
            # (in a full integration this would come from run_simulation's
            # per-second loop; kept minimal here so this script is easy to
            # run standalone against real hardware)
            import random
            if random.random() < 0.5:
                queue_len += 1
            phase = controller.step(queue_len)
            if phase == "G" and queue_len > 0:
                queue_len = max(0, queue_len - 1)

            # --- mode decision ---
            elderly_active = (elderly_at_s is not None and
                               elderly_at_s <= t < elderly_at_s + elderly_duration_s)
            if elderly_active:
                mode = "ELDERLY"
            elif queue_len >= cfg.queue_threshold:
                mode = "JAM"
            else:
                mode = "NORMAL"

            if phase != last_phase:
                ser.write(f"PHASE:{phase}\n".encode())
                last_phase = phase
            ser.write(f"MODE:{mode}\n".encode())

            print(f"t={t:4d}s  phase={phase}  queue={queue_len:2d}  mode={mode}")
            time.sleep(1.0 / speed)
    except KeyboardInterrupt:
        print("Stopped.")
    finally:
        try:
            ser.write(b"OFF\n")
            time.sleep(0.2)  # give the Arduino a moment to process it
        except Exception:
            pass  # connection may already be broken; nothing more we can do
        ser.close()
        print("LEDs turned off, serial connection closed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", required=True, help="Serial port, e.g. /dev/ttyUSB0 or COM5")
    parser.add_argument("--baud", type=int, default=9600)
    parser.add_argument("--speed", type=float, default=1.0, help="Real-time speed multiplier")
    parser.add_argument("--duration", type=int, default=600, help="Simulated seconds to run")
    parser.add_argument("--elderly-at", type=int, default=60,
                         help="Simulated second at which to trigger ELDERLY mode (default 60)")
    args = parser.parse_args()

    run_live(args.port, baud=args.baud, speed=args.speed,
              elderly_at_s=args.elderly_at, duration_s=args.duration)