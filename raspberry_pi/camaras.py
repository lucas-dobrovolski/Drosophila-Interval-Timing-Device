"""Imagen en vivo de las camaras USB (MJPEG por HTTP).

Cada camara se abre solo mientras alguien la mira, y se suelta 5 s despues
de que se cierra la pagina (asi no gasta USB ni procesador).
"""
import os
import threading
import time

import cv2

ANCHO, ALTO = 640, 480
FPS = 15
CALIDAD = 70           # calidad JPEG, 0 a 100
SIN_VISORES_S = 5      # segundos de gracia antes de soltar la camara

# Cada lugar de la pagina queda atado a un PUERTO USB fisico. Las dos camaras
# son identicas y no tienen numero de serie propio, asi que el puerto es lo unico
# estable. Para intercambiar lugares, intercambia estas dos lineas (o los cables).
LUGARES = {
    1: "platform-xhci-hcd.0-usb-0:2:1.0",
    2: "platform-xhci-hcd.1-usb-0:1:1.0",
}

_camaras = {}


def _fuentes():
    """Para cada lugar: la ruta de su camara, o None si no hay nada enchufado."""
    prueba = os.environ.get("CAMARAS")  # para probar sin camaras: rutas con coma
    if prueba:
        fuentes = [f or None for f in prueba.split(",")]
        return (fuentes + [None, None])[:len(LUGARES)]
    rutas = [f"/dev/v4l/by-path/{puerto}-video-index0" for puerto in LUGARES.values()]
    return [r if os.path.exists(r) else None for r in rutas]


def presentes():
    """[True, False]: si hay una camara enchufada en cada lugar."""
    return [f is not None for f in _fuentes()]


def obtener(numero):
    """Camara del lugar 1, 2... o None si el lugar esta vacio."""
    fuentes = _fuentes()
    if not 1 <= numero <= len(fuentes) or fuentes[numero - 1] is None:
        return None
    fuente = fuentes[numero - 1]
    if fuente not in _camaras:
        _camaras[fuente] = Camara(fuente)
    return _camaras[fuente]


class Camara:
    def __init__(self, fuente):
        self.fuente = fuente
        self.cond = threading.Condition()
        self.jpg = None
        self.numero = 0      # cuenta de imagenes nuevas
        self.visores = 0
        self.hilo = None

    def _abrir(self):
        if self.fuente.startswith("/dev/"):
            # se abre por el dispositivo real (/dev/videoN), no por el nombre largo
            cap = cv2.VideoCapture(os.path.realpath(self.fuente), cv2.CAP_V4L2)
            cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, ANCHO)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, ALTO)
        else:
            cap = cv2.VideoCapture(self.fuente)
        return cap

    def _correr(self):
        cap, ultimo, sin_visores = None, 0.0, None
        while True:
            with self.cond:
                if self.visores == 0:
                    sin_visores = sin_visores or time.monotonic()
                    if time.monotonic() - sin_visores > SIN_VISORES_S:
                        if cap:
                            cap.release()
                        self.jpg, self.hilo = None, None
                        return
                else:
                    sin_visores = None
            if cap is None:
                cap = self._abrir()
                if not cap.isOpened():
                    cap.release()
                    cap = None
                    time.sleep(2)
                    continue
            ok, imagen = cap.read()
            if not ok:  # se desconecto o termino: reintentar
                cap.release()
                cap = None
                time.sleep(1)
                continue
            if time.monotonic() - ultimo < 1 / FPS:
                continue
            ultimo = time.monotonic()
            ok, jpg = cv2.imencode(".jpg", imagen, [cv2.IMWRITE_JPEG_QUALITY, CALIDAD])
            if ok:
                with self.cond:
                    self.jpg, self.numero = jpg.tobytes(), self.numero + 1
                    self.cond.notify_all()

    def transmitir(self):
        """Generador para Flask: una imagen JPEG tras otra."""
        with self.cond:
            self.visores += 1
            if self.hilo is None:
                self.hilo = threading.Thread(target=self._correr, daemon=True)
                self.hilo.start()
        try:
            visto = -1
            while True:
                with self.cond:
                    llego = self.cond.wait_for(
                        lambda: self.jpg is not None and self.numero != visto, timeout=10)
                    if not llego:
                        return  # 10 s sin imagen: cortar, la pagina reintenta
                    visto, jpg = self.numero, self.jpg
                yield (b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                       + str(len(jpg)).encode() + b"\r\n\r\n" + jpg + b"\r\n")
        finally:
            with self.cond:
                self.visores -= 1
