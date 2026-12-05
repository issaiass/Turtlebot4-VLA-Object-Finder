#!/usr/bin/env bash
# Interactive cleanup at the end of a demo. Each item is asked separately, with what it does.
# Answer y or Y to remove; Enter or anything else keeps it. Never removed: .env, source code, docs,
# Docker images, and anything outside this repository except the caches listed below.
#
# Usage:
#   bash scripts/dev/cleanup.sh              ask about every item
#   bash scripts/dev/cleanup.sh --dry-run    list the items without asking or deleting
set -uo pipefail
source "$(dirname -- "${BASH_SOURCE[0]}")/../lib/common.sh"
cd "$ROOT"

DRY_RUN=0
[[ "${1:-}" == --dry-run ]] && DRY_RUN=1
REMOVED=()
KEPT=()

# ask "group" "what it does" "item name" command... : one prompt per item.
ask() {
    local group="$1" explain="$2" name="$3"; shift 3
    if (( DRY_RUN )); then
        printf '[dry-run] %s: %s\n' "$name" "$explain"
        return
    fi
    echo
    echo "[$group] $name"
    echo "  What it does: $explain"
    local answer
    read -r -p "  Remove it? [y/N/Enter = keep] " answer || answer=""
    case "$answer" in
        y | Y)
            if "$@"; then REMOVED+=("$name"); else echo "  failed: $name"; fi
            ;;
        *) KEPT+=("$name") ;;
    esac
}

stop_containers() {
    docker compose -f "$ROOT/compose.yaml" --profile mock --profile simulation --profile external --profile search down
    if docker container inspect "$GUI_CONTAINER" >/dev/null 2>&1; then docker rm -f "$GUI_CONTAINER" >/dev/null; fi
}

remove_photos_in_container() {
    if docker compose --profile simulation ps --status running -q application | grep -q .; then
        docker compose --profile simulation exec -T application rm -rf /ws/agent_photos
    else
        echo "  The application container is not running; its photos are removed with the container."
    fi
}

remove_folder() { rm -rf -- "$1"; }
remove_pycache() { find . -path ./.git -prune -o -path ./.venv -prune -o \( -name __pycache__ -o -name .pytest_cache \) -print0 | xargs -0 rm -rf --; }
remove_volume() { docker volume rm "$1" >/dev/null; }
remove_venv() { rm -rf -- .venv; }
remove_cache() { rm -rf -- "$1"; }

echo "Cleanup of demo data. Each item is asked separately. Enter keeps an item."

ask "Containers" "Stops the workshop containers (mock, simulation, application, gateway, inference, audio, search) and the GUI container. Images are kept." \
    "running workshop containers" stop_containers

if [[ -d data ]]; then
    ask "Mission data" "Deletes ./data: missions, the journal, settings, and PDF reports. Reports may be deliverables: copy them out first." \
        "mission data folder ./data" remove_folder data
fi
if docker volume inspect vlm-workshop-missions >/dev/null 2>&1; then
    ask "Mission data" "Deletes the Docker volume vlm-workshop-missions (mission records inside the containers). This cannot be undone." \
        "mission volume vlm-workshop-missions" remove_volume vlm-workshop-missions
fi
if docker volume inspect vlm-workshop-search-index >/dev/null 2>&1; then
    ask "Search" "Deletes the Docker volume vlm-workshop-search-index (photo vectors). The search service makes it again from the photos." \
        "photo search index volume vlm-workshop-search-index" remove_volume vlm-workshop-search-index
fi
ask "Mission data" "Deletes the photos taken by the robot inside the application container (/ws/agent_photos). Photos are evidence: copy them out first." \
    "robot photos inside the application container" remove_photos_in_container
if [[ -d artifacts ]]; then
    ask "Measurements" "Deletes ./artifacts: resource and spike measurement files that the docs refer to." \
        "measurement folder ./artifacts" remove_folder artifacts
fi
if [[ -d certs ]]; then
    ask "Access" "Deletes ./certs: the HTTPS certificate and key. Recreate them with scripts/runtime/make_certs.sh, and re-trust them on each phone." \
        "TLS certificate folder ./certs" remove_folder certs
fi
if docker volume inspect vlm-workshop-ollama >/dev/null 2>&1; then
    ask "Models" "Deletes the Docker volume vlm-workshop-ollama with the model weights. Shared by all workshop projects; re-download is about 3 GB." \
        "Ollama model volume vlm-workshop-ollama" remove_volume vlm-workshop-ollama
fi
if [[ -d /tmp/fastembed_cache ]]; then
    ask "Caches" "Deletes /tmp/fastembed_cache: the CLIP image-embedding model (about 340 MB). It is downloaded again when needed." \
        "fastembed model cache /tmp/fastembed_cache" remove_cache /tmp/fastembed_cache
fi
if [[ -d "$HOME/.mem0" ]]; then
    ask "Caches" "Deletes ~/.mem0: Mem0's local settings and history. Operator notes stored there are lost." \
        "Mem0 folder ~/.mem0" remove_cache "$HOME/.mem0"
fi
if [[ -d /tmp/claude-1000/mem0_qdrant ]]; then
    ask "Caches" "Deletes the local Qdrant store used by the Mem0 test (scratch data only)." \
        "Mem0 test store /tmp/claude-1000/mem0_qdrant" remove_cache /tmp/claude-1000/mem0_qdrant
fi
if [[ -d .venv ]]; then
    ask "Environment" "Deletes .venv: the project virtualenv with all test packages and the Chromium used for browser tests. Recreate it with scripts/dev/setup_venv.sh." \
        "project virtualenv .venv" remove_venv
fi
ask "Environment" "Deletes Python caches (__pycache__ and .pytest_cache) inside the repository. Rebuilt automatically." \
    "Python caches in the repository" remove_pycache

echo
if (( DRY_RUN )); then echo "Dry run: nothing was removed."; exit 0; fi
echo "Removed: ${REMOVED[*]:-nothing}"
echo "Kept:    ${KEPT[*]:-nothing}"
