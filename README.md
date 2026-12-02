# Plataforma

The table is a three-leg ball balancer. A camera on the Raspberry Pi finds the ball, a PID turns that error into a tilt, and an Arduino pulses three TMC2208 drivers. The Pi GPIOs no longer drive the motors.

## Overview

The machine lifts a round table with three NEMA 17 steppers, holds a ball on that table, and tips the table so the ball stays near the center. The person running it uses a terminal on the Pi. The vision loop is the product. A keyboard jog and a browser preview exist for setup.

The Pi is a 3 Model B. Each stepper is a 1.8° motor on a TMC2208 in 1/8 microstep mode (MS1 and MS2 left open), so one revolution is 1600 microsteps. Motor power is a separate VM supply. The Arduino Uno or Nano logic is 5 V, and each TMC2208 VIO pin uses that same 5 V. Common ground ties the Arduino, the drivers, and the motor supply together.

## Architecture

The Pi owns the camera, the ball detector, the PID, and the leg kinematics. It does not pulse STEP. It sends one line over USB at 115200 baud and waits for `OK`.

The Arduino owns ENABLE, STEP, and DIR for all three drivers. A move line steps every motor that still has counts left inside the same loop, so the table tilts instead of kicking one leg at a time. ENABLE is active low. DIR high is the positive direction and raises that corner.

```
camera -> ball center -> PID tilt -> leg angles -> microsteps
                                                      |
                                                      v
                                            Arduino STEP/DIR/EN
                                                      |
                                                      v
                                               three TMC2208
```

Wiring from the Arduino:

| Motor | ENABLE | STEP | DIR |
| --- | --- | --- | --- |
| 1 | 8 | 2 | 3 |
| 2 | 9 | 4 | 5 |
| 3 | 10 | 6 | 7 |

Pins 0 and 1 stay free for USB. Do not tie VM to the Arduino 5 V pin, and do not drive the motors from the Pi header.

## Components

`equilibrio.py` is the balancer. It enables the drivers, raises the table 300 microsteps, runs the camera loop, returns to level, and lowers the table before it releases the drivers.

`controle/pid.py` holds the step scale and the PID. The gains started from Aaed Musa's balancer and are scaled from his touch-table counts into pixels of a 320×240 frame. `controle/cinematica.py` turns a tilt into three step targets, clamped to ±80 microsteps from level.

`visao/esfera.py` finds a dark core with a bright ring and returns the ball center and the table center. No detection means the table goes back to level. `ferramentas/camera.py` serves the same camera as JPEGs on port 8080 so the framing can be checked without moving the motors.

`movimento/ponte.py` is the serial client. `firmware/ponte/ponte.ino` is the sketch already matched to that client. `ferramentas/setas.py` jogs motor 1 from the arrow keys. Enabling the bridge still turns on all three drivers.

`legado/` is the earlier GPIO code. Those header pins no longer switch, so that code is not the path to run.

## Style

Operator text is Portuguese. Module descriptions are English. Kinematics, vision, and the serial client stay out of the keyboard and browser code.

Positive steps raise the table. The cruise interval for a loaded arm is 4 ms, and a long move ramps in from 10 ms. A correction that includes a downward step uses 8 ms. The control loop sends at most 3 microsteps per motor per frame.

## Testing

Kinematics, without hardware:

```bash
python3 -c "from controle.cinematica import passos_da_inclinacao; print(passos_da_inclinacao(0, 0))"
```

A level table is `[0, 0, 0]`.

Jog motor 1 after the sketch is on the Arduino:

```bash
python3 ferramentas/setas.py
```

Up arrow is counterclockwise, down arrow is clockwise. `q` or Ctrl+C releases the drivers.

Balance for 18 seconds, or pass another duration:

```bash
python3 equilibrio.py
python3 equilibrio.py 30
```

Preview the camera:

```bash
python3 ferramentas/camera.py
```

Open `http://<pi>:8080/`. Stop that preview before starting `equilibrio.py`. Both want the camera.

Flash the sketch, from the Pi, with the Arduino Nano on `/dev/ttyUSB0`:

```bash
arduino-cli compile --fqbn arduino:avr:nano:cpu=atmega328 firmware/ponte
arduino-cli upload -p /dev/ttyUSB0 --fqbn arduino:avr:nano:cpu=atmega328 firmware/ponte
```

This Nano clone uses the newer bootloader. After a reset the sketch prints `RDY` and leaves ENABLE high, so the motors stay free until a program sends `H`.

## Deployment

Run the Python programs on the Pi, in this directory. The Arduino sketch is flashed once and then left in place. VM stays on the driver power pins. VIO is the Arduino 5 V rail. The three logic grounds meet the motor-supply ground.

The working height is the 300-microstep rise used by `equilibrio.py`. Do not replace that rise with a full revolution. The arms are glued and a full turn drives them into the stops.

## Maintenance

If a driver gets hot and the shaft clicks on and off, the pot is set too high for a stalled rotor, or a motor output is shorted. Lower Vref until the shaft holds, and stop sending steps while the chip is in that loop.

If `equilibrio.py` says the Arduino did not confirm the rise, do not start another 300-step rise on top of a partial one. Level and lower only from a known height.

`legado/` can stay as a record of the GPIO wiring. New motion goes through `movimento/ponte.py` and `firmware/ponte/ponte.ino`.

A useful technical note is one that a new person can run from: what the machine is, which file owns the camera, which file owns the steps, and which command starts a balance. Update this file when a pin, a step count, or the entry command changes.
