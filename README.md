# extlaser

A parametric CO2 laser cutter, generated as a [SolidCraft](https://github.com/tangency-labs/solidcraft) assembly.

You give it three travels and a tube class. It derives every other dimension, models every part, places all of them, drives the axes through their travel to prove that nothing collides and nothing is left hanging, and writes the assembly, the parts and the paperwork.

![The default machine, 400 x 300 x 50 mm with a 50 W tube: lid off and door down](docs/renders/open.png)

*Lid off and door down, the 400 x 300 x 50 mm machine with a 50 W tube: the bed on its tray, the gantry over it, the tube along the rear wall.  More views at the end of this page.*

```
nix develop
task build            # build/lc400x300x50-50w/
task build -- --x 600 --y 400 --z 80 --power 80
```

**This is a model, not a built machine.** It has been drawn and checked in a CAD kernel; no part of it has been cut, printed, wired or fired yet. Measure what you can actually buy before cutting anything (see [the parts it assumes](docs/design.md#the-bought-in-parts-it-assumes)).

## Inputs

| Input | Meaning | Range |
| --- | --- | --- |
| `x_travel`, `y_travel` | the cutting travels | 100 .. 1500 mm |
| `z_travel` | the focus travel, from the focal point on the bed's surface upwards | 10 .. 80 mm |
| `tube_power` | the sealed CO2 tube's class: its length and diameter, and its PSU's size | 40, 50, 60, 80, 100, 130, 150 W |
| `panel_t` | the plywood thickness (walls, deck, base, door) | 3 .. 12 mm |

Three machines are in [`machines/`](machines): the default 400 x 300 x 50 mm with a 50 W tube, a 300 x 200 x 30 mm with a 40 W tube, and a 600 x 400 x 80 mm with an 80 W tube.

## What a build leaves

```
build/lc400x300x50-50w/
  step/       the assembly (lc400x300x50-50w.step), every part, and the four moving groups:
              sub_gantry, sub_head, sub_lens, sub_door
  stl/        the printed parts
  dxf/        the plywood panels, each with its holes and notches
  renders/    pictures of the machine closed, open and cut away, and a GLB to view it in
  reports/    bom.md (what to cut, print and buy), cut-list.md (bars and sheets),
              verification.json (every check's result), summary.json (the machine's numbers)
  bom.csv     the same bill of materials, for a spreadsheet
  scripts/    the SolidCraft command scripts the files were built from
  designs/    the SolidCraft designs
```

`task show` (or `python -m extlaser show --spec machines/default.json`) prints a machine's numbers without building it.

## How the machine is arranged

* **Frame**: 2020 and 2040 aluminium extrusion with inside corner brackets, the way Voron printers are built, so every panel is a flat plywood sheet with holes on the slot lines and no folds. The front wall is the door, on a lift-off hinge.
* **Motion**: CoreXY. Two NEMA17 motors on printed towers behind the gantry, GT2 belts with the toothed idlers on printed posts at the ends of the gantry beam, MGN12 rails and carriage blocks. Focus (Z) is a NEMA17 on a T8 lead screw with a guide rod.
* **Optics**: the tube along the rear wall on printed cradles, three 20 mm silicon mirrors on printed mounts (fixed, on the gantry, on the head), a lens tube and an air nozzle.
* **Electronics**: a BIGTREETECH Octopus (CB1) running Klipper's `corexy` kinematics with a laser tool, a 24 V PSU, the laser PSU, all in a bay under the deck.

[docs/design.md](docs/design.md) explains every derived number, what is simplified, and how the result is checked.

## How it is checked

`task test` runs the generator's own tests on six machine sizes without CAD: the layout's constraints, every sheet outline, every rotation, the frame's boxes against each other.

`task test:all` (or `task build`, which verifies by default) also builds with `solidcraft-cli` and fails the build unless:

* every part comes out as one closed solid of the size it was meant to be;
* the assembly's bill of materials equals the generator's own placements;
* each axis moves exactly the travel asked for;
* nothing touches while each axis is swept through its whole range and the door through 95 degrees;
* no two parts overlap at the work envelope's corners, with Z up, or with the door half and fully open;
* the machine is one connected thing: no part floats free of the rest (parts within 0.6 mm of each other count as touching);
* every picture holds its whole machine: the camera is worked out from what the kernel measures, and the picture's own pixels are read back to confirm nothing ran off an edge.

The verdict is printed, and the detail is in `reports/verification.json`.  For the default machine that file currently reads: 14 poses without interference, four sweeps without contact (X at 41 positions, Y at 31, Z at 11, the door at 20), and 142 bodies in one connected group.

`task test:all` runs the same build on a 150 x 150 x 20 mm machine and checks its ten pictures too.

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

All six are of the default machine, straight from `task build`.  A build writes ten pictures: these, the front, the two gantry and head groups on their own, and the one at the top of this page.

| | |
| --- | --- |
| ![Shut](docs/renders/iso.png) | ![Lid off, from above](docs/renders/top_open.png) |
| Shut. | Lid off, from above: the tube along the rear wall, the two turning mirrors, the gantry, the head and the bed. |
| ![Cut at beam height, from above](docs/renders/beam_path.png) | ![Cut across the top of the bay](docs/renders/bay.png) |
| Cut at beam height, from above: tube, mirrors, gantry and head. | Cut across the top of the bay, from above: the controller and the two power supplies under the deck. |
| ![Front wall and door cut away](docs/renders/cutaway_front.png) | ![Cut through the head, from the right](docs/renders/cutaway_side.png) |
| Front wall and door cut away: the chamber, and the electronics under the deck. | Cut through the head at rest, seen from the right: base, electronics bay, deck, bed, head, beam, tube. |

## License

MIT, see [LICENSE](LICENSE).
