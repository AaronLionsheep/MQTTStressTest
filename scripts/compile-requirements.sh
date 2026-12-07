#!/usr/bin/env bash
# Regenerate the plugin's requirements.txt lockfile from requirements.in for Apple Silicon and Intel Macs.
# Extra arguments are passed to uv, for example --upgrade or --upgrade-package paho-mqtt.
# Run from the Server Plugin directory so uv writes a header without the space in the path.
set -euo pipefail

cd "$(dirname "$0")/../MQTTStressTest.indigoPlugin/Contents/Server Plugin"
uv pip compile requirements.in --universal --python-version=3.11 --output-file=requirements.txt "$@"
