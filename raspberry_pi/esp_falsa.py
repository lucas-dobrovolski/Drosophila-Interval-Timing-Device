"""ESP32 simulada: imita los comandos de main.cpp (solo Linux o macOS).

Terminal 1:  python esp_falsa.py
Terminal 2:  ESP_PORT=<puerto que imprime> python app.py

Los sensores son inventados. No valida rangos como la placa real.
"""
import os
import pty
import time
import tty

activo, fin, setpoint = "NONE", 0.0, "OFF"
cfg = dict(speed=200000, accel=5000, set=25.0, hyst=0.5, power=1023, cool=1, nc=0,
           cutmin=5.0, cutmax=40.0, setmin=10.0, setmax=35.0, smin=500, smax=2500,
           svt=1000, beta=3950, r0=10000, rs=10000, vref=3300, ntci=1000,
           dhti=2500, led=0)
CLAVES = {"V": "speed", "A": "accel", "H": "hyst", "P": "power", "COOL": "cool",
          "NC": "nc", "SMIN": "smin", "SMAX": "smax", "SVT": "svt", "BETA": "beta",
          "R0": "r0", "RS": "rs", "VREF": "vref", "NTCI": "ntci", "DHTI": "dhti",
          "L": "led"}


def procesar(cmd):
    """Segun lo que llega, que se responde."""
    global activo, fin, setpoint
    if time.monotonic() >= fin:
        activo = "NONE"
    nombre, *args = cmd.split()
    if cmd == "E":
        return f"ACTIVE: {activo}"
    if cmd == "S":
        activo, fin, setpoint = "NONE", 0.0, "OFF"
        return "STOP"
    if cmd == "D":
        temps = " ".join(f"t{i}=23.{i}0" for i in range(1, 6))
        return f"OK {temps} hr=55.0 tdht=23.4 dhtok=1 set={setpoint} peltier=0 error=NO"
    if cmd == "CFG":
        return "OK cfg " + " ".join(f"{k}={v}" for k, v in cfg.items())
    if cmd in ("SAVE", "RESETCFG"):
        return f"OK {cmd}"
    if nombre in ("M1", "M2", "M3", "M4", "SV") and args:
        if activo != "NONE":
            return "ERR ocupado"
        activo = "SERVO" if nombre == "SV" else f"MOTOR{nombre[1]}"
        fin = time.monotonic() + (1.0 if nombre == "SV" else 2.0)  # tiempo fijo
        return f"OK {cmd}"
    if nombre == "T" and args:
        setpoint = args[0]
        if setpoint != "OFF":
            cfg["set"] = float(setpoint)
        return f"OK {cmd}"
    if nombre in ("CUT", "SETRANGE") and len(args) == 2:
        a, b = ("cutmin", "cutmax") if nombre == "CUT" else ("setmin", "setmax")
        cfg[a], cfg[b] = float(args[0]), float(args[1])
        return f"OK {cmd}"
    if nombre in CLAVES and args:
        cfg[CLAVES[nombre]] = float(args[0])
        return f"OK {cmd}"
    return "ERR command"


def main():
    maestro, esclavo = pty.openpty()
    tty.setraw(esclavo)
    print(f"ESP32 falsa en {os.ttyname(esclavo)}  (Ctrl+C para salir)", flush=True)

    buf = b""
    while True:
        buf += os.read(maestro, 64)
        while b"\n" in buf:
            linea, buf = buf.split(b"\n", 1)
            cmd = linea.decode("ascii", errors="replace").strip()
            if not cmd:
                continue
            respuesta = procesar(cmd)
            if cmd not in ("E", "D"):  # llegan todo el tiempo, no se imprimen
                print(f"<- {cmd}\n-> {respuesta}", flush=True)
            os.write(maestro, (respuesta + "\r\n").encode("ascii"))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print()
