"""Shared helpers for the HCBS demand and capacity planning tools.

This module is imported by the scripts in this folder. It contains:

* CSV reading with column validation and clear error messages
* aggregation of visit rows into a gap-filled weekly series per territory
* small statistics helpers (mean, sample standard deviation, percentile)
* the two forecasting methods used by the forecast and accuracy tools
* the staffing conversion (direct-care hours per FTE)
* table output as CSV, JSON or Markdown

Only the Python standard library is used.
"""

import csv
import datetime as dt
import io
import json
import math
import os
import sys


class InputError(Exception):
    """Raised for problems with user-supplied files or arguments."""


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------

DATE_FORMATS = ("%Y-%m-%d", "%m/%d/%Y", "%Y/%m/%d")
DATE_COLUMN_CANDIDATES = ("week_start", "visit_date", "date")


def parse_date(text, line=None):
    """Parse a date in YYYY-MM-DD, MM/DD/YYYY or YYYY/MM/DD form."""
    value = (text or "").strip()
    for fmt in DATE_FORMATS:
        try:
            return dt.datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    where = " (line %d)" % line if line else ""
    raise InputError("cannot parse date '%s'%s; expected YYYY-MM-DD" % (value, where))


def parse_number(text, column, line=None, allow_negative=False):
    """Parse a finite number from a CSV cell."""
    value = (text or "").strip()
    where = " (line %d)" % line if line else ""
    try:
        number = float(value)
    except ValueError:
        raise InputError("column '%s' has a non-numeric value '%s'%s" % (column, value, where))
    if math.isnan(number) or math.isinf(number):
        raise InputError("column '%s' has a non-finite value%s" % (column, where))
    if number < 0 and not allow_negative:
        raise InputError("column '%s' has a negative value %s%s" % (column, value, where))
    return number


def week_start(day):
    """Return the Monday of the week containing ``day``."""
    return day - dt.timedelta(days=day.weekday())


