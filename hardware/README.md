# BeforeSiren — Hardware Prototype Reference (UNTESTED)

> **UNTESTED HARDWARE DESIGN:**  
> This folder documents a bill of materials, wiring map, and starter firmware sketch for a future physical prototype. It has **not** been bench-tested or field-tested; the hackathon submission is a software simulation PoC.

## 1. Estimated Bill of Materials (Per Vehicle Box)

| Component | Example Part | Purpose | Approx. Unit Cost (INR) |
|---|---|---|---:|
| MCU + Wi-Fi/BLE | ESP32-WROOM-32 DevKit | Sensor sampling, fusion, HMAC signing | ₹420 |
| 6-Axis IMU | MPU6050 (GY-521) | 3-axis accel + 3-axis gyro @ 20–100 Hz | ₹130 |
| GPS Module | u-blox NEO-6M + ceramic antenna | Speed & coordinates for 112 dispatch | ₹380 |
| LoRa Radio (IN865) | SX1276 / RFM95W (868/865 MHz) + whip antenna | Sub-GHz SIM-free long-range broadcast | ₹550 |
| Rider Interface | Tactile SOS / Cancel push-buttons + buzzer + LED | 10-min hold cancel & manual SOS | ₹90 |
| Power Stage | 12V-to-5V buck converter + 18650 Li-ion backup cell + TP4056 | Survives vehicle battery disconnect on impact | ₹320 |
| Enclosure | IP65 ABS box + vibration-damped mount | Weatherproof chassis mounting | ₹210 |
| **Total Estimated BoM** | | **Per vehicle unit (prototype qty 1)** | **₹2,100 (~USD 25)** |

## 2. Wiring Table (ESP32 -> Peripherals)

| Peripheral | Signal | ESP32 GPIO | Notes |
|---|---|---:|---|
| MPU6050 | VCC / GND | 3V3 / GND | I2C 400 kHz |
| MPU6050 | SDA / SCL | GPIO 21 / GPIO 22 | Pull-ups on GY-521 |
| NEO-6M GPS | TX / RX | GPIO 16 (RX2) / GPIO 17 (TX2) | UART2 @ 9600 baud |
| SX1276 LoRa | SCK / MISO / MOSI | GPIO 18 / 19 / 23 | VSPI bus |
| SX1276 LoRa | NSS (CS) / RST / DIO0 | GPIO 5 / 14 / 26 | 865–867 MHz IN865 |
| SOS Button | Active-LOW (INPUT_PULLUP) | GPIO 32 | Immediate SOS |
| Cancel Button | Active-LOW (INPUT_PULLUP) | GPIO 33 | Cancel hold / recall |
| Status Buzzer | PWM output | GPIO 25 | Audible 10-min hold warning |
