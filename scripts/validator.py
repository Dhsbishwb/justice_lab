#!/usr/bin/env python3
"""
validator.py

Comprehensive CSV validation script for Justice Lab incident data.

Usage (defaults use project-relative paths):
    python scripts/validator.py
Or with explicit paths:
    python scripts/validator.py --input ./data/raw/incidents_raw.csv \
        --cleaned ./data/cleaned/incidents_cleaned.csv \
        --report ./data/cleaned/validation_report.json
"""
from pathlib import Path
import pandas as pd
import re, json, math, os, argparse
from urllib.parse import urlparse
import ipaddress
from datetime import datetime, timezone, timedelta

# ---------------------------
# Configuration (adjustable)
# ---------------------------
PENANG_BBOX = {
    "lat_min": 5.00,
    "lat_max": 5.70,
    "lon_min": 100.00,
    "lon_max": 100.80
}
ALLOWED_INCIDENT_TYPES = {"neglect","abandonment","injury","cruelty","other"}
ALLOWED_STATUS = {"reported","verified","rescued","resolved"}
ALLOWED_SPECIES = {"dog","cat","other","unknown","n/a"}
ALLOWED_SOURCES = {"DVS","MBPP","4PAWS","SPCA","public","other"}
IMAGE_EXTENSIONS = {".jpg",".jpeg",".png",".webp",".gif"}

# ---------------------------
# Helper functions
# ---------------------------
def parse_bool(v):
    if pd.isna(v):
        return None
    if isinstance(v, bool):
        return v
    s = str(v).strip().lower()
    if s in {"true","t","1","yes","y"}:
        return True
    if s in {"false","f","0","no","n"}:
        return False
    return None

def safe_str(x):
    if pd.isna(x):
        return ""
    return str(x).strip()

def parse_datetime_iso(s):
    """
    Try to parse a datetime string. If no timezone info is present, assume +08:00 (Kuala Lumpur).
    Returns (iso_string_or_None, warning_or_None, parsed_datetime_object_or_None)
    """
    s0 = safe_str(s)
    if s0 == "":
        return None, "missing", None
    try:
        dt = pd.to_datetime(s0, utc=False, dayfirst=False, errors='raise')
    except Exception as e:
        return None, f"unparseable datetime ({e})", None
    if getattr(dt, 'tzinfo', None) is None:
        iso = dt.strftime("%Y-%m-%dT%H:%M:%S") + "+08:00"
        return iso, "no timezone; assumed +08:00", dt.replace(tzinfo=timezone(timedelta(hours=8)))
    else:
        iso = dt.isoformat()
        return iso, None, dt

def is_valid_url(url):
    if not url:
        return False, "empty"
    try:
        p = urlparse(url)
    except Exception as e:
        return False, f"invalid URL ({e})"
    if p.scheme not in ("http","https"):
        return False, f"unsupported URL scheme '{p.scheme}'"
    if not p.netloc:
        return False, "URL has no network location"
    hostname = p.hostname
    if hostname:
        try:
            ip = ipaddress.ip_address(hostname)
            if ip.is_private or ip.is_loopback or ip.is_reserved:
                return False, f"URL hostname is private/reserved IP ({hostname})"
        except ValueError:
            pass
    path = p.path.lower().split('?')[0].split('#')[0]
    if path and any(path.endswith(ext) for ext in IMAGE_EXTENSIONS):
        return True, None
    return True, "no image extension detected; verify remote content is an image"

def haversine_meters(lat1, lon1, lat2, lon2):
    R = 6371000
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi/2)**2 + math.cos(phi1)*math.cos(phi2)*math.sin(dlambda/2)**2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1-a))
    return R * c

# PII regex patterns (best-effort)
NRIC_REGEX = re.compile(r"\b\d{6}-\d{2}-\d{4}\b")
EMAIL_REGEX = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_REGEX = re.compile(r"(?:(?:\+?60)|0)\s*\d{1,3}[-\s]?\d{3,4}[-\s]?\d{3,4}")

