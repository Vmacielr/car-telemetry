# Car Telemetry

Acquisition et visualisation en temps réel des données moteur d'une voiture via le port OBD2, avec une stack conteneurisée MQTT, Telegraf, InfluxDB et Grafana.

Compatible avec tout véhicule OBD2 (norme européenne : essence depuis 2001, diesel depuis 2004). Un simulateur intégré permet de faire tourner la stack sans voiture ni matériel.

## Architecture

```mermaid
flowchart LR
    subgraph Voiture
        ECU[ECU moteur] -->|CAN / OBD2| OBD[Adaptateur Bluetooth OBD2]
    end
    OBD -->|Bluetooth| PHONE[Téléphone<br/>AndrOBD + MQTT]
    SIM[Simulateur Python]

    subgraph "Docker — réseau interne"
        MQ[(Mosquitto)]
        TG[Telegraf]
        IDB[(InfluxDB 2)]
        GF[Grafana]
    end

    PHONE -->|MQTT| MQ
    SIM -->|MQTT| MQ
    MQ --> TG --> IDB --> GF
```

| Service | Rôle | Exposition |
|---|---|---|
| Mosquitto | Broker MQTT, reçoit les trames JSON | `127.0.0.1:1883` |
| Telegraf | Lit MQTT, écrit dans InfluxDB | interne |
| InfluxDB 2 | Base de données temporelle | `127.0.0.1:8086` |
| Grafana | Tableaux de bord | `127.0.0.1:3001` |
| Simulator | Génère des données moteur réalistes | interne |

## Données

| Champ | Unité | Description |
|---|---|---|
| `rpm` | tr/min | Régime moteur |
| `speed_kmh` | km/h | Vitesse |
| `gear` | — | Rapport engagé (déduit) |
| `engine_load_pct` | % | Charge moteur |
| `map_kpa` / `boost_bar` | kPa / bar | Pression d'admission / suralimentation |
| `maf_gs` | g/s | Débit d'air |
| `coolant_c` | °C | Liquide de refroidissement |
| `intake_air_c` | °C | Air admis |
| `battery_v` | V | Tension batterie |

Chaque trame porte les tags `vehicle`, `session` et `source`, ce qui permet de suivre plusieurs véhicules et de comparer des sessions.

Exemple de trame publiée sur `car/obd` :

```json
{"ts": 1764335316000, "vehicle": "my-car", "session": "6a4dc3e8", "source": "simulator",
 "rpm": 2188, "speed_kmh": 50.0, "gear": 3, "engine_load_pct": 34.2, "map_kpa": 142.4,
 "boost_bar": 0.411, "maf_gs": 41.7, "coolant_c": 67.7, "intake_air_c": 22.9, "battery_v": 14.12}
```

## Démarrage

Prérequis : Docker et Docker Compose.

```bash
git clone https://github.com/Vmacielr/car-telemetry.git
cd car-telemetry
cp .env.example .env        # remplacer chaque "change-me" par un secret
docker compose up -d --build
```

Générer un secret :

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Dashboard : http://127.0.0.1:3001, dossier « Car Telemetry ».

Arrêter : `docker compose down`. Effacer aussi les données : `docker compose down -v`.

## Adapter à son véhicule

- `VEHICLE_ID` dans `.env` : identifiant libre du véhicule.
- Profil par défaut du simulateur : diesel 2.0 turbo, boîte 6 rapports. Les rapports, régimes de passage et pression de suralimentation sont des constantes en tête de `simulator/simulator.py`.

## Sécurité

- Aucun secret versionné : tout passe par `.env` (ignoré par Git), modèle fourni dans `.env.example`.
- Ports publiés uniquement sur `127.0.0.1` ; Telegraf et le simulateur n'en exposent aucun.
- MQTT authentifié : accès anonyme refusé, mot de passe haché, taille de message limitée.
- Grafana durci : pas d'accès anonyme, pas d'inscription, pas de télémétrie sortante.
- Images Docker épinglées sur des versions précises.
- Simulateur exécuté sans root (UID 10001).
- Healthchecks et ordre de démarrage contrôlé (`depends_on: service_healthy`).

## Feuille de route

- [x] Stack Docker Mosquitto / Telegraf / InfluxDB / Grafana
- [x] Simulateur de données moteur
- [x] Dashboard Grafana provisionné
- [ ] Acquisition réelle : adaptateur OBD2 Bluetooth et téléphone (AndrOBD vers MQTT)
- [ ] Accès distant via WireGuard, sans exposition Internet
- [ ] MQTT sur TLS
- [ ] Analyse post-session en Python (pandas)
- [ ] Lecture des codes défaut (DTC)
- [ ] Déploiement sur K3s

## Avertissement

Les données s'enregistrent pendant la conduite ; l'analyse se fait à l'arrêt. Ne jamais consulter un écran au volant.
