"""Waiting-time and unmet-authorized-hours tracker by demand level.

What it does
    Classifies each week in each territory as a low, medium or peak demand
    week from its authorized hours, then reports unmet authorized hours and
    waiting time for each demand level. A territory "ALL" pools the weeks of
    all territories, keeping each week's within-territory classification.

Formulas
    Demand level of a week (per territory, a = authorized hours):
        low     if a <= --low-percentile of the territory's weeks (default 33.3)
        peak    if a >= --peak-percentile of the territory's weeks (default 66.7)
        medium  otherwise
    unmet_hours(week)  = max(authorized_hours - delivered_hours, 0)
    unmet_pct          = sum(unmet_hours) / sum(authorized_hours) * 100
    mean_wait_days     = unweighted mean of the weekly avg_wait_days values
    max_wait_days      = largest weekly avg_wait_days value
    mean_clients_waiting = mean of clients_waiting (only if the column exists)

Input columns (CSV, one row per territory-week)
    week_start        week (YYYY-MM-DD)
    territory         territory or service area name
    authorized_hours  hours authorized for the week
    delivered_hours   hours actually delivered in the week
    avg_wait_days     average days from referral or authorization to start of
                      service, for clients starting or waiting that week
    clients_waiting   optional; number of clients waiting at week end

Example
    python tools/unmet_demand_tracker.py sample_data/service_tracking.csv --format md
"""

import argparse

import common

LEVELS = ("low", "medium", "peak")
REQUIRED = ["week_start", "territory", "authorized_hours", "delivered_hours", "avg_wait_days"]


def build_parser():
    parser = argparse.ArgumentParser(
        description="Waiting time and unmet authorized hours by demand level "
                    "(low, medium and peak weeks).")
    parser.add_argument("tracking_file", help="service tracking CSV")
    parser.add_argument("--low-percentile", type=float, default=33.3,
                        help="weeks at or below this percentile of authorized hours are "
                             "'low' (default: 33.3)")
    parser.add_argument("--peak-percentile", type=float, default=66.7,
                        help="weeks at or above this percentile of authorized hours are "
                             "'peak' (default: 66.7)")
    common.add_territory_arg(parser)
    common.add_output_args(parser)
    return parser


def summarise(territory, level, weeks, has_waiting, low_cut="", peak_cut=""):
    authorized = sum(w["authorized"] for w in weeks)
    delivered = sum(w["delivered"] for w in weeks)
    unmet = sum(w["unmet"] for w in weeks)
    row = {
        "territory": territory,
        "demand_level": level,
        "weeks": len(weeks),
        "low_threshold_hours": low_cut,
        "peak_threshold_hours": peak_cut,
        "mean_authorized_hours": round(authorized / len(weeks), 1),
        "mean_delivered_hours": round(delivered / len(weeks), 1),
        "total_unmet_hours": round(unmet, 1),
        "mean_unmet_hours": round(unmet / len(weeks), 1),
        "unmet_pct": round(100.0 * unmet / authorized, 2) if authorized else "",
        "mean_wait_days": round(common.mean(w["wait"] for w in weeks), 1),
        "max_wait_days": round(max(w["wait"] for w in weeks), 1),
    }
    if has_waiting:
        row["mean_clients_waiting"] = round(common.mean(w["waiting"] for w in weeks), 1)
    return row


def main():
    args = build_parser().parse_args()
    if not 0 < args.low_percentile < args.peak_percentile < 100:
        raise common.InputError(
            "percentiles must satisfy 0 < --low-percentile < --peak-percentile < 100")
    rows_in, header = common.read_rows(args.tracking_file, REQUIRED)
    has_waiting = "clients_waiting" in header
    data = {}
    for row in rows_in:
        line = row["_line"]
        territory = row["territory"].strip()
        if not territory:
            raise common.InputError("empty territory value (line %d)" % line)
        common.parse_date(row["week_start"], line)
        authorized = common.parse_number(row["authorized_hours"], "authorized_hours", line)
        delivered = common.parse_number(row["delivered_hours"], "delivered_hours", line)
        data.setdefault(territory, []).append({
            "authorized": authorized,
            "delivered": delivered,
            "unmet": max(authorized - delivered, 0.0),
            "wait": common.parse_number(row["avg_wait_days"], "avg_wait_days", line),
            "waiting": (common.parse_number(row["clients_waiting"], "clients_waiting", line)
                        if has_waiting else 0.0),
        })
    data = common.select_territories(data, args.territory)

    rows = []
    pooled = {level: [] for level in LEVELS}
    for territory in sorted(data):
        weeks = data[territory]
        if len(weeks) < 3:
            raise common.InputError(
                "territory '%s' needs at least 3 weeks to form demand levels" % territory)
        values = [w["authorized"] for w in weeks]
        low_cut = common.percentile(values, args.low_percentile)
        peak_cut = common.percentile(values, args.peak_percentile)
        by_level = {level: [] for level in LEVELS}
        for week in weeks:
            if week["authorized"] <= low_cut:
                level = "low"
            elif week["authorized"] >= peak_cut:
                level = "peak"
            else:
                level = "medium"
            by_level[level].append(week)
            pooled[level].append(week)
        for level in LEVELS:
            if by_level[level]:
                rows.append(summarise(territory, level, by_level[level], has_waiting,
                                      round(low_cut, 1), round(peak_cut, 1)))
    if len(data) > 1:
        for level in LEVELS:
            if pooled[level]:
                rows.append(summarise("ALL", level, pooled[level], has_waiting))

    columns = ["territory", "demand_level", "weeks", "low_threshold_hours",
               "peak_threshold_hours", "mean_authorized_hours", "mean_delivered_hours",
               "total_unmet_hours", "mean_unmet_hours", "unmet_pct", "mean_wait_days",
               "max_wait_days"]
    if has_waiting:
        columns.append("mean_clients_waiting")
    common.write_table(rows, columns, args)


if __name__ == "__main__":
    common.run(main)
