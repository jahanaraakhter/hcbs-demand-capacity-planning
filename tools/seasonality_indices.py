"""Seasonality indices by month or ISO week-of-year.

What it does
    For each territory, compares the average weekly demand hours observed in
    each calendar month (or each ISO week number) with the territory's overall
    average week. An index of 1.10 means weeks in that period run about 10%
    above the average week; 0.92 means about 8% below.

Formulas
    mean_hours(period) = average weekly hours over all weeks in that period
    overall_mean       = average weekly hours over all weeks
    seasonality_index  = mean_hours(period) / overall_mean
    A week belongs to the month of its Monday, or to its ISO week number.

    This is a simple ratio-to-overall-mean index. It does not remove trend,
    so with strongly growing or shrinking demand, periods late in the
    history are pushed up or down. Use at least two full years where possible.

Input columns (CSV)
    week_start | visit_date | date   date of the visit or week (YYYY-MM-DD)
    territory                        territory or service area name
    service_hours                    hours of service (see --hours-column)

Example
    python tools/seasonality_indices.py sample_data/visit_history.csv --period month
"""

import argparse

import common


def build_parser():
    parser = argparse.ArgumentParser(
        description="Seasonality indices of weekly demand hours by month or week-of-year.")
    parser.add_argument("visits_file", help="visit history CSV")
    parser.add_argument("--period", choices=("month", "week"), default="month",
                        help="season unit: calendar month or ISO week-of-year (default: month)")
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
    rows = []
    for territory, points in series.items():
        hours = [h for _w, _v, h in points]
        overall = common.mean(hours)
        if overall <= 0:
            raise common.InputError("territory '%s' has zero total hours" % territory)
        buckets = {}
        for week, _visits, value in points:
            key = week.month if args.period == "month" else week.isocalendar()[1]
            buckets.setdefault(key, []).append(value)
        for key in sorted(buckets):
            period_mean = common.mean(buckets[key])
            rows.append({
                "territory": territory,
                "period_type": args.period,
                "period": key,
                "weeks_observed": len(buckets[key]),
                "mean_weekly_hours": round(period_mean, 1),
                "seasonality_index": round(period_mean / overall, 4),
            })
    columns = ["territory", "period_type", "period", "weeks_observed",
               "mean_weekly_hours", "seasonality_index"]
    common.write_table(rows, columns, args)


if __name__ == "__main__":
    common.run(main)
