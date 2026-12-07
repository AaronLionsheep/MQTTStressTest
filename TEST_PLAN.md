# Test plan: connector variants B, C and D

This plan measures each proposed MQTT Connector change on its own, on both the Indigo server and a remote client, using the fork's `perf/timing-probes` branch. That branch contains variants B, C and D plus the timing probes, so every variant is a settings change and no reinstalling is needed between runs. Findings so far are in [ROADMAP.md](ROADMAP.md).

## Questions to answer

1. How much server time does each step of the connector's message handling take, and how much does B save on the server? (Phase 1)
2. How much does skipping `indigo.trigger.execute` for queue-only triggers (D) save? (Phase 2)
3. How much did the second broker device fetch cost, which C removes? (Phase 3)
4. Does `updateStatesOnServer` still cost anything when the values haven't changed? (Phase 4)
5. Why does one state change a second still cost the client half a core? Does it depend on what the client is showing? (Phase 5)
6. With B and D both on, what rate can the connector handle before latency climbs or messages are lost? (Phase 6)
7. With real household traffic, how often does the connector's `deviceUpdated` run for other plugins' devices, and what does it cost (candidate E)? (Phase 7)

## Setup (once)

1. In `../Indigo-MQTT`, check out `perf/timing-probes` and double-click `MQTT Connector.indigoPlugin` to install it over the current connector. Broker devices and triggers carry over.
2. In the connector's plugin settings, turn on **Log message handling timing** and set **Update broker last topic/payload states** to **On every message**.
3. Open the `perftest` Topic Component Match trigger and confirm **Run Trigger Actions** is on (the default).
4. Find the process IDs to watch on the server: `ps -axo pid,command | grep -E "IndigoServer|IndigoPluginHost" | grep -v grep`. Note IndigoServer, the plugin host whose command line contains `MQTT Connector.indigoPlugin`, and the one containing `MQTTStressTest.indigoPlugin`.
5. On the server, watch them with `top -stats pid,cpu,command -pid <server> -pid <connector> -pid <stress test>`. On the client machine, watch the Indigo client with `top -stats pid,cpu,command -pid <client>` or Activity Monitor.
6. Pick one client window layout for every run except phase 5 (for example the main window on the device list, broker device not selected), and don't change it between runs.

## Each run

1. Choose **Plugins → MQTT Connector → Log Message Timing Summary** to start a fresh summary (ignore what it logs).
2. Start the stress test with the label, rate, count and payload from the tables below. QoS is 0 for every run. Always fill in the label.
3. About 10 seconds in, note the steady CPU of the client, IndigoServer, the connector's plugin host and the stress test's plugin host.
4. When the run's results are logged, choose **Log Message Timing Summary** again. That summary covers exactly this run.
5. Wait about 30 seconds for CPU to settle before the next run.

Each run is 30 seconds, so the count is rate × 30.

## Phase 0: check the fork matches stock

Settings: states **On every message**, Run Trigger Actions **on**.

| Label | Rate | Count | Payload | Compare with |
|---|---|---|---|---|
| `P0-always` | 5 | 150 | 200 | Stock: client 104%, p50 14.7 ms |

If the client CPU and latency are far from stock, stop and report before going on: the probes or C changed something.

## Phase 1: variant B, with server-side timing

Settings: Run Trigger Actions **on**. Do each setting three times so the medians can be compared.

| Label | States setting | Rate | Count | Payload |
|---|---|---|---|---|
| `B-always-1`, `-2`, `-3` | On every message | 5 | 150 | 200 |
| `B-throttle-1`, `-2`, `-3` | At most once a second | 5 | 150 | 200 |
| `B-never-1`, `-2`, `-3` | Never | 5 | 150 | 200 |

Look at: `updateStatesOnServer` mean and count, `deviceUpdated (own)` count (the connector's own state changes coming back to it), `message total` mean, and server CPU.

## Phase 2: variant D

Settings: states **Never**, so D is measured without B's cost hiding it. Change **Run Trigger Actions** on the `perftest` trigger between runs.

| Label | Run Trigger Actions | Rate | Count | Payload |
|---|---|---|---|---|
| `D-on-50` | On | 50 | 1500 | 200 |
| `D-off-50` | Off | 50 | 1500 | 200 |
| `D-off-5` | Off | 5 | 150 | 200 |

Compare `D-off-5` with `B-never-*`, and `D-off-50` with `D-on-50`. Look at: `trigger.execute` mean and count (absent when off), `message total` mean, server and connector plugin host CPU, latency.

## Phase 3: variant C

No extra runs. C is always on, so read the `broker device fetch` mean from the phase 1 and 2 summaries: that is about what the removed second fetch cost per message.

## Phase 4: unchanged state values

Settings: states **On every message**, Run Trigger Actions **on**. With 600-byte payloads and a single topic, the connector sends the same `last_topic` and `last_payload` values every time.

| Label | Rate | Count | Payload |
|---|---|---|---|
| `P4-always-600` | 5 | 150 | 600 |

Compare `updateStatesOnServer` mean and the `deviceUpdated (own)` count with `B-always-*`. If the update still takes as long but `deviceUpdated (own)` drops to near zero, Indigo does the round trip but skips sending unchanged values.

## Phase 5: client display and the throttle cost

Settings: states **At most once a second**, Run Trigger Actions **on**. Change only what the client shows.

| Label | Client window | Rate | Count | Payload |
|---|---|---|---|---|
| `P5-selected` | Broker device selected in the device list, its states visible | 5 | 150 | 200 |
| `P5-triggers` | Main window on Triggers, no device list showing | 5 | 150 | 200 |
| `P5-hidden` | Indigo client minimized or hidden | 5 | 150 | 200 |

Only client CPU matters here. If it changes with what's showing, the cost is the client redrawing, which is worth reporting to Indigo.

## Phase 6: capacity with B and D

Settings: states **Never**, Run Trigger Actions **off**. Stop at the first rate where messages go missing, drain time passes 1 second, or the system feels sluggish.

| Label | Rate | Count | Payload |
|---|---|---|---|
| `P6-10` | 10 | 300 | 200 |
| `P6-25` | 25 | 750 | 200 |
| `P6-50` | 50 | 1500 | 200 |
| `P6-100` | 100 | 3000 | 200 |

At high rates the stress test plugin publishes and receives in one process, so check its plugin host CPU: if it is near 100%, the limit is the test plugin, not the connector.

## Phase 7: real traffic (candidate E)

No stress test. With your normal settings and household activity:

1. Choose **Log Message Timing Summary** to start.
2. Leave Indigo running normally for 10 minutes.
3. Choose **Log Message Timing Summary** again.

Look at: `deviceUpdated (other)` count and mean (each call fetches every broker device from the server, even if nothing is published), and `message total` for real Shelly messages.

## What to send back

For each run, paste:

- The stress test's three log lines (started, finished, latency)
- The timing summary logged right after it
- CPU: client, IndigoServer, connector plugin host, stress test plugin host

The stress test also writes every run to `summary.csv` in its results folder, which can be shared as is.

## Afterwards

Set the connector back to the settings you want to live with (for example states **Never** or **At most once a second**), and turn off **Log message handling timing**. To return to stock behavior entirely, set states to **On every message** and Run Trigger Actions on, or reinstall the upstream release.

Phases 0 to 6 are 21 runs, about 25 minutes with pauses; phase 7 adds 10 minutes.