def detect_pii(text):
    found = []
    if not text or pd.isna(text):
        return found
    s = str(text)
    if NRIC_REGEX.search(s):
        found.append("NRIC")
    if EMAIL_REGEX.search(s):
        found.append("EMAIL")
    if PHONE_REGEX.search(s):
        found.append("PHONE")
    return found

# ---------------------------
# Row validation
# ---------------------------
def validate_row(row, idx, config):
    issues = []
    warnings = []
    fixes = {}
    get = lambda k: row.get(k) if k in row else None

    # date_time
    date_raw = safe_str(get("date_time"))
    iso_dt, dt_warn, dt_obj = parse_datetime_iso(date_raw)
    if dt_obj is None:
        issues.append("date_time missing or unparseable")
    else:
        fixes["date_time_iso"] = iso_dt
        if dt_warn:
            warnings.append(dt_warn)
        now = datetime.now(timezone.utc).astimezone(timezone(timedelta(hours=8)))
        if dt_obj.tzinfo is None:
            dt_local = dt_obj.replace(tzinfo=timezone(timedelta(hours=8)))
        else:
            dt_local = dt_obj.astimezone(timezone(timedelta(hours=8)))
        if dt_local > now + timedelta(days=2):
            warnings.append("date_time is more than 2 days in the future")

    # incident_type
    itype = safe_str(get("incident_type")).lower()
    if itype == "":
        issues.append("incident_type missing")
    elif itype not in ALLOWED_INCIDENT_TYPES:
        warnings.append(f"incident_type '{itype}' not in allowed list; expected one of {sorted(ALLOWED_INCIDENT_TYPES)}")

    # status
    status = safe_str(get("status")).lower()
    if status == "":
        issues.append("status missing")
    elif status not in ALLOWED_STATUS:
        warnings.append(f"status '{status}' not in allowed list; expected one of {sorted(ALLOWED_STATUS)}")

    # lat/lon or neighbourhood
    lat_raw = get("lat")
    lon_raw = get("lon")
    lat = None; lon = None
    if pd.isna(lat_raw) or safe_str(lat_raw) == "" or str(lat_raw).lower()=="none":
        lat = None
    else:
        try:
            lat = float(lat_raw)
        except Exception as e:
            issues.append(f"lat not a valid float ({e})")
    if pd.isna(lon_raw) or safe_str(lon_raw) == "" or str(lon_raw).lower()=="none":
        lon = None
    else:
        try:
            lon = float(lon_raw)
        except Exception as e:
            issues.append(f"lon not a valid float ({e})")
    neighbourhood = safe_str(get("neighbourhood"))
    if (lat is None or lon is None):
        if neighbourhood == "":
            issues.append("either lat/lon pair or neighbourhood must be provided")
        else:
            if len(neighbourhood) > 200:
                warnings.append("neighbourhood string unusually long")
    else:
        if not (config["lat_min"] <= lat <= config["lat_max"]):
            warnings.append(f"lat {lat} outside Penang bbox {config['lat_min']}..{config['lat_max']}")
        if not (config["lon_min"] <= lon <= config["lon_max"]):
            warnings.append(f"lon {lon} outside Penang bbox {config['lon_min']}..{config['lon_max']}")
        if abs(lat - round(lat, 3)) < 1e-9 and abs(lon - round(lon, 3)) < 1e-9:
            warnings.append("lat/lon appear rounded to 3 decimal places; consider higher precision for mapping")

    # species
    species = safe_str(get("species")).lower()
    if species and species not in ALLOWED_SPECIES:
        warnings.append(f"species '{species}' not in common set; consider using one of {sorted(ALLOWED_SPECIES)}")

    # consent and photo URL
    consent = parse_bool(get("consent_flag"))
    photo_public_url = safe_str(get("photo_public_url"))
    photo_storage_path = safe_str(get("photo_storage_path"))

    if consent is True:
        if photo_public_url == "":
            issues.append("consent_flag TRUE but photo_public_url missing")
        else:
            ok, msg = is_valid_url(photo_public_url)
            if not ok:
                issues.append("photo_public_url invalid: " + msg)
            elif msg:
                warnings.append("photo_public_url: " + msg)
            else:
                fixes["photo_public_url_checked"] = photo_public_url
    elif consent is False:
        if photo_public_url != "":
            warnings.append("consent_flag FALSE but photo_public_url provided; will not publish until consent is TRUE")
    elif consent is None:
        warnings.append("consent_flag missing or unclear (expect TRUE/FALSE)")

    # photo_storage_path checks
    if photo_storage_path and photo_storage_path.lower().startswith("s3://"):
        pass
    elif photo_storage_path and photo_storage_path != "":
        if photo_storage_path.startswith("/") or photo_storage_path.startswith("gs://"):
            warnings.append("photo_storage_path is non-s3 path; ensure secure storage and access controls")
        else:
            warnings.append("photo_storage_path has unusual format; confirm intended storage location")

    # source validation
    source = safe_str(get("source"))
    if source and source not in ALLOWED_SOURCES:
        warnings.append(f"source '{source}' not in whitelist; ok but consider standardizing")

    # verified_flag parse
    if parse_bool(get("verified_flag")) is None:
        warnings.append("verified_flag unclear (use TRUE/FALSE)")

    # PII detection in notes & neighbourhood
    notes = safe_str(get("notes"))
    pii = detect_pii(notes)
    if pii:
        issues.append("PII detected in notes: " + ",".join(pii))
    n_pii = detect_pii(neighbourhood)
    if n_pii:
        issues.append("PII detected in neighbourhood field: " + ",".join(n_pii))

    return {
        "index": idx,
        "incident_id": safe_str(get("incident_id")),
        "public_id": safe_str(get("public_id")),
        "errors": issues,
        "warnings": warnings,
        "fixes": fixes,
        "lat": lat,
        "lon": lon,
        "date_time_iso": fixes.get("date_time_iso")
    }

