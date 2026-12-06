"""Holdout forecast accuracy (MAE, MAPE, bias) on the last N weeks.

What it does
    Holds out the last N weeks of each territory's history, forecasts them
    from the earlier weeks, and compares forecast with actual. Three methods
    are scored: naive (last observed value), moving average and simple
    exponential smoothing.

    Two evaluation modes:
      fixed    one forecast made at the start of the holdout and held flat
               for all N weeks (how a multi-week plan would be judged)
      rolling  a new one-week-ahead forecast for each holdout week, using all
               weeks before it (how a weekly re-forecast would be judged)

Formulas (a_t = actual, f_t = forecast, over the N holdout weeks)
    MAE  = mean( |a_t - f_t| )
    MAPE = mean( |a_t - f_t| / a_t ) * 100     (weeks with a_t = 0 are skipped)
    bias = mean( f_t - a_t )                   (positive = over-forecast)
    Forecast formulas are the same as in demand_forecast.py.

Input columns (CSV)
    week_start | visit_date | date   date of the visit or week (YYYY-MM-DD)
    territory                        territory or service area name
    service_hours                    hours of service (see --hours-column)

Example
    python tools/forecast_accuracy.py sample_data/visit_history.csv --holdout 12 --mode rolling
"""

import argparse

import common


def build_parser():
    parser = argparse.ArgumentParser(
        description="Holdout accuracy (MAE, MAPE, bias) of naive, moving average and "
                    "exponential smoothing forecasts on the last N weeks.")
    parser.add_argument("visits_file", help="visit history CSV")
    parser.add_argument("--holdout", type=int, default=8,
                        help="number of final weeks to hold out (default: 8)")
    parser.add_argument("--mode", choices=("fixed", "rolling"), default="fixed",
                        help="fixed-origin flat forecast or rolling one-week-ahead "
                             "(default: fixed)")
    parser.add_argument("--window", type=int, default=4,
                        help="moving average window in weeks (default: 4)")
    parser.add_argument("--alpha", type=float, default=0.3,
                        help="smoothing constant for exponential smoothing (default: 0.3)")
    parser.add_argument("--hours-column", default="service_hours",
                        help="name of the hours column (default: service_hours)")
    parser.add_argument("--date-column", default=None,
                        help="name of the date column (default: auto-detect)")
    common.add_territory_arg(parser)
    common.add_output_args(parser)
    return parser


def score(actuals, forecasts):
    errors = [f - a for a, f in zip(actuals, forecasts)]
    mae = common.mean(abs(e) for e in errors)
    pct = [abs(e) / a for a, e in zip(actuals, errors) if a > 0]
    mape = 100.0 * common.mean(pct) if pct else None
    return mae, mape, common.mean(errors)


def main():
    args = build_parser().parse_args()
    if args.holdout < 1:
        raise common.InputError("--holdout must be at least 1")
    series = common.load_weekly_series(args.visits_file, args.hours_column,
                                       args.date_column, territories=args.territory)
    methods = (
        ("naive", lambda history: history[-1]),
        ("ma", lambda history: common.moving_average_forecast(history, args.window)),
        ("ses", lambda history: common.exponential_smoothing_forecast(history, args.alpha)),
    )
    rows = []
    for territory, points in series.items():
        hours = [h for _w, _v, h in points]
        train_size = len(hours) - args.holdout
        if train_size < max(args.window, 1):
            raise common.InputError(
                "territory '%s' has %d weeks; need at least %d for a %d-week holdout "
                "and a %d-week window" % (territory, len(hours),
                                          args.holdout + args.window, args.holdout, args.window))
        actuals = hours[train_size:]
        for name, method in methods:
            if args.mode == "fixed":
                forecasts = [method(hours[:train_size])] * args.holdout
            else:
                forecasts = [method(hours[:train_size + i]) for i in range(args.holdout)]
            mae, mape, bias = score(actuals, forecasts)
            rows.append({
                "territory": territory,
                "method": name,
                "mode": args.mode,
                "train_weeks": train_size,
                "holdout_weeks": args.holdout,
                "holdout_start": points[train_size][0].isoformat(),
                "mean_actual_hours": round(common.mean(actuals), 1),
                "mae_hours": round(mae, 1),
                "mape_pct": round(mape, 2) if mape is not None else "",
                "bias_hours": round(bias, 1),
            })
    columns = ["territory", "method", "mode", "train_weeks", "holdout_weeks", "holdout_start",
               "mean_actual_hours", "mae_hours", "mape_pct", "bias_hours"]
    common.write_table(rows, columns, args)


if __name__ == "__main__":
    common.run(main)
