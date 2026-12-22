# Design notes

How the machine is arranged, what it assumes about the parts it is built
from, and what it leaves out.  The numbers are all derived in
`extlaser/layout.py`; this page explains them.

## Inputs and conventions

| Input | Meaning | Range |
| --- | --- | --- |
| `x_travel`, `y_travel` | the cutting travels | 100 .. 1500 mm |
| `z_travel` | the focus travel, from the focal point on the bed's surface upwards | 10 .. 80 mm |
| `tube_power` | the sealed CO2 tube's class: fixes its length and diameter and its PSU's size | 40, 50, 60, 80, 100, 130, 150 W |
| `panel_t` | the plywood thickness (the walls, deck, base, door) | 3 .. 12 mm |

World coordinates: X left to right, Y front to rear, Z up.  The origin is the
centre of the bed in X and Y and the underside of the frame in Z.  Every part
is placed at the home pose: X = Y = 0 (the lens over the bed's centre), Z = 0
(the focal point on the bed's surface, the nozzle tip 3 mm above it), door shut.

## The vertical stack

Everything hangs off the deck's height.  Measured from the deck's top surface:

| Height | What |
| --- | --- |
| 0 | deck: the floor of the cutting chamber, 6 mm plywood on the mid rails |
| -11 | top of the honeycomb bed, in a shallow well in the deck's opening |
| 40 .. 48 | Y rails, on the 2040 end stacks |
| 53 .. 59 | joint plates under the gantry beam |
| 59 .. 99 | the gantry beam (2040 on edge) |
| 79 | centreline of the X rail on the beam's front face |
| 47 | centre plane of both Y belts beside the end stacks |
| 114 | centre plane of the X belt over the beam |
| SH = z_beam - 24 | the head's shelf: its underside; the Z drive hangs below it, the turning mirror's mount stands on it |
| z_beam - 18 | the shelf's top, the Z motor's face, the mirror mounts' bases |
| z_beam | the beam's centreline: tube, M1, M2, M3 and the lens at Z top |

The beam height follows from the Z travel.  At Z top the lens carriage (16 mm
above the lens) and the nut's flange on it (3 mm) stop at least 10 mm short of the
25 mm coupler, which hangs 1 mm under the 6 mm shelf; the turning mirror's
mount is 6 mm of base and 18 mm to the mirror centre.  So:

    z_beam = max(z_lens0 + 19 + 10.5 + 25 + 1 + 6 + 18 + z_travel, deck + 147)
           = max(z_lens0 + 79.5 + z_travel, deck + 147)

with `z_lens0 = z_bed + 50.8` (the lens's focal length). The floor keeps
the shelf at least 2 mm above the X belt clamps at short Z travel. The clear
wall height leaves 25 mm above the X motor body or above the tube, whichever
is higher, rounded up to 5 mm. The top and bottom rails add 40 mm.

## The X and Y drives

The X belt runs over the gantry beam in one plane. A toothed idler at the
west end and a NEMA17 with a GT2 pulley at the east end both ride the gantry.
Their axes are 30 mm from the beam ends and 3 mm behind its centreline, so
the pitch lines of the straight runs are 3.1 mm forward and 9.1 mm rearward.
One clamp on each side of the head holds a belt end in the front run. The
rear run passes behind both clamps. As the motor circulates the belt, the
two ends travel together with the head. The motor's shaft extends down
through its mount to the pulley.

Each Y side has a belt around its rear motor pulley and front idler. The
motor tower and idler pedestal stand on the deck, on the same line 45 mm
inboard of the Y rail. The motor is 115 mm behind the bed's rear edge.
The idler is 60 mm ahead of the gantry centreline at the front of travel.
The clamp under each moving joint plate sits 15 mm behind the gantry
centreline. Both ends occupy the strand at local X = −6.1 mm. The idler
end enters from the front and the motor end from the rear. Each seats
8.5 mm into its blind channel against a 3 mm web and is held by a set
screw from below. The strand at local X = +6.1 mm travels freely through
the other guide. When the motor turns, both gripped ends move in the same
direction and pull the joint plate with them.

The Y rails sit 116 mm out from the bed edges. The 2040 beam stops 15 mm
short of each rail, leaving room above the Y carriage bolts. The X drive
mounts sit wholly on the beam, and the nearest head clamp clears its mount
by at least 9 mm throughout travel and adjustment. Each motor tower base
is 3 mm clear of its end stack in X.

The BOM lists one **1,076.3 mm** X belt and two **885.3 mm** Y belts for the
default machine. Each open GT2 belt is 6 mm wide and 1.38 mm thick. The cut
length follows the pitch line around two half-wraps at a 6.1 mm radius
and along two straight spans at the nominal idler settings. On X the head
replaces 46 mm of the front span. On Y the web replaces 3 mm of one span.
Both lengths include the seated ends and are independent of axis pose.

Each idler has 6 mm of longitudinal adjustment. The X mount slides along
the beam's existing top T-slot. Each Y pedestal slides on two slots over
fixed round deck holes. Fit the Y motors to their towers from underneath
before bolting the towers to the deck. Route the open Y belt through the
free guide and around the two pulleys before seating and securing its ends.
On X, leave the rear strand slack enough to move it aside while tightening
the head clamp screws. Move each idler away from its motor to take up slack,
then tighten its two mounting screws. Fit the axle spacers and washers
against the bearing inner races so tightening the axles leaves the idlers
free to spin. Match the pedestal's 5.2 mm insert bore to the selected M5
insert's installation diameter.

Each belt is one solid at the home pose. The belt clearances are measured
outside their clamp, pulley and idler assemblies. The drive mounts, axles
and motors are part of those assemblies.

## The optics

    tube (along X, at the rear) --+X--> M1 (on its tower) --(-Y)--> M2 (on the beam's left end)
                                   --(+X)--> M3 (on the head) --(-Z)--> lens --> work

The tube lies along the rear wall on two printed cradles, its output end 50 mm
from mirror 1.  M1 turns the beam forward along x = xL, the Y rail's line;
M2 rides the gantry at that x, 50 mm ahead of the gantry's centreline. It
turns the beam east along the head's line to M3, which turns it down through
the lens.
All three are 20 mm silicon mirrors on printed mounts: the mirror sits 0.2 mm
in front of a 45-degree sail with its face on the mount's origin plane.

A plywood screen stands between the working area and the tube, in holders on
the deck, clear of the motor towers and the cradles.

## The Z stage: focus

A NEMA17 over the head's shelf drives a T8 lead screw through a rigid coupler;
an 8 mm rod beside it guides.  Both run down through the printed lens
carriage, which also holds the lens tube and the air nozzle.  The screw and
the rod are cut from the shelf height so that at Z = 0 both still run through
the carriage and stop well above the bed.

## The frame and the panels

2020 extrusion, as Voron and most small printers use it, with cast inside
corner brackets (two 4 mm leaves and a diagonal web, 20 x 20 x 20) in every
concave corner:

* a bottom ring on rubber feet, carrying the base panel;
* four posts;
* a mid ring 130 mm up, carrying the deck, with Y members under the end stacks
  and crossmembers under the motor towers and the tube;
* a top ring under the lid.

Below the deck is the electronics bay (104 mm clear); above it the cutting
chamber. The clear width starts with room for the rails and the tube. The
clear depth starts with 80 mm in front of the bed and room for the tube
behind it. The electronics can add width or depth to this frame without
moving the rails or changing the requested travels.

The flat plywood walls screw to the frame's outer faces. Most of
the front is a door that drops forward and down on two lift-off hinges.
A 110 mm fixed front strip at the left carries the meter. Both hinge
centres sit 105 mm in from their respective ends of the moving door, with
the pins wholly inboard of the posts. The lid is 3 mm polycarbonate.

The door carries a window over the bed: an opening across the band between the
mid ring and the top ring, between the meter strip and the right post. A 3 mm acrylic pane lies
flat on the door's inside, 20 mm past the opening on every side, and four
plywood strips clamp it (the bottom and top ones the whole width of the pane,
the other two between them), each screwed through door, pane and strip with
M4 screws and nuts at most 150 mm apart.  The window lies within the depth of
the front rails, so the swinging door clears the frame.  The pane stops 2 mm
short of every member in its depth: the posts' brackets, the mid ring, and the
top corners' brackets, whose diagonal webs bring the pane's top edge 18 mm
below the top ring.  (`Layout.window()` refuses an opening under 60 x 60 mm;
nothing inside the allowed inputs comes near it: the smallest of the three
machines in `machines/` gets 896 x 165 mm.)

The deck's opening takes the bed: a honeycomb panel on a steel tray on a small
2020 frame hung from the deck's underside by printed Z brackets, so the bed
does not depend on anything in the bay.

Brackets standing on the bottom rails are notched out of the base panel; the
deck and base are notched at the posts' corners.

The four Ø40 × 15 mm rubber feet have M8 × 40 studs. A 20 mm steel spacer
on each stud spans from the rubber to the underside of the base panel,
which rests on top of the bottom rails. Insert the studs through the base
and fit a flat washer and thin M8 nut from the bay. Each stud is 11.5 mm
from the inner face of its side rail and 31.5 mm inboard of the end rail's
inner face. Those offsets clear the corner brackets and leave room for a
socket. The frame underside stays at CAD Z = 0 and the four floor faces
are at Z = −15 mm. The default nominal envelope is 1160 × 625 × 435 mm.
Place the front of the frame near the bench edge if opening the door to
95°, where the far edge can swing below the feet.
[Machinery foot mounts](https://www.barnwell.co.uk/products/machinery-foot-mounts/)

## Home switches and door interlock

| Axis | KW12-3 mounting point | Striker at home |
| --- | --- | --- |
| X | West end of the beam, on a bracket screwed into the top slot. The bracket puts the switch forward of the beam and to the side of the belt runs. | The west belt clamp rolls onto the lever at `x_left`. |
| Y, left | Through-bolted to the deck forward of the left joint plate and outboard of the left Y rail. | The front lower edge of the left joint plate meets the roller at `y_front`. |
| Y, right | Through-bolted to the deck forward of the right joint plate and outboard of the right Y rail. | The front lower edge of the right joint plate meets the roller at `y_front`. |
| Z | Screwed to the underside of the head shelf at the right side of the Z stage. The roller points down and in toward the carriage. | The top right edge of the lens carriage reaches the roller at `z_top`. |

Each Y motor homes against its own switch, so the gantry squares itself at every homing.
That requires two separate Y endstop inputs.

The striker meets the free roller at the nominal home position. A 45° lead-in
depresses the roller through 6 mm, then a straight section holds that lift.
The estimated switch closure lies within that 6 mm of lever movement, based
on the Omron D2F roller lever data. The build checks that every homing end
has at least 10 mm of additional axis travel before rigid contact or a
chain travel limit.
The X and Y guides support the full carriage blocks through that allowance.
The deck opening also clears the nozzle through X homing with Z down. The
far ends have no switch input, so the controller's software travel limits
provide the only commanded stop there.
[KW12-3 drawing](https://www.sirius-pcb.com/en/product/i3675/Subminiature-Microswitch-with-Hinge-roller-lever-KW12-3-5A-125V-3A-250V.html) · [Omron D2F data](https://omronfs.omron.com/en_US/ecb/products/pdf/en-d2f.pdf)

The room check in `reports/verification.json` sweeps each joint outward from
both limits, including its attached moving groups. The model splits the
housing and free lever for this check, so the striker can pass its own
lever while the housing and bracket stay in the check. Existing sliding
contacts may continue at their starting depth. The rigid limit is the last
clear travel on the CAD sweep, refined to 0.02 mm at the first new contact.
The chain checks can shorten that room and the report names the limiter.

| Default axis | Home room | First contact | Far room | First contact |
| --- | ---: | --- | ---: | --- |
| X | 10.77 mm | Head carrier and free X lever | 10.16 mm | East clamp and motor mount |
| Y | 29.84 mm | Door window and Z motor | 14.98 mm | Left joint plate and motor tower |
| Z | 10.48 mm | Lead-screw nut and coupler | 2.98 mm | Nozzle and honeycomb |

The KW12-3 drawing gives no lever travel. The housing, hole pattern and
terminal pitch follow that drawing. Lever height, roller diameter and
terminal thickness are estimated from it, so check the switch variant before
printing the brackets. Before relying on automatic homing, confirm on a real
switch that it closes within 6 mm of roller travel: the straight section of
each striker holds the lever where the lead-in left it and does not depress
it further.

The door's latch edge is above the window, opposite the bottom hinges.
The AZ15 ZVK-M16 body mounts on a wedge under the fixed front top rail,
near its right end. A second wedge bolts the B1 tongue to the door's
inside face. The wedges align the tongue and the forward-facing slot
with the closing arc. Shut, the tongue inserts 15 mm, with 0.5 mm of
side clearance, 0.9 mm above and below, and 0.75 mm at the tip in the CAD.
Those are fit dimensions for a simplified keyed opening. Fit and check the
actual switch and actuator to the manufacturer's instructions, and let the
door catch carry the closing load. Wire the interlock to disable laser
firing when the door opens, with axis motion remaining available. The CAD
shows the mounting geometry only.
[AZ15 mounting instructions](https://products.schmersal.com/en_US/az-15-zvk-m16-101152787)

## Services

The 6 mm bore × 9 mm OD silicone coolant hoses rise from the tube's
nominal upward barbs and turn on a 30 mm radius to brass bulkhead unions
at the rear. The two unions sit at the corresponding ends of the tube.
The bulkhead model assumes a 12 mm barrel in a 13 mm panel hole. Select
the hose and union adapters to match the supplied tube and chiller.

The 4 mm bore × 6 mm OD air hose enters through a low rear bulkhead.
It follows the left Y chain and crosses behind the gantry to the fixed
end of the X chain. The final section runs from the moving X bracket to
a side barb on the air nozzle. The 15.8 mm nozzle spigot fits into the
lens tube. The CAD assumes a 4 mm hose barb on the nozzle's side.

The chains use the Murrplastik MP15 020 R38 envelope, 15 × 20 mm inside
and 19 × 28 mm outside. Both fold upward with the fixed ends low and the
moving ends high. The X anchor sits inboard of the X motor plate, and
the lower run clears the Y motors at the rear of travel. The fixed
brackets use T-nuts at the rear frame and the rear face of the beam.
The cut lengths round up to whole 26 mm links and reserve at least 20 mm
of straight return at the home overtravel considered in the layout. The
default X chain is 598 mm (23 links) and the Y chain is 624 mm (24 links).
The moving brackets fasten to the left Y joint plate
and the head carrier. Fit the selected chains' end hardware to the
printed brackets, and check clearance and strain relief through travel.
The chain envelopes stand in for the hose inside them. Hose lengths in
the BOM include the chain runs and exclude the lengths outside the frame.
The chiller and the air pump sit outside the machine.

The rear edge of the flat bed tray meets a folded exhaust intake. Its
flattened front section rises over the deck and opens to a 100 mm duct
with a 0.5 mm wall and a single bend. The intake passes through a clearance
cutout in the tube guard below the beam. The short collar offsets the
duct upward from the existing 102 mm rear cutout to clear the deck and
rear rail. The duct to the blower and the blower itself sit outside the
machine and are listed in the BOM.

The layout uses a 75 mm internal duct and a narrower plenum when the west
cradle's upright extends into the centred plenum or the standard duct
would leave less than 3 mm under the laser tube. It measures the separation
of the glass tube's axis and the duct's sloping run in the YZ section and
subtracts both radii. The smaller duct seat is 12.5 mm lower. When the
cradle constrains the fit, the plenum shifts right to leave 4 mm beside its
upright. The guard opening and rear cutout follow the exhaust centreline.
A tapered collar accepts a 100 mm external duct with either internal
size. The 74 mm bore has about 44% less flow area than the 99 mm bore,
so it adds flow resistance and can reduce the blower's extraction rate.

The Y motors and both Y home switches route through the deck to the
controller bay. The X motor and X home switch feed into the Y carrier.
The Z motor and Z home switch feed into the X carrier and cross to the
Y carrier behind the gantry. Each cable ends at a bracket exit, and the
carrier feed crosses above the air hose before dropping through the deck.
The bay crossings use separate rows and heights. The interlock cable goes
down the right side. The deck holes behind the tube follow its leads. The
anode hole shifts to the right of the exhaust when the tube end lies over
the duct. The two current meter connections use the holes below the meter. Cable
stocks include the lengths inside the chains. Match the connectors,
grommets, strain relief and service loops to the actual hardware during
assembly. The two 30 mm side-panel grommets are spare pass-throughs.
The CAD wire diameters describe routing envelopes. Small differences in
height at the Z motor and in lateral position at the meter return use
sloping runs to preserve the 5 mm wire bend radius. When the laser PSU
sits across the bay from the anode, the anode lead crosses behind the other
deck drops. The carrier feed rises above the PSU where their paths meet.
The meter-to-PSU return passes under the tube-to-meter lead before it rises
to the PSU's height.

When a front-mounted PSU would block the right Y stepper lead, the lead
travels along the right wall below the other right-hand cables, then
crosses ahead of the PSU. The anode lead can change lanes ahead of the
bed frame to keep the two runs apart.

The right Y home-switch lead keeps its deck penetration and takes a
higher bay run when the laser PSU reaches it. If a turned case extends
into the crossover row, the lead clears the inboard face before it drops
to the controller lane. The anode passes under the rear bed crossmember
when the PSU sits under the bed, then rises to its terminal. At a right-side
PSU, its 6 mm bends take it around the downward leaves of the mid-frame
brackets. The rear lid braces and their brackets shift sideways where a
water hose reaches them. The tube and bulkhead seats stay in place. The
east tube cradle can shift along the tube to keep its upright clear of
the exhaust inlet.

The belts, hoses, drag chains, exhaust duct and wires have their own
checks. At the modelled pose the report checks both end seats to 0.6 mm,
at least 3 mm clearance from unrelated rigid parts, and at least 0.5 mm
between every flexible pair. Wire routes also clear the beam and mirrors
by at least 10 mm.

The seating check measures a 0.02 mm radius sphere at each end against
both the route and its attachment. An unmeasured pair gets one retry at
the same centre with radius 0.05 mm. The sphere reaches at most 0.03 mm
farther. The seat gap adds the radius used to the measured sphere-to-seat
distance. The 0.6 mm seat gate stays in effect. The end's
`witness_retries_mm` records the radius used for each retried pair.
If the retry also lacks a measurement, only that route is incomplete.
`unmeasured_witness_pairs` lists the affected ends and the kernel reasons.
Successful first measurements use the existing report fields.

The `chain_travel` check redraws the links' envelope at intervals of at
most 0.5 mm through the full rigid travel and overtravel. It uses SolidCraft's
rigid part bounds and the chain's straight and curved geometry to bound
clearance over the entire other axis. The report includes a lower bound
between the sampled poses. The check requires a valid return,
at least 20 mm of upper straight run at home overtravel, and at least 3 mm
of clearance from rigid parts other than the chain's own brackets.
The left Y switch cable angles inboard of the lower return, and the X
switch cable rises over the upper return. The tube-to-meter lead and its
deck opening stay to one side of the Y chain as the frame width changes.

SolidCraft requires at least 3 mm between each chain and every other
flexible occurrence at the modelled pose and at stations no more than
100 mm apart on the chain's own axis, including both overtravel ends.
The other axes stay at the modelled position. The report records
`minimum_flexible` at the modelled pose, `stations_flexible` for the
number of measured poses, and `minimum_flexible_over_travel` for the
lowest station clearance and its pose. An incomplete measurement fails
the check. The model draws hoses and wires up to the carrier exits and
accounts for the runs inside the carriers in the stock lengths.

| Travel and tube | X chain at modelled pose / across travel | Y chain at modelled pose / across travel | Stations, X / Y |
|---|---:|---:|---:|
| 150 x 150 x 20 mm, 40 W | 3.100 / 3.100 mm | 3.750 / 3.750 mm | 3 / 3 |
| 400 x 300 x 50 mm, 50 W | 3.100 / 3.100 mm | 3.793 / 3.750 mm | 6 / 5 |
| 1500 x 1500 x 80 mm, 50 W | 3.250 / 3.250 mm | 3.793 / 3.750 mm | 17 / 17 |

## The electronics bay

Three boxes stand on the base panel and take the first free floor area in this
order: left of the bed, right of it, under it (less headroom), in front of it
(shallow).  The controller (153 x 92 x 17) and the 24 V PSU (200 x 110 x 30)
are placed first, the laser PSU (its class's envelope) last, near the tube's
HV end. The laser PSU tries the right bay before the left. If any box
fails to fit, the generator tries frame sizes in order of total added
width and depth in 5 mm steps, trying more depth first on ties. Width
growth moves both side walls out equally and depth growth moves the front
wall forward. Candidate layouts for a grown frame reserve space beside the
bed brackets and the front cable crossings when the laser PSU uses
the front strip. The first size that holds all three boxes sets the envelope.
The layout then centres a front-mounted laser PSU when there is room between
the other boxes. This leaves the fore-aft cable lanes open along both sides
of the bed. The anode follows a lane between the bed hangers and the right
Y drive before crossing to that PSU in front of the bed. If the PSU sits
under the bed, the anode drops below the rear bed rail before approaching
its terminal. The anode runs outboard of any mid-rail bracket that obstructs
its path to a side-mounted PSU. The right Y switch drop moves inboard when
that PSU would block its usual lane, and the carrier feed approaches a
rotated controller from behind its other terminals.

## Tube current meter

The 85C1-A is a class 2.5 analogue DC meter with a white 0–30 mA scale and
a red pointer. Its bezel is 64 × 56.5 × 3 mm and the model is 65 mm deep.
The 60 × 52.5 × 62 mm case assumes a 2 mm setback inside the bezel on
each side. The two rear terminals are 51 mm apart in the CAD, as listed
in the manual's specification table. The illustration gives 51 mm for
the outer pair and 15 mm for the inner pair. Verify the supplied meter
and its connections before cutting or wiring.

The dial faces forward on the fixed strip left of the door. Its centre
is 64 mm from the strip's left edge and 85 mm below the top of the frame.
Cut the fascia opening to 64.5 × 57 mm and fasten the 2 mm aluminium trim
plate over it. The trim's smaller opening gives the bezel a seat. Insert
the meter from the front and fit the two rear plates and nuts to the M3
mounting studs. The bottom channels in the case give tool access to the
nuts, and the rear terminals face into the chamber. Shim
the two plywood overlap strips 0.4 mm behind the fascia, where they cover
the seam while the door clears them.

Wire the meter in series in the tube's return circuit as shown in the
tube and power supply manufacturers' diagrams. It reads actual tube
current independently of the controller's request. A LightBurn power
percentage is a request to the power supply and does not correspond to
the same percentage of the tube's rated current or its optical output.
Watch the meter while setting maximum power to stay within the tube
manufacturer's current limit. The CAD shows the meter placement and representative lead routing.
The BOM lists the modelled lead lengths.

> Have the high-voltage system installed and checked by someone qualified to work with laser power supplies.
> Even the return circuit can become hazardous under fault conditions.

## The bought-in parts it assumes

| Part | Modelled as | Where to change it |
| --- | --- | --- |
| MGN12H carriage | 45.4 long, 27 wide, 13 tall, four M3 x 3.5 holes on a 20 x 20 square about its centre (HIWIN MG series catalogue) | `MGN12H` in `extlaser/parts.py` |
| MGN12 rail | 12 x 8, mounting holes every 25 mm, 12.5 mm from each end; stock lengths a multiple of 50 | `mgn12_rail()` |
| NEMA17 | 42.3 square, 40 long, 22 mm pilot, 5 x 24 shaft | `NEMA17` |
| GT2 20T pulley and toothed idler | 9 wide, flanges 18 across, pitch radius 6.1, 5 mm bore | `Layout` and `gt2_20t()` |
| Sealed CO2 tube | glass envelope: length and diameter by class (40 W 700 x 50, 50 W 800 x 50, 60 W 1000 x 55, 80 W 1100 x 60, 100 W 1250 x 80, 130 W 1450 x 80, 150 W 1650 x 80) | `TUBE_DEFAULTS` in `extlaser/layout.py` |
| Laser PSU | envelope by class (50 W: 206 x 135 x 55) | `PSU_ENVELOPES` |
| Controller | a 153 x 92 x 17 box: BIGTREETECH Octopus V1.1 with a CB1 | `controller()` |
| Si mirror | 20 x 3 | `co2_mirror()` |
| Lens tube and nozzle | tube OD 19 x 31 for a 50.8 mm lens; nozzle tip 47.8 below the lens centre | `lens_tube()`, `air_nozzle()` |
| T8 screw, brass nut, 8 mm shaft, coupler | 8 mm screw; nut body 10.2, flange 18 x 3; coupler 19 x 25 | `T8_NUT`, the builders in `extlaser/parts.py` |
| Honeycomb bed | the work area, 10 mm thick, modelled solid | `honeycomb()` |
| Window pane | 3 mm clear acrylic, cut like a panel | `door_window()` |
| Tube current meter | 85C1-A, class 2.5, 0–30 mA DC, 64 × 56.5 mm bezel and 65 mm overall depth | `METER` in `extlaser/layout.py` |

Measure what you can actually buy and change the table before cutting
anything: a different carriage or tube moves every hole and wall that depends
on it, which is the point of generating the machine.

## What is simplified or left out

* **Belts** are placed as rigid home-pose models, with the open belt's cut length in the BOM.
* **Fasteners** are listed in the BOM. The idler axle screws, foot studs,
  spacers, washers and nuts, and meter clamp nuts have placed geometry.
  T-nuts, the remaining mounting and tension-adjustment hardware, and tube
  straps are BOM entries.
* **T-slots** in the extrusion are a simplified profile: a 6.2 mouth and an
  8 mm channel; it stands in for the real T and is narrower than a T-nut.
* **Service routes** show the in-machine hoses, duct and wires at the modelled
  pose. Only the chain being checked is redrawn during the travel check.
  The other flexible parts keep their drawn shapes and follow their mounting
  groups. The BOM includes stock for the hose and wire runs inside both
  chains, along with the external duct, blower, chiller, air pump, valve
  and their external hoses. Mains inlet and switch hardware and the
  chiller and air supply connections are listed for installation.
* **The honeycomb** is a solid block. The controller and power supplies are boxes.
* **Mass** is estimated from each part's volume and a library density:
  plywood and the honeycomb as oak (0.75 g/cm3), the acrylic pane as
  polycarbonate (1.20), electronics as ABS.
* The laser tube's electrodes are modelled as narrower cylinders inside its
  envelope; the tube's length input is its overall length.

## How it is checked

The non-CAD tests check the layout, sheet outlines, rotations and
clearances on six machine sizes from 150 x 150 x 20 to 1000 x 1000 x 80.
They also check the frame-growth and exhaust rules, the grown-frame cable
lanes, and the tube supports. The matrix checks the exhaust-to-tube gap
on all 4,620 grid layouts. On the same grid, the flexible clearance guard
samples the centrelines of the hoses, exhaust and wires at intervals of
at most 1 mm. Its signed result is the Euclidean point-to-box distance
minus the route radius. The guard uses the two leaves of each corner
bracket, the foot and upright of each cradle, and the circular tube
clearance for the exhaust. An allowance in `tests/test_flexible_matrix.py`
names the specific route and rigid occurrence, the permitted distance
band and the machine with a measured clearance. A different pair or a
distance outside that band fails the guard. SolidCraft checks the actual
solids, end seats, belts and drag chains on the 16 sweep machines.

The 21 CAD tests use `solidcraft-cli` to check the reference machines.

* Each part is one closed solid of the intended dimensions.
* The assembly's bill of materials equals the generator's own placements.
* Each axis is driven to both ends and moves exactly the travel asked for.
* The rigid parts clear each axis sweep in 5 or 10 mm steps and the door
  sweep through 95 degrees in 5 degree steps.
* The rigid parts clear the checked poses, including the work envelope's
  corners, Z up, and the door half and fully open.
* The checked bodies form one connected group.
* The kernel measures all 300 flexible pairs at the modelled pose, and
  every pair meets clearance.
* Both drag chains clear the rigid assembly through travel and overtravel.
  The combined homing report names the limiter at each end.
* The STLs of the printed parts enclose the same volume as their solids.

The default build has 114 distinct parts in 226 placements. Its rigid-body
verification covers 201 bodies, 14 poses and four sweeps.
All 50 exposed flexible ends are seated. The closest of the 300 flexible
pairs is the air bridge and cable bridge at 1.0 mm. The rigid-clearance
lower bounds through travel and overtravel are 3.150 mm for the X chain
and 4.250 mm for the Y chain.

The default modelled mass is 46.5 kg. The moving groups weigh 2.552 kg
(gantry), 0.879 kg (head), 0.116 kg (lens) and 2.214 kg (door).

A build names the failed or incomplete checks and exits with status 1
when verification fails. `reports/verification.json` holds the detail.
