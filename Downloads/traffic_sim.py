"""
traffic_sim.py
Phase 1: Adaptive vs. Fixed-Timer Traffic Light Simulation

Models a single-approach signalized intersection at 1-second resolution.
Cars arrive following a Poisson process. A signal controller cycles through
Green -> Amber -> Red phases and discharges queued cars at a saturation
flow rate during Green.

Two controllers are implemented:
  - FixedTimerController: constant Green=45s, Amber=5s, Red=20s
  - AdaptiveController: same base cycle, but Green is extended to 60s
    whenever the queue length at the start of the Green phase meets or
    exceeds a configurable threshold (default: 7 cars)

Metrics recorded per run:
  - average waiting time per vehicle (seconds)
  - max queue length observed (vehicles)
  - queue length time series (for plotting)
  - total throughput (vehicles discharged)

Run directly to execute both scenarios across multiple random seeds and
produce comparison plots (see visualize.py for the plotting step).
"""

import random
import statistics
from dataclasses import dataclass, field


# ----------------------------- Configuration ----------------------------- #

@dataclass
class SimConfig:
    sim_duration_s: int = 3600 * 2          # simulate 2 hours per run
    arrival_rate_per_min: float = 8.0       # avg cars/min (Poisson) -> demand level
    saturation_discharge_interval_s: float = 2.0  # 1 car discharges every 2s of green
    green_s: int = 45
    amber_s: int = 5
    red_s: int = 20
    extended_green_s: int = 60
    queue_threshold: int = 7                # trigger for adaptive extension
    random_seed: int = 42


@dataclass
class Car:
    arrival_time: int
    departure_time: int = None

    @property
    def wait_time(self):
        if self.departure_time is None:
            return None
        return self.departure_time - self.arrival_time


@dataclass
class SimResult:
    label: str
    avg_wait_s: float
    max_queue: int
    p95_wait_s: float
    throughput: int
    queue_timeseries: list = field(default_factory=list)
    phase_timeseries: list = field(default_factory=list)  # 'G'/'A'/'R' per second


# ----------------------------- Signal Controllers ----------------------------- #

class FixedTimerController:
    """Constant Green/Amber/Red cycle, never reacts to queue state."""

    def __init__(self, cfg: SimConfig):
        self.cfg = cfg
        self._phase = "G"
        self._phase_elapsed = 0
        self._green_len = cfg.green_s

    def step(self, queue_length: int):
        """Advance controller by one second. Returns current phase."""
        self._phase_elapsed += 1
        limit = {"G": self._green_len, "A": self.cfg.amber_s, "R": self.cfg.red_s}[self._phase]
        if self._phase_elapsed >= limit:
            self._phase_elapsed = 0
            if self._phase == "G":
                self._phase = "A"
            elif self._phase == "A":
                self._phase = "R"
            else:
                self._phase = "G"
                self._green_len = self.cfg.green_s  # fixed: always base length
        return self._phase


class AdaptiveController(FixedTimerController):
    """Extends green to `extended_green_s` when queue >= threshold at the
    moment green begins."""

    def step(self, queue_length: int):
        # Capture the queue length at the instant a new Green phase starts
        about_to_start_green = (self._phase == "R" and self._phase_elapsed + 1 >= self.cfg.red_s)
        phase = super().step(queue_length)
        if phase == "G" and self._phase_elapsed == 0:
            # we just transitioned into Green this second -> decide length
            if queue_length >= self.cfg.queue_threshold:
                self._green_len = self.cfg.extended_green_s
            else:
                self._green_len = self.cfg.green_s
        return phase


# ----------------------------- Simulation Engine ----------------------------- #

def run_simulation(cfg: SimConfig, adaptive: bool, label: str) -> SimResult:
    rng = random.Random(cfg.random_seed)
    controller = AdaptiveController(cfg) if adaptive else FixedTimerController(cfg)

    queue: list[Car] = []
    completed: list[Car] = []
    queue_timeseries = []
    phase_timeseries = []

    # discharge accumulator: fractional progress toward releasing next car
    discharge_accum = 0.0
    arrival_rate_per_s = cfg.arrival_rate_per_min / 60.0

    for t in range(cfg.sim_duration_s):
        # 1) Poisson arrivals this second
        if rng.random() < 1 - pow(2.718281828, -arrival_rate_per_s):
            # simple Bernoulli approx for low-rate Poisson per-second arrivals
            queue.append(Car(arrival_time=t))
        # allow occasional bursts at higher demand: add extra check
        if arrival_rate_per_s > 1 and rng.random() < (arrival_rate_per_s - 1):
            queue.append(Car(arrival_time=t))

        # 2) Advance signal controller
        phase = controller.step(len(queue))

        # 3) Discharge cars if Green
        if phase == "G" and queue:
            discharge_accum += 1.0 / cfg.saturation_discharge_interval_s
            while discharge_accum >= 1.0 and queue:
                car = queue.pop(0)
                car.departure_time = t
                completed.append(car)
                discharge_accum -= 1.0

        queue_timeseries.append(len(queue))
        phase_timeseries.append(phase)

    waits = [c.wait_time for c in completed if c.wait_time is not None]
    avg_wait = statistics.mean(waits) if waits else 0.0
    p95_wait = statistics.quantiles(waits, n=100)[94] if len(waits) >= 20 else (max(waits) if waits else 0)

    return SimResult(
        label=label,
        avg_wait_s=avg_wait,
        max_queue=max(queue_timeseries) if queue_timeseries else 0,
        p95_wait_s=p95_wait,
        throughput=len(completed),
        queue_timeseries=queue_timeseries,
        phase_timeseries=phase_timeseries,
    )


def run_comparison(cfg: SimConfig = None):
    cfg = cfg or SimConfig()
    fixed_result = run_simulation(cfg, adaptive=False, label="Fixed-Timer")
    adaptive_result = run_simulation(cfg, adaptive=True, label="Adaptive")
    return fixed_result, adaptive_result


if __name__ == "__main__":
    cfg = SimConfig()
    fixed, adaptive = run_comparison(cfg)
    for r in (fixed, adaptive):
        print(f"--- {r.label} ---")
        print(f"  Avg wait time : {r.avg_wait_s:.1f} s")
        print(f"  P95 wait time : {r.p95_wait_s:.1f} s")
        print(f"  Max queue     : {r.max_queue} cars")
        print(f"  Throughput    : {r.throughput} cars")
