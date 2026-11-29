#!/usr/bin/env python3

import json
import logging
import math
import os
import signal
import socket
import threading
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

LOGGER = logging.getLogger("garten-gateway")
TELEMETRY_TOPIC = "garten/pumpe/telemetry"
STATUS_TOPIC = "garten/pumpe/status"
COMMAND_TOPIC = "garten/pumpe/cmd/set"
AVAILABILITY_TOPIC = "garten/pumpe/availability"
BLUETOOTH_TOPIC = "garten/pumpe/gateway/bluetooth"
MAX_LINE_LENGTH = 128


def load_gateway_environment(env_file=None):
    path = Path(env_file) if env_file else Path(__file__).with_name(".env")
    return load_dotenv(dotenv_path=path, override=False)


@dataclass(frozen=True)
class GatewayConfig:
    bluetooth_address: str
    bluetooth_channel: int
    mqtt_host: str
    mqtt_port: int
    mqtt_username: str
    mqtt_password: str
    mqtt_client_id: str

    @classmethod
    def from_environment(cls):
        address = os.environ.get("BLUETOOTH_ADDRESS", "").strip().upper()
        if len(address) != 17 or any(
            len(part) != 2 or not all(c in "0123456789ABCDEF" for c in part)
            for part in address.split(":")
        ):
            raise ValueError("BLUETOOTH_ADDRESS must be a Bluetooth MAC address.")

        username = os.environ.get("MQTT_USERNAME", "")
        print("MQTT_USERNAME:", username)
        password = os.environ.get("MQTT_PASSWORD", "")
        if bool(username) != bool(password):
            raise ValueError("MQTT_USERNAME and MQTT_PASSWORD must be set together.")

        channel = int(os.environ.get("BLUETOOTH_CHANNEL", "1"))
        if not 1 <= channel <= 30:
            raise ValueError("BLUETOOTH_CHANNEL must be between 1 and 30.")

        port = int(os.environ.get("MQTT_PORT", "1883"))
        if not 1 <= port <= 65535:
            raise ValueError("MQTT_PORT must be between 1 and 65535.")

        host = os.environ.get("MQTT_HOST", "127.0.0.1").strip()
        if not host:
            raise ValueError("MQTT_HOST must not be empty.")

        return cls(
            bluetooth_address=address,
            bluetooth_channel=channel,
            mqtt_host=host,
            mqtt_port=port,
            mqtt_username=username,
            mqtt_password=password,
            mqtt_client_id=os.environ.get("MQTT_CLIENT_ID", "garten-linux-gateway"),
        )


class ArduinoLineDecoder:
    def __init__(self):
        self._buffer = bytearray()
        self._discarding_line = False

    def add_data(self, data):
        lines = []
        for byte in data:
            if self._discarding_line:
                if byte == ord("\n"):
                    self._discarding_line = False
                continue

            if byte == ord("\n"):
                lines.append(self._buffer.decode("ascii", errors="replace").rstrip("\r"))
                self._buffer.clear()
            elif len(self._buffer) >= MAX_LINE_LENGTH:
                self._buffer.clear()
                self._discarding_line = True
            else:
                self._buffer.append(byte)
        return lines

    def reset(self):
        self._buffer.clear()
        self._discarding_line = False


def decode_arduino_message(line):
    value = line.strip()
    if value == "STATE:1":
        return STATUS_TOPIC, json.dumps({"relay_on": True}), 1
    if value == "STATE:0":
        return STATUS_TOPIC, json.dumps({"relay_on": False}), 1
    if not value.startswith("DHT:") or value == "DHT:ERR":
        return None

    readings = value[4:].split(",")
    if len(readings) != 2:
        return None
    try:
        temperature = float(readings[0])
        humidity = float(readings[1])
    except ValueError:
        return None
    if (
        not math.isfinite(temperature)
        or not math.isfinite(humidity)
        or not 0 <= temperature <= 50
        or not 0 <= humidity <= 100
    ):
        return None

    payload = json.dumps(
        {"temperature_c": temperature, "humidity_percent": humidity}
    )
    return TELEMETRY_TOPIC, payload, 0


