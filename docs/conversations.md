---
description: >-
  Two conversations of an AI assistant with the tools of rodlift, as they happened: a
  flowing well and a rod-pumped well, and what to ask of a reply.
---

# Two conversations with an assistant

What does it look like when an assistant works with the [tools of rodlift](mcp.md)? Here
are two conversations as they happened, on 23 December 2026, with Claude Code 2.1.356 and the
model `claude-opus-5-6`. The assistant had the server of rodlift, over HTTP, and no other
tool. Each question was asked once, and nothing was corrected.

A model chooses its words and its calls each time anew. Another run gives another
conversation, and another model can do worse. What does not change is what a call answers:
a test of rodlift makes the 22 calls of this page again and compares the answers, and holds
the questions, the replies and the numbers of the tables to the record of the two
conversations, which the repository has in `tests/conversations`.

## A flowing well

The question:

> A vertical well, 2000 m deep, flows through 2 7/8 in tubing (inside diameter 62 mm). The oil is 30 °API, the gas gravity 0.7, the GOR 60 m3/m3 and the water cut 40 %. The reservoir pressure is 200 bar at 70 °C, the surface is at 25 °C. In a test it made 60 m3/d of liquid at a flowing bottomhole pressure of 160 bar. What will it flow against a wellhead pressure of 10 bar, and what if the water cut goes to 70 %?

The assistant made 11 calls:

| Tool | What was given | What came back |
|---|---|---|
| fluid_properties | 200 bar, 70 °C | `bubble_point` 122.3 bar |
| operating_point | water 40 %, `aziz_govier_fogarasi`, the default | `rate` 44.5 m³/d, `pressure` 170.4 bar |
| operating_point | water 70 %, `aziz_govier_fogarasi`, the default | `no_flow` |
| operating_point | water 40 %, `hagedorn_brown_modified` | `rate` 83.1 m³/d, `pressure` 144.6 bar |
| operating_point | water 70 %, `hagedorn_brown_modified` | `no_flow` |
| operating_point | water 40 %, `beggs_brill` | `rate` 61.5 m³/d, `pressure` 159.0 bar |
| operating_point | water 70 %, `beggs_brill` | `no_flow` |
| operating_point | water 70 %, `hagedorn_brown_modified`, with the curves | `no_flow` |
| operating_point | water 70 %, `aziz_govier_fogarasi`, the default, with the curves | `no_flow` |
| operating_point | water 70 %, `hagedorn_brown_modified`, gravity of the water 1.02 | `rate` 12.9 m³/d, `pressure` 191.4 bar |
| operating_point | water 70 %, `aziz_govier_fogarasi`, the default, gravity of the water 1.02 | `rate` 12.2 m³/d, `pressure` 191.9 bar |

This is the second of them. The numbers of the question are in it with the units that
they had there, and the bubble point is the one that the first call gave:

```json title="flowing-well-call.json"
{
  "name": "operating_point",
  "arguments": {
    "fluid": {
      "type": "BlackOil",
      "api": 30,
      "gas_sg": 0.7,
      "gor": {
        "value": 60,
        "unit": "m3/m3"
      },
      "water_cut": 0.4
    },
    "well": {
      "type": "Well",
      "pipe": {
        "type": "Pipe.vertical_well",
        "depth": {
          "value": 2000,
          "unit": "m"
        },
        "diameter": {
          "value": 62,
          "unit": "mm"
        }
      },
      "bottomhole_temperature": {
        "value": 70,
        "unit": "degC"
      },
      "surface_temperature": {
        "value": 25,
        "unit": "degC"
      },
      "wellhead_pressure": {
        "value": 10,
        "unit": "bar"
      }
    },
    "inflow": {
      "type": "CompositeIPR.from_test",
      "reservoir_pressure": {
        "value": 200,
        "unit": "bar"
      },
      "rate": {
        "value": 60,
        "unit": "m3/d"
      },
      "pressure": {
        "value": 160,
        "unit": "bar"
      },
      "bubble_point": {
        "value": 122.33,
        "unit": "bar"
      },
      "water_cut": 0.4
    },
    "units": {
      "system": "si",
      "pressure": "bar",
      "liquid_rate": "m3/d"
    }
  }
}
```

The reply:

