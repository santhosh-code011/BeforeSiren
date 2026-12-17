/*
 * BeforeSiren Vehicle Node Starter Sketch — UNTESTED PROTOTYPE REFERENCE
 * Target: ESP32 + MPU6050 + NEO-6M GPS + SX1276 LoRa (865 MHz IN865)
 *
 * WARNING: UNTESTED FIRMWARE. Provided purely as a hardware architecture reference
 * alongside the BeforeSiren software simulation PoC. Do not deploy in a vehicle
 * without proper calibration, watchdog hardware, and regulatory testing.
 */

#include <Wire.h>
#include <SPI.h>
#include <math.h>
// Libraries needed in Arduino IDE: TinyGPSPlus, LoRa (Sandeep Mistry), mbedtls

#define PIN_SOS_BTN     32
#define PIN_CANCEL_BTN  33
#define PIN_BUZZER      25
#define LORA_SS         5
#define LORA_RST        14
#define LORA_DIO0       26
#define MPU_ADDR        0x68

#define SAMPLE_RATE_HZ  20
#define HOLD_MS         600000UL  // 10 minutes hold for minor jolt / recall window

enum AlertState { STATE_IDLE, STATE_HOLD, STATE_SENT, STATE_CANCELLED };
AlertState currentState = STATE_IDLE;
unsigned long holdStartMs = 0;
unsigned long lastSampleMs = 0;
float prevSpeedKmh = 60.0;

void setup() {
  Serial.begin(115200);
  pinMode(PIN_SOS_BTN, INPUT_PULLUP);
  pinMode(PIN_CANCEL_BTN, INPUT_PULLUP);
  pinMode(PIN_BUZZER, OUTPUT);

  Wire.begin(21, 22);
  Wire.beginTransmission(MPU_ADDR);
  Wire.write(0x6B); // PWR_MGMT_1
  Wire.write(0);
  Wire.endTransmission(true);

  // Note: Initialize LoRa at 865E6 (IN865 ISM band) and GPS Serial2(9600) in full build.
  Serial.println("BeforeSiren Node (UNTESTED) Armed");
}

void readMPU6050(float &ax_g, float &ay_g, float &az_g, float &gyro_mag) {
  Wire.beginTransmission(MPU_ADDR);
  Wire.write(0x3B);
  Wire.endTransmission(false);
  Wire.requestFrom(MPU_ADDR, 14, true);

  int16_t ax = (Wire.read() << 8) | Wire.read();
  int16_t ay = (Wire.read() << 8) | Wire.read();
  int16_t az = (Wire.read() << 8) | Wire.read();
  Wire.read(); Wire.read(); // temp
  int16_t gx = (Wire.read() << 8) | Wire.read();
  int16_t gy = (Wire.read() << 8) | Wire.read();
  int16_t gz = (Wire.read() << 8) | Wire.read();

  ax_g = ax / 16384.0f;
  ay_g = ay / 16384.0f;
  az_g = az / 16384.0f;
  float gx_d = gx / 131.0f;
  float gy_d = gy / 131.0f;
  float gz_d = gz / 131.0f;
  gyro_mag = sqrtf(gx_d * gx_d + gy_d * gy_d + gz_d * gz_d);
}

void sendSignedLoRaPacket(const char *eventType, float severity) {
  // In production firmware: serialize msg_id, lat, lon, severity, nonce and sign with HMAC-SHA256.
  Serial.print("TX LoRa [865 MHz]: ");
  Serial.print(eventType);
  Serial.print(" severity=");
  Serial.println(severity);
}

void loop() {
  unsigned long now = millis();

  if (digitalRead(PIN_SOS_BTN) == LOW) {
    currentState = STATE_SENT;
    sendSignedLoRaPacket("SOS", 98.0f);
    delay(300);
  }

  if (digitalRead(PIN_CANCEL_BTN) == LOW && currentState == STATE_HOLD) {
    currentState = STATE_CANCELLED;
    noTone(PIN_BUZZER);
    Serial.println("Minor jolt hold cancelled by rider");
    delay(300);
  }

  if (currentState == STATE_HOLD && (now - holdStartMs >= HOLD_MS)) {
    currentState = STATE_SENT;
    noTone(PIN_BUZZER);
    sendSignedLoRaPacket("MINOR_ESCALATED", 60.0f);
  }

  if (now - lastSampleMs >= (1000 / SAMPLE_RATE_HZ)) {
    lastSampleMs = now;
    float ax, ay, az, gmag;
    readMPU6050(ax, ay, az, gmag);
    float dynG = sqrtf(ax * ax + ay * ay + (az - 1.0f) * (az - 1.0f));

    if (dynG > 4.2f && gmag > 175.0f && currentState == STATE_IDLE) {
      currentState = STATE_SENT;
      sendSignedLoRaPacket("SEVERE", 90.0f);
    } else if (dynG > 2.1f && gmag > 80.0f && currentState == STATE_IDLE) {
      currentState = STATE_HOLD;
      holdStartMs = now;
      tone(PIN_BUZZER, 2000);
    }
  }
}