class Gateway:
    def __init__(self, config, mqtt_client, mqtt_module):
        self.config = config
        self.mqtt_client = mqtt_client
        self.mqtt_module = mqtt_module
        self.stop_event = threading.Event()
        self._bluetooth_lock = threading.Lock()
        self._bluetooth_socket = None

        self.mqtt_client.on_connect = self._on_mqtt_connect
        self.mqtt_client.on_disconnect = self._on_mqtt_disconnect
        self.mqtt_client.on_message = self._on_mqtt_message
        self.mqtt_client.will_set(
            AVAILABILITY_TOPIC, payload="offline", qos=1, retain=True
        )
        if config.mqtt_username:
            self.mqtt_client.username_pw_set(
                config.mqtt_username, config.mqtt_password
            )

    def run(self):
        self.mqtt_client.connect(
            self.config.mqtt_host, self.config.mqtt_port, keepalive=30
        )
        self.mqtt_client.loop_start()
        LOGGER.info("MQTT-Client gestartet; verbinde mit %s.", self.config.mqtt_host)

        try:
            self._run_bluetooth_loop()
        finally:
            self._set_bluetooth_socket(None)
            try:
                self.mqtt_client.publish(
                    BLUETOOTH_TOPIC, payload="offline", qos=1, retain=True
                )
                self.mqtt_client.publish(
                    AVAILABILITY_TOPIC, payload="offline", qos=1, retain=True
                )
                self.mqtt_client.disconnect()
            finally:
                self.mqtt_client.loop_stop()

    def stop(self):
        self.stop_event.set()
        with self._bluetooth_lock:
            bluetooth_socket = self._bluetooth_socket
        if bluetooth_socket is not None:
            try:
                bluetooth_socket.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def _on_mqtt_connect(self, client, userdata, flags, reason_code, properties):
        LOGGER.info("MQTT-Benutzername gesetzt: %s", bool(self.config.mqtt_username))
        if reason_code != 0:
            LOGGER.error("MQTT-Verbindung abgelehnt: %s", reason_code)
            return
        LOGGER.info("Mit MQTT-Broker verbunden.")
        client.subscribe(
            COMMAND_TOPIC,
            options=self.mqtt_module.SubscribeOptions(
                qos=1,
                retainAsPublished=True,
                retainHandling=2,
            ),
        )
        client.publish(AVAILABILITY_TOPIC, payload="online", qos=1, retain=True)
        with self._bluetooth_lock:
            bluetooth_is_connected = self._bluetooth_socket is not None
        client.publish(
            BLUETOOTH_TOPIC,
            payload="online" if bluetooth_is_connected else "offline",
            qos=1,
            retain=True,
        )

    def _on_mqtt_disconnect(
        self, client, userdata, disconnect_flags, reason_code, properties
    ):
        if not self.stop_event.is_set():
            LOGGER.warning("MQTT-Verbindung getrennt: %s", reason_code)

    def _on_mqtt_message(self, client, userdata, message):
        if message.topic != COMMAND_TOPIC:
            return
        if message.retain:
            LOGGER.warning("Gespeicherter MQTT-Pumpenbefehl wird verworfen.")
            return
        if message.payload not in (b"0", b"1"):
            LOGGER.warning("Ungültiger MQTT-Pumpenbefehl wird verworfen.")
            return

        with self._bluetooth_lock:
            bluetooth_socket = self._bluetooth_socket
            if bluetooth_socket is None:
                LOGGER.warning("Pumpenbefehl verworfen: Arduino nicht verbunden.")
                return
            try:
                bluetooth_socket.sendall(message.payload)
            except OSError as error:
                LOGGER.error("Bluetooth-Befehl konnte nicht gesendet werden: %s", error)
                return
        LOGGER.info("MQTT-Befehl %s an Arduino gesendet.", message.payload.decode())

    def _run_bluetooth_loop(self):
        while not self.stop_event.is_set():
            bluetooth_socket = None
            try:
                bluetooth_socket = socket.socket(
                    socket.AF_BLUETOOTH,
                    socket.SOCK_STREAM,
                    socket.BTPROTO_RFCOMM,
                )
                bluetooth_socket.settimeout(10.0)
                bluetooth_socket.connect(
                    (self.config.bluetooth_address, self.config.bluetooth_channel)
                )
                bluetooth_socket.settimeout(1.0)
                self._set_bluetooth_socket(bluetooth_socket)
                self._publish_bluetooth_availability("online")
                LOGGER.info(
                    "Mit HC-06 %s verbunden.",
                    self.config.bluetooth_address,
                )
                bluetooth_socket.sendall(b"?")
                self._read_bluetooth(bluetooth_socket)
            except OSError as error:
                if not self.stop_event.is_set():
                    LOGGER.warning("Bluetooth-Verbindung fehlgeschlagen: %s", error)
            finally:
                self._set_bluetooth_socket(None)
                if bluetooth_socket is not None:
                    bluetooth_socket.close()
                if not self.stop_event.is_set():
                    self._publish_bluetooth_availability("offline")
                    self.stop_event.wait(5)

    def _read_bluetooth(self, bluetooth_socket):
        decoder = ArduinoLineDecoder()
        while not self.stop_event.is_set():
            try:
                data = bluetooth_socket.recv(256)
            except socket.timeout:
                continue
            if not data:
                raise ConnectionError("HC-06 hat die Verbindung beendet.")
            for line in decoder.add_data(data):
                self._handle_arduino_line(line)

    def _handle_arduino_line(self, line):
        message = decode_arduino_message(line)
        if message is None:
            if line.strip() != "DHT:ERR":
                LOGGER.warning("Unbekannte oder ungültige Arduino-Zeile: %r", line)
            return
        topic, payload, qos = message
        result = self.mqtt_client.publish(topic, payload, qos=qos, retain=True)
        if result.rc != self.mqtt_module.MQTT_ERR_SUCCESS:
            LOGGER.error("MQTT-Publish auf %s fehlgeschlagen: %s", topic, result.rc)

    def _publish_bluetooth_availability(self, value):
        result = self.mqtt_client.publish(
            BLUETOOTH_TOPIC, payload=value, qos=1, retain=True
        )
        if result.rc != self.mqtt_module.MQTT_ERR_SUCCESS:
            LOGGER.error("Bluetooth-Status konnte nicht veröffentlicht werden.")

    def _set_bluetooth_socket(self, bluetooth_socket):
        with self._bluetooth_lock:
            self._bluetooth_socket = bluetooth_socket


def main():
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    try:
        load_gateway_environment()
        config = GatewayConfig.from_environment()
        import paho.mqtt.client as mqtt

        client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2,
            client_id=config.mqtt_client_id,
            protocol=mqtt.MQTTv5,
        )
        gateway = Gateway(config, client, mqtt)
    except (ImportError, ValueError) as error:
        LOGGER.error("Gateway-Konfiguration ungültig: %s", error)
        return 2

    def request_shutdown(signum, frame):
        LOGGER.info("Beende Gateway (Signal %s).", signum)
        gateway.stop()

    signal.signal(signal.SIGTERM, request_shutdown)
    signal.signal(signal.SIGINT, request_shutdown)

    try:
        gateway.run()
    except (OSError, RuntimeError) as error:
        LOGGER.exception("Gateway wurde unerwartet beendet: %s", error)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
