# DobotDraw
Draw on an iPad and have a DOBOT Nova 5 reproduce the drawing on paper. DobotDraw is a Python web app that runs on a laptop; the iPad opens it in the browser.


System workflow
Wi-Fi
TCP/IP
iPad browserCanvas, shapes, freehand,size, preview
Laptop: Python web appPath processing, calibration,execution
DOBOT Nova 5 controllerExecutes the drawing

User flow: Draw → Preview → Confirm → Connect → Execute. The robot never moves just because something was drawn.

Features
1. Drawing canvas
[ ] Freehand drawing (Apple Pencil or finger)
[ ] Line, rectangle/square, circle, triangle
[ ] Undo, redo, eraser, clear
[ ] Multiple strokes
2. Dimensions and placement
[ ] Width and height in mm (e.g. 50 × 50)
[ ] Left and bottom offset on paper (e.g. 20 mm)
[ ] Fit to paper, maintain aspect ratio
[ ] Rotate, mirror, X/Y position
[ ] Drawing speed
3. Path preview
[ ] Drawing boundary and physical dimensions
[ ] Start point and direction arrows
[ ] Pen-down paths and pen-up moves
4. Robot connection
[ ] Enter robot IP (e.g. 192.168.1.50) and tap Connect
[ ] Check robot status, show Connected or an error
[ ] Enable execution only when connected
5. Execution
[ ] Start, pause, stop
[ ] Safety checks before motion
Architecture
text
DobotDraw
├── Drawing Interface    canvas, pencil, shapes, undo, clear
├── Drawing Data         strokes, points, curves, SVG-style paths
├── Path Planner         scaling, rotation, positioning, point generation, pen up/down
├── Calibration          paper origin, orientation, robot coordinates, pen offset
├── Robot Communication  connect, disconnect, send commands, receive status
└── Execution Manager    preview, start, pause, stop, safety checks
Requirements
DOBOT Nova 5 with TCP/IP remote control enabled
Pen holder mounted on the flange
Windows laptop with Python 3 (no extra packages; the server uses only the standard library)
iPad (Apple Pencil optional)
Laptop, iPad and robot able to reach each other on the network
Setup
powershell
git clone https://github.com/<your-username>/DobotDraw.git
cd DobotDraw
py web\server.py

The terminal shows two addresses:

Device	Address
Laptop	http://localhost:8000
iPad	http://<laptop-ip>:8000

Connect the iPad to the same Wi-Fi and open the iPad address in Safari. Press Ctrl+C to stop the server.

iPad can't reach the app?
Allow Python through the Windows firewall (Private networks) when prompted.
Check that the laptop and iPad are on the same network.
Use the iPad address printed at startup, as the laptop IP can change.
Safety
Keep the physical emergency stop within reach. The in-app Stop button is not a safety stop.
Test at low speed, first with the pen raised above the paper.
Verify calibration and the preview before every new setup.
Run only on a trusted, private network. Anyone who can open the app may be able to move the robot.
Background

An earlier attempt used Swift in Swift Playgrounds, which did not run the app. 

