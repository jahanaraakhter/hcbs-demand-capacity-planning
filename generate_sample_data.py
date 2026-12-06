"""Generate the synthetic sample data used by the tools and tests.

Writes three weekly-aggregated CSV files into sample_data/:

* visit_history.csv      week_start, territory, visits, service_hours
* caregiver_capacity.csv week_start, territory, caregiver_fte, available_hours
* service_tracking.csv   week_start, territory, authorized_hours, delivered_hours,
                         avg_wait_days, clients_waiting

All values are produced by a seeded random number generator from made-up
parameters. They do not describe any real agency, territory, client or
employee. Re-running the script reproduces the same files.

Usage:
    python generate_sample_data.py
"""

import csv
import datetime as dt
import os
import random

SEED = 20240101
START = dt.date(2024, 1, 1)  # a Monday
WEEKS = 104
HOURS_PER_FTE = 40.0
SHRINKAGE = 0.12
PRODUCTIVITY = 0.80
BLOCK = 13  # staffing is reset every 13 weeks from the previous block's demand

# territory: (base weekly authorized hours, weekly growth rate, noise CV)
TERRITORIES = {
    "Central": (2300.0, 0.0020, 0.04),
    "North": (1450.0, 0.0012, 0.05),
    "South": (900.0, 0.0005, 0.08),
}

# Multiplicative month effect: higher demand in winter months.
MONTH_FACTOR = {1: 1.10, 2: 1.08, 3: 1.03, 4: 0.98, 5: 0.95, 6: 0.93,
                7: 0.92, 8: 0.94, 9: 0.98, 10: 1.01, 11: 1.04, 12: 1.07}


def build_rows(rng):
    visits_rows, capacity_rows, tracking_rows = [], [], []
    direct_share = (1 - SHRINKAGE) * PRODUCTIVITY
    for territory, (base, growth, noise_cv) in TERRITORIES.items():
        authorized = []
        for t in range(WEEKS):
            week = START + dt.timedelta(days=7 * t)
            level = base * (1 + growth * t) * MONTH_FACTOR[week.month]
            authorized.append(max(0.0, level * rng.gauss(1.0, noise_cv)))
        for t in range(WEEKS):
            week = START + dt.timedelta(days=7 * t)
            block_start = (t // BLOCK) * BLOCK
            if block_start == 0:
                reference = base
            else:
                previous = authorized[block_start - BLOCK:block_start]
                reference = 0.98 * sum(previous) / len(previous)
            fte = round(reference / (HOURS_PER_FTE * direct_share), 1)
            available = fte * HOURS_PER_FTE * rng.gauss(1.0, 0.015)
            direct_capacity = available * direct_share
            delivered = min(authorized[t] * rng.uniform(0.95, 0.99), direct_capacity * 1.03)
            unmet_share = (authorized[t] - delivered) / authorized[t]
            visits = int(round(delivered / rng.gauss(2.2, 0.05)))
            wait_days = max(1.0, 4.0 + 60.0 * unmet_share + rng.gauss(0.0, 0.8))
            waiting = max(0, int(round((authorized[t] - delivered) / 12.0 + rng.gauss(0.0, 1.0))))
            stamp = week.isoformat()
            visits_rows.append([stamp, territory, visits, "%.1f" % delivered])
            capacity_rows.append([stamp, territory, "%.1f" % fte, "%.1f" % available])
            tracking_rows.append([stamp, territory, "%.1f" % authorized[t], "%.1f" % delivered,
                                  "%.1f" % wait_days, waiting])
    return visits_rows, capacity_rows, tracking_rows


def write_csv(path, header, rows):
    rows = sorted(rows, key=lambda row: (row[0], row[1]))
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)
    print("wrote %s (%d rows)" % (path, len(rows)))


def main():
    rng = random.Random(SEED)
    out_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sample_data")
    os.makedirs(out_dir, exist_ok=True)
    visits_rows, capacity_rows, tracking_rows = build_rows(rng)
    write_csv(os.path.join(out_dir, "visit_history.csv"),
              ["week_start", "territory", "visits", "service_hours"], visits_rows)
    write_csv(os.path.join(out_dir, "caregiver_capacity.csv"),
              ["week_start", "territory", "caregiver_fte", "available_hours"], capacity_rows)
    write_csv(os.path.join(out_dir, "service_tracking.csv"),
              ["week_start", "territory", "authorized_hours", "delivered_hours",
               "avg_wait_days", "clients_waiting"], tracking_rows)


if __name__ == "__main__":
    main()
