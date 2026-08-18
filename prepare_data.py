"""Rebuild the dashboard's data/raw and data/smoothed CSVs from the acquisition repo.

The dashboard reads two families of wide CSVs, one row per species-year:

    AVIBASEID, yr_db, Week-1 ... Week-52

`data/raw/<db><yy>rel_raw.csv`        relative frequency = weekly counts / that
                                      species' annual total (rows sum to 1)
`data/smoothed/<db><yy>rel_fsmoothed.csv`
                                      the functional-smoothing output from the
                                      acquisition pipeline, copied as-is

Usage:
    python prepare_data.py [--source /path/to/NorCal_bird_data_acquisition]
"""

import argparse
from pathlib import Path

import pandas as pd

REPO = Path(__file__).resolve().parent
DEFAULT_SOURCE = Path("/Users/codycarroll/Desktop/data/NorCal_bird_data_acquisition")

YEARS = list(range(2017, 2025))
WEEKS = [f"Week-{i}" for i in range(1, 53)]

# 2019 and 2022 counts are not in the acquisition repo's counts folders; they
# were committed to this repo earlier under a different naming scheme.
LOCAL_COUNTS = {
    ("ebird", 2019): "data/eb19_raw_counts_all.parquet",
    ("ebird", 2022): "data/eb22_raw_counts_all.parquet",
    ("inat", 2019): "data/in19_raw_counts_all.parquet",
    ("inat", 2022): "data/in22_raw_counts_all.parquet",
}

SOURCES = {
    # db key -> (smoothed csv template, counts parquet template)
    "ebird": (
        "eBird_NorCal_data/eBird_data_fsmoothed/ebird{yy}rel_fsmoothed.csv",
        "eBird_NorCal_data/eBird_data_counts/eBird{yr}_counts.parquet",
    ),
    "inat": (
        "iNat_NorCal_data/iNat_data_fsmoothed/inat{yy}rel_fsmoothed.csv",
        "iNat_NorCal_data/iNat_data_counts/iNat{yr}_counts.parquet",
    ),
}


def read_smoothed(path, yr_db):
    """Normalize the acquisition pipeline's smoothed CSV to the dash's layout."""
    df = pd.read_csv(path)
    if "AVIBASEID" not in df.columns:
        raise ValueError(f"{path} has no AVIBASEID column")
    df = df.set_index("AVIBASEID")
    df["yr_db"] = yr_db  # the file carries it, but re-stamp so it always matches
    return df[["yr_db"] + WEEKS]


def read_counts(path):
    """Weekly count matrix indexed by AVIBASEID, restricted to Week-1..52."""
    df = pd.read_parquet(path)
    if df.index.name != "AVIBASEID":
        df = df.set_index("AVIBASEID")
    return df[WEEKS]


def to_relative(counts, yr_db, keep_ids):
    """Row-normalize counts into relative frequency for the species we plot.

    Each species' 52 weekly counts are divided by its own annual total, so a
    bird that is uniformly present all year sits at 1/52 -- the dashed grey
    baseline drawn on every plot.
    """
    counts = counts.loc[counts.index.intersection(keep_ids)]
    totals = counts.sum(axis=1)
    if (totals == 0).any():
        dropped = totals.index[totals == 0].tolist()
        print(f"    dropping {len(dropped)} species with zero annual count: {dropped}")
        counts, totals = counts.loc[totals > 0], totals[totals > 0]
    rel = counts.div(totals, axis=0)
    rel.insert(0, "yr_db", yr_db)
    return rel


def main(source):
    raw_dir, smooth_dir = REPO / "data" / "raw", REPO / "data" / "smoothed"
    raw_dir.mkdir(parents=True, exist_ok=True)
    smooth_dir.mkdir(parents=True, exist_ok=True)

    written = []
    for db, (smooth_tmpl, counts_tmpl) in SOURCES.items():
        for yr in YEARS:
            yy = f"{yr % 100:02d}"
            yr_db = f"{db}{yy}"
            print(f"{yr_db}:")

            smoothed = read_smoothed(source / smooth_tmpl.format(yy=yy), yr_db)
            out = smooth_dir / f"{yr_db}rel_fsmoothed.csv"
            smoothed.to_csv(out)
            print(f"    {out.relative_to(REPO)}  ({len(smoothed)} species)")

            counts_path = LOCAL_COUNTS.get((db, yr))
            counts_path = REPO / counts_path if counts_path else source / counts_tmpl.format(yr=yr)
            if not counts_path.exists():
                print(f"    !! no counts file at {counts_path} -- raw data skipped")
                continue

            # The counts files carry more species than the smoother kept; the
            # two views of a year must cover the same birds or the Raw/Smooth
            # toggle would silently change which curves appear.
            rel = to_relative(read_counts(counts_path), yr_db, smoothed.index)
            missing = set(smoothed.index) - set(rel.index)
            if missing:
                print(f"    !! {len(missing)} smoothed species have no counts: {sorted(missing)}")
            out = raw_dir / f"{yr_db}rel_raw.csv"
            rel.to_csv(out)
            print(f"    {out.relative_to(REPO)}  ({len(rel)} species)")
            written.append(yr_db)

    print(f"\nDone -- {len(written)} database-years written.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE,
                        help="path to the NorCal_bird_data_acquisition checkout")
    args = parser.parse_args()
    main(args.source)
