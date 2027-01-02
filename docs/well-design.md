# Designing a rod-pumped well

This guide goes through the design of one rod-pumped well from start to finish: what the
reservoir can deliver, which pump size and pumping speed reach that rate, and whether the
rods and the pumping unit can carry the loads. Every step uses a public rodlift function,
and the test suite checks every number that an example gives, in its comments and in the
text.

The well: a 1,200 m (3,937 ft) pump setting depth, 2⅞ in tubing anchored near the pump, a
32 °API oil with 50 % water, and a well test of 150 bbl/d at a flowing bottomhole pressure
of 800 psi with a static reservoir pressure of 1,500 psi.

## 1. What the reservoir can deliver

Vogel's inflow curve, fitted to the test, gives the rate at any bottomhole pressure. Here
it is used for the total liquid, the usual practice for a pumped well with water:

```python
from rodlift import units
from rodlift.inflow import VogelIPR
from rodlift.pvt import BlackOil

IN, PSI = units.INCH, units.PSI
BPD = units.BBL_PER_DAY  # m³/s per bbl/d
LBF = units.LBF  # N per lbf

fluid = BlackOil(api=32.0, gas_sg=0.75, gor=60.0, water_cut=0.5)  # GOR in m³/m³
ipr = VogelIPR.from_test(1500 * PSI, 150 * BPD, pressure=800 * PSI)
ipr.max_rate / BPD               # bbl/d at zero bottomhole pressure (about 225)
```

So the well can make at most about 225 bbl/d, and only with the pump intake pressure
drawn down close to zero.

<!-- numbers:
225 bbl/d = ipr.max_rate / BPD
-->

## 2. The rod string, tubing and pumping unit

A two-taper Grade D string (⅞ in over ¾ in), the tubing, and a conventional (Class I)
pumping unit described by its API Spec 11E dimensions:

```python
from rodlift.rodpump import PumpingUnit, RodSection, RodString, Tubing

rods = RodString(
    (
        RodSection(length=480.0, diameter=0.875 * IN),
        RodSection(length=720.0, diameter=0.75 * IN),
    ),
    polished_rod_diameter=1.25 * IN,
)
tubing = Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN, anchored=True)


def pumping_unit(strokes_per_minute: float) -> PumpingUnit:
    return PumpingUnit(
        geometry="class_i",
        a=111 * IN, c=96.05 * IN, p=114 * IN, r=37 * IN, k=151.34 * IN, i=96 * IN,
        strokes_per_minute=strokes_per_minute,
    )


pumping_unit(8.0).stroke_length / IN   # polished-rod stroke, in (about 88.3)
```

## 3. Pump size and pumping speed

For each candidate plunger size and speed, `rod_pump_operating_point` finds the pump
intake pressure at which the pump's delivery, less plunger slippage, equals what the
reservoir supplies. It runs the wave-equation simulation at each trial pressure, so the
loads below come from the same run:

```python
from rodlift.nodal import rod_pump_operating_point
from rodlift.rodpump import Pump


conditions = dict(
    wellhead_pressure=100 * PSI,
    pump_temperature=330.0,         # K
    surface_temperature=300.0,      # K
    damping_viscosity=0.005,          # Pa·s, for the rod-fluid damping
    pressure_below_pump=30 * PSI,   # liquid between the pump and the perforations
    plunger_clearance=0.004 * IN,   # diametral fit, for the slippage
    plunger_length=48 * IN,
)
designs = {}
for diameter, speed in [(1.5, 8.0), (1.75, 8.0), (2.0, 8.0), (2.0, 10.0)]:
    pump = Pump(plunger_diameter=diameter * IN, dead_space=0.5)
    op = rod_pump_operating_point(
        ipr, rods, tubing, pump, pumping_unit(speed), fluid, **conditions
    )
    designs[diameter, speed] = op
    print(f"{diameter} in, {speed:4.1f} spm: {op.rate / BPD:5.1f} bbl/d, "
          f"intake {op.intake_pressure / PSI:4.0f} psi")
```

which prints

