"""Rebuild the dashboard's data/raw and data/smoothed CSVs.

The dashboard reads two families of wide CSVs, one row per species-year:

    AVIBASEID, yr_db, Week-1 ... Week-52

`data/raw/<db><yy>rel_raw.csv`        relative frequency (rows sum to 1)
`data/smoothed/<db><yy>rel_fsmoothed.csv`
                                      the same after Fourier smoothing

eBird: weekly reporting rates from the eBird Observation Dataset on GBIF
(CC BY 4.0, https://doi.org/10.15468/aomfnb), i.e. the number of checklists of
the week that report the species divided by the number of all checklists of the
week, then divided by its sum over the year. The weekly numbers of checklists
come from `checklists_gbif.py` of the Wasserstein PCA paper (folders names/ and
lists/). They replace the earlier eBird API pulls, which did not follow one
method in all years and did not correct for the number of checklists.

iNaturalist: weekly counts divided by the species' annual total, and the smoothed
curves of the acquisition pipeline, copied as-is.

Usage:
    python prepare_data.py [--source /path/to/NorCal_bird_data_acquisition]
                           [--checklists /path/to/eBird_checklists_gbif/NorCal]
"""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parent
DEFAULT_SOURCE = Path("/Users/codycarroll/Desktop/data/NorCal_bird_data_acquisition")
DEFAULT_CHECKLISTS = Path("/Users/codycarroll/Desktop/data/eBird_checklists_gbif/NorCal")

YEARS = list(range(2017, 2025))
WEEKS = [f"Week-{i}" for i in range(1, 53)]

# iNat 2019 and 2022 counts are not in the acquisition repo's counts folders;
# they were committed to this repo earlier under a different naming scheme.
LOCAL_COUNTS = {
    ("inat", 2019): "data/in19_raw_counts_all.parquet",
    ("inat", 2022): "data/in22_raw_counts_all.parquet",
}

SOURCES = {
    # db key -> (smoothed csv template, counts parquet template)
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


def ebird_rates(checklists, yr, species):
    """Weekly reporting rates of one year, rows scaled to sum to 1."""
    n = pd.DataFrame(0.0, index=species.index, columns=WEEKS)
    for w, week in enumerate(WEEKS, 1):
        names, lists = (json.loads((checklists / k / f"{yr}-{w:02d}.json").read_text()) for k in ("names", "lists"))
        assert names["records"] == lists["records"] == lists["recovered"], (yr, w)
        count = {}
        for name, k in names["species"].items():
            count[name.capitalize()] = count.get(name.capitalize(), 0) + k
        n[week] = species.map(count).fillna(0) / sum(lists["lists_by_length"])
    total = n.sum(axis=1)
    if (total == 0).any():
        print(f"    no checklists for {total.index[total == 0].tolist()}")
    rel = n[total > 0].div(total[total > 0], axis=0)
    rel.insert(0, "yr_db", f"ebird{yr % 100:02d}")
    return rel


def fourier_smooth(rel, yr_db):
    """Python copy of the acquisition pipeline's R smoother (`four_smooth`).

    A 9-term Fourier basis on weeks 1..52, floored at 0.001 and rescaled to
    integrate to 1 by the trapezoid rule. The period is 51 weeks, not 52,
    because the R code uses rangeval = range(1:52); it is kept so that all years
    are smoothed alike. Reproduces the pipeline's own files to within 1e-6.
    """
    t = np.arange(1, 53)
    cols = [np.ones(52)]
    for h in range(1, 5):
        cols += [np.sin(2 * np.pi * h * (t - 1) / 51), np.cos(2 * np.pi * h * (t - 1) / 51)]
    basis = np.stack(cols, axis=1)
    y = rel[WEEKS].to_numpy(float).T
    fit = np.maximum(basis @ np.linalg.lstsq(basis, y, rcond=None)[0], 0.001)
    area = ((fit[1:] + fit[:-1]) / 2).sum(axis=0)
    out = pd.DataFrame((fit / area).T, index=rel.index, columns=WEEKS)
    out.insert(0, "yr_db", yr_db)
    return out


def main(source, checklists):
    raw_dir, smooth_dir = REPO / "data" / "raw", REPO / "data" / "smoothed"
    raw_dir.mkdir(parents=True, exist_ok=True)
    smooth_dir.mkdir(parents=True, exist_ok=True)

    written = []
    species = pd.read_csv(REPO / "data" / "ebird_species.csv").set_index("AVIBASEID").sciName.sort_index()
    for yr in YEARS:
        yr_db = f"ebird{yr % 100:02d}"
        rel = ebird_rates(checklists, yr, species)
        rel.to_csv(raw_dir / f"{yr_db}rel_raw.csv")
        fourier_smooth(rel, yr_db).to_csv(smooth_dir / f"{yr_db}rel_fsmoothed.csv")
        print(f"{yr_db}: {len(rel)} species")
        written.append(yr_db)

    for db, (smooth_tmpl, counts_tmpl) in SOURCES.items():
        for yr in YEARS:
            yy = f"{yr % 100:02d}"
            yr_db = f"{db}{yy}"
            print(f"{yr_db}:")

            smoothed = read_smoothed(source / smooth_tmpl.format(yy=yy), yr_db)
            out = smooth_dir / f"{yr_db}rel_fsmoothed.csv"
            smoothed.to_csv(out)
            print(f"    {out.relative_to(REPO)}  ({len(smoothed)} species)")

            if (db, yr) in LOCAL_COUNTS:
                counts_path = REPO / LOCAL_COUNTS[(db, yr)]
            else:
                counts_path = source / counts_tmpl.format(yr=yr)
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
    parser.add_argument("--checklists", type=Path, default=DEFAULT_CHECKLISTS,
                        help="folder with names/ and lists/ of the weekly eBird checklists")
    args = parser.parse_args()
    main(args.source, args.checklists)