# ---------------------------
# CSV validation function
# ---------------------------
def validate_csv(path,
                 output_report=None,
                 cleaned_csv=None,
                 fix_normalize=True,
                 duplicate_distance_m=100,
                 duplicate_time_hours=48):
    # Normalize incoming path types
    path = Path(path)
    if output_report is None:
        output_report = path.parent.parent / "cleaned" / "validation_report.json"
    if cleaned_csv is None:
        cleaned_csv = path.parent.parent / "cleaned" / "incidents_cleaned.csv"
    output_report = Path(output_report)
    cleaned_csv = Path(cleaned_csv)

    # Ensure output directories exist
    output_report.parent.mkdir(parents=True, exist_ok=True)
    cleaned_csv.parent.mkdir(parents=True, exist_ok=True)

    # Read CSV
    df = pd.read_csv(path, dtype=str, keep_default_na=False, na_values=["", "None", "nan", "NaN"])
    df.columns = [c.strip() for c in df.columns]

    required_cols = ["date_time","incident_type","status","neighbourhood","lat","lon",
                     "consent_flag","photo_public_url","incident_id","public_id",
                     "photo_storage_path","source","verified_flag","species","notes"]
    for c in required_cols:
        if c not in df.columns:
            df[c] = ""

    results = []
    config = PENANG_BBOX.copy()

    for idx, row in df.iterrows():
        row_dict = row.to_dict()
        res = validate_row(row_dict, idx, config)
        results.append(res)

    # Global duplicate detection
    n = len(results)
    duplicate_groups = []
    visited = set()
    for i in range(n):
        if i in visited:
            continue
        a = results[i]
        group = [i]
        for j in range(i+1, n):
            b = results[j]
            if a["incident_id"] and b["incident_id"] and a["incident_id"] == b["incident_id"]:
                group.append(j); visited.add(j); continue
            if a["lat"] is not None and b["lat"] is not None and a["date_time_iso"] and b["date_time_iso"]:
                try:
                    lat1, lon1 = a["lat"], a["lon"]
                    lat2, lon2 = b["lat"], b["lon"]
                    dist = haversine_meters(lat1, lon1, lat2, lon2)
                    t1 = pd.to_datetime(a["date_time_iso"], errors='coerce')
                    t2 = pd.to_datetime(b["date_time_iso"], errors='coerce')
                    if pd.notna(t1) and pd.notna(t2):
                        dt_hours = abs((t2 - t1).total_seconds())/3600.0
                        same_type = True
                        if same_type and dist <= duplicate_distance_m and dt_hours <= duplicate_time_hours:
                            group.append(j); visited.add(j)
                except Exception:
                    pass
        if len(group) > 1:
            duplicate_groups.append(group)

    for group in duplicate_groups:
        ids = ", ".join(str(g) for g in group)
        for g in group:
            results[g]["warnings"].append(f"possible duplicate group rows: {ids}")

    # public_id uniqueness
    public_ids = [r["public_id"] for r in results if r["public_id"]]
    dup_public = {x for x in public_ids if public_ids.count(x) > 1}
    if dup_public:
        for r in results:
            if r["public_id"] in dup_public:
                r["errors"].append(f"public_id '{r['public_id']}' is duplicated in file")

    # summary & report
    total = len(results)
    rows_with_errors = sum(1 for r in results if r["errors"])
    rows_with_warnings = sum(1 for r in results if r["warnings"])
    summary = {
        "file": str(path),
        "total_rows": total,
        "rows_with_errors": rows_with_errors,
        "rows_with_warnings": rows_with_warnings,
        "duplicate_groups_count": len(duplicate_groups)
    }
    report = {"summary": summary, "rows": results, "duplicate_groups": duplicate_groups}

    # produce cleaned CSV
    if fix_normalize:
        df_clean = df.copy()
        for col in ["consent_flag","verified_flag"]:
            if col in df_clean.columns:
                df_clean[col] = df_clean[col].apply(lambda v: "TRUE" if parse_bool(v) else ("FALSE" if parse_bool(v) == False else ""))
        df_clean["incident_type"] = df_clean["incident_type"].apply(lambda v: safe_str(v).lower())
        df_clean["status"] = df_clean["status"].apply(lambda v: safe_str(v).lower())
        df_clean["species"] = df_clean["species"].apply(lambda v: safe_str(v).lower())
        def norm_dt(x):
            iso, warn, obj = parse_datetime_iso(x)
            return iso if iso else safe_str(x)
        df_clean["date_time"] = df_clean["date_time"].apply(norm_dt)
        df_clean.to_csv(str(cleaned_csv), index=False, encoding="utf-8")

    # write report JSON
    with open(str(output_report), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)

    return report, str(cleaned_csv), str(output_report)

