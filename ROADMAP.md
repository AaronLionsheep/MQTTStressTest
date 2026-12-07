# Roadmap

This plugin exists to measure how much the [MQTT Connector](https://github.com/FlyingDiver/Indigo-MQTT) plugin's per-message work costs Indigo, so proposed changes to the connector can be backed by numbers. Update this file as items are finished or plans change.

## Background

For every received MQTT message, the connector (as of the version read in December 2026):

1. Fetches the broker device twice: `indigo.devices[...]` in `mqtt_broker.py` `on_message` and again in `plugin.py` `processReceivedMessage`.
2. Updates the broker's `last_topic` and `last_payload` states with `updateStatesOnServer`, unconditionally. Payloads of 512 bytes or more are stored as `...`. Each update goes to every Indigo client and every plugin that called `indigo.devices.subscribeToChanges()`.
3. Calls `indigo.trigger.execute(trigger)` for every matching trigger, including `topicMatch` triggers that only queue messages.
4. Queues the message and sends the `message_queued` broadcast; consumers then call `fetchQueuedMessage` until the queue is empty.

The connector itself calls `indigo.devices.subscribeToChanges()` (to publish device changes), so each of its own broker state updates comes back to it as a `deviceUpdated` call that it discards.

## Done

- [x] Phase 1: minimal plugin. A paho-mqtt publisher thread sends numbered, timestamped messages at a set rate. The plugin receives them through the connector's queue the same way ShellyNGMQTT does, and writes latency percentiles, throughput, drain time, and missing, duplicate and out-of-order counts to `summary.csv` and a per-run messages CSV.
- [x] Tested phase 1 in Indigo against the stock connector (December 2026): the plugin installs, runs and reports results.

## Findings

### Summary

- The connector's `last_topic` / `last_payload` state updates on every received message are the main per-message cost. At only 5 messages/s with small payloads they keep a remote Indigo client at about 105% CPU (one full core) and the Indigo server machine at 50–60%.
- Turning the updates off (variant B, "Never") brings the client back to its 5–10% background and the server under 1%, and cuts p50 latency from 13.3 ms to 8.4 ms and p99 from 50.6 ms to 19.0 ms.
- Throttling to one update a second per broker still costs the client 50–60% CPU, so the Indigo client spends far more on each device state change than its size suggests. That may be worth reporting to Indigo separately.
- Without state updates, the rest of the connector's per-message work (triggers, queueing, fetches) doesn't load the client even at 50 messages/s. It adds some server latency (p50 8.8 ms at 5/s to 21.7 ms at 50/s); its server CPU cost, and so the value of variants C and D, is still unmeasured.
- Delivery was complete in every run: no missing, duplicate or out-of-order messages up to 50 messages/s.
- Real Shelly traffic arrives on many topics with mostly small payloads, so it changes these states on every message and pays the full cost.

### Details

- December 2026, stock connector: a remote Indigo client peaked above 100% CPU during a run of 25 messages at 5 messages/s with 200-byte payloads. This plugin writes no device states or variables and logs nothing per message, so the client load comes from the connector's per-message work, most likely the `last_topic` / `last_payload` state updates sent to every client.
- The same run with 600-byte payloads cut the client CPU a lot and halved latency (p50 14.1 ms → 7.6 ms, p99 27.5 ms → 14.6 ms). Each run publishes to one topic, so with payloads of 512 bytes or more neither `last_topic` nor `last_payload` changes after the first message, and there is little or nothing to send to clients. With 200-byte payloads `last_payload` changes every message. This points to state changes reaching clients as the main cost, on both the server and the clients. Real Shelly traffic arrives on many topics with mostly small payloads, so it behaves like the 200-byte case.
- Longer runs, stock connector, QoS 0:

  | Run | Remote client CPU (steady) | p50 | p95 | p99 | max | Missing |
  |---|---|---|---|---|---|---|
  | 200 bytes, 5/s, 150 messages | 104% | 14.7 ms | 24.6 ms | 61.2 ms | 67.2 ms | 0 |
  | 600 bytes, 5/s, 150 messages | 5–15% (normal background) | 8.8 ms | 13.6 ms | 20.6 ms | 62.6 ms | 0 |
  | 200 bytes, 10/s, 100 messages | 105% | 25.3 ms | 40.2 ms | 46.3 ms | 56.8 ms | 0 |
  | 600 bytes, 10/s, 300 messages | 6–10% | 12.4 ms | 18.4 ms | 24.7 ms | 32.7 ms | 0 |
  | 600 bytes, 25/s, 750 messages | 6–10% | 15.2 ms | 30.9 ms | 50.1 ms | 64.6 ms | 0 |
  | 600 bytes, 50/s, 1500 messages | 6–10% | 21.7 ms | 45.2 ms | 55.2 ms | 63.5 ms | 0 |

  At just 5 messages/s, a state change on every message keeps a remote Indigo client fully busy on one core. Without the changes the client stays at its idle level. Doubling the rate to 10/s leaves the client at about one core (it is saturated and falls behind rather than using more) and raises the server-side p50 latency from 14.7 ms to 25.3 ms, so the per-message state update cost also grows with rate on the server. Delivery stayed complete.

  Without state changes, the client stays at its background level even at 50/s, ten times the rate that saturated it with state changes. So the client load comes entirely from the state changes, and turning them off (variant B) is the change that matters for clients. The rest of the connector's per-message work (triggers, queueing, fetches) costs something on the server, with p50 latency rising from 8.8 ms at 5/s to 21.7 ms at 50/s, but 50/s without state changes is still faster than 10/s with them (25.3 ms). These runs didn't record IndigoServer or plugin host CPU, so the server-side size of variants C and D is still unmeasured. Some of the latency growth may also come from this plugin publishing and receiving in the same process.
- Variant B (`perf/broker-state-updates`), 200 bytes, 5/s, 150 messages, QoS 0, with the Indigo client and server on separate machines:

  | Setting | Client CPU | Server CPU | p50 | p95 | p99 | max | Missing |
  |---|---|---|---|---|---|---|---|
  | On every message | 105% | 50–60% | 13.3 ms | 29.4 ms | 50.6 ms | 50.9 ms | 0 |
  | At most once a second | 50–60% | 10% | 9.6 ms | 22.7 ms | 51.3 ms | 86.5 ms | 0 |
  | Never | 5–10% | under 1% | 8.4 ms | 14.5 ms | 19.0 ms | 20.5 ms | 0 |

  Turning the updates off brings the client back to background and the server close to idle, which confirms the broker state updates as the cause on both machines. Throttling to one update a second still costs the client half a core, so each state change costs the client far more than its size suggests. That points to how the Indigo client handles device state changes, which may be worth reporting to Indigo separately. With "Never", latency matches the 600-byte stock runs.

## Next

- [ ] Run [TEST_PLAN.md](TEST_PLAN.md) against the `perf/timing-probes` branch to measure variants B, C and D on the server and client.
- [ ] Option to spread messages over several topics (for example `perftest/<run id>/<n>`), so `last_topic` changes every message as it does with real traffic, and payloads of 512 bytes or more can be tested with changing states.
- [ ] Phase 2: change-counting mode. Optionally call `indigo.devices.subscribeToChanges()` and count `deviceUpdated` calls per MQTT message, to measure the fan-out from the broker state updates directly. Keep it off by default, because subscribing makes this plugin one more receiver of the overhead it measures.
- [ ] Phase 2: full ShellyNGMQTT pipeline. Publish Shelly-format status messages to ShellyNGMQTT test devices with fake addresses (for example `perftest-01`) and timestamp their state changes through `deviceUpdated`, to measure MQTT → connector → ShellyNGMQTT → device state.
- [ ] External sampler script for CPU (IndigoServer, Indigo client, the connector's and ShellyNGMQTT's IndigoPluginHost processes) and client network bytes (`nettop`), writing a CSV that lines up with `summary.csv` by time and label.
- [ ] Optional external publisher script for high-rate runs, so publishing doesn't share a process and GIL with the receiver.

## Connector variants to compare

Patch a development copy of the connector behind plugin preferences so variants can be switched without code edits. The development copy is the fork [AaronLionsheep/Indigo-MQTT](https://github.com/AaronLionsheep/Indigo-MQTT), cloned next to this project as `../Indigo-MQTT`, with one branch per change.

- [x] B: branch `perf/broker-state-updates` adds the plugin preference **Update broker last topic/payload states** (on every message, at most once a second per broker, or never). Tested in Indigo (December 2026, see Findings).
- [x] C: branch `perf/reuse-broker-device`, stacked on B, passes the broker device each broker already fetched into `processReceivedMessage` instead of fetching it again. Always on; not yet tested in Indigo.
- [x] D: branch `perf/skip-queue-trigger-execute`, stacked on C, adds **Run Trigger Actions** to Topic Component Match triggers that queue messages. Turning it off skips `indigo.trigger.execute` for that trigger; triggers saved before the option existed keep running. Not yet tested in Indigo.
- [x] Probes: branch `perf/timing-probes`, stacked on D, adds the plugin preference **Log message handling timing**. While on, **Plugins → MQTT Connector → Log Message Timing Summary** logs count, mean, max and total time since the last summary for the broker device fetch, the whole message, `updateStatesOnServer`, `queueMessage`, `trigger.execute`, and `deviceUpdated` calls (split into the connector's own devices and others). Not meant for the upstream pull request. Install this branch to test any combination of B and D.

- **A (stock):** unchanged
- **B:** no `last_topic` / `last_payload` state updates (or throttled to at most once a second per broker)
- **C:** B, plus the broker device passed into `processReceivedMessage` instead of fetched twice
- **D:** C, plus no `indigo.trigger.execute` for `topicMatch` triggers that only queue messages

For each variant, run at several rates (for example 1×, 5× and 10× real Shelly traffic), with payloads both under and over 512 bytes, 3 runs each, and compare medians.

## Afterwards

- [ ] Write up the results and open an issue or pull request on FlyingDiver/Indigo-MQTT proposing the changes the numbers support.

## Known limitations

- Latency includes this plugin's own fetch path: it waits on an event set by the broadcast, then calls `fetchQueuedMessage` until the queue is empty. ShellyNGMQTT instead polls every 0.1 s, so its real latency is higher by up to 100 ms.
- The plugin can't see client CPU or network use; those need external sampling.
- Only plugin-independent logic (`stress/messages.py`, `stress/results.py`) has unit tests. `plugin.py` needs Indigo, and could be tested with [pytest-indigo](https://github.com/AaronLionsheep/pytest-indigo) once it supports the needed parts of the API.
