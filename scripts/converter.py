#!/usr/bin/env python3
"""
converter.py

CSV -> GeoJSON converter for Justice Lab.

Usage:
  python scripts/converter.py
  python scripts/converter.py --input data/cleaned/incidents_cleaned.csv --output data/geojson/incidents.geojson

Notes:
 - Default input: ./data/cleaned/incidents_cleaned.csv
 - Default output: ./data/geojson/incidents.geojson
 - If a row has valid lat/lon it will be written as a Point feature.
 - Rows without lat/lon will be included as Feature with geometry=null and neighbourhood property retained
   (so front-end can show them in a separate list or geocode later).
"""
import argparse
import csv
import json
from pathlib import Path

DEFAULT_INPUT = "data/cleaned/incidents_cleaned.csv"
DEFAULT_OUTPUT = "data/geojson/incidents.geojson"

PROPERTY_FIELDS = [
    "incident_id",
    "public_id",
    "date_time",
    "incident_type",
    "status",
    "neighbourhood",
    "species",
    "source",
    "verified_flag",
    "consent_flag",
    "photo_public_url",
    # do NOT include internal-only fields like raw photo storage path or sensitive notes by default
]

def to_bool_str(s):
    if s is None:
        return False
    return str(s).strip().lower() in ("true","t","1","yes","y")

def read_csv_rows(input_path):
    if not Path(input_path).exists():
        raise FileNotFoundError(f"Input CSV not found: {input_path}")
    rows = []
    with open(input_path, newline='', encoding='utf-8') as csvfile:
        reader = csv.DictReader(csvfile)
        for r in reader:
            # normalize keys to expected names (strip)
            row = {k.strip(): v for k, v in r.items()}
            rows.append(row)
    return rows

def row_to_feature(row):
    # prepare properties limited to safe fields
    props = {}
    for f in PROPERTY_FIELDS:
        props[f] = row.get(f, "") if row.get(f, "") is not None else ""
    # preserve neighbourhood always (helpful if no coords)
    props["neighbourhood"] = row.get("neighbourhood","")
    # mark verified/consent as booleans so front-end can filter easily
    props["verified_flag"] = to_bool_str(row.get("verified_flag",""))
    props["consent_flag"] = to_bool_str(row.get("consent_flag",""))

    # 🔧 Accept both lat/lon and latitude/longitude
    lat_s = str(row.get("lat") or row.get("latitude") or "").strip()
    lon_s = str(row.get("lon") or row.get("longitude") or "").strip()

    geom = None
    try:
        if lat_s != "" and lon_s != "":
            lat = float(lat_s)
            lon = float(lon_s)
            geom = {"type": "Point", "coordinates": [lon, lat]}
    except Exception:
        geom = None

    feature = {"type": "Feature", "geometry": geom, "properties": props}
    return feature

def make_geojson(features):
    return {"type": "FeatureCollection", "features": features}

def write_geojson(out_path, fc):
    out_dir = Path(out_path).parent
    out_dir.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(fc, f, ensure_ascii=False, indent=2)

def main():
    parser = argparse.ArgumentParser(description="Convert cleaned CSV to GeoJSON")
    parser.add_argument("--input", "-i", default=DEFAULT_INPUT, help="Input cleaned CSV path")
    parser.add_argument("--output", "-o", default=DEFAULT_OUTPUT, help="Output GeoJSON path")
    args = parser.parse_args()

    try:
        rows = read_csv_rows(args.input)
    except FileNotFoundError as e:
        print("ERROR:", e)
        print("Make sure your validator produced the cleaned CSV at the expected path, or pass --input.")
        return

    features = []
    skipped_no_geom = 0
    for r in rows:
        feat = row_to_feature(r)
        # include all rows but count those without geometry
        if feat["geometry"] is None:
            skipped_no_geom += 1
        features.append(feat)

    fc = make_geojson(features)
    write_geojson(args.output, fc)

    total = len(features)
    print(f"Wrote GeoJSON: {args.output}")
    print(f"Total rows converted: {total}")
    print(f"Rows without lat/lon (geometry=null): {skipped_no_geom}")

if __name__ == "__main__":
    main()
