"""Demand profile: weekly or monthly visit and hour volumes by territory.

What it does
    Reads a visit history file and totals visits and service hours for each
    territory by week (weeks start on Monday) or by calendar month.

Formulas
    visits(territory, period)        = sum of visits in the period
    service_hours(territory, period) = sum of service hours in the period
    hours_per_visit                  = service_hours / visits
    share_of_period_hours_pct        = territory hours / all-territory hours
                                       in the same period * 100
    For monthly totals a week is assigned to the month of its Monday.

Input columns (CSV)
    week_start | visit_date | date   date of the visit or week (YYYY-MM-DD)
    territory                        territory or service area name
    service_hours                    hours of service (see --hours-column)
    visits                           optional; if absent each row is one visit

Example
    python tools/demand_profile.py sample_data/visit_history.csv --period month
"""

import argparse

import common


def build_parser():
    parser = argparse.ArgumentParser(
        description="Weekly or monthly visit and hour volumes by territory.")
    parser.add_argument("visits_file", help="visit history CSV")
    parser.add_argument("--period", choices=("week", "month"), default="week",
                        help="aggregation period (default: week)")
    parser.add_argument("--hours-column", default="service_hours",
                        help="name of the hours column (default: service_hours)")
    parser.add_argument("--date-column", default=None,
                        help="name of the date column (default: auto-detect)")
    common.add_territory_arg(parser)
    common.add_output_args(parser)
    return parser


def main():
    args = build_parser().parse_args()
    series = common.load_weekly_series(args.visits_file, args.hours_column,
                                       args.date_column, territories=args.territory)
    totals = {}
    for territory, points in series.items():
        for week, visits, hours in points:
            period = week.isoformat() if args.period == "week" else week.strftime("%Y-%m")
            cell = totals.setdefault((period, territory), [0.0, 0.0, 0])
            cell[0] += visits
            cell[1] += hours
            cell[2] += 1
    period_hours = {}
    for (period, _territory), cell in totals.items():
        period_hours[period] = period_hours.get(period, 0.0) + cell[1]

    rows = []
    for (period, territory) in sorted(totals):
        visits, hours, weeks = totals[(period, territory)]
        all_hours = period_hours[period]
        rows.append({
            "period": period,
            "territory": territory,
            "weeks_in_period": weeks,
            "visits": int(round(visits)),
            "service_hours": round(hours, 1),
            "hours_per_visit": round(hours / visits, 2) if visits else "",
            "share_of_period_hours_pct": round(100.0 * hours / all_hours, 1) if all_hours else "",
        })
    columns = ["period", "territory", "weeks_in_period", "visits", "service_hours",
               "hours_per_visit", "share_of_period_hours_pct"]
    common.write_table(rows, columns, args)


if __name__ == "__main__":
    common.run(main)
