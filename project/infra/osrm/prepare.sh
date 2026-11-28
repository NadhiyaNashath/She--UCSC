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
# The stock walking profile leaves out trunk roads. In Sri Lanka many main city
# streets are tagged that way and are walked along, so without them walking routes
# go kilometres round. Roads closed to people on foot (foot=no) stay closed.
docker run --rm "$IMAGE" sed -E \
  's/^( *)primary( +)= walking_speed,/\1trunk = walking_speed,\n\1trunk_link = walking_speed,\n&/' \
  /opt/foot.lua > data/foot.lua
grep -q 'trunk_link = walking_speed' data/foot.lua
for mode in car foot; do
  cp data/region.osm.pbf "data/$mode/region.osm.pbf"
  profile="/opt/$mode.lua"
  # Kept in /opt, beside the libraries it loads.
  [ "$mode" = foot ] && profile="/opt/foot-trunk.lua"
  docker run --rm -v "$PWD/data:/data" -v "$PWD/data/foot.lua:/opt/foot-trunk.lua:ro" "$IMAGE" \
    osrm-extract -p "$profile" "/data/$mode/region.osm.pbf"
  docker run --rm -v "$PWD/data:/data" "$IMAGE" osrm-partition "/data/$mode/region.osrm"
  docker run --rm -v "$PWD/data:/data" "$IMAGE" osrm-customize "/data/$mode/region.osrm"
  rm "data/$mode/region.osm.pbf"
done
echo "Done. Start the routers with:  docker compose up -d"
