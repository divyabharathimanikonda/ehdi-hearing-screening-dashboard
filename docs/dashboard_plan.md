# Tableau Public dashboard plan

Three charts built from **`data/processed/hsfs_dashboard_ready.csv`**: real, public, aggregate CDC EHDI Hearing Screening and
Follow-up Survey (HSFS) data for 2020 to 2022, one row per jurisdiction and year (167 rows). **Use only this file in the
workbook.** Do not add the synthetic data: it is made up and must never appear next to real results.

The file is made by `python src/build_dashboard_file.py` from `data/processed/hsfs_state_tidy.csv`. The three rate columns are
percentages from 0 to 100 and follow `docs/definitions.md`:

| Field | Calculated as |
|---|---|
| `pct_screened_by_1m` | `screened_by_1m` / `occurrent_births` x 100 (screened before 1 month, among births) |
| `pct_diagnosed_by_3m` | `diagnosed_by_3m` / `did_not_pass` x 100 |
| `pct_enrolled_ei_by_6m` | `enrolled_ei_by_6m` / `identified_hearing_loss` x 100 |

A rate is **empty** (Tableau shows it as **Null**) when CDC did not provide the numerator or denominator, or the denominator is 0.
That is on purpose: nothing is estimated. Do not turn Null into 0.

## Step 0: connect and set up (once)

1. In Tableau Public, **Connect > Text file** and pick `hsfs_dashboard_ready.csv`.
2. On the data source page, check each field's type icon: `jurisdiction` is text (**Abc**), the others are numbers (**#**).
3. In the Data pane of a worksheet, **right-click `year` > Convert to Dimension.** Tableau treats it as a number to add up
   otherwise, and the filter and the line chart will not work.
4. Right-click `jurisdiction` > **Geographic Role > State/Province.** (Tableau often does this by itself.)

## Chart 1: US map of `pct_screened_by_1m`

**What it shows:** the share of babies screened before 1 month of age, for each state, for one year. CDC's goal is 100%.

| Where | Drag this field |
|---|---|
| Double-click | `jurisdiction`: Tableau builds the map (it puts Longitude and Latitude on Columns and Rows) |
| Marks card: **Color** | `pct_screened_by_1m`, then right-click the pill > **Measure > Average** (explained below) |
| Filters shelf | `year`, tick one year only (start with **2022**), then right-click it > **Show Filter** > **Single Value (dropdown)** |
| Marks card: **Tooltip** | `screened_by_1m`, `occurrent_births` (so a viewer can see the counts behind the percentage) |

- Pick **Filled Maps** in the Marks card drop-down if you want whole states shaded rather than dots.
- Why Average: with exactly one year selected each state has one row, so Average is just that row's value. If you tick more
  than one year it becomes an unweighted average of years, which is wrong. Keep the filter on a single year.
- Edit the colour legend to a one-colour range (for example light to dark blue). Grey means Null (no value), not zero.
- Check the **"unknown"** note at the bottom right of the map. Tableau may not place territories such as Guam, American
  Samoa, Palau or Micronesia. Leave them unplaced and say so in a caption; do not guess locations.

**Values to check against (2022):** lowest is New Hampshire 80.13%; highest state is Connecticut 97.60% (the Northern Mariana Islands
is higher at 99.15% but may not plot); the national rate is 95.55%.
**Caution:** CDC flagged New Hampshire (2021, 2022) as having data migration problems that may make its data inaccurate.

## Chart 2: bar chart of the 10 lowest states for `pct_enrolled_ei_by_6m`

**What it shows:** the 10 states with the smallest share of infants identified with hearing loss who were enrolled in early
intervention by 6 months, for one year. CDC's goal is 100%.

| Where | Drag this field |
|---|---|
| Rows | `jurisdiction` |
| Columns | `pct_enrolled_ei_by_6m` (right-click the pill > **Measure > Average**) |
| Filters shelf | `year` > single value **2022** |
| Filters shelf | `jurisdiction` > on the **General** tab tick **Exclude** and select: American Samoa, Commonwealth of the Northern Mariana Islands, District of Columbia, Guam, Micronesia, Palau, Puerto Rico, Virgin Islands (these are not states) |
| Filters shelf | `jurisdiction` again > **Top** tab > **By field** > **Bottom 10** by `pct_enrolled_ei_by_6m`, **Average** |
| Marks card: **Label** | `pct_enrolled_ei_by_6m` |
| Marks card: **Tooltip** | `enrolled_ei_by_6m`, `identified_hearing_loss`, `enrolled_ei` |

- **Add the first two filters to Context.** Right-click the `year` pill and the **Exclude** `jurisdiction` pill on the Filters
  shelf > **Add to Context** (they turn grey). Tableau works out "bottom 10" before ordinary filters, so without this it
  ranks all years and all jurisdictions first and the chart is wrong.
- Sort the bars: click the sort icon on the axis so the lowest is at the top.
- Give the chart a title such as "10 lowest states, EI enrollment by 6 months, 2022".

**Values to check against (2022).** You should see exactly these 10 states, in this order:

