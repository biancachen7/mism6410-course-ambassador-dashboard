# Turn Data Into Decision: MISM 6410 Course Ambassador Dashboard

An interactive Tableau dashboard that pitches **MISM 6410 Information Visuals & Dashboards for Business** (Northeastern University, Oakland) to working analysts in the San Francisco Bay Area.

![Dashboard preview](dashboard_preview.png)

## The story

**Audience:** Excel-heavy business analysts in Bay Area tech companies (marketing, operations, finance) who wonder whether they need to switch careers to earn more.

**Big idea:** You don't need a new job title to earn more. Pay inside a single analyst title spreads by up to $88K in the Bay Area, and the analysts at the top are the ones whose numbers get acted on. MISM 6410 teaches exactly that skill: turning spreadsheets into dashboards that drive decisions.

| Panel | What it shows | Why it is there |
|---|---|---|
| ① Pay spread inside your job | 25th to 75th percentile salary for five business analyst roles | Viewers find their own role and see how wide pay is within one title |
| ② Climbing your own ladder beats switching ladders | Pay spread inside each role vs. the median raise from becoming a data scientist | The surprise: in 4 of 5 roles, growing in place is worth more than switching |
| ③ Employer skill demand | O\*NET importance of explaining what data means, plus the share of job postings naming Tableau | Every business analyst job needs data storytelling, the core skill of the course |
| ④ From this, to this | The same employment data as a cluttered chart and as a decluttered remake | Shows what the course actually trains: decluttering, color with purpose, action titles |
| Make it personal | Enter your role, salary and region | Calculates the upside hiding inside your current title |
| Call to action | Enroll in MISM 6410 | One clear next step |

## Tableau techniques used

- **Parameters:** role, salary and region selectors drive every chart
- **Parameter action:** click a role on a chart to make it "your role"
- **Highlight action:** hovering a role highlights it across all panels
- **Filters:** a parameter driven region filter plus role type filters
- **LOD calculations:** `FIXED` expressions compute each viewer's personal upside
- **Custom tooltips** with sources on every mark, dual axis charts, and a before/after layout

## Data sources

All data is public. CSVs are in [`data/`](data/) and packaged inside the `.twbx`.

| File | Used in | Source |
|---|---|---|
| `bay_area_analyst_wages_2025.csv` | ①, ②, Make it personal | U.S. Bureau of Labor Statistics, Occupational Employment and Wage Statistics (OEWS), May 2025: [San Francisco-Oakland-Fremont](https://www.bls.gov/oes/current/oes_41860.htm), [San Jose-Sunnyvale-Santa Clara](https://www.bls.gov/oes/current/oes_41940.htm), [U.S.](https://www.bls.gov/oes/current/oes_nat.htm) |
| `onet_skill_demand.csv` | ③ | O\*NET OnLine: [Interpreting the Meaning of Information for Others](https://www.onetonline.org/find/descriptor/result/4.A.4.a.1) (importance, 0 to 100) and [Tableau hot technology](https://onetonline.org/search/hot_tech/example?e=Tableau) (share of 2025 U.S. job postings, Lightcast data) |
| `us_analyst_employment_2021_2025.csv` | ④ | BLS OEWS national employment, May [2021](https://www.bls.gov/oes/2021/may/oes_nat.htm), [2022](https://www.bls.gov/oes/2022/may/oes_nat.htm), [2023](https://www.bls.gov/oes/2023/may/oes_nat.htm) and [2025](https://www.bls.gov/oes/current/oes_nat.htm) (the May 2024 page is no longer online) |

Data retrieved December 2026.

**Notes on interpretation**

- Pay spread describes how widely pay varies within a job; it does not prove that the course causes a raise.
- OEWS estimates are not designed for year over year comparison, so the growth figures in ④ are directional.
- Financial and investment analysts are not shown in ③ because O\*NET has no work activity rating for that occupation yet.

**O\*NET attribution:** This project includes information from the O\*NET Database by the U.S. Department of Labor, Employment and Training Administration (USDOL/ETA). Used under the [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) license. O\*NET® is a trademark of USDOL/ETA. The data has been filtered and reformatted for this dashboard; USDOL/ETA has not approved, endorsed, or tested these modifications. Tableau job posting shares come from Lightcast via O\*NET OnLine and are shown as aggregated figures with attribution.

## Reproduce the data

`scripts/data_pipeline.py` rebuilds every CSV the workbook reads.

```bash
pip install -r requirements.txt

# Rebuild from the raw snapshot in data/raw/ (no internet needed)
python scripts/data_pipeline.py --offline

# Pull fresh numbers from the BLS Public Data API, the BLS OEWS national flat files and the O*NET database
# (optional: export BLS_API_KEY=... to raise the API limit from 25 to 50 series per request)
python scripts/data_pipeline.py

# Compare a rebuild with the committed CSVs instead of overwriting them
python scripts/data_pipeline.py --offline --check
```

What the pipeline does:

1. **Pulls** May 2025 employment and annual wage percentiles (25th, median, 75th) for 8 occupations in 3 areas through the BLS Public Data API, national employment for 2021 to 2023 from the OEWS flat files, and the O\*NET importance score for "Interpreting the Meaning of Information for Others".
2. **Calculates** the pay spread inside each role (75th minus 25th percentile), the median raise from switching to data scientist, each role's employment index (2021 = 100), and converts O\*NET importance from its 1 to 5 scale to the 0 to 100 scale shown on O\*NET OnLine.
3. **Shapes** three tidy CSVs with the exact columns the Tableau data sources expect.

Two inputs have no API and are kept as documented constants in the script: BLS Employment Projections 2025 to 2035 (Table 1.2) and the Tableau share of job postings from O\*NET OnLine.

## How to open

Download `mism6410_course_ambassador_dashboard.twbx` and open it in Tableau Desktop or Tableau Public (version 2026.2 or later).

## About

Group course project for MISM 6410 Information Visuals & Dashboards for Business, MS in Business Analytics, Northeastern University (Fall 2026). Course details shown on the dashboard (credits, campus, term) are our student ambassador framing.
