"""
Data pipeline for the MISM 6410 Course Ambassador dashboard.

Builds the three CSVs the Tableau workbook reads:

    data/bay_area_analyst_wages_2025.csv      panels 1, 2 and "Make it personal"
    data/us_analyst_employment_2021_2025.csv  panel 4 (before / after)
    data/onet_skill_demand.csv                panel 3 (employer skill demand)

Two ways to run it:

    python scripts/data_pipeline.py --offline
        Rebuild the CSVs from the raw snapshot in data/raw/ (no internet needed).

    python scripts/data_pipeline.py
        Pull fresh numbers from the BLS Public Data API, the BLS OEWS national
        flat files and the O*NET database, save them to data/raw/, then rebuild.
        Optional: set BLS_API_KEY to raise the API limit from 25 to 50 series per call.

Add --check to compare the rebuilt CSVs with the ones already in data/.
"""

from __future__ import annotations

import argparse
import io
import os
import sys
import zipfile
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
RAW = DATA / "raw"

# --------------------------------------------------------------------------- configuration
# SOC code -> (display name, role type)
OCCUPATIONS = {
    "13-2011": ("Accountants and Auditors", "Business analyst role"),
    "13-1111": ("Management Analysts", "Business analyst role"),
    "13-1161": ("Market Research Analysts", "Business analyst role"),
    "13-2051": ("Financial and Investment Analysts", "Business analyst role"),
    "13-1082": ("Project Management Specialists", "Business analyst role"),
    "15-2031": ("Operations Research Analysts", "Data and decision role"),
    "15-1211": ("Computer Systems Analysts", "Data and decision role"),
    "15-2051": ("Data Scientists", "Data and decision role"),
}
DATA_SCIENTIST = "15-2051"

# BLS area code -> name used on the dashboard
AREAS = {
    "0041860": "San Francisco-Oakland-Fremont",   # MSA 41860
    "0041940": "San Jose-Sunnyvale-Santa Clara",  # MSA 41940
    "0000000": "United States",
}

# OEWS data types used in the BLS series ID
DATATYPES = {"01": "employment", "12": "annual_p25", "13": "annual_median", "14": "annual_p75"}

# Years shown in panel 4 (the May 2024 HTML page is no longer online, so 2024 is skipped)
TREND_YEARS = [2021, 2022, 2023, 2025]
CURRENT_YEAR = 2025

# BLS Employment Projections 2025-35, Table 1.2 (percent change, national). No API: copied by hand from
# https://www.bls.gov/emp/tables/occupational-projections-and-characteristics.htm
PROJECTED_GROWTH_2025_35 = {
    "13-2011": 5.0, "13-1111": 10.1, "13-1161": 7.0, "13-2051": 7.2,
    "13-1082": 6.7, "15-2031": 11.9, "15-1211": 7.9, "15-2051": 34.6,
}

# Share of 2025 U.S. job postings that mention Tableau (Lightcast data via O*NET OnLine, whole percents).
# No API: copied by hand from https://onetonline.org/search/hot_tech/example?e=Tableau
TABLEAU_SHARE = {"13-1161.00": 4, "13-1111.00": 9, "13-2011.00": 1, "13-1082.00": 1}

# O*NET work activity "Interpreting the Meaning of Information for Others"
ONET_ELEMENT = "4.A.4.a.1"
ONET_DB_URL = "https://www.onetcenter.org/dl_files/database/db_30_2_text/Work%20Activities.txt"

BLS_API = "https://api.bls.gov/publicAPI/v2/timeseries/data/"
# BLS asks automated clients to identify themselves
HEADERS = {"User-Agent": "MISM6410 student project (biancachen7@users.noreply.github.com)"}

SOURCES = {
    "wages": "BLS OEWS May 2025 (annual wages, released Jul 2026); BLS Employment Projections 2025-35 (national, Table 1.2)",
    "trend": "BLS OEWS national estimates, May of each year (May 2024 page no longer online)",
    "onet": ("O*NET OnLine: importance of 'Interpreting the Meaning of Information for Others' (0-100); "
             "Tableau share of 2025 U.S. job postings (Lightcast via O*NET Hot Technology)"),
}


# --------------------------------------------------------------------------- fetch (online)
def series_id(area: str, soc: str, datatype: str) -> str:
    """OEWS series ID: OEU + M (metro) or N (national) + area + industry 000000 + occupation + datatype."""
    prefix = "OEUN" if area == "0000000" else "OEUM"
    return f"{prefix}{area}000000{soc.replace('-', '')}{datatype}"


