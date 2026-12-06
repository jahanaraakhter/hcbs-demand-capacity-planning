"""Demand variability metrics by territory.

What it does
    Summarises how much weekly demand hours vary in each territory, and for
    all territories combined (row "ALL", computed on the summed weekly series).

Formulas (x = weekly service hours, n = number of weeks)
    mean                  = sum(x) / n
    sd                    = sqrt( sum((x - mean)^2) / (n - 1) )
    coefficient_of_variation (CV) = sd / mean
    peak_to_average       = max(x) / mean
    trough_to_average     = min(x) / mean
    p90_to_average        = 90th percentile of x / mean
    Percentiles use linear interpolation between order statistics.

Input columns (CSV)
    week_start | visit_date | date   date of the visit or week (YYYY-MM-DD)
    territory                        territory or service area name
    service_hours                    hours of service (see --hours-column)

Example
    python tools/demand_variability.py sample_data/visit_history.csv --format md
"""

import argparse

import common


def build_parser():
    parser = argparse.ArgumentParser(
        description="Coefficient of variation and peak-to-average ratio of weekly "
                    "demand hours by territory.")
    parser.add_argument("visits_file", help="visit history CSV")
    parser.add_argument("--hours-column", default="service_hours",
                        help="name of the hours column (default: service_hours)")
    parser.add_argument("--date-column", default=None,
                        help="name of the date column (default: auto-detect)")
    common.add_territory_arg(parser)
    common.add_output_args(parser)
    return parser


def describe(name, weeks_hours):
    weeks = [week for week, _ in weeks_hours]
    hours = [value for _, value in weeks_hours]
    if len(hours) < 2:
        raise common.InputError("territory '%s' needs at least 2 weeks of data" % name)
    average = common.mean(hours)
    if average <= 0:
        raise common.InputError("territory '%s' has zero total hours" % name)
    sd = common.sample_sd(hours)
    peak = max(hours)
    return {
        "territory": name,
        "weeks": len(hours),
        "mean_weekly_hours": round(average, 1),
        "sd_weekly_hours": round(sd, 1),
        "coefficient_of_variation": round(sd / average, 4),
        "min_weekly_hours": round(min(hours), 1),
        "peak_weekly_hours": round(peak, 1),
        "peak_week": weeks[hours.index(peak)].isoformat(),
        "peak_to_average": round(peak / average, 3),
        "trough_to_average": round(min(hours) / average, 3),
        "p90_to_average": round(common.percentile(hours, 90) / average, 3),
    }


def main():
    args = build_parser().parse_args()
    series = common.load_weekly_series(args.visits_file, args.hours_column,
                                       args.date_column, territories=args.territory)
    rows = [describe(territory, [(w, h) for w, _v, h in points])
            for territory, points in series.items()]
    if len(series) > 1:
        rows.append(describe("ALL", common.total_series(series)))
    columns = ["territory", "weeks", "mean_weekly_hours", "sd_weekly_hours",
               "coefficient_of_variation", "min_weekly_hours", "peak_weekly_hours",
               "peak_week", "peak_to_average", "trough_to_average", "p90_to_average"]
    common.write_table(rows, columns, args)


if __name__ == "__main__":
    common.run(main)
