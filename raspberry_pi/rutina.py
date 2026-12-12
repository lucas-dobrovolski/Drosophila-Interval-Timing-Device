"""Manda las ordenes a la ESP32, ejecuta rutinas y guarda archivos."""
import json
import math
import threading
import time
from pathlib import Path

from enlace import EnlaceESP32

CARPETA = Path(__file__).parent
ARCHIVO_PARAMETROS = CARPETA / "parametros.json"
ARCHIVO_RUTINA = CARPETA / "rutina.json"

MOTORES = 4
MIN_PASOS = 100          # main.cpp rechaza V y A menores que 100
MAX_PASOS_POR_S = 200000
PARAMETROS_INICIALES = {"pasos_por_mm": 12800, "velocidad_mm_s": 15.625,
                        "aceleracion_mm_s2": 0.390625, "max_mm": 10.0}

esp = EnlaceESP32()
cortar = threading.Event()       # se activa con STOP
candado = threading.Lock()       # para que STOP y una orden no se crucen
corriendo = False
mensaje = "Sin actividad"


# ---------- archivos ----------
def leer_parametros():
    guardados = {}
    if ARCHIVO_PARAMETROS.exists():
        guardados = json.loads(ARCHIVO_PARAMETROS.read_text())
    return {**PARAMETROS_INICIALES, **guardados}


def guardar_parametros(nuevos):
    p = {k: numero(nuevos.get(k), k) for k in PARAMETROS_INICIALES}
    if any(v <= 0 for v in p.values()):
        raise ValueError("los parametros tienen que ser mayores que 0")
    velocidad = round(p["velocidad_mm_s"] * p["pasos_por_mm"])
    aceleracion = round(p["aceleracion_mm_s2"] * p["pasos_por_mm"])
    if not MIN_PASOS <= velocidad <= MAX_PASOS_POR_S:
        raise ValueError(f"velocidad fuera de rango: {velocidad} pasos/s")
    if aceleracion < MIN_PASOS:
        raise ValueError(f"aceleracion demasiado chica: {aceleracion} pasos/s2")
    ARCHIVO_PARAMETROS.write_text(json.dumps(p, indent=2))


def leer_rutina():
    if ARCHIVO_RUTINA.exists():
        return json.loads(ARCHIVO_RUTINA.read_text())
    return {"pasos": [], "repeticiones": 1}


def guardar_rutina(pasos, repeticiones):
    pasos, repeticiones = revisar(pasos, repeticiones)
    datos = {"pasos": pasos, "repeticiones": repeticiones}
    ARCHIVO_RUTINA.write_text(json.dumps(datos, indent=2))


# ---------- revisar antes de ejecutar ----------
def numero(valor, nombre):
    try:
        n = float(valor)
    except (TypeError, ValueError):
        raise ValueError(f"{nombre}: falta un numero")
    if not math.isfinite(n):
        raise ValueError(f"{nombre}: numero no valido")
    return n


def entero(valor, nombre, minimo, maximo):
    n = numero(valor, nombre)
    if n != int(n) or not minimo <= n <= maximo:
        raise ValueError(f"{nombre}: entero entre {minimo} y {maximo}")
    return int(n)


def segundos(valor, nombre):
    s = numero(valor, nombre)
    if not 0 <= s <= 86400:
        raise ValueError(f"{nombre}: entre 0 y 86400 segundos")
    return s


def revisar(pasos, repeticiones):
    """Revisa TODA la rutina antes de mover nada."""
    p = leer_parametros()
    repeticiones = entero(repeticiones, "repeticiones", 1, 100000)
    if not pasos:
        raise ValueError("la rutina esta vacia")
    limpios = []
    for i, paso in enumerate(pasos, 1):
        orden = paso.get("orden")
        donde = f"paso {i}"
        if orden == "mover":
            motor = entero(paso.get("motor"), f"{donde}, motor", 1, MOTORES)
            mm = numero(paso.get("mm"), f"{donde}, mm")
            if abs(mm) > p["max_mm"]:
                raise ValueError(f"{donde}: maximo {p['max_mm']} mm por orden")
            limpios.append({"orden": orden, "motor": motor, "mm": mm})
        elif orden == "servo":
            angulo = entero(paso.get("angulo"), f"{donde}, angulo", 0, 180)
            limpios.append({"orden": orden, "angulo": angulo})
        elif orden == "luz":
            brillo = entero(paso.get("brillo"), f"{donde}, brillo", 0, 1023)
            s = segundos(paso.get("segundos"), f"{donde}, segundos")
            limpios.append({"orden": orden, "brillo": brillo, "segundos": s})
        elif orden == "esperar":
            s = segundos(paso.get("segundos"), f"{donde}, segundos")
            limpios.append({"orden": orden, "segundos": s})
        else:
            raise ValueError(f"{donde}: orden desconocida")
    return limpios, repeticiones


