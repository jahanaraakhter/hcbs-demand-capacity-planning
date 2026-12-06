"""Capacity gap analysis: required vs. available caregiver hours.

What it does
    Joins a demand file and a capacity file on territory and week, converts
    demand (direct-care hours) into the paid caregiver hours required to
    deliver it, and reports the gap against the paid caregiver hours
    available. With --summary it reports one row per territory instead of one
    row per territory-week.

Formulas
    required_hours = demand_hours / ((1 - shrinkage) * productivity)
    gap_hours      = available_hours - required_hours   (negative = shortage)
    gap_fte        = gap_hours / hours_per_fte
    coverage_pct   = available_hours / required_hours * 100
    status         = shortage  if coverage_pct < 100 - tolerance
                     surplus   if coverage_pct > 100 + tolerance
                     balanced  otherwise

Input columns
    Demand file (CSV):
        week_start | visit_date | date   date (YYYY-MM-DD), summed to weeks
        territory
        <hours column>                   weekly direct-care demand hours,
                                         default service_hours (--hours-column)
    Capacity file (CSV):
        week_start                       week (YYYY-MM-DD)
        territory
        available_hours                  paid caregiver hours scheduled that
                                         week (--capacity-column)
    Only territory-weeks present in both files are compared.

Example
    python tools/capacity_gap.py sample_data/service_tracking.csv \
        sample_data/caregiver_capacity.csv --hours-column authorized_hours --summary
"""

import argparse

import common


def build_parser():
    parser = argparse.ArgumentParser(
        description="Required vs. available caregiver hours by territory and week.")
    parser.add_argument("demand_file", help="demand CSV (visit history, tracking or forecast)")
    parser.add_argument("capacity_file", help="capacity CSV with available caregiver hours")
    parser.add_argument("--hours-column", default="service_hours",
                        help="demand hours column in the demand file (default: service_hours)")
    parser.add_argument("--capacity-column", default="available_hours",
                        help="paid hours column in the capacity file (default: available_hours)")
    parser.add_argument("--date-column", default=None,
                        help="date column in the demand file (default: auto-detect)")
    parser.add_argument("--tolerance-pct", type=float, default=2.0,
                        help="coverage within 100 +/- this is 'balanced' (default: 2)")
    parser.add_argument("--summary", action="store_true",
                        help="report one row per territory instead of per week")
    common.add_staffing_args(parser)
    common.add_territory_arg(parser)
    common.add_output_args(parser)
    return parser


def load_capacity(path, column):
    rows, _header = common.read_rows(path, ["week_start", "territory", column])
    capacity = {}
    for row in rows:
        line = row["_line"]
        week = common.week_start(common.parse_date(row["week_start"], line))
        key = (row["territory"].strip(), week)
        capacity[key] = capacity.get(key, 0.0) + common.parse_number(row[column], column, line)
    return capacity


def main():
    args = build_parser().parse_args()
    if args.tolerance_pct < 0:
        raise common.InputError("--tolerance-pct must not be negative")
    share = common.direct_care_share(args)
    common.productive_hours_per_fte(args)  # validates --hours-per-fte
    demand = common.load_weekly_series(args.demand_file, args.hours_column,
                                       args.date_column, territories=args.territory)
    capacity = load_capacity(args.capacity_file, args.capacity_column)

    rows = []
    for territory, points in demand.items():
        for week, _visits, hours in points:
            if (territory, week) not in capacity:
                continue
            available = capacity[(territory, week)]
            required = hours / share
            gap = available - required
            coverage = 100.0 * available / required if required > 0 else None
            if coverage is None or coverage > 100 + args.tolerance_pct:
                status = "surplus"
            elif coverage < 100 - args.tolerance_pct:
                status = "shortage"
            else:
                status = "balanced"
            rows.append({
                "territory": territory,
                "week_start": week.isoformat(),
                "demand_hours": round(hours, 1),
                "required_hours": round(required, 1),
                "available_hours": round(available, 1),
                "gap_hours": round(gap, 1),
                "gap_fte": round(gap / args.hours_per_fte, 2),
                "coverage_pct": round(coverage, 1) if coverage is not None else "",
                "status": status,
            })
    if not rows:
        raise common.InputError(
            "no territory-weeks are present in both the demand and the capacity file")

    if not args.summary:
        columns = ["territory", "week_start", "demand_hours", "required_hours",
                   "available_hours", "gap_hours", "gap_fte", "coverage_pct", "status"]
        common.write_table(rows, columns, args)
        return

    summary = []
    for territory in sorted({row["territory"] for row in rows}):
        group = [row for row in rows if row["territory"] == territory]
        required = sum(row["required_hours"] for row in group)
        available = sum(row["available_hours"] for row in group)
        worst = min(group, key=lambda row: row["gap_hours"])
        shortfall = sum(-row["gap_hours"] for row in group if row["gap_hours"] < 0)
        summary.append({
            "territory": territory,
            "weeks": len(group),
            "shortage_weeks": sum(1 for row in group if row["status"] == "shortage"),
            "balanced_weeks": sum(1 for row in group if row["status"] == "balanced"),
            "surplus_weeks": sum(1 for row in group if row["status"] == "surplus"),
            "total_required_hours": round(required, 1),
            "total_available_hours": round(available, 1),
            "coverage_pct": round(100.0 * available / required, 1) if required else "",
            "total_shortfall_hours": round(shortfall, 1),
            "mean_gap_fte": round(common.mean(row["gap_fte"] for row in group), 2),
            "worst_week": worst["week_start"],
            "worst_gap_hours": worst["gap_hours"],
        })
    columns = ["territory", "weeks", "shortage_weeks", "balanced_weeks", "surplus_weeks",
               "total_required_hours", "total_available_hours", "coverage_pct",
               "total_shortfall_hours", "mean_gap_fte", "worst_week", "worst_gap_hours"]
    common.write_table(summary, columns, args)


if __name__ == "__main__":
    common.run(main)
