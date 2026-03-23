# Wearable Control Unit — Hardware Wiring Guide

## GPIO Pin Map

| Component    | BCM GPIO | Physical Pin | Direction | Notes                  |
|--------------|----------|--------------|-----------|------------------------|
| START Button | GPIO 17  | Pin 11       | INPUT     | Pull-up, press = LOW   |
| STOP Button  | GPIO 27  | Pin 13       | INPUT     | Pull-up, press = LOW   |
| Green LED    | GPIO 22  | Pin 15       | OUTPUT    | Via 220Ω resistor      |
| Red LED      | GPIO 23  | Pin 16       | OUTPUT    | Via 220Ω resistor      |
| Active Buzzer| GPIO 24  | Pin 18       | OUTPUT    | Active buzzer (3.3V)   |
| GND (shared) | —        | Pin 6        | —         | Common ground          |

---

## Wiring Rules

- All components share **common GND** (Pin 6)
- Buttons connect **GPIO → GND** (no external resistor needed — internal pull-up enabled)
- Each LED **must** use a **220Ω resistor** in series
- Buzzer is **active type** (buzzes when pin goes HIGH), powered directly from GPIO 3.3V
- **Never connect to 5V GPIO** — Raspberry Pi GPIO is 3.3V logic only

---

## Button Wiring (per button)

```
GPIO pin ──────────┬────── [Button] ─── GND (Pin 6)
                   │
              (internal pull-up, enabled in software)
```

- At rest (button open):  GPIO reads HIGH (1)
- Button pressed:         GPIO reads LOW  (0)  ← falling edge = event

---

## LED Wiring (per LED)

```
GPIO pin ── [220Ω resistor] ── [LED anode (+)] ── [LED cathode (−)] ── GND
```

- Long leg of LED = anode (+) — faces the resistor
- Short leg of LED = cathode (−) — faces GND
- 220Ω limits current to ~15mA which is within Pi GPIO safe range

---

## Buzzer Wiring

```
GPIO 24 (Pin 18) ──── [Buzzer +] ──── [Buzzer −] ──── GND (Pin 6)
```

- Use an **active** buzzer (has internal oscillator, buzzes on DC)
- Do NOT use a passive buzzer (requires PWM tone generation)
- Verify polarity — most active buzzers have a + marking on the case

---

## Breadboard Quick-Reference

```
Raspberry Pi 40-pin header (relevant pins only):

  3.3V  [ 1] [ 2]  5V
  GPIO2 [ 3] [ 4]  5V
  GPIO3 [ 5] [ 6]  GND  ◄── common ground rail
  GPIO4 [ 7] [ 8]  GPIO14
    GND [ 9] [10]  GPIO15
 GPIO17 [11] [12]  GPIO18   GPIO17 = START button
 GPIO27 [13] [14]  GND      GPIO27 = STOP button
 GPIO22 [15] [16]  GPIO23   GPIO22 = Green LED, GPIO23 = Red LED
   3.3V [17] [18]  GPIO24   GPIO24 = Buzzer
```

---

## State Machine

| System State              | Green LED | Red LED | Buzzer  |
|---------------------------|-----------|---------|---------|
| Idle (not recording)      | OFF       | ON      | OFF     |
| Recording + hands in FOV  | ON        | OFF     | OFF     |
| Recording + NO hands in FOV | OFF     | ON      | **ON**  |

**Buzzer is a continuous alert signal** — it stays ON the entire time
hands are missing during recording. It turns OFF immediately when
hands are detected again or recording stops.

---

## Parts List

| Component          | Spec                        | Qty |
|--------------------|-----------------------------|-----|
| Push button        | Momentary, non-latching     | 2   |
| LED (green)        | 5mm, standard               | 1   |
| LED (red)          | 5mm, standard               | 1   |
| Resistor           | 220Ω, 1/4W                  | 2   |
| Active buzzer      | 3–5V, DC drive, active type | 1   |
| Breadboard / PCB   | Full-size breadboard or PCB | 1   |
| Jumper wires       | M-F for Pi header           | ~10 |
