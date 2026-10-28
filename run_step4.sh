#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

docker run -it --rm \
  --pull never \
  --network none \
  --read-only \
  --tmpfs /tmp:rw,nosuid,nodev,size=64m \
  --cap-drop ALL \
  --security-opt no-new-privileges=true \
  --user "$(id -u):$(id -g)" \
  --pids-limit 64 \
  --memory 512m \
  --cpus 1 \
  -e LANGGRAPH_STRICT_MSGPACK=true \
  -e PYTHONDONTWRITEBYTECODE=1 \
  -v "$PWD/app:/app/app:ro" \
  -v "$PWD/data/local:/app/data/local" \
  -w /app \
  construction-safety:step4 \
  python app/step4.py "$@"