# hcbs-demand-capacity-planning

Decision-support tools that link demand variability to workforce capacity in
home and community-based services (HCBS). The scripts take a history of
service visits, describe how demand varies by territory and season, forecast
weekly demand hours, and translate those hours into caregiver staffing
requirements, capacity gaps, buffer capacity and scenario comparisons.

The project is a set of ten small command-line scripts. Each one reads CSV
files and writes a CSV, JSON or Markdown table. It uses only the Python
standard library (Python 3.9 or later); there is nothing to install.

Author: Jahanara Akther

## The tools

| # | Script | What it does |
| --- | --- | --- |
| 1 | `tools/demand_profile.py` | Weekly or monthly visit and hour volumes by territory |
| 2 | `tools/demand_variability.py` | Coefficient of variation, peak-to-average and related ratios of weekly hours by territory |
| 3 | `tools/seasonality_indices.py` | Seasonality indices by calendar month or ISO week-of-year |
| 4 | `tools/demand_forecast.py` | Moving average and simple exponential smoothing forecast of weekly demand hours |
| 5 | `tools/forecast_accuracy.py` | Holdout accuracy (MAE, MAPE, bias) on the last N weeks, fixed-origin or rolling |
| 6 | `tools/staffing_requirements.py` | Converts forecast hours into required caregiver FTEs given productivity and shrinkage |
| 7 | `tools/capacity_gap.py` | Required vs. available caregiver hours by territory and week, with an optional territory summary |
| 8 | `tools/scenario_comparison.py` | Low / expected / peak demand scenarios with cost, service attainment and shortage |
| 9 | `tools/safety_capacity.py` | Buffer capacity for a target service level from the standard deviation of weekly demand |
| 10 | `tools/unmet_demand_tracker.py` | Waiting time and unmet authorized hours in low, medium and peak demand weeks |

`tools/common.py` holds the shared CSV, statistics, forecasting and output
helpers.

## Quick start

Run these from the repository root. The sample data is already included;
the first command only regenerates it.

```
python generate_sample_data.py

python tools/demand_profile.py sample_data/visit_history.csv --period month
python tools/demand_variability.py sample_data/visit_history.csv --format md
python tools/seasonality_indices.py sample_data/visit_history.csv --period month
python tools/demand_forecast.py sample_data/visit_history.csv --method ses --horizon 8 --output forecast.csv
python tools/forecast_accuracy.py sample_data/visit_history.csv --holdout 12 --mode rolling
python tools/staffing_requirements.py forecast.csv --format md
python tools/capacity_gap.py sample_data/service_tracking.csv sample_data/caregiver_capacity.csv --hours-column authorized_hours --summary
python tools/scenario_comparison.py sample_data/visit_history.csv --capacity-file sample_data/caregiver_capacity.csv --format md
python tools/safety_capacity.py sample_data/visit_history.csv --service-level 0.95
python tools/unmet_demand_tracker.py sample_data/service_tracking.csv --format md
```

Options shared by all tools:

- `--output PATH` writes to a file instead of stdout.
- `--format csv|json|md` selects the output format (default `csv`).
- `--territory NAME` limits the run to one territory; repeat it for several.
- `--help` lists every option and its default.

A tool exits with status 2 and prints a one-line `error:` message if a file
is missing, a required column is absent, a value cannot be parsed or a
parameter is out of range.

Run the tests with:

```
python -m unittest discover -s tests
```

## Input file formats

All inputs are CSV files with a header row. Dates are `YYYY-MM-DD`
(`MM/DD/YYYY` is also accepted). Extra columns are ignored.

**Visit history** (tools 1-5, 8, 9; also usable as the demand file in tool 7)

| Column | Meaning |
| --- | --- |
| `week_start`, `visit_date` or `date` | Date of the visit, or the Monday of the week for pre-aggregated data |
| `territory` | Territory or service area name |
| `service_hours` | Hours of service (another column can be chosen with `--hours-column`) |
| `visits` | Optional. Number of visits in the row; if absent each row counts as one visit |

The file may contain one row per visit or one row per territory-week. Rows
are summed into weeks starting on Monday. Weeks with no rows between a
territory's first and last week are treated as zero.

**Demand file for staffing** (tool 6): `week_start`, `territory`,
`forecast_hours` (or `--hours-column`), and optionally `method`. The output
of `demand_forecast.py` is in this format.

**Caregiver capacity** (tools 7, 8)

| Column | Meaning |
| --- | --- |
| `week_start` | Week |
| `territory` | Territory name, matching the demand file |
| `available_hours` | Paid caregiver hours scheduled in the week |

**Service tracking** (tool 10; also the demand file in the tool 7 example)

| Column | Meaning |
| --- | --- |
| `week_start` | Week |
| `territory` | Territory name |
| `authorized_hours` | Hours authorized for the week |
| `delivered_hours` | Hours delivered in the week |
| `avg_wait_days` | Average days from referral or authorization to start of service |
| `clients_waiting` | Optional. Clients waiting at week end |

## Formulas

Weekly hours are written x_1 .. x_n (oldest first).

**Variability (tool 2)**

- mean = sum(x) / n; sd = sqrt(sum((x - mean)^2) / (n - 1))
- coefficient of variation = sd / mean
- peak-to-average = max(x) / mean; trough-to-average = min(x) / mean
- p90-to-average = 90th percentile / mean (linear interpolation)

**Seasonality (tool 3)**

- seasonality index(period) = mean weekly hours in the period / overall mean weekly hours
- a week belongs to the month of its Monday, or to its ISO week number

**Forecast (tools 4, 5)**

