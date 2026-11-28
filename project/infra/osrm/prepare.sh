#!/usr/bin/env sh
# Download the Sri Lanka OpenStreetMap extract and build the car and foot graphs.
# Needs Docker running. Re-run to refresh the map data.
#   ./prepare.sh            (Sri Lanka)
#   EXTRACT_URL=... ./prepare.sh   (another region)
set -eu
cd "$(dirname "$0")"
EXTRACT_URL="${EXTRACT_URL:-https://download.geofabrik.de/asia/sri-lanka-latest.osm.pbf}"
IMAGE="ghcr.io/project-osrm/osrm-backend:v5.27.1"
mkdir -p data/car data/foot
curl -fL --retry 3 -o data/region.osm.pbf "$EXTRACT_URL"
for mode in car foot; do
  cp data/region.osm.pbf "data/$mode/region.osm.pbf"
  docker run --rm -v "$PWD/data:/data" "$IMAGE" osrm-extract -p "/opt/$mode.lua" "/data/$mode/region.osm.pbf"
  docker run --rm -v "$PWD/data:/data" "$IMAGE" osrm-partition "/data/$mode/region.osrm"
  docker run --rm -v "$PWD/data:/data" "$IMAGE" osrm-customize "/data/$mode/region.osrm"
  rm "data/$mode/region.osm.pbf"
done
echo "Done. Start the routers with:  docker compose up -d"
