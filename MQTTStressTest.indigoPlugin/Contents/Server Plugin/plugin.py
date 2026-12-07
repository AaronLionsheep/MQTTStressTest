import csv
import os
import threading
import time
import uuid

import indigo  # pyright: ignore[reportMissingImports, reportMissingModuleSource]
import paho.mqtt.client as mqtt
from stress.messages import StressMessage
from stress.results import Receipt, RunSummary

MQTT_CONNECTOR_ID = "com.flyingdiver.indigoplugin.mqtt"
IDLE_TIMEOUT = 10
"""Seconds without a new message, after publishing ends, before a run is finished"""


class Plugin(indigo.PluginBase):
    def __init__(self, pluginId, pluginDisplayName, pluginVersion, pluginPrefs):
        super().__init__(pluginId, pluginDisplayName, pluginVersion, pluginPrefs)
        self.mqtt_plugin = indigo.server.getPlugin(MQTT_CONNECTOR_ID)
        self.wake = threading.Event()
        self.broker_id = None
        """The MQTT Connector broker device that last queued a stress test message"""

        # The current run, if any
        self.run_id = None
        self.run_settings = {}
        self.receipts: list[Receipt] = []
        self.sent = 0
        self.publish_start = self.publish_end = 0.0
        self.publish_done = threading.Event()
        self.stop_publishing = threading.Event()
        self.last_activity = 0.0

    def startup(self):
        if not self.mqtt_plugin:
            self.logger.error("The MQTT Connector plugin is required.")
        indigo.server.subscribeToBroadcast(
            MQTT_CONNECTOR_ID, f"{MQTT_CONNECTOR_ID}-message_queued", "message_handler"
        )

    def message_handler(self, notification):
        """Wake the concurrent thread when the MQTT Connector queues a stress test message."""
        if notification["message_type"] == self.pluginPrefs.get(
            "message-type", "perftest"
        ):
            self.broker_id = int(notification["brokerID"])
            self.wake.set()

    def runConcurrentThread(self):
        try:
            while True:
                # Wait on an event instead of polling so the fetch delay doesn't hide latency changes
                self.wake.wait(1.0)
                self.wake.clear()
                self.fetch_messages()
                if self.run_id and self.publish_done.is_set():
                    received = len({r.seq for r in self.receipts})
                    if (
                        received >= self.sent
                        or time.monotonic() - self.last_activity > IDLE_TIMEOUT
                    ):
                        self.finish_run()
                self.sleep(0.001)  # Raises StopThread when the plugin is stopping
        except self.StopThread:
            self.stop_publishing.set()

    def fetch_messages(self):
        """Fetch queued messages from the MQTT Connector the same way ShellyNGMQTT does."""
        if self.broker_id is None:
            return
        props = {"message_type": self.pluginPrefs.get("message-type", "perftest")}
        while True:
            data = self.mqtt_plugin.executeAction(
                "fetchQueuedMessage",
                deviceId=self.broker_id,
                props=props,
                waitUntilDone=True,
            )
            if data is None:
                return
            received = time.monotonic()
            message = StressMessage.decode(data["payload"])
            if message is None or message.run != self.run_id:
                continue
            self.receipts.append(
                Receipt(seq=message.seq, sent=message.sent, received=received)
            )
            self.last_activity = received

    #
    # Running a test
    #

    def start_test(self, values_dict, menu_item_id):
        """Validate the test settings and start publishing."""
        errors = indigo.Dict()
        settings = {}
        for key, minimum in (
            ("rate", 1),
            ("count", 1),
            ("payload-size", 0),
            ("qos", 0),
        ):
            value = values_dict.get(key, "").strip()
            if not value.isdigit() or int(value) < minimum:
                errors[key] = f"Enter a whole number of at least {minimum}."
            else:
                settings[key] = int(value)
        if settings.get("qos", 0) > 2:
            errors["qos"] = "QoS must be 0, 1 or 2."
        if self.run_id:
            errors["showAlertText"] = "A test is already running. Stop it first."
        if not self.pluginPrefs.get("host"):
            errors["showAlertText"] = (
                "Set the MQTT broker in the plugin's settings first."
            )
        if errors:
            return False, values_dict, errors
        settings["label"] = values_dict.get("label", "").strip()

        self.run_id = uuid.uuid4().hex[:8]
        self.run_settings = settings
        self.receipts = []
        self.sent = 0
        self.publish_done.clear()
        self.stop_publishing.clear()
        threading.Thread(
            target=self.publish, args=(self.run_id, settings), daemon=True
        ).start()
        self.logger.info(
            f"Started run {self.run_id} {settings['label']!r}: {settings['count']} messages at {settings['rate']}/s, "
            f"{settings['payload-size']} bytes, QoS {settings['qos']}"
        )
        return True

    def stop_test(self):
        """Stop publishing; the run finishes once the remaining messages arrive or time out."""
        if not self.run_id:
            self.logger.info("No test is running.")
            return
        self.stop_publishing.set()
        self.logger.info(f"Stopping run {self.run_id}")

    def publish(self, run_id, settings):
        """Publish the run's messages at a steady rate, from its own MQTT client."""
        client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2, client_id=f"indigo-stress-{run_id}"
        )
        if self.pluginPrefs.get("username"):
            client.username_pw_set(
                self.pluginPrefs["username"], self.pluginPrefs.get("password") or None
            )
        topic = f"{self.pluginPrefs.get('topic-prefix', 'perftest')}/{run_id}"
        self.publish_start = self.publish_end = time.monotonic()
        try:
            client.connect(
                self.pluginPrefs["host"], int(self.pluginPrefs.get("port") or 1883)
            )
            client.loop_start()
            info = None
            self.publish_start = time.monotonic()
            for seq in range(settings["count"]):
                if self.stop_publishing.is_set():
                    break
                # Schedule from the start time so a slow publish doesn't lower the rate
                delay = self.publish_start + seq / settings["rate"] - time.monotonic()
                if delay > 0:
                    time.sleep(delay)
                payload = StressMessage(
                    run=run_id, seq=seq, sent=time.monotonic()
                ).encode(settings["payload-size"])
                info = client.publish(topic, payload, qos=settings["qos"])
                self.sent = seq + 1
            self.publish_end = time.monotonic()
            if info is not None:
                info.wait_for_publish(timeout=30)
        except Exception:
            self.logger.exception(f"Run {run_id}: publishing failed")
        finally:
            client.disconnect()
            client.loop_stop()
            self.last_activity = time.monotonic()
            self.publish_done.set()

    def finish_run(self):
        """Log the run's summary and write its results to CSV files."""
        summary = RunSummary.from_receipts(
            self.sent, self.receipts, self.publish_start, self.publish_end
        )

        def ms(value):
            return "n/a" if value is None else f"{value:.1f} ms"

        self.logger.info(
            f"Run {self.run_id} finished: sent {summary.sent} at {summary.publish_rate:.1f}/s, "
            f"received {summary.received} at {summary.throughput:.1f}/s, missing {summary.missing}, "
            f"duplicates {summary.duplicates}, out of order {summary.out_of_order}, drain {summary.drain_s:.2f} s"
        )
        self.logger.info(
            f"Run {self.run_id} latency: p50 {ms(summary.p50_ms)}, p95 {ms(summary.p95_ms)}, "
            f"p99 {ms(summary.p99_ms)}, max {ms(summary.max_ms)}"
        )

        folder = self.pluginPrefs.get("results-folder") or os.path.join(
            indigo.server.getLogsFolderPath(self.pluginId), "results"
        )
        try:
            os.makedirs(folder, exist_ok=True)
            started = time.strftime("%Y%m%d-%H%M%S")
            with open(
                os.path.join(folder, f"{started}-{self.run_id}-messages.csv"),
                "w",
                newline="",
            ) as f:
                writer = csv.writer(f)
                writer.writerow(["seq", "latency_ms"])
                writer.writerows([r.seq, f"{r.latency_ms:.3f}"] for r in self.receipts)

            # One summary file for all runs, so variants are easy to compare
            summary_path = os.path.join(folder, "summary.csv")
            row = {
                "finished": time.strftime("%Y-%m-%d %H:%M:%S"),
                "run": self.run_id,
                **self.run_settings,
                **vars(summary),
            }
            is_new = not os.path.exists(summary_path)
            with open(summary_path, "a", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=list(row))
                if is_new:
                    writer.writeheader()
                writer.writerow(row)
            self.logger.info(f"Run {self.run_id} results written to {folder}")
        except OSError:
            self.logger.exception(
                f"Run {self.run_id}: unable to write results to {folder}"
            )
        self.run_id = None

    #
    # UI
    #

    def validatePrefsConfigUi(self, values_dict):
        errors = indigo.Dict()
        if not values_dict.get("host", "").strip():
            errors["host"] = "Enter the broker's host name or IP address."
        port = values_dict.get("port", "").strip()
        if not port.isdigit() or not 0 < int(port) < 65536:
            errors["port"] = "Enter a port from 1 to 65535."
        if not values_dict.get("message-type", "").strip():
            errors["message-type"] = (
                "Enter the message type the MQTT Connector trigger queues."
            )
        if errors:
            return False, values_dict, errors
        return True, values_dict