def read_rows(path, required):
    """Read a CSV file and return (rows, header).

    Each row is a dict with an extra ``_line`` key holding its line number.
    Raises InputError if the file is missing, empty or lacks a required column.
    """
    if not os.path.isfile(path):
        raise InputError("input file not found: %s" % path)
    try:
        with open(path, "r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle, restval="")
            header = [name.strip() for name in (reader.fieldnames or [])]
            reader.fieldnames = header
            rows = []
            for row in reader:
                if not any((value or "").strip() for value in row.values() if isinstance(value, str)):
                    continue
                row["_line"] = reader.line_num
                rows.append(row)
    except (OSError, UnicodeDecodeError, csv.Error) as exc:
        raise InputError("cannot read %s: %s" % (path, exc))
    if not header:
        raise InputError("%s is empty or has no header row" % path)
    missing = [name for name in required if name not in header]
    if missing:
        raise InputError(
            "%s is missing required column(s): %s (found: %s)"
            % (path, ", ".join(missing), ", ".join(header))
        )
    if not rows:
        raise InputError("%s has a header but no data rows" % path)
    return rows, header


def detect_date_column(header, date_col, path):
    """Return the date column to use, auto-detecting common names."""
    if date_col:
        if date_col not in header:
            raise InputError("%s has no date column '%s'" % (path, date_col))
        return date_col
    for name in DATE_COLUMN_CANDIDATES:
        if name in header:
            return name
    raise InputError(
        "%s needs a date column named one of: %s (or pass --date-column)"
        % (path, ", ".join(DATE_COLUMN_CANDIDATES))
    )


def select_territories(data, wanted):
    """Filter a {territory: ...} dict to the requested territories."""
    if not wanted:
        return data
    unknown = [name for name in wanted if name not in data]
    if unknown:
        raise InputError(
            "unknown territory: %s (available: %s)"
            % (", ".join(unknown), ", ".join(sorted(data)))
        )
    return {name: data[name] for name in data if name in wanted}


def load_weekly_series(path, hours_col="service_hours", date_col=None,
                       visits_col="visits", territories=None):
    """Load a visit history file as weekly totals per territory.

    The file may hold one row per visit or one row per territory-week. Rows
    are summed into weeks starting on Monday. If there is no visits column,
    each row counts as one visit. Weeks with no rows between a territory's
    first and last week are filled with zero.

    Returns {territory: [(week_start_date, visits, hours), ...]} with each
    list sorted by week.
    """
    rows, header = read_rows(path, ["territory", hours_col])
    date_col = detect_date_column(header, date_col, path)
    has_visits = visits_col in header
    data = {}
    for row in rows:
        line = row["_line"]
        territory = (row.get("territory") or "").strip()
        if not territory:
            raise InputError("empty territory value (line %d)" % line)
        week = week_start(parse_date(row.get(date_col), line))
        hours = parse_number(row.get(hours_col), hours_col, line)
        visits = parse_number(row.get(visits_col), visits_col, line) if has_visits else 1.0
        cell = data.setdefault(territory, {}).setdefault(week, [0.0, 0.0])
        cell[0] += visits
        cell[1] += hours
    data = select_territories(data, territories)
    series = {}
    for territory in sorted(data):
        weeks = data[territory]
        current, last = min(weeks), max(weeks)
        points = []
        while current <= last:
            visits, hours = weeks.get(current, (0.0, 0.0))
            points.append((current, visits, hours))
            current += dt.timedelta(days=7)
        series[territory] = points
    return series


def total_series(series):
    """Sum weekly hours across territories: returns sorted [(week, hours)]."""
    totals = {}
    for points in series.values():
        for week, _visits, hours in points:
            totals[week] = totals.get(week, 0.0) + hours
    return sorted(totals.items())


# ---------------------------------------------------------------------------
# Statistics
# ---------------------------------------------------------------------------

def mean(values):
    values = list(values)
    if not values:
        raise InputError("cannot average an empty list of values")
    return sum(values) / len(values)


def sample_sd(values):
    """Sample standard deviation (n - 1 denominator); 0 for fewer than 2 values."""
    values = list(values)
    if len(values) < 2:
        return 0.0
    centre = sum(values) / len(values)
    return math.sqrt(sum((v - centre) ** 2 for v in values) / (len(values) - 1))


def percentile(values, pct):
    """Percentile with linear interpolation between order statistics."""
    ordered = sorted(values)
    if not ordered:
        raise InputError("cannot take a percentile of an empty list of values")
    if not 0 <= pct <= 100:
        raise InputError("percentile must be between 0 and 100, got %s" % pct)
    position = (len(ordered) - 1) * pct / 100.0
    lower = int(math.floor(position))
    upper = int(math.ceil(position))
    if lower == upper:
        return ordered[lower]
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


# ---------------------------------------------------------------------------
# Forecasting
# ---------------------------------------------------------------------------

def moving_average_forecast(history, window):
    """Forecast = mean of the last ``window`` observations."""
    if window < 1:
        raise InputError("--window must be at least 1")
    if len(history) < window:
        raise InputError(
            "need at least %d weeks of history for a %d-week moving average, got %d"
            % (window, window, len(history))
        )
    return sum(history[-window:]) / window


def exponential_smoothing_forecast(history, alpha):
    """Simple exponential smoothing; forecast = final smoothed level.

    L_1 = y_1;  L_t = alpha * y_t + (1 - alpha) * L_(t-1)
    """
    if not 0 < alpha <= 1:
        raise InputError("--alpha must be greater than 0 and at most 1")
    if not history:
        raise InputError("need at least 1 week of history for exponential smoothing")
    level = history[0]
    for value in history[1:]:
        level = alpha * value + (1 - alpha) * level
    return level


# ---------------------------------------------------------------------------
# Staffing conversion
# ---------------------------------------------------------------------------

def add_staffing_args(parser):
    group = parser.add_argument_group("staffing parameters")
    group.add_argument("--hours-per-fte", type=float, default=40.0,
                       help="paid hours per week for one FTE (default: 40)")
    group.add_argument("--shrinkage", type=float, default=0.12,
                       help="share of paid hours lost to leave, training and absence, "
                            "0 to <1 (default: 0.12)")
    group.add_argument("--productivity", type=float, default=0.80,
                       help="share of on-duty hours spent in direct service; the rest is "
                            "travel and documentation, >0 to 1 (default: 0.80)")


def direct_care_share(args):
    """Direct-care hours delivered per paid hour = (1 - shrinkage) * productivity."""
    if not 0 <= args.shrinkage < 1:
        raise InputError("--shrinkage must be at least 0 and below 1")
    if not 0 < args.productivity <= 1:
        raise InputError("--productivity must be greater than 0 and at most 1")
    return (1 - args.shrinkage) * args.productivity


def productive_hours_per_fte(args):
    """Direct-care hours per FTE per week."""
    if args.hours_per_fte <= 0:
        raise InputError("--hours-per-fte must be greater than 0")
    return args.hours_per_fte * direct_care_share(args)


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------

def add_output_args(parser):
    parser.add_argument("--output", "-o", default=None,
                        help="output file path (default: write to stdout)")
    parser.add_argument("--format", "-f", choices=("csv", "json", "md"), default="csv",
                        help="output format: csv, json or md (Markdown table); default: csv")


def add_territory_arg(parser):
    parser.add_argument("--territory", action="append", default=None, metavar="NAME",
                        help="limit to this territory; repeat for several (default: all)")


def render_table(rows, columns, fmt):
    """Render a list of dict rows as CSV, JSON or a Markdown table."""
    if fmt == "json":
        return json.dumps([{c: row.get(c, "") for c in columns} for row in rows], indent=2) + "\n"
    if fmt == "md":
        lines = ["| " + " | ".join(columns) + " |",
                 "| " + " | ".join("---" for _ in columns) + " |"]
        for row in rows:
            lines.append("| " + " | ".join(str(row.get(c, "")) for c in columns) + " |")
        return "\n".join(lines) + "\n"
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(columns)
    for row in rows:
        writer.writerow([row.get(c, "") for c in columns])
    return buffer.getvalue()


def write_table(rows, columns, args):
    """Write rows to args.output (or stdout) in args.format."""
    text = render_table(rows, columns, args.format)
    if args.output:
        try:
            with open(args.output, "w", encoding="utf-8", newline="") as handle:
                handle.write(text)
        except OSError as exc:
            raise InputError("cannot write %s: %s" % (args.output, exc))
    else:
        sys.stdout.write(text)


def run(main):
    """Run a tool's main(); print input errors to stderr and exit with status 2."""
    try:
        main()
    except InputError as exc:
        sys.stderr.write("error: %s\n" % exc)
        sys.exit(2)