| State | Rate | Enrolled by 6 months / identified |
|---|---|---|
| Kentucky | 0.00% | 0 / 54 |
| Nebraska | 0.00% | 0 / 42 |
| Texas | 0.00% | 0 / 490 |
| South Dakota | 3.70% | 1 / 27 |
| Alaska | 6.25% | 1 / 16 |
| Oklahoma | 6.82% | 6 / 88 |
| Rhode Island | 12.50% | 3 / 24 |
| Virginia | 16.15% | 21 / 130 |
| Mississippi | 17.54% | 10 / 57 |
| Delaware | 18.18% | 2 / 11 |

Three zeros tie at the bottom, so which of them Tableau lists first is arbitrary.

**Two cautions to put on the dashboard (do not leave them out):**

1. **Small numbers.** Rates rest on few infants. Alaska is 1 of 16 and Delaware is 2 of 11. One more or fewer enrolled infant
   moves a state by several points. The tooltip shows the counts for this reason. Do not rank states on this chart as if the gaps were precise.
2. **The zeros need checking before anyone reads them as "no services".** The CDC table prints 0.0% for Kentucky, Nebraska and Texas,
   and this file reproduces that. But the same rows show enrollment at other ages: Nebraska has 42 infants enrolled in total and none
   counted "before 6 months", and Texas has 191 and none. That pattern may be a reporting gap (age at enrollment not reported) rather than a
   true zero. I have not been able to confirm this (**TO VERIFY**). Suggested caption: "Reported by the jurisdiction as 0; may reflect
   missing age-at-enrollment data."

## Chart 3: trend line, 2020 to 2022

**What it shows:** the national rate for each of the three 1-3-6 measures in each year.

**Do not drag the three `pct_` fields into this chart.** Tableau's default is to average them, which gives each jurisdiction the same
weight regardless of size (for example 2022 screened by 1 month would show 94.68% instead of 95.55%). Make a **calculated field** for
each measure instead (**Analysis > Create Calculated Field**), which adds up the counts first and divides once:

| Name the field | Formula |
|---|---|
| `National % screened by 1 month` | `SUM([screened_by_1m]) / SUM(IF NOT ISNULL([screened_by_1m]) THEN [occurrent_births] END)` |
| `National % diagnosed by 3 months` | `SUM([diagnosed_by_3m]) / SUM(IF NOT ISNULL([diagnosed_by_3m]) THEN [did_not_pass] END)` |
| `National % enrolled in EI by 6 months` | `SUM([enrolled_ei_by_6m]) / SUM(IF NOT ISNULL([enrolled_ei_by_6m]) THEN [identified_hearing_loss] END)` |

The `IF NOT ISNULL(...)` part keeps a jurisdiction whose numerator is blank out of the denominator too (South Carolina 2020 has no
1-month count, but its births would otherwise be counted).

| Where | Drag this field |
|---|---|
| Columns | `year` (it should be a blue, discrete pill) |
| Rows | **Measure Values** (at the bottom of the Data pane). In the Measure Values card remove everything except the three national fields |
| Marks card: **Color** | **Measure Names** |
| Marks card: **Label** | **Measure Values** |
| Mark type | **Line** |

- Right-click an axis value > **Format** and set the number format to **Percentage** with 1 decimal.
- Set the axis range from 0% to 100% so the lines are not exaggerated.
- Optional: to see one state instead, drag `jurisdiction` to Filters and pick exactly one state. Then you can use the plain
  `pct_` fields, because there is only one row per year.

**Values to check against:**

| Measure | 2020 | 2021 | 2022 |
|---|---|---|---|
| Screened by 1 month | 95.45% | 95.52% | 95.55% |
| Diagnosed by 3 months | 36.44% | 42.69% | 39.87% |
| Enrolled in EI by 6 months | 44.41% | 42.19% | 40.88% |

The 2022 figures match the CDC national summary in `docs/definitions.md` (95.6%, 39.9%, 40.9%).

**Cautions for the trend:**

- **The set of jurisdictions changes by year** (Alabama only in 2020, Mississippi only in 2022, Micronesia and the Virgin Islands only in
  2020 and 2021, American Samoa missing in 2021), and some rows have no 3 or 6 month data, so a change from one year to the next is
  partly a change in who is counted. Three years is a short trend.
- **2020 has two known inconsistencies inside CDC's own tables** (Maine's 1-month total is 198 above its components; Delaware's EI by 6
  months is 0 against 3 in its Part C column). They are described in the README. They are too small to move the national percentages
  visibly.
- The 3 month measure's denominator is "Total Not Pass", which includes infants sent straight to diagnostic evaluation, as CDC defines it.

## Put on the dashboard

- Source line: "Source: CDC, EHDI Hearing Screening and Follow-up Survey (HSFS), 2020 to 2022 (annual aggregate data reported by
  jurisdictions)." Add: "This is an independent analysis. Use of CDC material does not imply endorsement by CDC, HHS or the U.S.
  Government." (Reuse terms are in `DATA_SOURCES.md`.)
- A note that the data are aggregate counts reported by jurisdictions, with no individual-level data.
- Measure definitions in one line each (the table at the top of this file), and the rule that empty means "not provided", not zero.
- Your own name and a link to the GitHub repository, which holds the code and the checks behind the file.

## Before you publish

- Compare the check values above with what your charts show. If a number differs, the field setup is wrong, not the data.
- Tableau Public workbooks and their data are public. This file holds only public CDC aggregates, so that is fine; do not add anything else to the workbook.
