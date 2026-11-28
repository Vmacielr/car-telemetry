"""Simulateur de télémétrie OBD2.

Profil par défaut : moteur diesel 2.0 turbo (~170 ch), boîte manuelle 6 rapports.

Génère des trames réalistes (régime, vitesse, rapport, charge, pression de
suralimentation, débit d'air, températures, tension batterie) et les publie en
JSON sur un broker MQTT. Il sera remplacé par les vraies données de l'adaptateur
OBD2 : le format des trames est identique, rien d'autre ne change dans la stack.

Le modèle est volontairement simple mais cohérent :
  - un cycle de conduite (ralenti, accélération, croisière, décélération) ;
  - le régime est déduit de la vitesse et du rapport engagé (boîte 6 vitesses) ;
  - la suralimentation dépend de la charge et du régime (turbo à géométrie variable) ;
  - le liquide de refroidissement chauffe progressivement jusqu'à ~90 °C.
"""

from __future__ import annotations

import json
import logging
import math
import os
import random
import signal
import sys
import time
import uuid
from dataclasses import dataclass, field

import paho.mqtt.client as mqtt

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("simulator")

# --- Profil véhicule par défaut (diesel 2.0 turbo, 6 rapports) -----------------
# km/h pour 1000 tr/min sur chaque rapport (ordre de grandeur)
KMH_PER_1000RPM = [0.0, 8.2, 14.8, 23.0, 31.5, 40.0, 48.5]
IDLE_RPM = 850
REDLINE_RPM = 4800
SHIFT_UP_RPM = 2400
SHIFT_DOWN_RPM = 1300
ATM_KPA = 101.3            # pression atmosphérique
MAX_BOOST_KPA = 150.0      # surpression max (~1,5 bar relatif)
VEHICLE_ID = os.environ.get("VEHICLE_ID", "my-car")


