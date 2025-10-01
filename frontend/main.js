// main.js — fetches from your FastAPI endpoints and renders map + dashboard

const API_BASE = "http://127.0.0.1:8000"; // change if deployed elsewhere
const GEOJSON_URL = `${API_BASE}/incidents.geojson`;
const JSON_URL = `${API_BASE}/incidents.json?limit=5000`;

let map, markerCluster, heatLayer, chart;
let currentGeoJSON = null;
let currentRows = [];

/* ------------------ Fetch helpers ------------------ */
async function fetchGeoJSON() {
  const res = await fetch(GEOJSON_URL);
  if (!res.ok) throw new Error("Failed to fetch GeoJSON");
  return res.json();
}
async function fetchRows() {
  const res = await fetch(JSON_URL);
  if (!res.ok) throw new Error("Failed to fetch JSON rows");
  const data = await res.json();
  return data.rows || [];
}

/* ------------------ Map init ------------------ */
function initMap() {
  map = L.map('map').setView([5.42, 100.33], 12);
  L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
    attribution: '&copy; OpenStreetMap contributors'
  }).addTo(map);

  markerCluster = L.markerClusterGroup();
  map.addLayer(markerCluster);

  // heatLayer is optional — created when needed
  heatLayer = null;
}

/* ------------------ Render markers ------------------ */
function clearMarkers() {
  markerCluster.clearLayers();
  if (heatLayer) {
    map.removeLayer(heatLayer);
    heatLayer = null;
  }
}

function renderMarkers(geojson, filters={}) {
  clearMarkers();
  if (!geojson || !geojson.features) return;

  const heatPoints = [];

  geojson.features.forEach(f => {
    const props = f.properties || {};
    const geom = f.geometry;

    // Filter by properties (simple)
    if (filters.incident_type && props.incident_type !== filters.incident_type) return;
    if (filters.status && props.status !== filters.status) return;
    if (filters.species && props.species !== filters.species) return;
    if (filters.sinceDays) {
      if (!props.date_time) return;
      const dt = new Date(props.date_time);
      const cutoff = new Date();
      cutoff.setDate(cutoff.getDate() - filters.sinceDays);
      if (dt < cutoff) return;
    }

    // Create popup content (safe: photo only if consent true)
    const hasPhoto = props.photo_public_url && props.photo_public_url !== "";
    const popupHtml = `
      <div style="min-width:180px">
        <strong>${props.incident_type || "Incident"}</strong> (${props.status || "unknown"})<br/>
        <small>${props.date_time || "No date"}</small><br/>
        Species: ${props.species || "Unknown"}<br/>
        Location: ${props.neighbourhood || "Unknown"}<br/>
        ${hasPhoto ? `<a href="${props.photo_public_url}" target="_blank" rel="noopener">Photo (consent)</a>` : "No photo available"}
      </div>
    `;

    if (geom && geom.type === "Point" && Array.isArray(geom.coordinates)) {
      const lon = geom.coordinates[0], lat = geom.coordinates[1];
      const m = L.marker([lat, lon]);
      m.bindPopup(popupHtml);
      markerCluster.addLayer(m);
      heatPoints.push([lat, lon, 0.6]); // 3rd param intensity
    }
    // If geometry is null, keep the record for list display / geocode later
  });

  // optional heatmap (comment-in to enable)
  if (heatPoints.length > 0) {
    heatLayer = L.heatLayer(heatPoints, {radius: 25, blur: 15, maxZoom: 17});
    // Toggle: add only if heat mode enabled; for now we add it as overlay
    // map.addLayer(heatLayer);
  }

  // adjust view to cluster bounds if any markers
  if (markerCluster.getLayers().length > 0) {
    map.fitBounds(markerCluster.getBounds().pad(0.1));
  }
}

