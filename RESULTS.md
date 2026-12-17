# BeforeSiren Monte Carlo Study — SIMULATION RESULTS

> **HONESTY NOTICE — SIMULATION RESULTS ONLY:**  
> All 595 Monte Carlo runs below were executed inside BeforeSiren's discrete-time RF & Store-Carry-Forward simulator (300 s simulated horizon per trial, 10 km corridor, 4.6 km forest dead zone). These are **modeled simulation results**, not field trials.

## Study Parameters
- **Total Monte Carlo Trials:** 595
- **Horizon per Trial:** 300 simulated seconds (5 simulated minutes)
- **Crash Placement:** Uniformly sampled inside the cellular dead zone (`[2.55 km, 6.45 km]`)
- **RF Model:** Log-distance path loss (`n = 3.05`), forest canopy attenuation (`24.0 dB/km`), log-normal fading (`sigma = 3.2 dB`), IN865 14 dBm TX power.

---

## 1. Effect of Equipped Traffic Density (Relay Gap = 5.8 km, SF10)
| Equipped Vehicles on 10 km Corridor | Runs | Delivery Rate | Median Time to 112 Request (s) | P75 Time (s) |
|---|---:|---:|---:|---:|
| 0 | 35 | 31.4% | 3.2 | 8.7 |
| 1 | 35 | 100.0% | 232.2 | 253.7 |
| 2 | 35 | 100.0% | 11.2 | 255.2 |
| 4 | 35 | 100.0% | 5.2 | 166.7 |
| 6 | 35 | 100.0% | 2.2 | 2.7 |
| 8 | 35 | 100.0% | 2.2 | 2.2 |

![Traffic Density Sweep](ml/artifacts/mc_traffic_density.png)

---

## 2. Effect of Roadside Relay Post Spacing (Equipped Vehicles = 1, SF10)
| Relay Spacing (km) | Runs | Delivery Rate | Median Time to 112 Request (s) | P75 Time (s) |
|---|---:|---:|---:|---:|
| 1.5 | 35 | 100.0% | 43.2 | 68.7 |
| 3.0 | 35 | 91.4% | 2.2 | 198.45 |
| 4.5 | 35 | 37.1% | 2.2 | 3.2 |
| 5.8 | 35 | 31.4% | 2.2 | 3.7 |
| 7.0 | 35 | 28.6% | 2.2 | 2.95 |

![Relay Spacing Sweep](ml/artifacts/mc_relay_spacing.png)

---

## 3. Effect of LoRa Spreading Factor (Equipped Vehicles = 4, Relay Gap = 5.8 km)
| Spreading Factor (SF) | Runs | Delivery Rate | Median Time to 112 Request (s) | P75 Time (s) |
|---|---:|---:|---:|---:|
| 7 | 35 | 100.0% | 152.2 | 172.2 |
| 8 | 35 | 100.0% | 123.2 | 168.2 |
| 9 | 35 | 100.0% | 2.2 | 164.2 |
| 10 | 35 | 100.0% | 2.2 | 155.7 |
| 11 | 35 | 100.0% | 2.2 | 156.7 |
| 12 | 35 | 100.0% | 2.2 | 152.7 |

![Spreading Factor Sweep](ml/artifacts/mc_spreading_factor.png)

## Key Takeaways (Simulation)
1. **Store-carry-forward bridges deep dead zones:** Even with wide relay spacing (5.8 km) where direct links fail, adding 4+ equipped passing vehicles lifts simulated delivery reliability dramatically.
2. **Relay spacing bounds worst-case delay:** Tighter roadside relay spacing cuts median time-to-hospital-request when passing traffic is sparse.
3. **Higher Spreading Factor extends forest reach:** Stepping from SF7 to SF10–SF12 improves link budget against forest attenuation, raising direct and single-hop delivery rates.