> **At 40 % water cut the well should flow about 60 m³/d of liquid (roughly 45 to 85), about 36 m³/d of it oil. At 70 % it probably won't flow by itself, or will only trickle.**
>
> | Correlation | 40 % water: liquid rate | Flowing bottomhole pressure | 70 % water |
> |---|---|---|---|
> | Aziz-Govier-Fogarasi | 44 m³/d | 170 bar | no flow |
> | Beggs-Brill | 62 m³/d | 159 bar | no flow |
> | Hagedorn-Brown (modified) | 83 m³/d | 145 bar | no flow |
>
> **Inflow:** The calculated bubble point is 122 bar (Standing), below the 160 bar test pressure. The test therefore gives a productivity index of 60 / (200 − 160) = 1.5 m³/d per bar. I used the composite curve, which bends below the bubble point.
>
> **40 % water cut:** The spread comes from the tubing correlations, which differ at rates this low. The middle result is close to your test point.
>
> **70 % water cut:** There is less gas per m³ of liquid and the column is heavier, so the tubing needs more pressure than the reservoir gives at every rate.
>
> - **At 59 m³/d:** the tubing needs 179 to 192 bar (Hagedorn-Brown and Aziz), but the reservoir gives only 161.
> - **At about 6 m³/d:** the shortfall is only about 4 bar, so this end is sensitive to the inputs.
> - **With lighter water:** I assumed a water gravity of 1.07. At 1.02, the same two correlations give 12 to 13 m³/d of liquid, about 4 m³/d of oil. I wouldn't count on that being stable. Plan for artificial lift before the water cut gets that high.
>
> **Assumptions**
>
> - The GOR stays at 60 m³ per m³ of oil, and the productivity index and reservoir pressure don't change as the water cut rises.
> - The tubing runs to the full 2000 m, and the 10 bar wellhead pressure is absolute.
> - The fluid temperature is linear from 70 to 25 °C.
>
> **To narrow it down:** The wellhead pressure during the test would show which correlation fits this well, if the well was flowing up this tubing. The measured water gravity matters most for the 70 % case. If you send me both, I can rerun it.

What to read in it:

- **`no_flow` is an answer.** The tool says that the well does not flow at 70 % of
  water, with the default correlation and with the two others that the assistant asked
  for. It then asked for the curves, to see by how much.
- **The spread is part of the answer.** Three published correlations give 44, 62 and
  83 m³/d for the same well. The reply says so, and says which measurement would choose
  between them.
- **Some numbers are the model's own arithmetic**: the productivity index, the oil in a
  rate of liquid. They are right here, and no tool gave them.

## A rod-pumped well

The question:

> I have a rod-pumped well with the pump at 1500 m: a 1 3/4 in plunger, anchored 2 7/8 in tubing (2.441 in inside), 600 m of 7/8 in rods over 900 m of 3/4 in rods, grade D, and a 1 1/4 in polished rod. The surface stroke is 86 in at 8 strokes/min. The oil is 30 °API with a gas gravity of 0.7 and a GOR of 60 m3/m3, the water cut is 40 %, and the wellhead pressure 5 bar. The reservoir has 90 bar at 70 °C, the surface is at 25 °C, and a test gave 20 m3/d of liquid at 50 bar flowing. What rate should I get, do the rods hold, and is it worth going to 10 strokes/min?

The assistant made 11 calls:

| Tool | What was given | What came back |
|---|---|---|
| fluid_properties | 90 bar, 70 °C | `bubble_point` 122.3 bar, `oil_viscosity` 1.6 cP |
| fluid_properties | 50 bar, 47.5 °C | `bubble_point` 112.2 bar, `oil_viscosity` 4.2 cP |
| inflow | the test, by the relationship of Wiggins | `max_rate` 36.9 m³/d |
| rod_pump_operating_point | 8 strokes/min, 50 % of the gas separated | `rate` 24.1 m³/d, `intake_pressure` 40.0 bar |
| rod_pump_operating_point | 10 strokes/min, 50 % of the gas separated | `rate` 27.6 m³/d, `intake_pressure` 30.6 bar |
| rod_pump_operating_point | 8 strokes/min, 80 % of the gas separated | `rate` 26.7 m³/d, `intake_pressure` 33.2 bar |
| rod_pump_operating_point | 8 strokes/min, 0 % of the gas separated | `rate` 21.6 m³/d, `intake_pressure` 46.3 bar |
| rod_pump_design_checks | 8 strokes/min, 50 % of the gas separated | `peak_polished_rod_load` 57.0 kN, `loading_percent` 68.4 and 64.4 |
| rod_pump_design_checks | 10 strokes/min, 50 % of the gas separated | `peak_polished_rod_load` 63.7 kN, `loading_percent` 78.3 and 77.7 |
| rod_pump_design_checks | 10 strokes/min, 80 % of the gas separated, 150 bar above the pump, 20 bar at its intake | `peak_polished_rod_load` 70.6 kN, `loading_percent` 86.7 and 86.5, the 3/4 in rods in compression |
| rod_pump_operating_point | 10 strokes/min, 80 % of the gas separated | `rate` 30.8 m³/d, `intake_pressure` 21.3 bar |

