"""La app: que pasa cuando se toca cada boton."""
import logging

from flask import Flask, Response, jsonify, request

import camaras
import config_esp
import rutina
from pagina import PAGINA

app = Flask(__name__)


@app.get("/")
def inicio():
    return PAGINA


@app.get("/api/estado")  # la pagina lo pregunta cada 1 segundo
def estado():
    return jsonify({**rutina.estado(), "camaras": camaras.presentes()})


@app.get("/api/camaras")  # para diagnostico: que puerto y dispositivo tiene cada lugar
def lista_camaras():
    import os
    return jsonify([{"lugar": n, "puerto": p, "dispositivo": os.path.realpath(
        f"/dev/v4l/by-path/{p}-video-index0") if hay else None}
        for (n, p), hay in zip(camaras.LUGARES.items(), camaras.presentes())])


@app.get("/camara/<int:numero>")
def camara(numero):
    cam = camaras.obtener(numero)
    if cam is None:
        return "no hay camara", 404
    return Response(cam.transmitir(), headers={"Cache-Control": "no-store"},
                    mimetype="multipart/x-mixed-replace; boundary=frame")


@app.post("/api/mover")
def mover():
    d = request.get_json()
    rutina.ejecutar([{"orden": "mover", "motor": d["motor"], "mm": d["mm"]}], 1)
    return jsonify(ok=True)


@app.post("/api/servo")
def servo():
    d = request.get_json()
    rutina.ejecutar([{"orden": "servo", "angulo": d["angulo"]}], 1)
    return jsonify(ok=True)


@app.post("/api/luz")
def luz():
    rutina.luz(request.get_json()["brillo"])
    return jsonify(ok=True)


@app.post("/api/temperatura")
def temperatura():
    rutina.temperatura(request.get_json()["valor"])  # None = apagar
    return jsonify(ok=True)


# ---------- configuracion guardada en la ESP32 ----------
@app.get("/api/config")
def ver_config():
    return jsonify(config_esp.leer())


@app.post("/api/config")
def aplicar_config():
    config_esp.aplicar(request.get_json())
    return jsonify(ok=True)


@app.post("/api/config/guardar")
def guardar_config():
    config_esp.guardar()
    return jsonify(ok=True)


@app.post("/api/config/fabrica")
def fabrica_config():
    config_esp.valores_de_fabrica()
    return jsonify(ok=True)


@app.post("/api/ejecutar")
def ejecutar():
    d = request.get_json()
    rutina.ejecutar(d["pasos"], d["repeticiones"])
    return jsonify(ok=True)


@app.post("/api/stop")
def stop():
    rutina.parar()
    return jsonify(ok=True)


@app.get("/api/parametros")
def ver_parametros():
    return jsonify(rutina.leer_parametros())


@app.post("/api/parametros")
def guardar_parametros():
    rutina.guardar_parametros(request.get_json())
    return jsonify(ok=True)


@app.get("/api/rutina")
def ver_rutina():
    return jsonify(rutina.leer_rutina())


@app.post("/api/rutina")
def guardar_rutina():
    d = request.get_json()
    rutina.guardar_rutina(d["pasos"], d["repeticiones"])
    return jsonify(ok=True)


# Cualquier error de datos o de comunicacion se muestra en la pagina
@app.errorhandler(ValueError)
@app.errorhandler(OSError)
def mostrar_error(error):
    return jsonify(error=str(error)), 400


logging.getLogger("werkzeug").setLevel(logging.ERROR)  # menos texto en consola
print("Pagina en http://<ip-de-la-rpi>:5000", flush=True)
app.run(host="0.0.0.0", port=5000)
