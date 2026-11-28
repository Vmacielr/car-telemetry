# 🏎️ Car Telemetry

Acquisition et visualisation en temps réel des données moteur d'une voiture via le port **OBD2**, avec une stack conteneurisée **MQTT → Telegraf → InfluxDB → Grafana**.

Conçu pour être **réutilisable sur n'importe quel véhicule** compatible OBD2 (norme européenne : essence depuis 2001, diesel depuis 2004). Un simulateur intégré permet de tout faire tourner sans voiture ni matériel.

---

## 🧭 Architecture

```mermaid
flowchart LR
    subgraph Voiture
        ECU[ECU moteur] -->|CAN / OBD2| OBD[Adaptateur Bluetooth OBD2]
    end
    OBD -->|Bluetooth| PHONE[Téléphone<br/>AndrOBD + MQTT]
    SIM[Simulateur Python<br/><i>sans matériel</i>]

    subgraph "Docker — réseau interne ct-telemetry"
        MQ[(Mosquitto<br/>MQTT authentifié)]
        TG[Telegraf]
        IDB[(InfluxDB 2<br/>séries temporelles)]
        GF[Grafana<br/>dashboards]
    end

    PHONE -->|MQTT| MQ
    SIM -->|MQTT| MQ
    MQ --> TG --> IDB --> GF
```

| Service | Rôle | Exposition |
|---|---|---|
| **Mosquitto** | Broker MQTT qui reçoit les trames JSON | `127.0.0.1:1883` |
| **Telegraf** | Consomme MQTT, écrit dans InfluxDB | interne uniquement |
| **InfluxDB 2** | Base de données temporelle | `127.0.0.1:8086` |
| **Grafana** | Tableaux de bord temps réel et analyse | `127.0.0.1:3001` |
| **Simulator** | Génère des données moteur réalistes | interne uniquement |

## 📊 Données collectées

| Champ | Unité | Description |
|---|---|---|
| `rpm` | tr/min | Régime moteur |
| `speed_kmh` | km/h | Vitesse |
| `gear` | — | Rapport engagé (déduit) |
| `engine_load_pct` | % | Charge moteur calculée |
| `map_kpa` / `boost_bar` | kPa / bar | Pression d'admission / suralimentation |
| `maf_gs` | g/s | Débit massique d'air |
| `coolant_c` | °C | Température liquide de refroidissement |
| `intake_air_c` | °C | Température d'air admis |
| `battery_v` | V | Tension batterie |

Chaque trame porte les tags `vehicle` (configurable), `session` et `source` (`simulator` ou matériel réel), ce qui permet de suivre **plusieurs véhicules** et de comparer des sessions.

Exemple de trame publiée sur `car/obd` :

```json
{"ts": 1764335316000, "vehicle": "my-car", "session": "6a4dc3e8", "source": "simulator",
 "rpm": 2188, "speed_kmh": 50.0, "gear": 3, "engine_load_pct": 34.2, "map_kpa": 142.4,
 "boost_bar": 0.411, "maf_gs": 41.7, "coolant_c": 67.7, "intake_air_c": 22.9, "battery_v": 14.12}
```

## 🚀 Démarrage rapide

Prérequis : Docker + Docker Compose.

```bash
git clone https://github.com/Vmacielr/car-telemetry.git
cd car-telemetry
cp .env.example .env        # puis remplacer chaque "change-me" par un secret
docker compose up -d --build
```

Générer un secret : `python -c "import secrets; print(secrets.token_urlsafe(32))"`

Puis ouvrir **http://127.0.0.1:3001** → dossier *Car Telemetry* → **Télémétrie véhicule — temps réel**.

Arrêter : `docker compose down` · Tout effacer (données comprises) : `docker compose down -v`

La stack est reproductible à l'identique sur n'importe quelle machine : un `git clone` + un `.env` local suffisent.

## 🚗 Adapter à son véhicule

- `VEHICLE_ID` dans `.env` : identifiant libre du véhicule.
- Le simulateur utilise par défaut un profil **diesel 2.0 turbo, boîte 6 rapports** : rapports de boîte, régime de passage et pression de suralimentation maximale sont des constantes en tête de `simulator/simulator.py`.

## 🔐 Sécurité

Choix appliqués dès la conception :

- **Aucun secret versionné** : tout passe par `.env` (ignoré par Git), un modèle `.env.example` est fourni.
- **Surface d'exposition minimale** : ports publiés uniquement sur `127.0.0.1`, Telegraf et le simulateur n'ont aucun port.
- **MQTT authentifié** : `allow_anonymous false`, mot de passe stocké haché (`mosquitto_passwd`), taille de message limitée.
- **Grafana durci** : pas d'accès anonyme, pas d'inscription, pas de télémétrie sortante, cookies `SameSite=strict`.
- **Images épinglées** sur des versions précises (pas de `:latest`) pour des déploiements reproductibles.
- **Conteneur applicatif sans root** (utilisateur dédié UID 10001 dans le simulateur).
- **Healthchecks** et ordre de démarrage maîtrisé (`depends_on: service_healthy`).

Vérifications effectuées :

```text
GET /api/search sans authentification  -> 401
mosquitto_pub anonyme                   -> Connection Refused: not authorised
```

## 🗺️ Feuille de route

- [x] Stack Docker Mosquitto / Telegraf / InfluxDB / Grafana
- [x] Simulateur de données moteur réaliste
- [x] Dashboard Grafana provisionné automatiquement
- [ ] Acquisition réelle : adaptateur OBD2 Bluetooth + téléphone (AndrOBD → MQTT)
- [ ] Accès distant sécurisé depuis la voiture : tunnel **WireGuard** (aucune exposition Internet)
- [ ] MQTT sur TLS
- [ ] Analyse post-session en Python (pandas) : courbe turbo vs régime, dérive thermique
- [ ] Lecture des codes défaut (DTC)
- [ ] Déploiement de la stack sur Kubernetes (K3s)

## ⚠️ Avertissement

Les données s'enregistrent pendant la conduite, l'analyse se fait **à l'arrêt**. Ne jamais consulter un écran au volant.
