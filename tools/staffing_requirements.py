"""Staffing requirement calculator: forecast hours to required caregiver FTEs.

What it does
    Converts weekly demand (direct-care) hours into the paid caregiver hours
    and full-time equivalents (FTEs) needed to deliver them, allowing for
    shrinkage (paid time not on duty) and productivity (share of on-duty time
    spent in direct service rather than travel and documentation).

Formulas
    direct_hours_per_fte = hours_per_fte * (1 - shrinkage) * productivity
    required_fte         = demand_hours / direct_hours_per_fte
    required_paid_hours  = required_fte * hours_per_fte
    required_fte_rounded = required_fte rounded up to the next --fte-step
                           (default 0.5 FTE)

    Example with the defaults (40 h, shrinkage 0.12, productivity 0.80):
    direct_hours_per_fte = 40 * 0.88 * 0.80 = 28.16 hours per week.

Input columns (CSV)
    week_start       week the demand applies to (YYYY-MM-DD)
    territory        territory or service area name
    forecast_hours   weekly direct-care demand hours (see --hours-column)
    method           optional; carried through to the output if present
    The output of demand_forecast.py has exactly these columns.

Example
    python tools/demand_forecast.py sample_data/visit_history.csv --method ses -o forecast.csv
    python tools/staffing_requirements.py forecast.csv
"""

import argparse
import math

import common


def build_parser():
    parser = argparse.ArgumentParser(
        description="Convert weekly demand hours into required caregiver FTEs given "
                    "productivity and shrinkage.")
    parser.add_argument("demand_file",
                        help="CSV with week_start, territory and a demand hours column "
                             "(for example the output of demand_forecast.py)")
    parser.add_argument("--hours-column", default="forecast_hours",
                        help="name of the demand hours column (default: forecast_hours)")
    parser.add_argument("--fte-step", type=float, default=0.5,
                        help="round required FTE up to a multiple of this (default: 0.5)")
    common.add_staffing_args(parser)
    common.add_territory_arg(parser)
    common.add_output_args(parser)
    return parser


def main():
    args = build_parser().parse_args()
    if args.fte_step <= 0:
        raise common.InputError("--fte-step must be greater than 0")
    per_fte = common.productive_hours_per_fte(args)
    rows_in, header = common.read_rows(args.demand_file,
                                       ["week_start", "territory", args.hours_column])
    has_method = "method" in header
    by_territory = {}
    for row in rows_in:
        by_territory.setdefault(row["territory"].strip(), []).append(row)
    by_territory = common.select_territories(by_territory, args.territory)

    rows = []
    for territory in sorted(by_territory):
        for row in by_territory[territory]:
            line = row["_line"]
            week = common.parse_date(row["week_start"], line)
            hours = common.parse_number(row[args.hours_column], args.hours_column, line)
            fte = hours / per_fte
            rounded = math.ceil(round(fte / args.fte_step, 9)) * args.fte_step
            out = {
                "territory": territory,
                "week_start": week.isoformat(),
                "demand_hours": round(hours, 1),
                "direct_hours_per_fte": round(per_fte, 2),
                "required_fte": round(fte, 2),
                "required_fte_rounded": round(rounded, 2),
                "required_paid_hours": round(fte * args.hours_per_fte, 1),
            }
            if has_method:
                out["method"] = row["method"].strip()
            rows.append(out)
    columns = ["territory", "week_start"] + (["method"] if has_method else []) + [
        "demand_hours", "direct_hours_per_fte", "required_fte", "required_fte_rounded",
        "required_paid_hours"]
    common.write_table(rows, columns, args)


if __name__ == "__main__":
    common.run(main)