@dataclass
class Engine:
    speed_kmh: float = 0.0
    gear: int = 0
    rpm: float = IDLE_RPM
    load_pct: float = 15.0
    boost_kpa: float = 0.0
    coolant_c: float = 18.0
    intake_c: float = 18.0
    phase: str = "idle"
    phase_left: float = 5.0
    target_kmh: float = 0.0
    trip_km: float = 0.0
    session: str = field(default_factory=lambda: uuid.uuid4().hex[:8])

    def _next_phase(self) -> None:
        """Choisit la prochaine phase du cycle de conduite."""
        if self.phase in ("idle", "decel"):
            self.phase = "accel"
            self.target_kmh = random.choice([50, 70, 90, 110, 130])
            self.phase_left = 30
        elif self.phase == "accel":
            self.phase = "cruise"
            self.phase_left = random.uniform(20, 60)
        else:  # cruise
            if random.random() < 0.3:
                self.phase, self.target_kmh, self.phase_left = "decel", 0.0, 25
            else:
                self.phase = "accel"
                self.target_kmh = max(30, min(130, self.target_kmh + random.choice([-30, -20, 20, 30])))
                self.phase_left = 20
        log.info("phase=%s cible=%.0f km/h", self.phase, self.target_kmh)

    def step(self, dt: float) -> None:
        self.phase_left -= dt
        if self.phase_left <= 0:
            self._next_phase()

        # Dynamique longitudinale simplifiée (m/s² convertis en km/h/s)
        if self.phase == "accel" and self.speed_kmh < self.target_kmh:
            accel = random.uniform(1.8, 3.2) * 3.6
            self.load_pct = random.uniform(65, 95)
        elif self.phase == "decel" or self.speed_kmh > self.target_kmh + 2:
            accel = -random.uniform(1.5, 3.0) * 3.6
            self.load_pct = random.uniform(0, 8)       # frein moteur : injection coupée
        else:
            accel = (self.target_kmh - self.speed_kmh) * 0.3 + random.uniform(-0.5, 0.5)
            self.load_pct = random.uniform(25, 45)
        self.speed_kmh = max(0.0, self.speed_kmh + accel * dt)
        if self.speed_kmh < 1 and self.phase == "decel":
            self.speed_kmh, self.phase, self.phase_left = 0.0, "idle", random.uniform(5, 15)

        # Boîte de vitesses : passage selon le régime
        if self.speed_kmh < 3:
            self.gear = 0
        else:
            if self.gear == 0:
                self.gear = 1
            rpm_now = self.speed_kmh / KMH_PER_1000RPM[self.gear] * 1000
            if rpm_now > SHIFT_UP_RPM and self.gear < 6 and self.load_pct < 90:
                self.gear += 1
            elif rpm_now < SHIFT_DOWN_RPM and self.gear > 1:
                self.gear -= 1

        target_rpm = IDLE_RPM if self.gear == 0 else self.speed_kmh / KMH_PER_1000RPM[self.gear] * 1000
        target_rpm = max(IDLE_RPM, min(REDLINE_RPM, target_rpm))
        self.rpm += (target_rpm - self.rpm) * min(1.0, 6 * dt) + random.uniform(-15, 15)

        # Turbo : la pression monte avec la charge, surtout au-delà de ~1500 tr/min
        spool = 1 / (1 + math.exp(-(self.rpm - 1600) / 250))
        target_boost = MAX_BOOST_KPA * (self.load_pct / 100) * spool
        self.boost_kpa += (target_boost - self.boost_kpa) * min(1.0, 3 * dt)

        # Thermique : montée vers 90 °C (thermostat), légère hausse en charge
        target_coolant = 90 + self.load_pct * 0.04
        self.coolant_c += (target_coolant - self.coolant_c) * 0.004 * dt * 5
        self.intake_c = 18 + self.boost_kpa * 0.12 + random.uniform(-0.3, 0.3)

        self.trip_km += self.speed_kmh * dt / 3600

    def frame(self) -> dict:
        map_kpa = ATM_KPA + self.boost_kpa
        # Débit d'air (g/s) ~ cylindrée × régime × densité de l'air admis
        maf = 1.956 * (self.rpm / 120) * (map_kpa / ATM_KPA) * 1.18 * 0.85
        return {
            "ts": int(time.time() * 1000),
            "vehicle": VEHICLE_ID,
            "session": self.session,
            "source": "simulator",
            "rpm": round(self.rpm),
            "speed_kmh": round(self.speed_kmh, 1),
            "gear": self.gear,
            "engine_load_pct": round(self.load_pct, 1),
            "map_kpa": round(map_kpa, 1),
            "boost_bar": round(self.boost_kpa / 100, 3),
            "maf_gs": round(maf, 1),
            "coolant_c": round(self.coolant_c, 1),
            "intake_air_c": round(self.intake_c, 1),
            "battery_v": round(14.1 + random.uniform(-0.15, 0.15), 2),
            "trip_km": round(self.trip_km, 3),
        }


def main() -> int:
    host = os.environ.get("MQTT_HOST", "localhost")
    port = int(os.environ.get("MQTT_PORT", "1883"))
    user = os.environ.get("MQTT_USER")
    password = os.environ.get("MQTT_PASSWORD")
    topic = os.environ.get("MQTT_TOPIC", "car/obd")
    hz = max(1.0, min(20.0, float(os.environ.get("SIM_HZ", "5"))))
    if not user or not password:
        log.error("MQTT_USER et MQTT_PASSWORD sont obligatoires")
        return 1

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"sim-{uuid.uuid4().hex[:6]}")
    client.username_pw_set(user, password)
    client.reconnect_delay_set(min_delay=1, max_delay=30)
    client.connect(host, port, keepalive=30)
    client.loop_start()

    running = True

    def stop(*_):
        nonlocal running
        running = False

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    engine = Engine()
    log.info("simulation démarrée : %s:%s topic=%s %.0f Hz session=%s", host, port, topic, hz, engine.session)
    dt = 1 / hz
    while running:
        engine.step(dt)
        client.publish(topic, json.dumps(engine.frame()), qos=0)
        time.sleep(dt)

    client.loop_stop()
    client.disconnect()
    return 0


if __name__ == "__main__":
    sys.exit(main())