/* ------------------ Dashboard visuals ------------------ */
function updateCounters(rows, filters={}) {
  const filtered = rows.filter(r => {
    if (filters.incident_type && r.incident_type !== filters.incident_type) return false;
    if (filters.status && r.status !== filters.status) return false;
    if (filters.species && r.species !== filters.species) return false;
    if (filters.sinceDays) {
      if (!r.date_time) return false;
      const dt = new Date(r.date_time);
      const cutoff = new Date();
      cutoff.setDate(cutoff.getDate() - filters.sinceDays);
      if (dt < cutoff) return false;
    }
    return true;
  });

  document.getElementById("totalCases").textContent = filtered.length;
  document.getElementById("verifiedCases").textContent = filtered.filter(r => !!r.verified_flag).length;
  document.getElementById("photoCases").textContent = filtered.filter(r => r.photo_public_url && r.photo_public_url !== "").length;
  return filtered;
}

function updateChart(rows) {
  // create simple date-count time series
  const counts = {};
  rows.forEach(r => {
    if (!r.date_time) return;
    const d = r.date_time.split("T")[0];
    counts[d] = (counts[d] || 0) + 1;
  });
  const labels = Object.keys(counts).sort();
  const data = labels.map(l => counts[l]);

  const ctx = document.getElementById("casesChart").getContext("2d");
  if (chart) chart.destroy();
  chart = new Chart(ctx, {
    type: 'line',
    data: { labels, datasets: [{ label: 'Cases per day', data, fill:false, borderWidth:2 }] },
    options: { responsive:true, scales: { x: { display:true }, y: { display:true, beginAtZero:true } } }
  });
}

/* ------------------ Incident list (rows without geometry or all rows) ------------------ */
function renderList(rows) {
  const list = document.getElementById("incidentList");
  list.innerHTML = "";
  rows.forEach(r => {
    const li = document.createElement("li");
    li.innerHTML = `<strong>${r.incident_type || 'Incident'}</strong> — ${r.neighbourhood || 'Unknown'} <br/>
                    <small>${r.date_time || ''} • ${r.status || ''} • ${r.species || ''}</small>`;
    list.appendChild(li);
  });
}

/* ------------------ Filter helpers and UI wiring ------------------ */
function readFiltersUI() {
  const incident_type = document.getElementById("incidentTypeFilter").value;
  const status = document.getElementById("statusFilter").value;
  const species = document.getElementById("speciesFilter").value;
  const timeframe = document.getElementById("timeframeFilter").value;
  const filters = { incident_type, status, species };
  if (timeframe) filters.sinceDays = parseInt(timeframe, 10);
  return filters;
}

document.getElementById("applyFilters").addEventListener("click", async () => {
  const filters = readFiltersUI();
  // Use currentGeoJSON / currentRows to avoid re-fetching
  renderMarkers(currentGeoJSON, filters);
  const filteredRows = updateCounters(currentRows, filters);
  renderList(filteredRows);
  updateChart(filteredRows);
});

document.getElementById("resetFilters").addEventListener("click", async () => {
  document.getElementById("incidentTypeFilter").value = "";
  document.getElementById("statusFilter").value = "";
  document.getElementById("speciesFilter").value = "";
  document.getElementById("timeframeFilter").value = "";
  const filters = {};
  renderMarkers(currentGeoJSON, filters);
  updateCounters(currentRows, filters);
  renderList(currentRows);
  updateChart(currentRows);
});

/* ------------------ Bootstrapping ------------------ */
async function initApp() {
  try {
    initMap();
    // fetch both datasets in parallel
    const [geojson, rows] = await Promise.all([fetchGeoJSON(), fetchRows()]);
    currentGeoJSON = geojson;
    currentRows = rows;

    renderMarkers(geojson);
    const countsFiltered = updateCounters(rows, {});
    renderList(rows);
    updateChart(rows);

  } catch (err) {
    console.error("App init error:", err);
    alert("Error loading data. Make sure the backend is running at " + API_BASE);
  }
}

window.addEventListener("DOMContentLoaded", initApp);