The reply:

> **Expect about 24 m³/d of liquid (roughly 14 m³/d of oil) at 8 strokes/min. The grade D rods hold with margin. Going to 10 strokes/min adds about 3.5 m³/d and the rods still pass, so it is worth doing if your gearbox and unit structure have room.** I couldn't check those without the pumping unit's data.
>
> | | 8 strokes/min | 10 strokes/min |
> |---|---|---|
> | Liquid rate | 24.1 m³/d | 27.6 m³/d (+15 %) |
> | Oil at 40 % water cut | about 14.5 m³/d | about 16.6 m³/d |
> | Pump intake pressure | 40 bar | 31 bar |
> | Peak / minimum polished-rod load | 57.0 / 28.4 kN | 63.7 / 24.3 kN |
> | Goodman loading, 7/8 in rods | 68 % | 78 % |
> | Goodman loading, 3/4 in rods | 64 % | 78 % |
>
> The Goodman loadings already include a 0.9 service factor for salt water. With H₂S the usual factor for grade D is 0.7, and the margin would be much thinner.
>
> **Is 10 strokes/min worth it?**
>
> - **Cost:** the 15 % more liquid comes with 12 % more peak load and a load range about 38 % wider. There are also 25 % more cycles, so expect more rod and tubing wear.
> - **Rod buckling:** I ran a harsh case at 10 strokes/min, with 150 bar above the pump, 20 bar intake and a different rod motion. Stress stayed at 87 %, but the bottom of the 3/4 in rods went into compression, so the check failed. Consider sinker bars if you speed up.
> - **Gas first:** the bubble point is about 122 bar, above your 90 bar reservoir pressure, so free gas reaches the pump. Better gas separation gains nearly as much as the extra speed:
>
> | Gas separated at the pump | 8 strokes/min | 10 strokes/min |
> |---|---|---|
> | 0 % | 21.6 m³/d | not run |
> | 50 % (assumed above) | 24.1 m³/d | 27.6 m³/d |
> | 80 % | 26.7 m³/d | 30.8 m³/d |
>
> I would improve the gas anchor or set the pump below the perforations first, if possible, then speed up. The reservoir's maximum is about 37 m³/d, so gains shrink as you draw it down.
>
> **What I assumed**
>
> - **Pump:** at the perforations, with 0.3 m valve spacing and no plunger leakage. A worn pump would deliver less.
> - **Motion and damping:** simple harmonic rod motion and 4 cP fluid around the rods.
> - **Inflow:** a Wiggins oil-and-water curve fitted to your single test, with 50 and 90 bar taken as absolute.
>
> **To firm this up,** send me the unit's API designation, its linkage dimensions, and the counterbalance if you know it. I can then check gearbox torque and structure load. A fluid level or dynamometer card at 8 strokes/min would show whether 50 % gas separation is realistic.

What to read in it:

- **The question left things out, and the reply says what was put in their place**: the
  gas that is separated at the pump, the spacing of its valves, the viscosity around the
  rods, the motion of the unit. The rate moves from 21.6 to 26.7 m³/d with the first of
  them alone.
- **Not all of it comes from rodlift.** The service factor of 0.7 for H₂S, the advice on
  sinker bars and that on the depth of the pump are what the model knows, or believes
  that it knows. No tool gave them, and rodlift does not vouch for them.
- **It did not check the pumping unit**, and says so. The tool does that where the call
  has the unit: its dimensions for the torque, its API designation for its ratings.

## What to ask of a reply

- The status, the method and the warnings are in every answer. If a reply does not say
  them, ask for them.
- Ask which numbers come from a call. A client usually shows the calls, with their
  arguments: they are where a misread unit or a wrong depth is seen.
- Ask what was assumed.