def fetch_bls_series(ids: list[str], api_key: str | None) -> dict[str, float]:
    """Latest value for each BLS series ID (OEWS only publishes the current year through the API)."""
    batch = 50 if api_key else 25
    values: dict[str, float] = {}
    for i in range(0, len(ids), batch):
        payload = {"seriesid": ids[i:i + batch]}
        if api_key:
            payload["registrationkey"] = api_key
        resp = requests.post(BLS_API, json=payload, headers=HEADERS, timeout=60)
        resp.raise_for_status()
        body = resp.json()
        if body.get("status") != "REQUEST_SUCCEEDED":
            raise RuntimeError(f"BLS API error: {body.get('message')}")
        for s in body["Results"]["series"]:
            if s["data"]:
                v = s["data"][0]["value"]
                values[s["seriesID"]] = float(v) if v not in ("-", "*", "#") else float("nan")
    return values


def fetch_current_wages(api_key: str | None) -> pd.DataFrame:
    """Employment and annual wage percentiles for every area x occupation, May 2025."""
    combos = [(a, soc, dt) for a in AREAS for soc in OCCUPATIONS for dt in DATATYPES]
    values = fetch_bls_series([series_id(*c) for c in combos], api_key)
    rows = {}
    for area, soc, dt in combos:
        rows.setdefault((AREAS[area], soc), {})[DATATYPES[dt]] = values.get(series_id(area, soc, dt))
    df = pd.DataFrame([{"area": a, "soc": s, **v} for (a, s), v in rows.items()])
    return df[["area", "soc", "employment", "annual_p25", "annual_median", "annual_p75"]]


def fetch_national_employment(current: pd.DataFrame) -> pd.DataFrame:
    """National employment by year: past years from the OEWS flat files, the current year from the API pull."""
    frames = []
    for year in TREND_YEARS:
        if year == CURRENT_YEAR:
            us = current[current["area"] == "United States"][["soc", "employment"]].copy()
        else:
            url = f"https://www.bls.gov/oes/special-requests/oesm{str(year)[2:]}nat.zip"
            resp = requests.get(url, headers=HEADERS, timeout=120)
            resp.raise_for_status()
            with zipfile.ZipFile(io.BytesIO(resp.content)) as z:
                xlsx = next(n for n in z.namelist() if n.lower().endswith(".xlsx"))
                sheet = pd.read_excel(z.open(xlsx))
            sheet.columns = [c.upper() for c in sheet.columns]
            us = sheet[sheet["OCC_CODE"].isin(OCCUPATIONS)][["OCC_CODE", "TOT_EMP"]]
            us = us.rename(columns={"OCC_CODE": "soc", "TOT_EMP": "employment"})
        us["year"] = year
        frames.append(us)
    df = pd.concat(frames, ignore_index=True)
    df["employment"] = pd.to_numeric(df["employment"], errors="coerce")
    return df[["year", "soc", "employment"]]


def fetch_onet_importance() -> pd.DataFrame:
    """O*NET importance (1-5 scale) converted to the 0-100 scale O*NET OnLine displays."""
    resp = requests.get(ONET_DB_URL, headers=HEADERS, timeout=120)
    resp.raise_for_status()
    wa = pd.read_csv(io.StringIO(resp.text), sep="\t")
    im = wa[(wa["Element ID"] == ONET_ELEMENT) & (wa["Scale ID"] == "IM")]
    im = im[im["O*NET-SOC Code"].isin(TABLEAU_SHARE)]
    out = pd.DataFrame({
        "onet_soc": im["O*NET-SOC Code"],
        "importance_0_100": ((im["Data Value"] - 1) / 4 * 100).round().astype(int),
    })
    return out.reset_index(drop=True)


# --------------------------------------------------------------------------- build (offline)
def build_wages(raw: pd.DataFrame) -> pd.DataFrame:
    df = raw.copy()
    df["Occupation"] = df["soc"].map(lambda s: OCCUPATIONS[s][0])
    df["Role Type"] = df["soc"].map(lambda s: OCCUPATIONS[s][1])
    df["Pay Spread P25 to P75"] = df["annual_p75"] - df["annual_p25"]
    ds_median = df[df["soc"] == DATA_SCIENTIST].set_index("area")["annual_median"]
    df["Median Jump to Data Scientist"] = df["area"].map(ds_median) - df["annual_median"]
    df["Growth 2025-35 Pct"] = df["soc"].map(PROJECTED_GROWTH_2025_35)
    df["Source"] = SOURCES["wages"]
    df = df.rename(columns={"area": "Metro", "soc": "SOC Code", "employment": "Employment",
                            "annual_p25": "Wage P25", "annual_median": "Wage Median", "annual_p75": "Wage P75"})
    cols = ["Metro", "SOC Code", "Occupation", "Role Type", "Employment", "Wage P25", "Wage Median", "Wage P75",
            "Pay Spread P25 to P75", "Median Jump to Data Scientist", "Growth 2025-35 Pct", "Source"]
    area_order = {name: i for i, name in enumerate(AREAS.values())}
    soc_order = {soc: i for i, soc in enumerate(OCCUPATIONS)}
    df = df.sort_values(by=["Metro", "SOC Code"], key=lambda c: c.map(area_order if c.name == "Metro" else soc_order))
    int_cols = cols[4:10]
    df[int_cols] = df[int_cols].astype("Int64")
    return df[cols].reset_index(drop=True)


