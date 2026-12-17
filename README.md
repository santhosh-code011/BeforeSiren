# BeforeSiren

**Zero-SIM Crash Detection, Store-Carry-Forward LoRa Mesh & Automated 112 Hospital Escalation**

*Road Safety Hackathon 2027 — Theme 3: Emergency Care that Saves Crash Victims*

---

## Problem

India loses roughly **1.85 lakh lives a year (~506 deaths/day)** in road crashes. On night rural, ghat, and forest highways, victims often lose the Golden Hour because:
1. An unconscious or trapped rider cannot call **112**.
2. Cellular dead zones block mobile calls and smartphone SOS apps.
3. Sending an ambulance to a clinic without night ICU or trauma beds wastes critical minutes.

**BeforeSiren** detects severe crashes automatically, relays alerts out of cellular dead zones using passing traffic over LoRa radio, and connects 112 to trauma-ready hospitals with automatic escalation.

---

## Key Features

- **20 Hz Crash Detection & Sensor Fusion:** Buffers 3.0-second windows (60 samples @ 20 Hz) of accelerometer, gyroscope, and GPS speed; classifies `SEVERE`, `MINOR`, `POTHOLE`, `HARD_BRAKING`, `SPEED_BREAKER`, and `NORMAL` using a trained `LogisticRegression` model alongside rule-based fusion, with a `0–100` severity score.
- **Safety State Machine:**
  - **Severe Crash / Coma Case:** Triggers `DETECTED -> SENT` immediately with **zero victim action** (recallable for 10 simulated minutes).
  - **Minor Jolt:** Waits **10 simulated minutes** in `HOLD` so a conscious rider can cancel false alerts.
  - **Manual SOS:** Bypasses hold and broadcasts immediately.
  - **Road Noise Filtering:** Potholes, speed breakers, and hard braking stay `IDLE`.
- **Store-Carry-Forward LoRa Network:** Simulates a 10 km night highway with a 4.6 km cellular dead zone, RF path loss, forest attenuation, fading, duplicate suppression, TTL bounds, beacons, and ACKs.
- **HMAC-SHA256 Anti-Spoofing:** Signs every packet and blocks forged or replayed alerts at the gateway (`GW-112`).
- **112 Dijkstra Dispatch & Escalation:** Ranks hospitals by shortest road ETA, trauma level, and available beds; automatically escalates on decline or timeout and dispatches an ambulance on the live map.

---

## Tech Stack

- **Backend:** Python 3.11+, FastAPI, Uvicorn, WebSockets, Pydantic
- **ML & Simulation:** NumPy, pandas, scikit-learn, joblib, Matplotlib
- **Frontend:** HTML5, CSS3, Vanilla JavaScript, HTML5 Canvas (100% offline with local fonts)
- **Testing & CI:** pytest, httpx, Dockerfile, GitHub Actions

---

## System Architecture

```mermaid
flowchart LR
    BOX["Vehicle Box (20 Hz IMU + GPS + LoRa)"] -->|"865 MHz LoRa Broadcast"| SCF["Passing Vehicles / Roadside Relays (Store-Carry-Forward)"]
    SCF -->|"Multi-Hop + ACK"| GW["Gateway GW-112 (HMAC-SHA256 + Anti-Replay)"]
    GW -->|"Verified Coordinates & Severity"| ERSS["112 Control Room (Dijkstra Shortest Path)"]
    ERSS -->|"Request #1"| H1["Hospital #1 (Accept / Decline / Timeout)"]
    H1 -->|"Decline / Timeout -> Escalate"| H2["Hospital #2 (Level-I Trauma Accepts)"]
    H2 -->|"ALS Dispatch"| AMB["Ambulance En Route"]
```

---

## Folder Structure

