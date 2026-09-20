"""
phase3_realworld.py
Phase 3: Real-World Japan Traffic Data Integration

Site selected: Tomei Expressway (E1 東名高速道路), the Yamato Tunnel
(大和トンネル) bottleneck between Yokohama-Machida IC and Ebina JCT,
Kanagawa Prefecture.

Why this site:
  - Ranked the #1 worst congestion point in Japan by MLIT's expressway
    congestion-loss-time ranking (Ebina JCT -> Yokohama-Machida, upbound:
    134 hours/year of congestion loss; the reverse direction ranked #3
    with 105 hours/year).
  - Chronic bottleneck: ~140,000 vehicles/day average through the section,
    with congestion regularly extending ~10 km from the tunnel mouth.
  - Well documented in NEXCO Chuo press releases, MLIT parliamentary
    Q&A records, and daily traffic-report livestream/camera services,
    which makes peak-hour patterns easy to corroborate independently.
  - Peak hours: weekdays around 18:00; weekends/holidays around 9:00
    and 18:00 (both directions).
  - Currently (2024-2029) under a widening/added-lane construction
    project, which NEXCO itself projects will temporarily *lengthen*
    the queue by ~1 km (to ~11 km) and add ~5 minutes of travel time,
    illustrating how sensitive this corridor is to even small capacity
    changes -- a good stress-test case for adaptive control.

Sources (accessed 2026-08-29):
  - NEXCO Chuo press release on the widening works
  - Diet (National Diet) written question on Yamato Tunnel congestion,
    citing MLIT's expressway congestion ranking
  - JAF Mate Online traffic topic on the construction-related lane closures
  NOTE: this script's peak-hour figures and lane counts are grounded in
  the sources above; the specific "congested travel time" figure used
  below is a research assumption (see compute_travel_time_ratio docstring)
  because per-5-minute historical speed data must be pulled from JARTIC's
  own data portal, which requires an account/data agreement to query at
  scale. Swap in real JARTIC probe/travel-time data before publishing.
"""

from dataclasses import dataclass

from traffic_sim import SimConfig, run_simulation


@dataclass
class RealWorldSite:
    name: str
    route: str
    section: str
    length_km: float
    free_flow_speed_kmh: float = 100.0  # expressway design speed
    daily_traffic_vehicles: int = 140_000
    peak_hours_weekday: tuple = ("18:00",)
    peak_hours_weekend: tuple = ("09:00", "18:00")


YAMATO_TUNNEL_SITE = RealWorldSite(
    name="Yamato Tunnel bottleneck (大和トンネル)",
    route="Tomei Expressway (E1)",
    section="Yokohama-Machida IC -> Ebina JCT",
    length_km=10.0,
)


def standard_duration_min(site: RealWorldSite) -> float:
    """Free-flow travel time for the section, in minutes."""
    return site.length_km / site.free_flow_speed_kmh * 60.0


def compute_travel_time_ratio(standard_min: float, actual_min: float) -> float:
    """
    Travel Time Ratio = duration in traffic / standard duration.
    A ratio > 1.4 is flagged here as a congestion spike (per project spec),
    which is stricter than NEXCO's own operational definition of jūtai
    (average speed < 40 km/h sustained for 1+ km, 15+ min) but is a
    reasonable, simple threshold for triggering adaptive control.
    """
    return actual_min / standard_min


CONGESTION_SPIKE_THRESHOLD = 1.4


def classify_and_scale_demand(ratio: float, base_arrival_rate_per_min: float = 8.0):
    """
    Maps a Travel Time Ratio to a simulation demand level, and returns
    whether it should flag a congestion spike (switch to adaptive mode).
    Scaling is linear in (ratio - 1): a ratio of 1.0 (free flow) keeps
    the base demand; higher ratios scale demand up, capped at 3x base,
    which is a modeling simplification -- real deployments should fit
    this curve to observed queue-length-vs-travel-time-ratio data.
    """
    spike = ratio >= CONGESTION_SPIKE_THRESHOLD
    scale = min(1.0 + max(0.0, ratio - 1.0), 3.0)
    scaled_rate = base_arrival_rate_per_min * scale
    return spike, scaled_rate


def run_site_scenario(site: RealWorldSite, actual_min: float, seed: int = 1):
    std_min = standard_duration_min(site)
    ratio = compute_travel_time_ratio(std_min, actual_min)
    spike, demand_rate = classify_and_scale_demand(ratio)

    cfg = SimConfig(arrival_rate_per_min=demand_rate, random_seed=seed)
    fixed = run_simulation(cfg, adaptive=False, label="Fixed-Timer")
    adaptive = run_simulation(cfg, adaptive=True, label="Adaptive")

    return {
        "site": site.name,
        "standard_duration_min": round(std_min, 1),
        "actual_duration_min": actual_min,
        "travel_time_ratio": round(ratio, 2),
        "congestion_spike": spike,
        "scaled_demand_per_min": round(demand_rate, 1),
        "fixed_avg_wait_s": round(fixed.avg_wait_s, 1),
        "adaptive_avg_wait_s": round(adaptive.avg_wait_s, 1),
        "fixed_max_queue": fixed.max_queue,
        "adaptive_max_queue": adaptive.max_queue,
    }


if __name__ == "__main__":
    site = YAMATO_TUNNEL_SITE
    std = standard_duration_min(site)
    print(f"Site: {site.name}")
    print(f"Route: {site.route}, section: {site.section}, length: {site.length_km} km")
    print(f"Standard (free-flow) duration: {std:.1f} min\n")

    # Sweep a few observed/assumed actual-duration scenarios, from light
    # traffic up to a severe jam consistent with the ~10km queues reported
    # for this site (average crawl speed ~10-15 km/h in a severe jam).
    scenarios_min = {
        "Light traffic (near free-flow)": 8,
        "Moderate (evening build-up)": 20,
        "Heavy (typical peak)": 35,
        "Severe (reported 10km queue, ~15km/h crawl)": 40,
    }

    for label, actual in scenarios_min.items():
        result = run_site_scenario(site, actual_min=actual)
        flag = "SPIKE -> adaptive mode" if result["congestion_spike"] else "normal"
        print(f"--- {label} ---")
        print(f"  actual duration     : {actual} min")
        print(f"  travel time ratio    : {result['travel_time_ratio']}  ({flag})")
        print(f"  scaled demand        : {result['scaled_demand_per_min']} cars/min")
        print(f"  fixed avg wait       : {result['fixed_avg_wait_s']} s | max queue {result['fixed_max_queue']}")
        print(f"  adaptive avg wait    : {result['adaptive_avg_wait_s']} s | max queue {result['adaptive_max_queue']}")
        print()
