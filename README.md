# MQTT Stress Test

An Indigo plugin that measures how fast MQTT messages get through the [MQTT Connector](https://github.com/FlyingDiver/Indigo-MQTT) plugin to a consumer plugin. It publishes numbered, timestamped messages at a steady rate and receives them the same way ShellyNGMQTT does: through the connector's `message_queued` broadcast and `fetchQueuedMessage` action. Each run reports latency percentiles, throughput, drain time, and missing, duplicate and out-of-order messages.

It measures delivery only. Measure CPU (IndigoServer, the Indigo client, the plugin hosts) and client network traffic separately with `top` and `nettop` during runs.

## Setup

1. Install the plugin. Indigo installs `paho-mqtt` from `requirements.txt`.
2. In the plugin's settings, enter the MQTT broker the messages are published to. Use the same broker the MQTT Connector broker device connects to.
3. On the MQTT Connector broker device, subscribe to `perftest/#` (or `<topic prefix>/#` if you changed it).
4. In Indigo, create an MQTT Connector **Topic Component Match** trigger for that broker with the components `Match: perftest`, `Any`, `End`, turn on **Queue Message**, and set the message type to `perftest`. Don't add actions to it.

## Running a test

Choose **Plugins → MQTT Stress Test → Start Stress Test...**, enter a label for the variant you're testing, the rate, message count, payload size and QoS, and click **Start**. **Stop Stress Test** stops publishing early.

A run finishes when every message has arrived, or 10 seconds after publishing ends without a new message. The summary is logged, and two files are written to the results folder (by default `results` in the plugin's logs folder):

- `summary.csv`: one row per run, for comparing variants
- `<time>-<run id>-messages.csv`: the latency of every received message

The connector stores payloads under 512 bytes in its broker device's `last_payload` state and `...` for larger ones, so test both sides of that size.

## Development

Tools live in a conda environment:

```sh
conda env create -f environment.yml
conda run -n mqttstresstest-dev pytest
conda run -n mqttstresstest-dev ruff check
conda run -n mqttstresstest-dev ruff format
```

`requirements.in` lists the packages the plugin imports. `requirements.txt` is generated from it; after changing `requirements.in`, run `conda run -n mqttstresstest-dev scripts/compile-requirements.sh` and then `conda env update -f environment.yml --prune`.
