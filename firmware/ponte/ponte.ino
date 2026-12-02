/*
  Step and direction bridge for three TMC2208 drivers.

  Motor 1  ENABLE 8   STEP 2   DIR 3
  Motor 2  ENABLE 9   STEP 4   DIR 5
  Motor 3  ENABLE 10  STEP 6   DIR 7

  DIR high is the positive direction (table up on this platform).
  ENABLE is active low.

  Lines from the host, 115200 baud:
    H
        enable every driver, wake pulse each way, then wait
    X
        disable every driver
    K
        one microstep forward and back on every motor
    G <delta> <period_us> <ramp>
        signed microsteps on motor 1 only
    M <d1> <d2> <d3> <period_us> <ramp>
        signed microsteps on the three motors in the same loop
*/

const int AXIS_COUNT = 3;
const int EN_PIN[AXIS_COUNT] = {8, 9, 10};
const int STEP_PIN[AXIS_COUNT] = {2, 4, 6};
const int DIR_PIN[AXIS_COUNT] = {3, 5, 7};

const unsigned long PULSE_HIGH_US = 50;
const unsigned long RAMP_US = 10000;
const unsigned long DIR_SETUP_US = 200;
const int MAX_STEPS = 2000;

bool enabled = false;
bool dirHigh[AXIS_COUNT] = {false, false, false};
char line[64];
uint8_t lineLength = 0;

void waitUs(unsigned long duration) {
  while (duration > 10000UL) {
    delayMicroseconds(10000);
    duration -= 10000UL;
  }
  if (duration > 0) {
    delayMicroseconds(duration);
  }
}

void setDirection(int axis, bool high) {
  if (high == dirHigh[axis]) {
    return;
  }
  digitalWrite(DIR_PIN[axis], high ? HIGH : LOW);
  dirHigh[axis] = high;
  delayMicroseconds(DIR_SETUP_US);
}

void stepOnce(int axis) {
  digitalWrite(STEP_PIN[axis], HIGH);
  delayMicroseconds(PULSE_HIGH_US);
  digitalWrite(STEP_PIN[axis], LOW);
}

unsigned long rampPeriod(int index, int count, unsigned long cruiseUs) {
  unsigned long startUs = cruiseUs > RAMP_US ? cruiseUs : RAMP_US;
  int ramp = count / 5;
  if (ramp < 8) {
    ramp = 8;
  }
  long rising = (long)index * 1000L / ramp;
  long falling = (long)(count - 1 - index) * 1000L / ramp;
  long blend = rising < falling ? rising : falling;
  if (blend < 0) {
    blend = 0;
  }
  if (blend > 1000) {
    blend = 1000;
  }
  long period = (long)startUs + ((long)cruiseUs - (long)startUs) * blend / 1000L;
  if (period < (long)PULSE_HIGH_US) {
    period = PULSE_HIGH_US;
  }
  return (unsigned long)period;
}

void wakeAxis(int axis) {
  setDirection(axis, true);
  stepOnce(axis);
  setDirection(axis, false);
  stepOnce(axis);
}

void enableDrivers() {
  for (int axis = 0; axis < AXIS_COUNT; axis++) {
    digitalWrite(EN_PIN[axis], LOW);
  }
  enabled = true;
  delay(50);
  for (int axis = 0; axis < AXIS_COUNT; axis++) {
    wakeAxis(axis);
  }
  delay(300);
}

void disableDrivers() {
  for (int axis = 0; axis < AXIS_COUNT; axis++) {
    digitalWrite(STEP_PIN[axis], LOW);
    digitalWrite(EN_PIN[axis], HIGH);
  }
  enabled = false;
  delay(20);
}

void moveAxes(int d0, int d1, int d2, unsigned long periodUs, bool ramp) {
  int delta[AXIS_COUNT] = {d0, d1, d2};
  if (periodUs > 100000UL) {
    periodUs = 100000UL;
  }
  int total = 0;
  for (int axis = 0; axis < AXIS_COUNT; axis++) {
    if (delta[axis] > MAX_STEPS) {
      delta[axis] = MAX_STEPS;
    }
    if (delta[axis] < -MAX_STEPS) {
      delta[axis] = -MAX_STEPS;
    }
    int magnitude = delta[axis] < 0 ? -delta[axis] : delta[axis];
    if (magnitude > total) {
      total = magnitude;
    }
    if (delta[axis] != 0) {
      setDirection(axis, delta[axis] > 0);
    }
  }
  int sent[AXIS_COUNT] = {0, 0, 0};
  for (int index = 0; index < total; index++) {
    unsigned long period = periodUs;
    if (ramp) {
      period = rampPeriod(index, total, periodUs);
    }
    for (int axis = 0; axis < AXIS_COUNT; axis++) {
      int magnitude = delta[axis] < 0 ? -delta[axis] : delta[axis];
      if (sent[axis] >= magnitude) {
        continue;
      }
      stepOnce(axis);
      sent[axis]++;
    }
    if (period > PULSE_HIGH_US) {
      waitUs(period - PULSE_HIGH_US);
    }
  }
}

void runLine() {
  if (line[0] == 'H' && line[1] == '\0') {
    enableDrivers();
    Serial.println("OK");
    return;
  }
  if (line[0] == 'X' && line[1] == '\0') {
    disableDrivers();
    Serial.println("OK");
    return;
  }
  if (line[0] == 'K' && line[1] == '\0') {
    if (!enabled) {
      Serial.println("ERR");
      return;
    }
    for (int axis = 0; axis < AXIS_COUNT; axis++) {
      wakeAxis(axis);
    }
    Serial.println("OK");
    return;
  }
  int delta = 0;
  unsigned long periodUs = 0;
  int ramp = 0;
  if (sscanf(line, "G %d %lu %d", &delta, &periodUs, &ramp) == 3) {
    if (!enabled || delta == 0) {
      Serial.println("ERR");
      return;
    }
    moveAxes(delta, 0, 0, periodUs, ramp != 0);
    Serial.println("OK");
    return;
  }
  int d1 = 0;
  int d2 = 0;
  int d3 = 0;
  if (sscanf(line, "M %d %d %d %lu %d", &d1, &d2, &d3, &periodUs, &ramp) == 5) {
    if (!enabled || (d1 == 0 && d2 == 0 && d3 == 0)) {
      Serial.println("ERR");
      return;
    }
    moveAxes(d1, d2, d3, periodUs, ramp != 0);
    Serial.println("OK");
    return;
  }
  Serial.println("ERR");
}

void setup() {
  for (int axis = 0; axis < AXIS_COUNT; axis++) {
    pinMode(EN_PIN[axis], OUTPUT);
    pinMode(STEP_PIN[axis], OUTPUT);
    pinMode(DIR_PIN[axis], OUTPUT);
    digitalWrite(EN_PIN[axis], HIGH);
    digitalWrite(STEP_PIN[axis], LOW);
    digitalWrite(DIR_PIN[axis], LOW);
  }
  Serial.begin(115200);
  Serial.println("RDY");
}

void loop() {
  while (Serial.available() > 0) {
    char received = Serial.read();
    if (received == '\r') {
      continue;
    }
    if (received != '\n') {
      if (lineLength < sizeof(line) - 1) {
        line[lineLength++] = received;
      }
      continue;
    }
    line[lineLength] = '\0';
    lineLength = 0;
    if (line[0] != '\0') {
      runLine();
    }
  }
}
