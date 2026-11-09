#!/usr/bin/env bash
# show_logs.sh
# Prints logs for qot_paper_app accumulated since its latest launch/restart,
# then immediately exits and returns control to the shell prompt.
# Pass -f or --follow to stream logs continuously if desired.

set -euo pipefail

CONTAINER_NAME="qot_paper_app"

# Check if container exists and is running
IS_RUNNING=$(docker inspect -f '{{.State.Running}}' "$CONTAINER_NAME" 2>/dev/null || echo "false")

if [ "$IS_RUNNING" != "true" ]; then
    echo "Container '$CONTAINER_NAME' is not currently running."
    echo "Start it with: docker compose up -d"
    exit 1
fi

# Get start timestamp of the current running container instance
STARTED_AT=$(docker inspect -f '{{.State.StartedAt}}' "$CONTAINER_NAME")

# Check if follow mode is requested
FOLLOW_ARG=""
if [ "${1:-}" = "-f" ] || [ "${1:-}" = "--follow" ]; then
    FOLLOW_ARG="-f"
    echo "=== Streaming logs for $CONTAINER_NAME (Started At: $STARTED_AT) - Press Ctrl+C to exit ==="
else
    echo "=== Current launch logs for $CONTAINER_NAME (Started At: $STARTED_AT) ==="
fi

# Print/stream logs strictly since the current container's startup time
if [ -n "$FOLLOW_ARG" ]; then
    docker logs -f --since "$STARTED_AT" "$CONTAINER_NAME"
else
    docker logs --since "$STARTED_AT" "$CONTAINER_NAME"
fi
