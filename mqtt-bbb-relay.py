#!/usr/bin/env python3
"""
Home Assistant MQTT Discovery: advertise a "light" entity and mirror ON/OFF to another MQTT topic.

- Connects to an MQTT broker (optional username/password and TLS).
- Publishes Home Assistant discovery config for an MQTT Light.
- Publishes availability (online) and initial state.
- Subscribes to the light command topic (ON/OFF).
- When commanded ON/OFF, publishes state back to HA AND mirrors ON/OFF to a configurable mirror topic.

Requirements:
  pip install paho-mqtt
"""

import json
import ssl
import time
from dataclasses import dataclass
from typing import Optional

import paho.mqtt.client as mqtt


@dataclass
class MqttSettings:
    host: str = "192.168.178.210"
    port: int = 1883
    username: Optional[str] = None
    password: Optional[str] = None
    client_id: str = "mqtt-bbb-relay"
    keepalive: int = 60

    # TLS
    use_tls: bool = False
    cafile: Optional[str] = None  # path to CA cert, or None to use system
    insecure: bool = False        # True skips hostname verification (not recommended)

@dataclass
class LightEntity:
    # Home Assistant discovery identity
    node_id: str = "demo_node"
    object_id: str = "demo_light"
    name: str = "Demo Light"

    # Home Assistant MQTT Discovery prefix
    discovery_prefix: str = "homeassistant"

    # Topics for the MQTT light
    availability_topic: str = "demo/light/availability"
    state_topic: str = "demo/light/state"
    command_topic: str = "demo/light/command"

    # Mirror topic (send ON/OFF here when state changes)
    mirror_topic: str = "cmnd/bbb/60"

    # Retain discovery + state so HA survives restarts
    retain_discovery: bool = True
    retain_state: bool = True

class HaMqttLight:
    def __init__(self, mqtt_cfg: MqttSettings, light: LightEntity):
        self.mqtt_cfg = mqtt_cfg
        self.light = light

        self.client = mqtt.Client(client_id=mqtt_cfg.client_id, protocol=mqtt.MQTTv311)

        if mqtt_cfg.username is not None:
            self.client.username_pw_set(mqtt_cfg.username, mqtt_cfg.password)

        # Last Will: mark the entity unavailable if this client drops
        self.client.will_set(
            topic=self.light.availability_topic,
            payload="offline",
            qos=1,
            retain=True,
        )

        if mqtt_cfg.use_tls:
            self.client.tls_set(
                ca_certs=mqtt_cfg.cafile,
                cert_reqs=ssl.CERT_REQUIRED,
                tls_version=ssl.PROTOCOL_TLS_CLIENT,
            )
            if mqtt_cfg.insecure:
                self.client.tls_insecure_set(True)

        self.client.on_connect = self.on_connect
        self.client.on_disconnect = self.on_disconnect
        self.client.on_message = self.on_message

        self._is_on = False  # cached state

    def discovery_topic(self) -> str:
        # homeassistant/light/<node_id>/<object_id>/config
        return f"{self.light.discovery_prefix}/light/{self.light.node_id}/{self.light.object_id}/config"

    def discovery_payload(self) -> dict:
        return {
            "name": self.light.name,
            "unique_id": f"{self.light.node_id}_{self.light.object_id}",
            "availability_topic": self.light.availability_topic,
            "state_topic": self.light.state_topic,
            "command_topic": self.light.command_topic,
            "payload_on": "ON",
            "payload_off": "OFF",
            "state_on": "ON",
            "state_off": "OFF",
            "qos": 1,
            "retain": True,
            "device": {
                "identifiers": [self.light.node_id],
                "name": self.light.node_id,
                "model": "Virtual MQTT Light",
                "manufacturer": "Python",
            },
        }

    def publish_discovery(self):
        self.client.publish(
            self.discovery_topic(),
            payload=json.dumps(self.discovery_payload(), separators=(",", ":")),
            qos=1,
            retain=self.light.retain_discovery,
        )

    def publish_availability(self, online: bool):
        self.client.publish(
            self.light.availability_topic,
            payload="online" if online else "offline",
            qos=1,
            retain=True,
        )

    def publish_state(self):
        self.client.publish(
            self.light.state_topic,
            payload="ON" if self._is_on else "OFF",
            qos=1,
            retain=self.light.retain_state,
        )

    def mirror_state(self):
        """Publish ON/OFF to the configured mirror topic."""
        self.client.publish(
            self.light.mirror_topic,
            payload="ON" if self._is_on else "OFF",
            qos=1,
            retain=False,
        )

    def connect_and_loop(self):
        self.client.connect(self.mqtt_cfg.host, self.mqtt_cfg.port, self.mqtt_cfg.keepalive)
        self.client.loop_forever()

    # Callbacks
    def on_connect(self, client, userdata, flags, rc):
        if rc != 0:
            print(f"MQTT connect failed rc={rc}")
            return

        print("MQTT connected")
        self.publish_discovery()
        self.publish_availability(True)
        self.publish_state()
        client.subscribe(self.light.command_topic, qos=1)
        client.subscribe(self.light.mirror_topic, qos=1)

        # Optional: publish a startup marker to the mirror topic's sibling, if desired
        # client.publish("tele/python_demo/startup", str(int(time.time())), qos=1, retain=False)

    def on_disconnect(self, client, userdata, rc):
        print(f"MQTT disconnected rc={rc}")

    def on_message(self, client, userdata, msg):
        payload = (msg.payload or b"").decode("utf-8", errors="replace").strip().upper()
        if payload not in ("ON", "OFF"):
            return

        desired_on = (payload == "ON")
        if desired_on == self._is_on:
            return  # no change

        if msg.topic == self.light.command_topic:
            # Command came from Home Assistant -> mirror it out
            self._is_on = desired_on
            self.publish_state()
            self.mirror_state()

        elif msg.topic == self.light.mirror_topic:
            # Command came from mirror_topic -> DO NOT mirror back (prevents loops)
            self._is_on = desired_on
            self.publish_state()

def main():
    # ---- Configure these ----
    mqtt_cfg = MqttSettings(
        host="192.168.178.210",
        port=1883,
        username=None,     # or "mqtt_user"
        password=None,     # or "mqtt_pass"
        use_tls=False,     # True if your broker requires TLS
        cafile=None,       # path to CA cert if needed
        insecure=False,    # True to skip hostname verification (not recommended)
        client_id="mqtt_bbb_client",
    )

    light = LightEntity(
        node_id="bbb_light_kitchen",
        object_id="kuechentisch_licht",
        name="Licht Küchentisch",
        availability_topic="bbb/kitchen_light/availability",
        state_topic="bbb/kitchen_light/state",
        command_topic="bbb/kitchen_light/command",
        mirror_topic="cmnd/bbb/60",
    )
    # -------------------------

    HaMqttLight(mqtt_cfg, light).connect_and_loop()


if __name__ == "__main__":
    main()