# ---------- hablar con la ESP32 ----------
def mandar(comando, espera=1.0):
    respuesta = esp.enviar(comando, espera)
    if respuesta.startswith("ERR"):
        raise ValueError(f"la ESP32 rechazo '{comando}': {respuesta}")
    return respuesta


def activo():
    """Que se esta moviendo: NONE, MOTOR1..MOTOR4 o SERVO."""
    respuesta = mandar("E")
    if not respuesta.startswith("ACTIVE:"):
        raise ValueError(f"respuesta inesperada: {respuesta}")
    return respuesta.split(":", 1)[1].strip()


def leer_datos():
    """Convierte la respuesta de D ('OK t1=.. hr=..') en un diccionario."""
    partes = mandar("D").split()[1:]
    datos = dict(p.split("=", 1) for p in partes if "=" in p)
    return {k: (None if v == "nan" else v) for k, v in datos.items()}


# ---------- ejecucion ----------
def si_no_hay_stop(comando):
    """Manda el comando solo si no se toco STOP."""
    with candado:
        if cortar.is_set():
            return False
        mandar(comando)
        return True


def esperar_turno():
    while not cortar.is_set() and activo() != "NONE":
        time.sleep(0.2)


def hacer(paso):
    orden = paso["orden"]
    if orden == "mover":
        p = leer_parametros()
        mandar(f"V {round(p['velocidad_mm_s'] * p['pasos_por_mm'])}")
        mandar(f"A {round(p['aceleracion_mm_s2'] * p['pasos_por_mm'])}")
        if si_no_hay_stop(f"M{paso['motor']} {round(paso['mm'] * p['pasos_por_mm'])}"):
            esperar_turno()
    elif orden == "servo":
        if si_no_hay_stop(f"SV {paso['angulo']}"):
            esperar_turno()
    elif orden == "luz":
        if si_no_hay_stop(f"L {paso['brillo']}"):
            cortar.wait(paso["segundos"])
            si_no_hay_stop("L 0")  # con STOP ya la apago el comando S
    else:
        cortar.wait(paso["segundos"])  # STOP interrumpe la espera


def correr(pasos, repeticiones):
    global corriendo, mensaje
    try:
        for r in range(1, repeticiones + 1):
            for i, paso in enumerate(pasos, 1):
                if cortar.is_set():
                    break
                mensaje = (f"Repeticion {r}/{repeticiones}, "
                           f"paso {i}/{len(pasos)}: {paso['orden']}")
                hacer(paso)
        mensaje = "Detenido" if cortar.is_set() else "Terminado"
    except Exception as error:  # ante cualquier falla: avisar y apagar todo
        mensaje = f"ERROR: {error}"
        try:
            esp.enviar("S")
        except OSError:
            mensaje += " (no se pudo mandar STOP)"
    finally:
        corriendo = False


def ejecutar(pasos, repeticiones):
    global corriendo
    pasos, repeticiones = revisar(pasos, repeticiones)
    with candado:
        if corriendo:
            raise ValueError("ya hay algo ejecutandose")
        corriendo = True
        cortar.clear()
    threading.Thread(target=correr, args=(pasos, repeticiones), daemon=True).start()


def parar():
    with candado:
        cortar.set()
        mandar("S")


def no_durante_rutina():
    if corriendo:
        raise ValueError("no se puede mientras hay algo ejecutandose")


# ---------- ordenes sueltas ----------
def luz(brillo):
    no_durante_rutina()
    mandar(f"L {entero(brillo, 'brillo', 0, 1023)}")


def temperatura(valor):
    """valor en grados, o None para apagar la peltier."""
    if valor is None:
        mandar("T OFF")
    else:
        mandar(f"T {numero(valor, 'temperatura'):.1f}")


def estado():
    dispositivo, datos = None, {}
    try:
        dispositivo = activo()
        datos = leer_datos()
    except (ValueError, OSError):
        pass
    return {"esp": dispositivo is not None, "activo": dispositivo, "datos": datos,
            "corriendo": corriendo, "mensaje": mensaje}
