// SPDX-License-Identifier: GPL-2.0-only
// Optional Arduino Dock 2 sketch, ATmega328P, 16 MHz. UART1 on the Omega.
// With no host connected all pins keep their reset input state.
#include <Arduino.h>
#include <string.h>

static char line[24];
static uint8_t used;
static bool invalid;
static unsigned long lastByte;
static unsigned long lastReady;

static bool decimal(const char *s, int &value) {
  value = 0;
  if (!*s) return false;
  while (*s) {
    if (*s < '0' || *s > '9') return false;
    value = 10 * value + (*s++ - '0');
    if (value > 255) return false;
  }
  return true;
}

static bool processLine() {
  // OPIO1 <command> <pin> <value>. Validate the entire line before I/O.
  if (strncmp(line, "OPIO1 ", 6) || !line[6] || line[7] != ' ') return false;
  char op = line[6];
  char *split = strchr(line + 8, ' ');
  if (!split) return false;
  *split = 0;
  int pin, value;
  if (!decimal(line + 8, pin) || !decimal(split + 1, value)) return false;
  if (pin < 2 || pin > 17) return false; // D0/D1 serial, A4/A5 I2C
  if (value && op != 'W' && op != 'P') return false;
  switch (op) {
    case 'R':
      // digitalRead() in the AVR core disables PWM. Sample PINx instead.
      value = !!(*portInputRegister(digitalPinToPort(pin)) & digitalPinToBitMask(pin));
      break;
    case 'A':
      if (pin < A0) return false;
      value = analogRead(pin);
      break;
    case 'I': pinMode(pin, INPUT); break;
    case 'U': pinMode(pin, INPUT_PULLUP); break;
    case 'W':
      if (value > 1) return false;
      digitalWrite(pin, value ? HIGH : LOW);
      pinMode(pin, OUTPUT);
      break;
    case 'P':
      if (!digitalPinHasPWM(pin)) return false;
      analogWrite(pin, value);
      break;
    default: return false;
  }
  Serial.print(F("OPIO1 "));
  Serial.print(op);
  Serial.print(' ');
  Serial.print(pin);
  Serial.print(' ');
  Serial.println(value);
  return true;
}

void setup() {
  Serial.begin(57600);
}

void loop() {
  if ((used || invalid) && millis() - lastByte > 250) {
    used = 0;
    invalid = false;
  }
  if (millis() - lastReady >= 600 && !used && !invalid) {
    Serial.println(F("OPIO1 READY"));
    lastReady = millis();
  }
  while (Serial.available()) {
    int c = Serial.read();
    lastByte = millis();
    if (c == '\n') {
      line[used] = 0;
      if (invalid || !processLine()) Serial.println(F("OPIO1 ERROR"));
      used = 0;
      invalid = false;
    } else if (c < 32 || c > 126 || used >= sizeof(line) - 1) {
      invalid = true;
    } else {
      line[used++] = (char)c;
    }
  }
}