```text
1.5 in,  8.0 spm: 135.5 bbl/d, intake  857 psi
1.75 in,  8.0 spm: 162.8 bbl/d, intake  686 psi
2.0 in,  8.0 spm: 179.5 bbl/d, intake  562 psi
2.0 in, 10.0 spm: 192.8 bbl/d, intake  447 psi
```

A small pump leaves the intake pressure high and much of the well's potential unused.
The 2 in plunger at 10 strokes/min produces the most, about 193 bbl/d; the inflow curve
is flattening towards its 225 bbl/d maximum, so larger pumps would add little.

The lower the intake pressure, the more of what enters the pump is free gas: 43 % of the
volume at 447 psi, against 19 % at 857 psi. That gas is compressed before the travelling
valve opens, and what is left between the valves expands before the standing valve
opens, so the pump takes in fluid over 91 % of its stroke in the last design, against
97.9 % in the first. The rates above are the liquid that comes in over that effective
stroke:

```python
from rodlift.rodpump import free_gas_fraction

first, last = designs[1.5, 8.0], designs[2.0, 10.0]
free_gas_fraction(fluid, pressure=last.intake_pressure, temperature=330.0)   # (about 43 %)
free_gas_fraction(fluid, pressure=first.intake_pressure, temperature=330.0)  # (about 19 %)
last.pump.effective_pump_stroke / last.pump.pump_stroke     # (about 91 %)
first.pump.effective_pump_stroke / first.pump.pump_stroke   # (about 97.9 %)
```

<!-- numbers:
193 bbl/d = last.rate / BPD
225 bbl/d = ipr.max_rate / BPD
43 % = free_gas_fraction(fluid, pressure=last.intake_pressure, temperature=330.0)
447 psi = last.intake_pressure / PSI
19 % = free_gas_fraction(fluid, pressure=first.intake_pressure, temperature=330.0)
857 psi = first.intake_pressure / PSI
91 % = last.pump.effective_pump_stroke / last.pump.pump_stroke
97.9 % = first.pump.effective_pump_stroke / first.pump.pump_stroke
-->

