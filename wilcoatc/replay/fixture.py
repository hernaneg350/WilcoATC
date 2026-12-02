"""A tiny synthetic navdata set, built with the real ``navdata.build.build``.

There is no nav.sqlite in the repo and the real one is built from downloaded
CSVs. For tests we write a minimal CSV set (two fictional US airports, KTST and
KDST) and run it through the genuine builder, so the schema and the derived
columns (spoken names, snapped frequencies) are the production ones.

Nothing here touches the user's data folder: callers pass a temp directory.
"""

from __future__ import annotations

import csv
import io
import contextlib
from pathlib import Path

AIRPORT_COLS = ["id", "ident", "type", "name", "latitude_deg", "longitude_deg",
                "elevation_ft", "continent", "iso_country", "iso_region",
                "municipality", "scheduled_service", "icao_code", "iata_code"]
FREQ_COLS = ["airport_ident", "type", "description", "frequency_mhz"]
RWY_COLS = ["airport_ident", "le_ident", "he_ident", "length_ft", "width_ft",
            "surface", "lighted", "closed",
            "le_latitude_deg", "le_longitude_deg", "le_elevation_ft",
            "le_heading_degT", "le_displaced_threshold_ft",
            "he_latitude_deg", "he_longitude_deg", "he_elevation_ft",
            "he_heading_degT", "he_displaced_threshold_ft"]
NAVAID_COLS = ["ident", "name", "type", "frequency_khz", "latitude_deg",
               "longitude_deg", "elevation_ft", "iso_country",
               "associated_airport"]

# Fictional fields. 8000 ft of runway 09/27 at 40N is 0.02855 deg of longitude.
AIRPORTS = [
    dict(id=1, ident="KTST", type="large_airport", name="Test Field",
         latitude_deg=40.0, longitude_deg=-100.0, elevation_ft=1000,
         continent="NA", iso_country="US", iso_region="US-KS",
         municipality="Testville", scheduled_service="yes",
         icao_code="KTST", iata_code="TST"),
    dict(id=2, ident="KDST", type="medium_airport", name="Destination Field",
         latitude_deg=40.6, longitude_deg=-99.2, elevation_ft=900,
         continent="NA", iso_country="US", iso_region="US-NE",
         municipality="Desttown", scheduled_service="yes",
         icao_code="KDST", iata_code="DST"),
]
FREQS = [
    ("KTST", "ATIS", "Test ATIS", 127.25),
    ("KTST", "CLD", "Test Clearance", 121.8),
    ("KTST", "GND", "Test Ground", 121.9),
    ("KTST", "TWR", "Test Tower", 118.3),
    ("KTST", "APP", "Test Approach", 124.5),
    ("KTST", "DEP", "Test Departure", 125.7),
    ("KDST", "ATIS", "Destination ATIS", 126.0),
    ("KDST", "GND", "Destination Ground", 121.7),
    ("KDST", "TWR", "Destination Tower", 119.1),
    ("KDST", "APP", "Destination Approach", 120.4),
]
_HALF = 0.01428
RUNWAYS = [
    dict(airport_ident="KTST", le_ident="09", he_ident="27", length_ft=8000,
         width_ft=150, surface="ASP", lighted=1, closed=0,
         le_latitude_deg=40.0, le_longitude_deg=-100.0 - _HALF,
         le_elevation_ft=1000, le_heading_degT=90, le_displaced_threshold_ft=0,
         he_latitude_deg=40.0, he_longitude_deg=-100.0 + _HALF,
         he_elevation_ft=1000, he_heading_degT=270, he_displaced_threshold_ft=0),
    dict(airport_ident="KDST", le_ident="18", he_ident="36", length_ft=7000,
         width_ft=150, surface="ASP", lighted=1, closed=0,
         le_latitude_deg=40.6 + 0.0096, le_longitude_deg=-99.2,
         le_elevation_ft=900, le_heading_degT=180, le_displaced_threshold_ft=0,
         he_latitude_deg=40.6 - 0.0096, he_longitude_deg=-99.2,
         he_elevation_ft=900, he_heading_degT=0, he_displaced_threshold_ft=0),
]
NAVAIDS = [
    dict(ident="TST", name="Test VOR", type="VORTAC", frequency_khz=113500,
         latitude_deg=40.02, longitude_deg=-99.98, elevation_ft=1000,
         iso_country="US", associated_airport="KTST"),
]


def _write(path: Path, cols, rows) -> None:
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)


def write_csvs(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    _write(folder / "airports.csv", AIRPORT_COLS, AIRPORTS)
    _write(folder / "airport-frequencies.csv", FREQ_COLS,
           [dict(airport_ident=a, type=t, description=d, frequency_mhz=f)
            for a, t, d, f in FREQS])
    _write(folder / "runways.csv", RWY_COLS, RUNWAYS)
    _write(folder / "navaids.csv", NAVAID_COLS, NAVAIDS)
    _write(folder / "overrides.csv", ["airport_ident", "type", "frequency_mhz"],
           [])
    return folder


def build_navdb(folder: Path) -> Path:
    """Write the CSVs under ``folder/csv`` and build ``folder/nav.sqlite``
    with the production builder. Returns the database path."""
    from ..navdata import build as nav_build

    csvs = write_csvs(Path(folder) / "csv")
    db = Path(folder) / "nav.sqlite"
    with contextlib.redirect_stdout(io.StringIO()):
        nav_build.build(data_dir=csvs, db_path=db)
    return db
