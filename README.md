# extlaser

A parametric CO2 laser cutter, generated as a [SolidCraft](https://github.com/tangency-labs/solidcraft) assembly.

You give it three travels and a tube class. The generator derives the machine dimensions, places the CAD parts, checks rigid-part clearance through the travel, and writes the assembly, parts and bill of materials.

![The default machine, 400 x 300 x 50 mm with a 50 W tube: lid off and door down](docs/renders/open.png)

*Lid off and door down on the 400 x 300 x 50 mm machine with a 50 W tube. The grey intake behind the bed leads under the tube to the rear exhaust collar. More views at the end of this page.*

Picture generation uses a Vulkan driver with the loader supplied by the Nix wrapper, and `python -m extlaser build --no-render` runs geometry evaluation, clearance checks, and STEP and DXF exports without a graphics driver.

```
nix develop
task build            # build/lc400x300x50-50w/
task build -- --x 600 --y 400 --z 80 --power 80
```

**CAD prototype.** The drive uses one cut-length belt for X and one on each side for Y. Slotted idler mounts set tension on all three belts. [Drive geometry and assembly notes](docs/design.md#the-x-and-y-drives)

## Inputs

| Input | Meaning | Range |
| --- | --- | --- |
| `x_travel`, `y_travel` | the cutting travels | 100 .. 1500 mm |
| `z_travel` | the focus travel, from the focal point on the bed's surface upwards | 10 .. 80 mm |
| `tube_power` | the sealed CO2 tube's class: its length and diameter, and its PSU's size | 40, 50, 60, 80, 100, 130, 150 W |
| `panel_t` | the plywood thickness (walls, deck, base, door) | 3 .. 12 mm |

Y travel can be as short as 100 mm at every tube power. If the electronics
do not fit the starting frame, the generator grows the enclosure in 5 mm
steps while keeping the requested travels. `task show` reports the added
width and depth.

Three machines are in [`machines/`](machines): the default 400 x 300 x 50 mm with a 50 W tube, a 300 x 200 x 30 mm with a 40 W tube, and a 600 x 400 x 80 mm with an 80 W tube.

## What a build leaves

A rebuild replaces that machine's output folder.

```
build/lc400x300x50-50w/
  step/       the assembly (lc400x300x50-50w.step), every part, and the four moving groups:
              sub_gantry, sub_head, sub_lens, sub_door
  stl/        the printed parts
  dxf/        the sheets to cut (plywood panels, the window pane and meter plates), each with its
              holes and notches
  renders/    pictures of the machine closed, open and cut away, and a GLB to view it in
  reports/    bom.md (what to cut, print and buy), cut-list.md (bars and sheets),
              verification.json (every check's result), summary.json (the machine's numbers)
  bom.csv     the same bill of materials, for a spreadsheet
  scripts/    the SolidCraft command scripts the files were built from
  designs/    the SolidCraft designs
```

`task show` (or `python -m extlaser show --spec machines/default.json`) prints a machine's numbers without building it.

## How the machine is arranged

* **Frame**. The plywood walls screw to 2020 and 2040 extrusion. Most of the front is a lift-off door with a 3 mm acrylic window over the bed. The fixed strip at the left carries the tube current meter.
* **Motion**. The X belt's front strand grips the head. On each Y belt, both ends of the same strand seat against a 3 mm web in the clamp under the moving joint plate. The other strand runs freely through the block. The default cut lengths are 1,076.3 mm for X and 885.3 mm for each Y belt. Focus (Z) uses a NEMA17, a T8 lead screw and a guide rod.
* **Homing**. The west belt clamp trips X at the west end of the gantry beam. Each Y joint plate trips its own switch at the front of its rail, so the two Y motors home independently to square the gantry. The lens carriage trips Z at the top of its travel, against a switch hanging from the head shelf. Configure software travel limits for all three axes.
* **Door interlock**. The AZ15 body hangs below the front top rail near the right end. Its B1 key mounts on the inside of the door at the top latch edge. Wire the interlock to disable laser firing when the door opens, with axis motion remaining available. The CAD shows placement only.
* **Feet**. Four 40 × 15 mm rubber feet seat beneath the base on through-studs and steel spacers. They raise the underside of the frame 15 mm above the floor.
* **Optics**: the tube along the rear wall on printed cradles, three 20 mm silicon mirrors on printed mounts (fixed, on the gantry, on the head), a lens tube and an air nozzle.
* **Services**. Two coolant hoses run from the tube to rear bulkheads. The air-assist hose and moving cables use the X and Y drag chains. The default chains are 598 mm and 624 mm long, respectively. An internal duct connects the bed tray to the rear exhaust collar. [Service routing](docs/design.md#services)
* **Electronics**. A BIGTREETECH Octopus (CB1), a 24 V PSU and the laser PSU sit in a bay under the deck.

The default assembly places 114 distinct parts in 226 occurrences. Its standing envelope is 1160 × 625 × 435 mm and its modelled mass is 46.5 kg. Placed parts include the belts, four home switches, door interlock, feet and their hardware, meter and its clamp hardware, bulkhead unions, drag chains, internal exhaust and the exposed runs of hoses and wiring.

BOM-only entries include T-nuts and most fasteners, hose and wire stock for all runs including inside the chains, tube straps, mains wiring and controls, the chiller, air pump and valve, extractor blower and external duct. [Design notes](docs/design.md)

## Tube current meter

The fixed panel to the left of the door carries a front-facing 85C1-A
analogue DC meter with a 0–30 mA scale. Wire it in series in the tube's
return circuit as shown in the tube and power supply manufacturers'
diagrams. The meter shows the actual tube current independently of the
controller's request. A LightBurn power percentage is a request to the
power supply and does not correspond to the same percentage of the tube's
rated current or optical output. Watch the meter while setting maximum
power to stay within the tube manufacturer's current limit. The CAD shows
the meter placement and representative lead routing. The BOM lists wire lengths from the model.

> Have the high-voltage system installed and checked by someone qualified to work with laser power supplies.
> Even the return circuit can become hazardous under fault conditions.

## How it is checked

Inside `nix develop`, run `bash sweep.sh` or `task test:sweep` to verify
16 machines with SolidCraft. The sweep includes low-Z exhaust fits, the
right Y switch lead past the laser PSU, the anode lead past the bed rail
and bay brackets, and the 300 x 1500 x 80 mm tube witness case. A passing row has
zero interferences, sweep contacts and floating parts, all flexible ends
seated, and `0` and `PASS` in the last columns. Use `bash sweep.sh --help`
for the machine IDs and options. CI verifies the same 16 machines in
separate jobs.

`task test:matrix` runs `python -m extlaser matrix`. It constructs the parts
and assembly data for 4,620 combinations of X, Y, Z and tube power and checks
the 3 mm exhaust-to-tube clearance without the CAD kernel. It prints each
failing spec and exits with an error if any fail. The Nix layout matrix check
runs the same command.

`ruff check .` runs the same lint check as CI. `task test` runs the
kernel-free suite, including a 3 mm guard for the hoses, exhaust and
leads at home on all 4,620 layouts. The guard samples centrelines every
1 mm against the rigid geometry and subtracts the route radius. An
explicit allowlist gives the kernel measurements and signed distance
bands for openings and slots that an enclosing box fills in. Nix also
exposes the guard as the `flexible-clearance-matrix` check.

`task test:all` includes the 21 CAD tests. It builds the
three reference machines and checks the ten pictures of the 150 x 150 x 20
mm machine. A verified build runs these checks with `solidcraft-cli`.

The right Y switch lead passes above the PSU where its case reaches the
lead's deck penetration. The anode lead passes below the rear bed rail
and around the feet of the bay brackets. Both leads keep their seats and
bend radii. SolidCraft retries an unmeasured seating witness once at the
same centre, using a 0.05 mm sphere in place of the 0.02 mm sphere. The
report records the retry radius and any pairs that still lack measurements.

The exhaust uses a 75 mm internal duct and a narrower plenum if the standard
100 mm duct would leave less than 3 mm under the laser tube or the west cradle
intrudes into the centred plenum. The tapered collar fits a 100 mm external
duct in both cases. The smaller bore has about 44% less cross-sectional area,
which increases flow resistance and can reduce extraction airflow.

* Each part is one closed solid of the intended size.
* The assembly's bill of materials equals the generator's own placements.
* Each axis moves exactly the travel asked for.
* The rigid parts clear each axis sweep through its whole range and the door sweep through 95 degrees.
* The rigid parts clear the checked poses, including the work envelope's corners, Z up, and the door half and fully open.
* All rigid bodies form one connected group. Parts within 0.6 mm of each other count as touching.
* Each flexible route is seated at both ends within 0.6 mm and clears unrelated rigid parts by at least 3 mm at the modelled pose. Wires also clear the beam and mirrors by at least 10 mm.
* Every flexible pair is at least 0.5 mm apart at the modelled pose.
* Every rendered picture holds its whole subject, checked against the kernel's measurements and the picture's pixels.

For the default machine, `reports/verification.json` records 14 poses without interference and four sweeps without contact (X at 41 positions, Y at 31, Z at 11, and the door at 20). All 201 rigid bodies form one connected group. The report records 50 seated flexible ends and 300 flexible pairs, with a smallest gap of 1.0 mm between the air hose and cable bridge. `reports/summary.json` lists the rigid-check exclusions for the belts, hoses, drag chains, exhaust duct and wires.

The chain envelopes are evaluated at intervals of 0.5 mm or less, with rigid clearance bounded over the other axis. The default lower bounds are 3.150 mm for the X chain and 4.250 mm for the Y chain.
Both chains must clear every other flexible occurrence by at least 3 mm at the modelled pose and at SolidCraft stations no more than 100 mm apart through travel, including both overtravel ends. The other axes stay at the modelled position. Cables and hoses keep their drawn shapes and follow their mounting groups as the checked chain changes shape.

| Travel and tube | X chain at modelled pose / across travel | Y chain at modelled pose / across travel |
|---|---:|---:|
| 150 x 150 x 20 mm, 40 W | 3.100 / 3.100 mm | 3.750 / 3.750 mm |
| 400 x 300 x 50 mm, 50 W | 3.100 / 3.100 mm | 3.793 / 3.750 mm |
| 1500 x 1500 x 80 mm, 50 W | 3.250 / 3.250 mm | 3.793 / 3.750 mm |

Each home-switch end must have 10 mm of homing room for an estimated 6 mm
of roller movement. The report names the rigid pair or chain that limits
travel at each end of all three axes. [Home switch and travel details](docs/design.md#home-switches-and-door-interlock)

## Without Nix

Python 3.10 or newer (standard library only) and `solidcraft-cli` 0.58.0, from the Linux AppImage on SolidCraft's releases page, on `PATH` or named by `SOLIDCRAFT_CLI`:

```
pip install -e .[test]
python -m pytest tests -q -m "not cad"
python -m extlaser build --x 400 --y 300 --z 50 --power 50
```

The generator's tests need no CAD at all.

## Layout of the repository

| Path | What |
| --- | --- |
| `extlaser/layout.py` | every dimension of a machine, derived from its inputs: the single source of truth |
| `extlaser/parts.py` | every part as a SolidCraft command script |
| `extlaser/assembly.py` | where each part goes, the four moving groups and their joints |
| `extlaser/verify.py` | the travel, interference and support checks |
| `extlaser/build.py`, `report.py`, `renders.py` | one build: files, bill of materials, cut list, pictures |
| `extlaser/dsl.py`, `cad.py`, `boxes.py` | the command-script helpers, the `solidcraft-cli` driver, box arithmetic |
| `tests/` | the generator's tests (`cad` marks the ones that build) |
| `nix/`, `flake.nix` | `solidcraft-cli` from the official AppImage, and the development shell |

To change a bought-in part (a carriage, a tube, a pulley), change its entry in `extlaser/parts.py` or `extlaser/layout.py`: every hole and wall that depends on it moves with it.

## More views

The eight views below and the open view above are from the default build. The build also writes the gantry-group picture.

Pictures use Vulkan because SolidCraft 0.58.0's OpenGL renderer returns a black image for a translucent body, so a build that falls back to OpenGL reports `the picture is one flat colour: nothing was drawn`.

| | |
| --- | --- |
| ![Shut, from the front corner](docs/renders/iso.png) | ![From the front](docs/renders/front.png) |
| The bed is visible through the shut door. The round opening in the right wall is a 30 mm spare cable grommet cutout. The left wall has a matching cutout. | The gantry, head, drag chain, tubes and back wall show through the pane, with the bed below the window's lower sightline at this camera height. The meter sits on the fixed strip. The pair of holes above the right end of the window takes the interlock key fasteners. |
| ![Lid off, from above](docs/renders/top_open.png) | ![Cut at beam height, from above](docs/renders/beam_path.png) |
| The grey bar across the chamber from front to back is the lid's centre support rail (`top_y_1`), visible with the lid lifted off. The bed is seen directly from above. The dark U-shaped runs are the drag chains. The grey exhaust duct passes beneath the tube, and the orange line carries air. The round holes beside the bed take deck cable grommets. | The section at beam height cuts across the tube, X chain return and several cable risers, with the bed visible directly through the section. The round openings beside the bed are deck cable grommet cutouts. |
| ![Cut across the top of the bay](docs/renders/bay.png) | ![Front wall and door cut away](docs/renders/cutaway_front.png) |
| The section shows the controller, power supplies and staggered cable runs. The cut plane clips the rear cable risers, including the two Y stepper leads and the purple tube leads. Lower runs pass under the hatched deck rails and cross them in projection. The rectangular frame in the middle supports the bed above the cut. | The front section exposes the chamber and bay. It cuts through the X chain and the cables at the front of the bay. The round hole in the right wall is the spare cable pass-through. |
| ![Cut through the head, from the right](docs/renders/cutaway_side.png) | ![The head group on its own](docs/renders/sub_head.png) |
| The tapered exhaust plenum starts at the shallow rectangular intake behind the bed and connects to the round duct under the tube. The left Y stepper lead lines up with the plenum in this view and passes through the deck farther from the camera. The brass fittings connect the external hoses. The round opening below the cable runs is the left wall's spare cable pass-through. | The head group on its own: its printed carrier with the rail block and the two belt clamps, the Z motor, lead screw and guide rod, and the turning mirror on its 45 degree mount. The cables enter the X chain at the blue bracket. The orange air line connects to the nozzle on the lens carriage in the assembly. |

## License

MIT, see [LICENSE](LICENSE).