def build_trend(raw: pd.DataFrame) -> pd.DataFrame:
    """Business analyst roles only; index each role to 2021 = 100 and label the two highlighted roles."""
    df = raw[raw["soc"].str.startswith("13-")].copy()
    base = df[df["year"] == TREND_YEARS[0]].set_index("soc")["employment"]
    df["Employment Index 2021=100"] = (df["employment"] / df["soc"].map(base) * 100).round(1)
    last = df[df["year"] == TREND_YEARS[-1]].set_index("soc")["employment"]
    growth = ((last / base - 1) * 100).round().astype(int)
    labels = {"13-1082": "Project management", "13-1161": "Market research"}
    df["End Label"] = [f"{labels[s]} +{growth[s]}%" if y == TREND_YEARS[-1] and s in labels else ""
                       for y, s in zip(df["year"], df["soc"])]
    df["Highlight"] = df["soc"].map(lambda s: OCCUPATIONS[s][0] if s in labels else "Other business roles")
    df["Occupation"] = df["soc"].map(lambda s: OCCUPATIONS[s][0])
    df["Source"] = SOURCES["trend"]
    df = df.rename(columns={"year": "Year", "soc": "SOC Code", "employment": "Employment"})
    df["Employment"] = df["Employment"].astype("Int64")
    df = df.sort_values(["Year", "SOC Code"])
    return df[["Year", "SOC Code", "Occupation", "Employment", "Employment Index 2021=100",
               "End Label", "Highlight", "Source"]].reset_index(drop=True)


def build_onet(raw: pd.DataFrame) -> pd.DataFrame:
    df = raw.copy()
    df["SOC Code"] = df["onet_soc"].str[:7]
    df["Occupation"] = df["SOC Code"].map(lambda s: OCCUPATIONS[s][0])
    df["Role Type"] = df["SOC Code"].map(lambda s: OCCUPATIONS[s][1])
    df["Tableau Share of Postings"] = df["onet_soc"].map(TABLEAU_SHARE)
    df["Source"] = SOURCES["onet"]
    order = {s: i for i, s in enumerate(TABLEAU_SHARE)}
    df = df.sort_values("onet_soc", key=lambda c: c.map(order))
    df = df.rename(columns={"onet_soc": "O*NET-SOC Code", "importance_0_100": "Storytelling Importance"})
    return df[["Occupation", "O*NET-SOC Code", "Role Type", "Storytelling Importance",
               "Tableau Share of Postings", "Source"]].reset_index(drop=True)


# --------------------------------------------------------------------------- main
def compare(new: pd.DataFrame, path: Path) -> bool:
    if not path.exists():
        print(f"  {path.name}: no committed file to compare")
        return True
    old = pd.read_csv(path, dtype=str, keep_default_na=False)
    fresh = pd.read_csv(io.StringIO(new.to_csv(index=False)), dtype=str, keep_default_na=False)
    same = old.equals(fresh)
    print(f"  {path.name}: {'matches' if same else 'DIFFERS from'} the committed file")
    return same


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--offline", action="store_true", help="rebuild from data/raw/ without downloading")
    ap.add_argument("--check", action="store_true", help="compare the rebuilt CSVs with data/ instead of overwriting")
    args = ap.parse_args()

    if args.offline:
        wages_raw = pd.read_csv(RAW / "bls_oews_may2025_wages.csv", dtype={"soc": str})
        trend_raw = pd.read_csv(RAW / "bls_oews_national_employment.csv", dtype={"soc": str})
        onet_raw = pd.read_csv(RAW / "onet_importance.csv", dtype={"onet_soc": str})
    else:
        print("Downloading from BLS and O*NET ...")
        wages_raw = fetch_current_wages(os.environ.get("BLS_API_KEY"))
        trend_raw = fetch_national_employment(wages_raw)
        onet_raw = fetch_onet_importance()
        RAW.mkdir(parents=True, exist_ok=True)
        wages_raw.to_csv(RAW / "bls_oews_may2025_wages.csv", index=False)
        trend_raw.to_csv(RAW / "bls_oews_national_employment.csv", index=False)
        onet_raw.to_csv(RAW / "onet_importance.csv", index=False)

    outputs = {
        "bay_area_analyst_wages_2025.csv": build_wages(wages_raw),
        "us_analyst_employment_2021_2025.csv": build_trend(trend_raw),
        "onet_skill_demand.csv": build_onet(onet_raw),
    }

    if args.check:
        ok = all(compare(df, DATA / name) for name, df in outputs.items())
        return 0 if ok else 1
    for name, df in outputs.items():
        df.to_csv(DATA / name, index=False)
        print(f"  wrote data/{name} ({len(df)} rows)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
