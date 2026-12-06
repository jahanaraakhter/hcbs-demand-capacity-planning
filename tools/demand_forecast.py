"""Forecast weekly demand hours with a moving average and exponential smoothing.

What it does
    For each territory, forecasts weekly service hours for the next H weeks
    after the last week in the history. Both methods produce a level (flat)
    forecast: the same value for every week of the horizon.

Formulas (y_1 .. y_n = weekly hours, oldest first)
    Moving average, window k:
        forecast = (y_(n-k+1) + ... + y_n) / k
    Simple exponential smoothing, smoothing constant alpha:
        L_1 = y_1
        L_t = alpha * y_t + (1 - alpha) * L_(t-1)
        forecast = L_n
    Neither method models trend or seasonality.

Input columns (CSV)
    week_start | visit_date | date   date of the visit or week (YYYY-MM-DD)
    territory                        territory or service area name
    service_hours                    hours of service (see --hours-column)

Output columns
    territory, week_start, horizon_week, method, forecast_hours
    (this file can be passed directly to staffing_requirements.py)

Example
    python tools/demand_forecast.py sample_data/visit_history.csv --horizon 8 --method ses
"""

import argparse
import datetime as dt

import common


def build_parser():
    parser = argparse.ArgumentParser(
        description="Moving average and simple exponential smoothing forecast of "
                    "weekly demand hours by territory.")
    parser.add_argument("visits_file", help="visit history CSV")
    parser.add_argument("--method", choices=("ma", "ses", "both"), default="both",
                        help="ma = moving average, ses = simple exponential smoothing "
                             "(default: both)")
    parser.add_argument("--window", type=int, default=4,
                        help="moving average window in weeks (default: 4)")
    parser.add_argument("--alpha", type=float, default=0.3,
                        help="smoothing constant for exponential smoothing, >0 to 1 "
                             "(default: 0.3)")
    parser.add_argument("--horizon", type=int, default=8,
                        help="number of future weeks to forecast (default: 8)")
    parser.add_argument("--hours-column", default="service_hours",
                        help="name of the hours column (default: service_hours)")
    parser.add_argument("--date-column", default=None,
                        help="name of the date column (default: auto-detect)")
    common.add_territory_arg(parser)
    common.add_output_args(parser)
    return parser


def main():
    args = build_parser().parse_args()
    if args.horizon < 1:
        raise common.InputError("--horizon must be at least 1")
    series = common.load_weekly_series(args.visits_file, args.hours_column,
                                       args.date_column, territories=args.territory)
    methods = ("ma", "ses") if args.method == "both" else (args.method,)
    rows = []
    for territory, points in series.items():
        history = [h for _w, _v, h in points]
        last_week = points[-1][0]
        for method in methods:
            if method == "ma":
                value = common.moving_average_forecast(history, args.window)
            else:
                value = common.exponential_smoothing_forecast(history, args.alpha)
            for step in range(1, args.horizon + 1):
                rows.append({
                    "territory": territory,
                    "week_start": (last_week + dt.timedelta(days=7 * step)).isoformat(),
                    "horizon_week": step,
                    "method": method,
                    "forecast_hours": round(value, 1),
                })
    columns = ["territory", "week_start", "horizon_week", "method", "forecast_hours"]
    common.write_table(rows, columns, args)


if __name__ == "__main__":
    common.run(main)
