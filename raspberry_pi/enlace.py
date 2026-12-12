"""Comunicacion serie con la ESP32. No hace falta tocarlo."""
import os
import termios  # solo Linux/macOS
import threading
import time

import serial
from serial.tools import list_ports

BAUD = 115200


def buscar_puerto():
    """Usa ESP_PORT si esta definido; si no, el primer puerto USB serie."""
    if os.environ.get("ESP_PORT"):
        return os.environ["ESP_PORT"]
    for p in list_ports.comports():
        if "ttyUSB" in p.device or "ttyACM" in p.device:
            return p.device
    raise serial.SerialException("no se encontro ningun puerto USB serie")


class EnlaceESP32:
    def __init__(self):
        self.ser = None
        self.lock = threading.Lock()  # un solo comando en el cable a la vez

    def _abrir(self):
        puerto = buscar_puerto()
        print(f"Abriendo puerto {puerto}", flush=True)
        ser = serial.Serial()
        ser.port, ser.baudrate = puerto, BAUD
        ser.timeout, ser.write_timeout = 0.2, 1
        ser.dtr = False  # evita que abrir el puerto reinicie la placa
        ser.rts = False
        ser.open()
        self.ser = ser
        time.sleep(2)  # por si igual arranco
        self.ser.reset_input_buffer()
        # main.cpp prende los LEDs al arrancar: apagarlos apenas se conecta
        self.ser.write(b"L 0\n")
        time.sleep(0.2)

    def _cerrar(self):
        if self.ser:
            self.ser.close()
        self.ser = None

    def enviar(self, comando, espera=1.0):
        """Manda un comando y devuelve la linea de respuesta."""
        with self.lock:
            try:
                if self.ser is None:
                    self._abrir()
                self.ser.reset_input_buffer()  # descarta basura vieja
                self.ser.write((comando + "\n").encode("ascii"))
                limite = time.monotonic() + espera
                while time.monotonic() < limite:
                    linea = self.ser.readline().decode("ascii", errors="replace").strip()
                    if linea.startswith(("OK", "ERR", "ACTIVE:", "STOP")):
                        return linea
                    # lo demas (arranque, "DONE M1") se ignora
                raise TimeoutError("la ESP32 no respondio")
            except TimeoutError:
                raise  # no contesto: NO cerrar ni reabrir el puerto
            except (serial.SerialException, OSError):
                self._cerrar()  # se reintenta abrir en el proximo comando
                raise
            except termios.error:  # pasa al desenchufar la placa
                self._cerrar()
                raise OSError("se perdio la conexion con la ESP32")
