import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from garten_gateway import (
    ArduinoLineDecoder,
    COMMAND_TOPIC,
    Gateway,
    GatewayConfig,
    MAX_LINE_LENGTH,
    STATUS_TOPIC,
    TELEMETRY_TOPIC,
    decode_arduino_message,
    load_gateway_environment,
)


class FakePublishResult:
    rc = 0


class FakeMqttModule:
    MQTT_ERR_SUCCESS = 0

    class SubscribeOptions:
        def __init__(self, **kwargs):
            self.options = kwargs


class FakeMqttClient:
    def __init__(self):
        self.published = []
        self.subscribed = []

    def will_set(self, *args, **kwargs):
        pass

    def username_pw_set(self, *args):
        pass

    def publish(self, *args, **kwargs):
        self.published.append((args, kwargs))
        return FakePublishResult()

    def subscribe(self, *args, **kwargs):
        self.subscribed.append((args, kwargs))


class FakeBluetoothSocket:
    def __init__(self):
        self.sent = []

    def sendall(self, payload):
        self.sent.append(payload)


def make_gateway():
    config = GatewayConfig(
        bluetooth_address="AA:BB:CC:DD:EE:FF",
        bluetooth_channel=1,
        mqtt_host="localhost",
        mqtt_port=1883,
        mqtt_username="",
        mqtt_password="",
        mqtt_client_id="test-gateway",
    )
    client = FakeMqttClient()
    return Gateway(config, client, FakeMqttModule), client


class EnvironmentLoadingTests(unittest.TestCase):
    def test_loads_values_from_env_file(self):
        with tempfile.TemporaryDirectory() as directory:
            env_file = Path(directory) / ".env"
            env_file.write_text(
                "BLUETOOTH_ADDRESS=AA:BB:CC:DD:EE:FF\nMQTT_HOST=broker.local\n",
                encoding="utf-8",
            )
            with patch.dict(os.environ, {}, clear=True):
                self.assertTrue(load_gateway_environment(env_file))
                config = GatewayConfig.from_environment()

        self.assertEqual(config.bluetooth_address, "AA:BB:CC:DD:EE:FF")
        self.assertEqual(config.mqtt_host, "broker.local")

    def test_existing_process_environment_overrides_env_file(self):
        with tempfile.TemporaryDirectory() as directory:
            env_file = Path(directory) / ".env"
            env_file.write_text(
                "BLUETOOTH_ADDRESS=AA:BB:CC:DD:EE:FF\n",
                encoding="utf-8",
            )
            with patch.dict(
                os.environ,
                {"BLUETOOTH_ADDRESS": "11:22:33:44:55:66"},
                clear=True,
            ):
                load_gateway_environment(env_file)
                config = GatewayConfig.from_environment()

        self.assertEqual(config.bluetooth_address, "11:22:33:44:55:66")


class ArduinoLineDecoderTests(unittest.TestCase):
    def test_decodes_complete_lines_across_packets(self):
        decoder = ArduinoLineDecoder()
        self.assertEqual(decoder.add_data(b"STA"), [])
        self.assertEqual(decoder.add_data(b"TE:1\r\nDHT:23.0,56.0\n"), [
            "STATE:1",
            "DHT:23.0,56.0",
        ])

    def test_discards_oversized_line_until_newline(self):
        decoder = ArduinoLineDecoder()
        self.assertEqual(decoder.add_data(b"x" * (MAX_LINE_LENGTH + 1)), [])
        self.assertEqual(decoder.add_data(b"ignored\nSTATE:0\n"), ["STATE:0"])


class ArduinoMessageTests(unittest.TestCase):
    def test_encodes_confirmed_relay_state(self):
        self.assertEqual(
            decode_arduino_message("STATE:1"),
            (STATUS_TOPIC, '{"relay_on": true}', 1),
        )

    def test_encodes_valid_telemetry(self):
        self.assertEqual(
            decode_arduino_message("DHT:23.0,56.0"),
            (
                TELEMETRY_TOPIC,
                '{"temperature_c": 23.0, "humidity_percent": 56.0}',
                0,
            ),
        )

    def test_rejects_invalid_sensor_values_and_lines(self):
        for line in (
            "DHT:ERR",
            "DHT:nan,20",
            "DHT:23,101",
            "DHT:23",
            "STATE:2",
        ):
            with self.subTest(line=line):
                self.assertIsNone(decode_arduino_message(line))


class MqttCommandTests(unittest.TestCase):
    def test_subscribes_without_replaying_retained_commands(self):
        gateway, client = make_gateway()

        gateway._on_mqtt_connect(client, None, None, 0, None)

        self.assertEqual(client.subscribed[0][0], (COMMAND_TOPIC,))
        self.assertEqual(
            client.subscribed[0][1]["options"].options,
            {"qos": 1, "retainAsPublished": True, "retainHandling": 2},
        )

    def test_forwards_only_nonretained_zero_or_one_commands(self):
        gateway, _ = make_gateway()
        bluetooth = FakeBluetoothSocket()
        gateway._set_bluetooth_socket(bluetooth)

        for payload, retained in ((b"1", False), (b"0", False), (b"1", True), (b"2", False)):
            message = type(
                "Message",
                (),
                {"topic": COMMAND_TOPIC, "payload": payload, "retain": retained},
            )()
            gateway._on_mqtt_message(None, None, message)

        self.assertEqual(bluetooth.sent, [b"1", b"0"])

    def test_does_not_queue_commands_without_bluetooth(self):
        gateway, _ = make_gateway()
        message = type(
            "Message",
            (),
            {"topic": COMMAND_TOPIC, "payload": b"1", "retain": False},
        )()
        gateway._on_mqtt_message(None, None, message)


if __name__ == "__main__":
    unittest.main()