```text
BeforeSiren/
├── app/
│   ├── detector.py          # Rule-based fusion + live ML classifier
│   ├── dispatch.py          # Dijkstra road graph, ranking & hospital escalation
│   ├── main.py              # FastAPI REST + WebSocket server
│   ├── models.py            # Telemetry, packet & dispatch dataclasses
│   ├── network.py           # LoRa RF link & store-carry-forward simulation
│   ├── security.py          # HMAC-SHA256 signing & anti-replay verification
│   ├── sensors.py           # 20 Hz IMU+GPS stream & 27-feature extractor
│   ├── simulator.py         # End-to-end orchestrator, Demo Mode, Replay & Export
│   └── state_machine.py     # Alert state machine (HOLD / 10-min recall / coma / SOS)
├── ml/
│   ├── generate_dataset.py  # 24,000-window synthetic dataset generator
│   ├── train_evaluate.py    # 5-fold CV, tuning, ablation & robustness evaluation
│   ├── monte_carlo.py       # 595-run Monte Carlo study
│   └── artifacts/           # Trained model.joblib, synthetic_dataset.npz & JSON metrics
├── static/                  # Offline HTML/CSS/JS control-room UI & local fonts
├── tests/                   # 49 pytest unit & integration tests
├── hardware/                # UNTESTED ESP32 + MPU6050 + NEO-6M + LoRa reference
├── .github/workflows/ci.yml # GitHub Actions pytest workflow
├── config.py                # Simulation, RF & dispatch parameters
├── run.py                   # Single-command launcher
├── requirements.txt         # Python dependencies
├── .env.example             # Environment variable template
├── Dockerfile               # Container configuration
├── LICENSE                  # MIT License
├── MODEL_CARD.md            # Synthetic ML evaluation & limitations
└── RESULTS.md               # Monte Carlo simulation study results
```

---

## Setup and Run

### Prerequisites
- Python **3.11+**
- `pip` and `venv`

### Windows (PowerShell)
```powershell
git clone https://github.com/santhosh-code011/BeforeSiren.git
cd BeforeSiren
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python run.py
```

### macOS / Linux (Bash)
```bash
git clone https://github.com/santhosh-code011/BeforeSiren.git
cd BeforeSiren
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python run.py
```

Open **http://127.0.0.1:8000** in your browser.

### Run Tests
```bash
pytest -v
```

### Regenerate ML Model & Monte Carlo Study (Optional)
```bash
python -m ml.generate_dataset
python -m ml.train_evaluate
python -m ml.monte_carlo
```

---

## How to Use the App

1. **Auto-Play Walkthrough:** Click **▶ Demo Mode (100s)** in the top bar for a scripted run showing a dead-zone crash, truck relay, hospital escalation, and ambulance dispatch.
2. **Pothole:** Severity stays low (`~3/100`) and state remains `IDLE`.
3. **Minor Jolt → Cancel / Recall:** Enters `HOLD` for 10 simulated minutes, then cancels cleanly before LoRa broadcast.
4. **Coma Case / Severe Crash:** Sends immediately (`0` victim action); a passing equipped vehicle carries the packet to `GW-112`, `#1 Satyam Forest PHC` declines (`No ICU`), `#2 Tiruvallur Trauma Centre` accepts, and `AMB-108` travels along the green Dijkstra route.
5. **Fake Alert:** Demonstrates forged HMAC and replay attacks being blocked at `GW-112`.
6. **Replay & Export JSON:** Review recorded incident frames or download telemetry as JSON.

---

## Simulation Notice & Key Results

All sensor streams, RF propagation, traffic mobility, hospital responses, ML datasets, and Monte Carlo trials are **software simulations**, not field trials.

- **ML Evaluation (`MODEL_CARD.md`):** On 24,000 scenario-split synthetic windows, `LogisticRegression` achieved `99.94%` accuracy, `100.00%` `SEVERE` recall, and `0.00%` false alarm rate on the 4,797-window test set.
- **Monte Carlo Study (`RESULTS.md`):** Across 595 simulated dead-zone trials, 1+ equipped relay vehicles raised 300 s delivery from `31.4%` (0 cars) to `100.0%`, and `6+` cars cut median 112 request latency to `2.2 s`.

---

## Future Scope

1. Bench-test and calibrate the ESP32 + MPU6050 + NEO-6M + SX1276 prototype (`hardware/`, marked UNTESTED).
2. Run RSSI and packet-delivery field trials on a real low-signal highway stretch.
3. Integrate verified `GW-112` payloads with ERSS-112 CAD APIs and PM-RAHAT trauma workflows.

---

## Team & License

- **Team Lead:** C Santhosh — Prathyusha Engineering College, Tiruvallur
- **Contributors:** BeforeSiren Hackathon Team — Prathyusha Engineering College, Tiruvallur
- **License:** [MIT License](LICENSE)
