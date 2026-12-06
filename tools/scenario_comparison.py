"""Scenario comparison: low, expected and peak demand against one capacity plan.

What it does
    Derives three weekly demand scenarios from the history (summed over the
    selected territories) and evaluates a fixed regular capacity, plus a
    limited amount of flexible capacity (overtime or agency hours), against
    each one. Reports cost, service attainment and shortage per scenario.

Formulas (all hours are weekly direct-care hours)
    low demand      = --low-percentile of weekly hours   (default 10th)
    expected demand = mean of weekly hours
    peak demand     = --peak-percentile of weekly hours  (default 95th)

    C = regular capacity, D = scenario demand
    regular_hours_used = min(D, C)
    flex_hours_used    = min(max(D - C, 0), C * max_flex_share)
    delivered_hours    = regular_hours_used + flex_hours_used
    shortage_hours     = D - delivered_hours
    service_attainment = delivered_hours / D * 100
    idle_hours         = max(C - D, 0)
    weekly_cost        = C * regular_cost_per_hour
                         + flex_hours_used * flex_cost_per_hour
    cost_per_delivered_hour = weekly_cost / delivered_hours

    Regular capacity is paid for whether or not it is used. It is either
    given directly (--capacity-hours) or taken from a capacity file as
        C = mean weekly available_hours * (1 - shrinkage) * productivity.
    The default cost rates are placeholders; supply your own.

Input columns
    Visit history (CSV): week_start | visit_date | date, territory,
        service_hours (--hours-column)
    Capacity file (CSV, optional): week_start, territory, available_hours
        (paid caregiver hours per week)

Example
    python tools/scenario_comparison.py sample_data/visit_history.csv \
        --capacity-file sample_data/caregiver_capacity.csv --format md
"""

import argparse

import common


def build_parser():
    parser = argparse.ArgumentParser(
        description="Compare low, expected and peak demand scenarios on cost, service "
                    "attainment and shortage for a given capacity.")
    parser.add_argument("visits_file", help="visit history CSV")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--capacity-hours", type=float,
                        help="regular direct-care capacity in hours per week")
    source.add_argument("--capacity-file",
                        help="capacity CSV; regular capacity is derived from its mean "
                             "weekly available_hours")
    parser.add_argument("--capacity-column", default="available_hours",
                        help="paid hours column in the capacity file (default: available_hours)")
    parser.add_argument("--low-percentile", type=float, default=10.0,
                        help="percentile of weekly hours for the low scenario (default: 10)")
    parser.add_argument("--peak-percentile", type=float, default=95.0,
                        help="percentile of weekly hours for the peak scenario (default: 95)")
    parser.add_argument("--regular-cost-per-hour", type=float, default=30.0,
                        help="cost per direct-care hour of regular capacity (default: 30)")
    parser.add_argument("--flex-cost-per-hour", type=float, default=45.0,
                        help="cost per overtime or agency direct-care hour (default: 45)")
    parser.add_argument("--max-flex-share", type=float, default=0.10,
                        help="flexible hours available as a share of regular capacity "
                             "(default: 0.10)")
    parser.add_argument("--hours-column", default="service_hours",
                        help="name of the hours column (default: service_hours)")
    parser.add_argument("--date-column", default=None,
                        help="name of the date column (default: auto-detect)")
    common.add_staffing_args(parser)
    common.add_territory_arg(parser)
    common.add_output_args(parser)
    return parser


def capacity_from_file(args, territories):
    rows, _header = common.read_rows(args.capacity_file,
                                     ["week_start", "territory", args.capacity_column])
    weekly = {}
    for row in rows:
        if row["territory"].strip() not in territories:
            continue
        line = row["_line"]
        week = common.week_start(common.parse_date(row["week_start"], line))
        weekly[week] = weekly.get(week, 0.0) + common.parse_number(
            row[args.capacity_column], args.capacity_column, line)
    if not weekly:
        raise common.InputError("capacity file has no rows for the selected territories")
    return common.mean(weekly.values()) * common.direct_care_share(args)


def main():
    args = build_parser().parse_args()
    if args.low_percentile >= args.peak_percentile:
        raise common.InputError("--low-percentile must be below --peak-percentile")
    if args.max_flex_share < 0:
        raise common.InputError("--max-flex-share must not be negative")
    if args.regular_cost_per_hour < 0 or args.flex_cost_per_hour < 0:
        raise common.InputError("cost rates must not be negative")
    series = common.load_weekly_series(args.visits_file, args.hours_column,
                                       args.date_column, territories=args.territory)
    hours = [value for _week, value in common.total_series(series)]
    if len(hours) < 4:
        raise common.InputError("need at least 4 weeks of history to build scenarios")
    if args.capacity_file:
        capacity = capacity_from_file(args, set(series))
    else:
        capacity = args.capacity_hours
    if capacity is None or capacity <= 0:
        raise common.InputError("regular capacity must be greater than 0")

    scenarios = (
        ("low", "p%g of weekly hours" % args.low_percentile,
         common.percentile(hours, args.low_percentile)),
        ("expected", "mean of weekly hours", common.mean(hours)),
        ("peak", "p%g of weekly hours" % args.peak_percentile,
         common.percentile(hours, args.peak_percentile)),
    )
    rows = []
    for name, basis, demand in scenarios:
        regular = min(demand, capacity)
        flex = min(max(demand - capacity, 0.0), capacity * args.max_flex_share)
        delivered = regular + flex
        cost = capacity * args.regular_cost_per_hour + flex * args.flex_cost_per_hour
        rows.append({
            "scenario": name,
            "basis": basis,
            "demand_hours": round(demand, 1),
            "regular_capacity_hours": round(capacity, 1),
            "regular_hours_used": round(regular, 1),
            "flex_hours_used": round(flex, 1),
            "delivered_hours": round(delivered, 1),
            "shortage_hours": round(demand - delivered, 1),
            "service_attainment_pct": round(100.0 * delivered / demand, 1) if demand else "",
            "idle_hours": round(max(capacity - demand, 0.0), 1),
            "weekly_cost": round(cost, 2),
            "cost_per_delivered_hour": round(cost / delivered, 2) if delivered else "",
        })
    columns = ["scenario", "basis", "demand_hours", "regular_capacity_hours",
               "regular_hours_used", "flex_hours_used", "delivered_hours", "shortage_hours",
               "service_attainment_pct", "idle_hours", "weekly_cost", "cost_per_delivered_hour"]
    common.write_table(rows, columns, args)


if __name__ == "__main__":
    common.run(main)