# ---------------------------
# CLI entrypoint
# ---------------------------
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Validate Justice Lab incident CSV")
    project_root = Path(__file__).parent.parent.resolve()
    default_input = project_root / "data" / "raw" / "incidents_raw.csv"
    default_cleaned = project_root / "data" / "cleaned" / "incidents_cleaned.csv"
    default_report = project_root / "data" / "cleaned" / "validation_report.json"

    parser.add_argument("--input", "-i", type=str, default=str(default_input),
                        help="Path to raw input CSV")
    parser.add_argument("--cleaned", "-c", type=str, default=str(default_cleaned),
                        help="Path to write cleaned CSV")
    parser.add_argument("--report", "-r", type=str, default=str(default_report),
                        help="Path to write validation report JSON")
    parser.add_argument("--no-normalize", action="store_true", help="Do not normalize/clean CSV output")

    args = parser.parse_args()

    input_csv = Path(args.input)
    if not input_csv.exists():
        print(f"ERROR: input CSV not found: {input_csv}")
        print("Create the file or pass --input path/to/your.csv")
        raise SystemExit(1)

    report, cleaned_csv_path, report_json = validate_csv(
        input_csv,
        output_report=args.report,
        cleaned_csv=args.cleaned,
        fix_normalize=(not args.no_normalize)
    )

    # Print human summary
    print("\nValidation summary:")
    print(json.dumps(report["summary"], indent=2))
    print("\nSample per-row findings (first 10 rows):")
    for r in report["rows"][:10]:
        print(f"- Row {r['index']}: {len(r['errors'])} errors, {len(r['warnings'])} warnings")
        if r['errors']:
            for e in r['errors']:
                print("   ERROR:", e)
        if r['warnings']:
            for w in r['warnings']:
                print("   WARN:", w)

    print(f"\nCleaned CSV saved to: {cleaned_csv_path}")
    print(f"Validation report saved to: {report_json}")
