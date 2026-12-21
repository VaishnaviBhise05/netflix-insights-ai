"""Load the Netflix titles CSV into PostgreSQL (cleaned).

Usage:
    python load_data.py path/to/netflix_titles.csv

Reads DATABASE_URL from the environment or a .env file.
"""
import argparse
import os
import re
import sys

import numpy as np
import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import Date, create_engine, text

TABLE = "netflix_titles"


def normalize_db_url(url: str) -> str:
    return re.sub(r"^postgres(ql)?://", "postgresql+psycopg2://", url.strip())


def clean(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = [c.strip().lower() for c in df.columns]
    df = df.rename(columns={"cast": "cast_members"})  # "cast" is a SQL keyword
    df = df.drop_duplicates(subset="show_id")

    for col in df.select_dtypes(include="object").columns:
        s = df[col].str.strip()
        df[col] = s.mask(s == "")

    # A few rows have the movie length stored in the rating column. Move it.
    misplaced = df["rating"].str.match(r"^\d+\s*min$", na=False)
    move = misplaced & df["duration"].isna()
    df.loc[move, "duration"] = df.loc[move, "rating"]
    df.loc[misplaced, "rating"] = np.nan

    parts = df["duration"].str.extract(r"(?P<v>\d+)\s*(?P<u>[A-Za-z]+)")
    df["duration_value"] = pd.to_numeric(parts["v"]).astype("Int64")
    unit = parts["u"].str.lower().str.rstrip("s")
    df["duration_unit"] = unit.where(unit.isin(["min", "season"]))

    added = pd.to_datetime(df["date_added"], format="%B %d, %Y", errors="coerce")
    df["date_added"] = added.dt.date.where(added.notna(), None)
    df["added_year"] = added.dt.year.astype("Int64")
    df["release_year"] = pd.to_numeric(df["release_year"], errors="coerce").astype("Int64")

    cols = [
        "show_id", "type", "title", "director", "cast_members", "country",
        "date_added", "added_year", "release_year", "rating", "duration",
        "duration_value", "duration_unit", "listed_in", "description",
    ]
    return df[cols].reset_index(drop=True)


def main() -> None:
    load_dotenv()
    parser = argparse.ArgumentParser()
    parser.add_argument("csv", nargs="?", default="netflix_titles.csv")
    args = parser.parse_args()

    url = os.getenv("DATABASE_URL")
    if not url:
        sys.exit("DATABASE_URL is not set. Put it in .env or export it.")
    if not os.path.exists(args.csv):
        sys.exit(f"CSV not found: {args.csv}")

    raw = pd.read_csv(args.csv, encoding="utf-8-sig", encoding_errors="replace", engine="python")
    df = clean(raw)
    print(f"Read {len(raw)} rows, keeping {len(df)} after removing duplicates.")

    engine = create_engine(normalize_db_url(url))
    df.to_sql(TABLE, engine, if_exists="replace", index=False,
              dtype={"date_added": Date()}, chunksize=1000)

    with engine.begin() as conn:
        if engine.dialect.name == "postgresql":
            conn.execute(text(f"ALTER TABLE {TABLE} ADD PRIMARY KEY (show_id)"))
            conn.execute(text(f"CREATE INDEX ON {TABLE} (type)"))
            conn.execute(text(f"CREATE INDEX ON {TABLE} (release_year)"))
        count = conn.execute(text(f"SELECT COUNT(*) FROM {TABLE}")).scalar()
    print(f"Done. Table '{TABLE}' now has {count} rows.")


if __name__ == "__main__":
    main()
