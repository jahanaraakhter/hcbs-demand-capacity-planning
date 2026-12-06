"""Safety-capacity (buffer) calculator for a target service level.

What it does
    For each territory, computes how many direct-care hours of capacity above
    average weekly demand are needed so that weekly demand is covered in the
    target share of weeks, assuming weekly demand is approximately normal.
    A row "ALL" repeats the calculation on the summed weekly series, which
    shows the effect of pooling capacity across territories.

Formulas (x = weekly demand hours)
    mean, sd              = mean and sample standard deviation of x
    z                     = standard normal quantile of the service level
                            (for example 0.95 -> 1.645)
    buffer_hours          = z * sd
    target_capacity_hours = mean + buffer_hours
    direct_hours_per_fte  = hours_per_fte * (1 - shrinkage) * productivity
    buffer_fte            = buffer_hours / direct_hours_per_fte
    target_fte            = target_capacity_hours / direct_hours_per_fte

    The service level here is the probability that a week's demand does not
    exceed capacity (a cycle service level), not the share of hours served.
    sd is computed on raw weekly hours, so trend and seasonality in the
    history increase it; --last-weeks limits the calculation to recent weeks.

Input columns (CSV)
    week_start | visit_date | date   date of the visit or week (YYYY-MM-DD)
    territory                        territory or service area name
    service_hours                    hours of service (see --hours-column)

Example
    python tools/safety_capacity.py sample_data/visit_history.csv --service-level 0.95
"""

import argparse
from statistics import NormalDist

import common


def build_parser():
    parser = argparse.ArgumentParser(
        description="Buffer capacity needed for a target service level, from the "
                    "standard deviation of weekly demand hours.")
    parser.add_argument("visits_file", help="visit history CSV")
    parser.add_argument("--service-level", type=float, default=0.95,
                        help="target probability that weekly demand is covered, "
                             "between 0.5 and 1 exclusive of 1 (default: 0.95)")
    parser.add_argument("--last-weeks", type=int, default=None,
                        help="use only the most recent N weeks (default: all weeks)")
    parser.add_argument("--hours-column", default="service_hours",
                        help="name of the hours column (default: service_hours)")
    parser.add_argument("--date-column", default=None,
                        help="name of the date column (default: auto-detect)")
    common.add_staffing_args(parser)
    common.add_territory_arg(parser)
    common.add_output_args(parser)
    return parser


def main():
    args = build_parser().parse_args()
    if not 0.5 <= args.service_level < 1:
        raise common.InputError("--service-level must be at least 0.5 and below 1")
    if args.last_weeks is not None and args.last_weeks < 2:
        raise common.InputError("--last-weeks must be at least 2")
    per_fte = common.productive_hours_per_fte(args)
    z = NormalDist().inv_cdf(args.service_level)
    series = common.load_weekly_series(args.visits_file, args.hours_column,
                                       args.date_column, territories=args.territory)
    groups = [(territory, [h for _w, _v, h in points]) for territory, points in series.items()]
    if len(series) > 1:
        groups.append(("ALL", [value for _week, value in common.total_series(series)]))

    rows = []
    for name, hours in groups:
        if args.last_weeks:
            hours = hours[-args.last_weeks:]
        if len(hours) < 2:
            raise common.InputError("territory '%s' needs at least 2 weeks of data" % name)
        average = common.mean(hours)
        sd = common.sample_sd(hours)
        buffer_hours = z * sd
        target = average + buffer_hours
        rows.append({
            "territory": name,
            "weeks": len(hours),
            "mean_weekly_hours": round(average, 1),
            "sd_weekly_hours": round(sd, 1),
            "service_level": args.service_level,
            "z_value": round(z, 3),
            "buffer_hours": round(buffer_hours, 1),
            "buffer_pct_of_mean": round(100.0 * buffer_hours / average, 1) if average else "",
            "target_capacity_hours": round(target, 1),
            "buffer_fte": round(buffer_hours / per_fte, 2),
            "target_fte": round(target / per_fte, 2),
        })
    columns = ["territory", "weeks", "mean_weekly_hours", "sd_weekly_hours", "service_level",
               "z_value", "buffer_hours", "buffer_pct_of_mean", "target_capacity_hours",
               "buffer_fte", "target_fte"]
    common.write_table(rows, columns, args)


if __name__ == "__main__":
    common.run(main)
