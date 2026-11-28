"""Master v0.4 section 6.3, O-05. All return differences use percentage points."""
import random
from collections import defaultdict
from math import floor

SETTINGS = {
    "version": "v0.4 section 6.3", "max_depth": 3, "min_leaf": "max(30, ceil(0.05*N_d))",
    "max_audited": 3, "distinct_features_min": 2,
    "discovery": dict(matched_count=40, nonmatched_count=40, total_sessions=20,
                      matched_sessions=8, nonmatched_sessions=8),
    "held_out": dict(matched_count=25, nonmatched_count=40, total_sessions=15,
                     matched_sessions=6, nonmatched_sessions=6),
    "score": "abs(delta_pp)*sqrt(n_S*n_C/(n_S+n_C))/sample_sd",
    "tie_break": "fewer predicates, then lexicographic path ID",
    "bootstrap_reps": 1000, "valid_min": 950, "percentiles": [2.5, 97.5],
    "magnitude_sd_factor": .20, "tentative_group_min": 10,
}
DISCLOSURE = ("Synthetic-only retrospective associations cannot establish causation. Holding duration "
              "is observed after close. Nominal 95% intervals are unadjusted for multiple comparisons. "
              "False discoveries are possible and cross-day dependence may persist. No trading advice.")


def support_failures(summary, partition):
    return [f"{partition}_{field}_below_{limit}" for field, limit in SETTINGS[partition].items()
            if summary[field] < limit]


def percentile(ordered, probability):
    index = probability * (len(ordered) - 1)
    lower = floor(index)
    return ordered[lower] + (index - lower) * (ordered[min(lower + 1, len(ordered)-1)] - ordered[lower])


def bootstrap(rows, predicate, seed):
    # Resample date totals and counts together, preserving both trade weighting and overlap.
    clusters = defaultdict(lambda: [0, 0., 0, 0.])
    for row in rows:
        totals = clusters[row["session_date"]]
        offset = 0 if predicate(row) else 2
        totals[offset] += 1
        totals[offset + 1] += row["net_return_pct"]
    days = [clusters[date] for date in sorted(clusters)]
    rng = random.Random(seed)
    estimates = []
    for _ in range(1000):
        sample = [rng.choice(days) for _ in days]
        n, s, c, t = map(sum, zip(*sample))
        if n and c:
            estimates.append(s / n - t / c)
    out = dict(seed=seed, repetitions=1000, valid_resamples=len(estimates),
               method="nominal 95% unadjusted whole-session percentile bootstrap")
    if len(estimates) < 950 or len(days) < 2:
        return dict(out, status="not_estimable", reason="fewer_than_950_valid_resamples"
                    if len(estimates) < 950 else "single_session")
    estimates.sort()
    return dict(out, status="estimable", interval_pp=[percentile(estimates, p) for p in (.025, .975)])


def qualify(discovery, held_out, sigma):
    failures = support_failures(held_out, "held_out")
    delta = held_out["return_difference_percentage_points"]
    aligned = delta is not None and delta * discovery["return_difference_percentage_points"] > 0
    if not aligned:
        failures.append("nonzero_directions_do_not_match")
    if delta is None or abs(delta) < .20 * sigma:
        failures.append("held_out_magnitude")
    interval = held_out["uncertainty"].get("interval_pp")
    if interval is None:
        failures.append("interval_not_estimable")
    elif interval[0] <= 0 <= interval[1]:
        failures.append("interval_includes_zero")
    if not failures:
        status = "held_out_supported"
    elif aligned and min(held_out["matched_count"], held_out["nonmatched_count"]) >= 10:
        status = "tentative"
    else:
        status = "not_supported"
    return status, failures, "consistent" if aligned else ("not_estimable" if delta is None else "inconsistent")
