# Drosophila Interval Timing Device

Design and development of an experimental platform for studying interval timing in *Drosophila melanogaster*.

This repository contains the ESP32-S3 firmware and the Python application intended to run on a Raspberry Pi 5.

## Repository contents

- `firmware/`: ESP32-S3 firmware and PlatformIO project configuration.
- `raspberry_pi/`: Python application, web interface, serial communication, camera handling, configuration, routine execution, and a serial-device simulator.
- `models_3d/`: **Coming soon.** Blender source files and STL files for the 3D-printed parts will be added here.
- `photos/`: **Coming soon.** Photographs of the assembled device and its components will be added here.
- `hardware/`: Hardware documentation, including electrical schematics, pin assignments, and the component list, will be added here.

## Software requirements

### ESP32-S3 firmware

The firmware is configured as a PlatformIO project. Open the `firmware/` directory in Visual Studio Code with the PlatformIO extension. Board settings and library dependencies are specified in `firmware/platformio.ini`.

### Raspberry Pi application

The application uses Python, Flask, PySerial, and OpenCV. On a Linux system, create a virtual environment and install the dependencies:

```bash
cd raspberry_pi
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

The Flask server uses port 5000 by default. The serial connection to the ESP32-S3 is configured by the application.

## Network and safety notice

The current web application listens on all network interfaces and does not implement user authentication. It provides controls that can operate physical actuators. Run it only on a trusted local network; do not expose it directly to the Internet or forward its port through a router.

Before operating the device, check the wiring, power supplies, mechanical travel limits, and emergency-stop behavior. Test actuator commands with the mechanism clear of obstructions.

## Development status

This repository accompanies an ongoing device-development project. The presence of source code does not imply that every firmware function or hardware subsystem is fully integrated or validated. Refer to the code and project documentation for the current implementation status.

## License

No license has been specified. Unless a license is added, the contents are not automatically granted for reuse, modification, or redistribution.