Each result reports its `status`: `"ok"` means that the pump's delivery and the inflow
agree at the intake pressure returned, and anything else says why they do not (a
pumped-off well, a pump that tags, a well that would flow). `op.ok` is true for `"ok"`
alone, and [Results that did not succeed](scope.md#results-that-did-not-succeed) lists
the others. The function also passes on the warnings of the simulation at the point it
returns.

## 4. Can the pumping unit carry it?

The counterbalance that equalises the upstroke and downstroke torque peaks, the gearbox
torque over the cycle, and the unit's ratings from its API Spec 11E designation
(C-228D-213-86: 228,000 in·lbf gearbox, 21,300 lbf structure, 86 in nominal maximum
stroke; the exact stroke of the longest crank hole is the 88.3 in computed above):

```python
from rodlift.rodpump import (
    CrankCounterbalance, check_pumping_unit, optimum_counterbalance, torque_analysis,
)


def check_unit(diameter: float, speed: float):
    result = designs[diameter, speed].pump  # the simulation at the operating point
    unit = pumping_unit(speed)
    moment = optimum_counterbalance(result, unit)
    torque = torque_analysis(result, unit, CrankCounterbalance(max_moment=moment))
    return check_pumping_unit("C-228D-213-86", result, torque)


fast = check_unit(2.0, 10.0)
fast.torque_loading_percent      # gearbox, % of its rating (about 76.4)
fast.speed_loading_percent       # % of the critical speed (about 55)
```

At 10 strokes/min the gearbox works at about three quarters of its rating and the unit
runs at 55 % of its critical speed: within the ratings. At 8 strokes/min the same pump
gives 179 bbl/d, 7 % less, with the gearbox at 71 % of its rating:

```python
1 - designs[2.0, 8.0].rate / designs[2.0, 10.0].rate     # rate given up (about 7 %)
(designs[2.0, 10.0].rate - designs[2.0, 8.0].rate) / BPD  # the same, bbl/d (about 13.3)
slow = check_unit(2.0, 8.0)
slow.torque_loading_percent      # gearbox, % of rating (about 71)
slow.structure_loading_percent   # structure, % of rating (about 51.5)
slow.speed_loading_percent       # % of the critical speed (about 44)
```

<!-- numbers:
88.3 in = pumping_unit(8.0).stroke_length / IN
55 % of its critical speed = fast.speed_loading_percent / 100
179 bbl/d = designs[2.0, 8.0].rate / BPD
7 % less = 1 - designs[2.0, 8.0].rate / designs[2.0, 10.0].rate
71 % of its rating = slow.torque_loading_percent / 100
44 % = slow.speed_loading_percent / 100
13.3 bbl/d = (designs[2.0, 10.0].rate - designs[2.0, 8.0].rate) / BPD
25 % more strokes = 10.0 / 8.0 - 1
-->

The critical speed is the speed above which the rods could not follow the falling
horsehead on the downstroke; at 44 % of it the unit is far from that limit. The design
here takes the 2 in pump at 8 strokes/min: the last 13.3 bbl/d would cost 25 % more
strokes, and with them more wear of the rods, the pump and the gearbox (10 strokes/min
remains available, within the ratings, if the extra production is worth it):

```python
op = designs[2.0, 8.0]
op.status                        # "ok": pump and reservoir balance
op.rate / BPD                    # bbl/d (about 179.5)
op.intake_pressure / PSI         # psi (about 562)
op.slippage / BPD                # plunger slippage, bbl/d (about 1.6)
result = op.pump
result.surface_load.max() / LBF  # peak polished-rod load, lbf (about 10960)
result.effective_pump_stroke / result.pump_stroke   # part of the stroke that takes in fluid (about 93.5 %)
```

## 5. Can the rods carry it?

`rod_string_loading` places each taper's maximum and minimum stress on the modified
Goodman diagram, here with the API service factor for Grade D rods in salt water:

```python
from rodlift.rodpump import SERVICE_FACTORS, rod_string_loading

rod_check = rod_string_loading(
    result, service_factor=SERVICE_FACTORS["D"]["salt_water"]
)
rod_check.loading_percent[0]     # top taper, % of the allowable stress (about 61)
rod_check.loading_percent[1]     # bottom taper, % (about 57)
rod_check.in_compression         # (False, False): no taper goes into effective compression
```

Both tapers stay well below 100 %, and neither goes into compression. The Goodman
check uses the true stress in the rods; compression is judged on the effective load,
the true load plus the local fluid pressure times the rod cross-section. On the
downstroke the true load of the bottom rods is negative, because the tubing pressure
pushes on the rod end, but that hydrostatic load cannot buckle them. A negative
effective load could: sinker bars or a heavier bottom taper are the usual remedies
when `in_compression` flags a taper.

## 6. After start-up: checking with a fluid level

Once the well runs, an acoustic survey gives the fluid level in the annulus.
`pump_intake_pressure` converts it to an intake pressure (casinghead pressure, gas column
and the annular liquid column, lightened by the gas flowing up the annulus) to compare
with the design. The liquid of that column is usually oil, although the well makes 50 %
of water: in steady pumping the water has separated below the pump (Takacs 2015, Section
6.2.3.2). The fluid of the design gives its density, here halfway down the column:

```python
from rodlift.rodpump import pump_intake_pressure

annulus = fluid.properties(pressure=230 * PSI, temperature=326.0)  # halfway down
annulus.oil_density              # kg/m³ (about 835)
survey = pump_intake_pressure(
    casing_pressure=50 * PSI,
    fluid_level=900.0,               # m from the surface
    pump_depth=1200.0,               # m
    gas_sg=0.75,
    liquid_density=annulus.oil_density,
    surface_temperature=300.0,
    pump_temperature=330.0,
)
survey.intake_pressure / PSI     # psi (about 410)
```

<!-- numbers:
410 psi = survey.intake_pressure / PSI
562 psi = op.intake_pressure / PSI
-->

Here the survey gives about 410 psi against the 562 psi of the design: the pump draws
the well down more than predicted. An intake pressure well above the design value would
mean the pump is not delivering what was expected (worn pump, gas interference, a leak);
one near it confirms the design. `rodlift.rodpump.diagnose` then turns a measured
surface card into a pump card to find out which.
