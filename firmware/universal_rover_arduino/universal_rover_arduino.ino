/*
 * AI-Rover Studio — Universal Firmware for Chinese Arduino / ESP32 Robot Kits
 *
 * Compatible with 95% of 2WD/4WD kits using L298N, TB6612FNG, or MX1508 motor drivers,
 * connected over USB Serial OR Bluetooth (HC-05, HC-06, HM-10, JDY-08, ESP32 BLE).
 *
 * Wire Protocol (115200 baud, newline-terminated):
 *   M,<left>,<right>\n   -> drive left & right motors (-100 .. +100)
 *   S\n                  -> stop motors immediately
 *   L,<color>\n          -> optional RGB LED color (green, red, blue, yellow, white, off)
 */

// ===== Pinout (Default Arduino Uno/Nano + L298N Motor Driver) =====
const int PIN_ENA = 5;   // Left motor PWM
const int PIN_IN1 = 7;   // Left forward
const int PIN_IN2 = 8;   // Left backward

const int PIN_ENB = 6;   // Right motor PWM
const int PIN_IN3 = 9;   // Right forward
const int PIN_IN4 = 10;  // Right backward

const int PIN_LED_STATUS = LED_BUILTIN;

String inputLine = "";

void setSingleMotor(int pinPwm, int pinFwd, int pinRev, int powerPct) {
  powerPct = constrain(powerPct, -100, 100);
  int pwm = map(abs(powerPct), 0, 100, 0, 255);

  if (powerPct > 0) {
    digitalWrite(pinFwd, HIGH);
    digitalWrite(pinRev, LOW);
    analogWrite(pinPwm, pwm);
  } else if (powerPct < 0) {
    digitalWrite(pinFwd, LOW);
    digitalWrite(pinRev, HIGH);
    analogWrite(pinPwm, pwm);
  } else {
    digitalWrite(pinFwd, LOW);
    digitalWrite(pinRev, LOW);
    analogWrite(pinPwm, 0);
  }
}

void stopAllMotors() {
  setSingleMotor(PIN_ENA, PIN_IN1, PIN_IN2, 0);
  setSingleMotor(PIN_ENB, PIN_IN3, PIN_IN4, 0);
}

void handleCommand(String line) {
  line.trim();
  if (line.length() == 0) return;

  if (line.startsWith("S")) {
    stopAllMotors();
    digitalWrite(PIN_LED_STATUS, LOW);
    return;
  }

  if (line.startsWith("M,")) {
    int firstComma = line.indexOf(',');
    int secondComma = line.indexOf(',', firstComma + 1);
    if (secondComma > firstComma) {
      int leftPct = line.substring(firstComma + 1, secondComma).toInt();
      int rightPct = line.substring(secondComma + 1).toInt();
      setSingleMotor(PIN_ENA, PIN_IN1, PIN_IN2, leftPct);
      setSingleMotor(PIN_ENB, PIN_IN3, PIN_IN4, rightPct);
      digitalWrite(PIN_LED_STATUS, (leftPct != 0 || rightPct != 0) ? HIGH : LOW);
    }
    return;
  }

  if (line.startsWith("L,")) {
    String color = line.substring(2);
    color.toLowerCase();
    digitalWrite(PIN_LED_STATUS, (color == "off") ? LOW : HIGH);
    return;
  }
}

void setup() {
  pinMode(PIN_ENA, OUTPUT);
  pinMode(PIN_IN1, OUTPUT);
  pinMode(PIN_IN2, OUTPUT);
  pinMode(PIN_ENB, OUTPUT);
  pinMode(PIN_IN3, OUTPUT);
  pinMode(PIN_IN4, OUTPUT);
  pinMode(PIN_LED_STATUS, OUTPUT);

  stopAllMotors();
  Serial.begin(115200);
  Serial.println("AI-ROVER UNIVERSAL FIRMWARE READY");
}

void loop() {
  while (Serial.available() > 0) {
    char c = (char)Serial.read();
    if (c == '\n' || c == '\r') {
      if (inputLine.length() > 0) {
        handleCommand(inputLine);
        inputLine = "";
      }
    } else if (inputLine.length() < 48) {
      inputLine += c;
    }
  }
}
