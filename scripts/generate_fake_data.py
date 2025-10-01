# scripts/generate_fake_data.py
import csv, random, sys
from pathlib import Path
from faker import Faker

fake = Faker()

# --- Penang neighborhoods ---
penang_neighbourhoods = [
    "George Town", "Batu Ferringhi", "Tanjung Bungah", "Bayan Lepas", "Gelugor",
    "Ayer Itam", "Balik Pulau", "Butterworth", "Bukit Mertajam", "Bukit Minyak",
    "Bukit Tambun", "Jelutong", "Paya Terubong", "Teluk Bahang", "Teluk Kumbar",
    "Tanjung Tokong", "Pulau Tikus"
]

# --- Directories and file paths ---
raw_dir = Path("data/raw")
raw_dir.mkdir(parents=True, exist_ok=True)
output_file = raw_dir / "incidents_raw.csv"

# --- Dynamic row count via CLI ---
NUM_ROWS = int(sys.argv[1]) if len(sys.argv) > 1 else 20

# --- Options for fake data ---
incident_types = ["neglect", "abandonment", "injury", "cruelty", "other"]
statuses = ["reported", "verified"]
species_options = ["dog", "cat"]

def random_coords():
    """Generate random coordinates roughly around Penang."""
    lat = random.uniform(5.35, 5.45)
    lon = random.uniform(100.28, 100.36)
    return lat, lon

# --- Generate rows ---
rows = []
for i in range(NUM_ROWS):
    dt = fake.date_time_between(start_date="-30d", end_date="now")
    lat, lon = random_coords()
    row = {
        "public_id": f"JLAB-{dt.strftime('%Y%m%d')}-{i:03d}",
        "date_time": dt.isoformat(),
        "neighbourhood": random.choice(penang_neighbourhoods),
        "incident_type": random.choice(incident_types),
        "status": random.choice(statuses),
        "species": random.choice(species_options),
        "source": random.choice(["DVS", "MBPP", "NGO", "Public"]),
        "verified_flag": random.choice([True, False]),
        "consent_flag": random.choice([True, False]),
        "photo_public_url": "https://example.org/photos/sample.jpg",
        "latitude": lat,
        "longitude": lon,
        "lat": lat,
        "lon": lon,
    }
    rows.append(row)

# --- Write CSV with all headers ---
with open(output_file, "w", newline="", encoding="utf-8") as f:
    writer = csv.DictWriter(f, fieldnames=rows[0].keys())
    writer.writeheader()
    writer.writerows(rows)

print(f"✅ Wrote {NUM_ROWS} fake rows to {output_file}")
