#!/usr/bin/env bash
# Keep the images the stack runs, so an update can be undone (plan task 27-U.1, docs/update_path.md).
#   update_images.sh snapshot           tag the current images as <name>:prev-<time> (run BEFORE a build)
#   update_images.sh list               show the kept snapshots
#   update_images.sh rollback <stamp> <service>...   put the snapshot back as :local and recreate those services
# Compose builds into the same :local tags, so without a snapshot the previous image is lost.
set -euo pipefail
cd "$(dirname "$0")/../.."
IMAGES=(vlm-workshop-ros vlm-workshop-search vlm-workshop-audio)
COMPOSE=(docker compose -f compose.yaml -f compose.gpu.yaml --profile simulation --profile search)

case "${1:-}" in
  snapshot)
    stamp="$(date +%Y%m%d-%H%M%S)"
    for name in "${IMAGES[@]}"; do
      if docker image inspect "$name:local" >/dev/null 2>&1; then
        docker tag "$name:local" "$name:prev-$stamp"
        echo "$name:prev-$stamp  $(docker image inspect -f '{{.Id}}' "$name:local" | cut -c1-19)"
      fi
    done
    ;;
  list)
    docker images --format '{{.Repository}}:{{.Tag}}  {{.ID}}  {{.CreatedSince}}' | grep -E "^($(IFS='|'; echo "${IMAGES[*]}")):prev-" || echo "no snapshots"
    ;;
  rollback)
    stamp="${2:?usage: rollback <stamp> <service>...}"
    shift 2
    [ "$#" -gt 0 ] || { echo "name the services to recreate (for example: gateway)" >&2; exit 2; }
    for name in "${IMAGES[@]}"; do
      if docker image inspect "$name:prev-$stamp" >/dev/null 2>&1; then
        docker tag "$name:prev-$stamp" "$name:local"
        echo "$name:local is now $name:prev-$stamp"
      fi
    done
    "${COMPOSE[@]}" up -d --no-deps --no-build "$@"
    ;;
  *)
    sed -n 2,6p "$0" | sed 's/^# \{0,1\}//'
    exit 2
    ;;
esac