- moving average, window k: forecast = mean of the last k weeks
- simple exponential smoothing: L_1 = x_1; L_t = alpha * x_t + (1 - alpha) * L_(t-1); forecast = L_n
- both forecasts are flat across the horizon
- MAE = mean(|actual - forecast|); MAPE = mean(|actual - forecast| / actual) * 100; bias = mean(forecast - actual)

**Staffing (tools 6, 7, 9)**

- direct hours per FTE = hours per FTE * (1 - shrinkage) * productivity
  (defaults: 40 * (1 - 0.12) * 0.80 = 28.16)
- required FTE = demand hours / direct hours per FTE
- required paid hours = demand hours / ((1 - shrinkage) * productivity)
- gap hours = available hours - required paid hours; gap FTE = gap hours / hours per FTE
- coverage % = available hours / required paid hours * 100

Shrinkage is the share of paid hours lost to leave, training and absence.
Productivity is the share of on-duty hours spent in direct service; the
remainder is travel and documentation.

**Scenarios (tool 8)**, with regular capacity C and scenario demand D in direct-care hours

- low = 10th percentile, expected = mean, peak = 95th percentile of weekly hours (percentiles adjustable)
- flex hours used = min(max(D - C, 0), C * max flex share)
- delivered = min(D, C) + flex hours used; shortage = D - delivered
- service attainment % = delivered / D * 100
- weekly cost = C * regular cost per hour + flex hours used * flex cost per hour

**Safety capacity (tool 9)**

- buffer hours = z * sd, where z is the standard normal quantile of the service level
- target capacity = mean + buffer hours

**Unmet demand (tool 10)**

- a week is low / medium / peak by where its authorized hours fall against the
  territory's 33.3rd and 66.7th percentiles (adjustable)
- unmet hours = max(authorized - delivered, 0); unmet % = sum(unmet) / sum(authorized) * 100

## Example output

Output of the following command on the included synthetic sample data:

```
python tools/safety_capacity.py sample_data/visit_history.csv --service-level 0.95 --format md
```

| territory | weeks | mean_weekly_hours | sd_weekly_hours | service_level | z_value | buffer_hours | buffer_pct_of_mean | target_capacity_hours | buffer_fte | target_fte |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Central | 104 | 2372.8 | 146.7 | 0.95 | 1.645 | 241.3 | 10.2 | 2614.0 | 8.57 | 92.83 |
| North | 104 | 1452.5 | 82.2 | 0.95 | 1.645 | 135.1 | 9.3 | 1587.6 | 4.8 | 56.38 |
| South | 104 | 865.4 | 65.9 | 0.95 | 1.645 | 108.5 | 12.5 | 973.9 | 3.85 | 34.58 |
| ALL | 104 | 4690.6 | 240.1 | 0.95 | 1.645 | 394.9 | 8.4 | 5085.6 | 14.02 | 180.6 |

The `ALL` row is computed on the summed weekly series. Its buffer is smaller
than the sum of the three territory buffers because territory fluctuations
partly offset each other.

And the scenario comparison:

```
python tools/scenario_comparison.py sample_data/visit_history.csv --capacity-file sample_data/caregiver_capacity.csv --format md
```

| scenario | basis | demand_hours | regular_capacity_hours | regular_hours_used | flex_hours_used | delivered_hours | shortage_hours | service_attainment_pct | idle_hours | weekly_cost | cost_per_delivered_hour |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| low | p10 of weekly hours | 4366.6 | 4807.0 | 4366.6 | 0.0 | 4366.6 | 0.0 | 100.0 | 440.4 | 144210.81 | 33.03 |
| expected | mean of weekly hours | 4690.6 | 4807.0 | 4690.6 | 0.0 | 4690.6 | 0.0 | 100.0 | 116.4 | 144210.81 | 30.74 |
| peak | p95 of weekly hours | 5146.6 | 4807.0 | 4807.0 | 339.6 | 5146.6 | 0.0 | 100.0 | 0.0 | 159492.49 | 30.99 |

These numbers describe the synthetic data only.

## Limitations

- The forecasts are level forecasts. Moving average and simple exponential
  smoothing do not model trend or seasonality, so they lag when demand is
  rising, falling or seasonal. Use the seasonality indices and the holdout
  accuracy tool to judge whether that is acceptable for a given series.
- Seasonality indices are ratios to the overall mean and are not detrended.
  With less than two full years of history they rest on very few weeks per
  period.
- A visit history records delivered service. When capacity was short,
  delivered hours understate demand; where available, use authorized hours
  (`--hours-column`) as the demand measure.
- The safety-capacity calculation assumes weekly demand is roughly normal
  and uses the raw standard deviation, which includes trend and seasonal
  movement. The service level is the probability of covering a week's
  demand, not the share of hours served.
- Staffing conversion uses one productivity and one shrinkage value for all
  territories and weeks. It does not consider caregiver skills, client-
  caregiver matching, travel distances, shift patterns or visit timing
  within the week.
- Scenario costs use two flat hourly rates supplied by the user; the default
  rates are placeholders, not estimates of actual costs.
- Monthly figures assign each week to the month of its Monday.
- When a forecast file is used as the demand file for `capacity_gap.py`, it
  should contain a single method (`--method ma` or `--method ses`), since
  rows for the same territory and week are summed.
- The tools support planning discussions. They are not a scheduling system
  and their output should be reviewed by someone who knows the service.

## Data and privacy

All data in `sample_data/` is synthetic. It is produced by
`generate_sample_data.py` from made-up parameters and a fixed random seed,
and contains no patient, client or employee information and no data from
any real organization. Territory names are placeholders. If you run the
tools on your own data, keep only aggregated or de-identified files in any
shared repository.

## Related research

Akther, J., et al. "Demand variability and capacity planning in home and
community-based services: A decision-analytic framework for health services
managers," American Journal of Data Science and Analytics, 2023.

## License

MIT License. See `LICENSE`.
