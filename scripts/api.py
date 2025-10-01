"""
api.py - FastAPI service for Justice Lab incidents

Place this file in:
C:/Users/Teh Qi Yang/OneDrive/Desktop/justice_lab/scripts/api.py

Default GeoJSON path:
C:/Users/Teh Qi Yang/OneDrive/Desktop/justice_lab/data/geojson/incidents.geojson

Run locally (from project root):
    .venv/Scripts/activate
    uvicorn scripts.api:app --reload --port 8000
"""

import os
import json
from pathlib import Path
from typing import Optional, List
from datetime import datetime
from fastapi import FastAPI, Query, HTTPException
from fastapi.middleware.cors import CORSMiddleware

# Config: override via environment variable if required
DEFAULT_GEOJSON = Path(
    r"C:/Users/Teh Qi Yang/OneDrive/Desktop/justice_lab/data/geojson/incidents.geojson"
)
GEOJSON_PATH = Path(os.environ.get("INCIDENTS_GEOJSON", str(DEFAULT_GEOJSON)))

# Optional admin token (to protect reload endpoint). Set ADMIN_TOKEN env var if you want.
ADMIN_TOKEN = os.environ.get("ADMIN_TOKEN", None)

# Fields we consider public-safe. Anything else in original properties will be removed.
PUBLIC_FIELDS = [
    "public_id",
    "date_time",
    "neighbourhood",
    "incident_type",
    "status",
    "species",
    "source",
    "verified_flag",
    "consent_flag",
    "photo_public_url",
]

app = FastAPI(title="Justice Lab Incidents API", version="0.2")

# allow simple CORS for your frontend dev; restrict origins in production if needed
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # change to specific origins in production
    allow_credentials=True,
    allow_methods=["GET"],
    allow_headers=["*"],
)


def load_geojson(path: Path):
    """
    Load and validate a GeoJSON file from disk. Returns the parsed dict.
    Raises FileNotFoundError if missing.
    """
    if not path.exists():
        raise FileNotFoundError(f"GeoJSON file not found at: {path}")
    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    # basic validation
    if not isinstance(data, dict) or data.get("type") != "FeatureCollection":
        raise ValueError("GeoJSON file malformed or not a FeatureCollection")
    if "features" not in data or not isinstance(data["features"], list):
        raise ValueError("GeoJSON has no features list")
    return data


def sanitize_feature(feat: dict):
    """
    Return a sanitized copy of the feature where properties only include PUBLIC_FIELDS.
    If photo_public_url exists but consent_flag is falsy, photo_public_url is removed.
    Geometry is preserved as-is (if present).
    """
    props = feat.get("properties", {}) or {}
    public_props = {}
    for k in PUBLIC_FIELDS:
        if k in props:
            public_props[k] = props[k]
    # enforce photo display rules: only include photo_public_url if consent_flag truthy
    consent = public_props.get("consent_flag")
    # Normalize boolean-like values: accept True/False or strings
    consent_truthy = False
    if isinstance(consent, bool):
        consent_truthy = consent
    elif isinstance(consent, str):
        consent_truthy = consent.strip().lower() in ("true", "t", "1", "yes", "y")
    if not consent_truthy:
        # remove photo_public_url if present
        if "photo_public_url" in public_props:
            public_props["photo_public_url"] = ""
    # Only expose the sanitized properties and geometry
    return {
        "type": "Feature",
        "geometry": feat.get("geometry"),
        "properties": public_props,
    }


@app.get("/health")
def health():
    """
    Basic health endpoint. Useful for uptime monitoring.
    """
    try:
        data = load_geojson(GEOJSON_PATH)
        count = len(data.get("features", []))
    except Exception as e:
        return {"status": "error", "geojson_path": str(GEOJSON_PATH), "error": str(e)}
    return {"status": "ok", "geojson_path": str(GEOJSON_PATH), "feature_count": count}


@app.get("/incidents.geojson")
def incidents_geojson(
    only_verified: Optional[bool] = Query(
        None, description="If true, return only verified incidents (verified_flag==true)"
    ),
    incident_type: Optional[str] = Query(
        None, description="Filter by incident_type (neglect, abandonment, injury, cruelty, other)"
    ),
    since: Optional[str] = Query(
        None,
        description="ISO datetime filter (e.g. 2025-09-29T00:00:00+08:00). If provided, only incidents with date_time > since are returned.",
    ),
    limit: int = Query(1000, ge=1, le=5000),
):
    """
    Returns a FeatureCollection of incidents (GeoJSON). Filters applied server-side.
    Only public-safe properties are returned.
    """
    try:
        data = load_geojson(GEOJSON_PATH)
    except FileNotFoundError as e:
        raise HTTPException(status_code=500, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=500, detail=f"GeoJSON invalid: {e}")

    features = data.get("features", [])
    filtered: List[dict] = []

    # parse 'since' filter if provided
    since_dt = None
    if since:
        try:
            since_dt = datetime.fromisoformat(since)
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid 'since' ISO datetime")

    for feat in features:
        props = feat.get("properties", {}) or {}

        # apply only_verified filter
        if only_verified is True:
            verified = props.get("verified_flag", False)
            # normalize truthy
            if isinstance(verified, str):
                verified = verified.strip().lower() in ("true", "t", "1", "yes", "y")
            if not verified:
                continue

        # apply incident_type filter
        if incident_type:
            it = (props.get("incident_type") or "").strip().lower()
            if it != incident_type.strip().lower():
                continue

        # apply since filter
        if since_dt:
            dt_raw = props.get("date_time")
            if not dt_raw:
                # no date -> skip this filter
                pass
            else:
                try:
                    dt_obj = datetime.fromisoformat(dt_raw)
                    if dt_obj <= since_dt:
                        continue
                except Exception:
                    # if date unparseable, skip filtering that feature
                    pass

        # sanitize and append
        sanitized = sanitize_feature(feat)
        filtered.append(sanitized)
        if len(filtered) >= limit:
            break

    out = {"type": "FeatureCollection", "features": filtered, "count": len(filtered)}
    return out


@app.get("/incidents.json")
def incidents_json(limit: int = Query(1000, ge=1, le=5000)):
    """
    Returns a JSON list of properties (fast for dashboards).
    """
    try:
        data = load_geojson(GEOJSON_PATH)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    rows = []
    for feat in data.get("features", []):
        props = feat.get("properties", {}) or {}
        # only keep public fields, and apply photo consent rule
        public_props = {k: props.get(k, "") for k in PUBLIC_FIELDS}
        consent = public_props.get("consent_flag")
        consent_truthy = False
        if isinstance(consent, bool):
            consent_truthy = consent
        elif isinstance(consent, str):
            consent_truthy = consent.strip().lower() in ("true", "t", "1", "yes", "y")
        if not consent_truthy:
            public_props["photo_public_url"] = ""
        rows.append(public_props)
        if len(rows) >= limit:
            break
    return {"count": len(rows), "rows": rows}


@app.get("/reload")
def reload_geojson(admin_token: Optional[str] = Query(None, description="Admin token to reload GeoJSON")):
    """
    Force a reload/validation of the GeoJSON file. Protected by ADMIN_TOKEN if set.
    Useful for manual refresh after ingestion.
    """
    if ADMIN_TOKEN:
        if not admin_token or admin_token != ADMIN_TOKEN:
            raise HTTPException(status_code=403, detail="Missing or invalid admin_token")
    try:
        data = load_geojson(GEOJSON_PATH)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    return {"status": "reloaded", "feature_count": len(data.get("features", []))}
