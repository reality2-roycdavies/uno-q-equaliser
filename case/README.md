# UNO Q equaliser case

A desktop enclosure for a bare UNO Q running the Bluetooth equaliser. The USB-C lead exits on the left. The lid covers the headers, buttons and Qwiic connector. Remove it for access. The assembled shell measures **82.6 × 60 × 22.4 mm** before feet.

![Lid, base, slotted grille, pixel mask and solid window rendered from the STL files](preview.png)

## View the case in 3D

Copy [UNO-Q-viewer.html](UNO-Q-viewer.html) to any computer and open it in a modern browser. The viewer opens with the solid window fitted, contains all five printed parts and works offline. Drag to rotate, scroll or pinch to zoom, and choose **Exploded** to see the parts separately. Use the insert buttons to compare the open lid, grille, pixel mask and solid panel. The model shows the empty enclosure, without electronics or screws.

To view it over a trusted local network, run `python3 case/serve.py` from the project root on the computer holding the files. Open the printed address on the other device. The server shares just the viewer with anyone who can reach that address until you press Ctrl+C. To choose a specific network interface, use `--bind` followed by its local IPv4 address. The UNO Q can stay disconnected.

## Check the fit first

**Revision 2 has been checked against the supplied case files. Physical fit is still untested.** Print the [A4 paper template](output/pdf/fit-check.pdf) at actual size and measure the 50 mm line. Hold the cutout level over the unpowered board with USB-C on the left. Check the mounting holes, all four corners of the LED grid and clearance for the moulded end of your USB-C lead. The drawing uses the maximum board rectangle, including the stepped right edge.

The [Arduino UNO Q mechanical drawing, page 35](https://docs.arduino.cc/resources/datasheets/ABX00162-ABX00173-datasheet.pdf#page=35) gives the 68.58 × 53.34 mm outline and UNO mounting pattern. The supplied `Case+for+Arduino+Uno+Q` top and bottom STLs provide the LED pattern, port position and a cross-check for the four board mounts. The maximum difference between the standard mount centres and the reference is 0.11 mm. This case has its own screw fixings and extra height to enclose the headers. Its halves fit each other only.

With the USB-C connector on the left, the centre of the matrix is 44.85 mm from the left and 12.46 mm from the lower board edge. The 13 columns are spaced 2.101 mm apart and the 8 rows about 2.008 mm apart. The new opening clears all 104 reference holes by at least 2.2 mm when viewed straight down.

## Choose an insert

The lid has a **31.2 × 20 mm** through-opening and a recessed seat on its underside. All three inserts measure 34.3 × 23.1 mm with 0.25 mm nominal clearance on each edge. Use one at a time.

| Desired appearance | Part and material |
| --- | --- |
| Visible lights with opaque filament | [Slotted grille](print/grille.stl), 1 mm thick. Each of its 13 slots lines up with an LED column. |
| Individual dots with opaque filament | [Pixel mask](print/pixels.stl), 1 mm thick. Its 104 holes are 1.5 mm in diameter. View from directly above. |
| Frosted, glowing panel | [Solid window](print/window.stl) in translucent or natural PETG. Print three solid 0.2 mm layers. Test the light transmission before fixing it in place. Diffusion can blur the bars. |
| Completely hidden LEDs | Print the same solid window in fully opaque filament. |
| Sharpest view of individual dots | Leave the opening clear or use thin clear sheet cut to the insert outline. |

The lid sits above the headers, so looking across it at an angle can hide LEDs behind the mask or grille. Try the inserts loose before taping one in place. Check that the slicer preserves the thin webs between openings. Use variable line width if needed.

## Print and assemble

1. Open [UNO-Q-solid.3mf](UNO-Q-solid.3mf) as geometry in Bambu Studio or another slicer. It contains the [base](print/base.stl), [lid](print/lid.stl) and [solid window](print/window.stl) as separate objects. Choose the screen filament independently or print the window separately. For the alternative grille and pixel mask, use [UNO-Q.3mf](UNO-Q.3mf). Keep the supplied orientations with the outside of the lid against the bed.
2. Start with PETG, a 0.4 mm nozzle, 0.2 mm layers, three perimeters and 20% infill. The parts are designed for printing without supports. Check the first layer and the short spans above the screw head recesses in the slicer. Use a smooth plate for the window.
3. With power disconnected, place the board on the four short posts. Check it sits level and the screw heads clear components. Use four **2.5 × 6 mm** pan-head thread-forming screws for plastic. Tighten gently by hand. Stop if the board flexes or a screw binds.
4. Test the opening over the display. Seat the chosen insert from inside the lid. Secure its edges with small strips of thin removable tape, keeping vents clear.
5. Align the two USB-C cutouts. Drive four **2.5 × 12 mm** thread-forming screws from underneath into the lid. Use heads up to 5 mm in diameter. The pilot holes are 2.1 mm. Check the fit of your screws in the empty shell first.
6. Add four small adhesive feet about 3 mm tall near the corners to keep the bottom vents open. Check that the cable seats fully without bearing on the plastic. Check temperature and audio stability during the first extended playback.

## Adjust the model

[UNO-Q.step](UNO-Q.step) contains three solids in assembly position with the solid window fitted. The [C++ model](src/case.cpp) generates all three inserts. Coordinates start at the lower-left corner of the board, looking down with USB-C to the left. X runs right, Y runs up and Z starts at the outside of the case floor.

- The aperture starts at X 29.253, Y 2.457 mm. Adjust `cx` and `cy` for position and `ww` and `wh` for size. Check clearance to the vents after editing. The seat and both inserts follow the opening.
- The 18 × 10 mm cable opening is centred 37.83 mm from the bottom board edge and 2.6 mm above the underside of the PCB. The reference has a 12 × 5 mm outer opening. The extra room here accommodates the plug body through a deeper side wall. Adjust `portY` and `portW` to suit. Keep clear of the corner posts.
- The board underside sits 7 mm above the build plate with a 5 mm gap under the PCB. The lid interior is 20.2 mm above the build plate. No shield or heatsink was modelled.

Run `bash case/src/build.sh` from the project root on Linux with Open CASCADE 7.9, g++, Python 3 and rsvg-convert. The build checks single solids, collisions against a simplified board and cable envelope, and closed STL edges. It regenerates the CAD, meshes, 3MF, standalone viewer and paper template. The preview is a separate render of this revision.
