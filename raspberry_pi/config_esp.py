"""Configuracion que vive dentro de la ESP32 (comandos CFG, SAVE, etc.)."""
from rutina import entero, mandar, no_durante_rutina, numero

# nombre en CFG -> comando que lo cambia (los pares se mandan aparte)
COMANDOS = {"hyst": "H", "power": "P", "cool": "COOL", "nc": "NC",
            "smin": "SMIN", "smax": "SMAX", "svt": "SVT", "beta": "BETA",
            "r0": "R0", "rs": "RS", "vref": "VREF", "ntci": "NTCI", "dhti": "DHTI"}

# los mismos limites que main.cpp: (minimo, maximo, tiene que ser entero)
LIMITES = {"hyst": (0.1, 10, False), "power": (0, 1023, True), "cool": (0, 1, True),
           "nc": (0, 4, True), "smin": (200, 3000, True), "smax": (200, 3000, True),
           "svt": (100, 5000, True), "beta": (1000, 10000, False),
           "r0": (100, 1000000, False), "rs": (100, 1000000, False),
           "vref": (3000, 3500, True), "ntci": (100, 10000, True),
           "dhti": (500, 10000, True), "cutmin": (-40, 100, False),
           "cutmax": (-40, 100, False), "setmin": (-40, 100, False),
           "setmax": (-40, 100, False)}


def leer():
    partes = mandar("CFG").split()
    cfg = {k: float(v) for k, v in (p.split("=", 1) for p in partes if "=" in p)}
    faltan = [k for k in [*LIMITES, "set"] if k not in cfg]
    if faltan:
        raise ValueError(f"respuesta de CFG incompleta, faltan: {faltan}")
    return cfg


def texto(v):
    """Numero como lo entiende main.cpp (sin notacion cientifica)."""
    return str(int(v)) if v == int(v) else f"{v:.2f}"


def aplicar(nuevos):
    """Revisa todo primero y despues manda solo lo que cambio."""
    no_durante_rutina()
    actual = leer()
    n = {}
    for k, (minimo, maximo, es_entero) in LIMITES.items():
        if es_entero:
            n[k] = entero(nuevos.get(k), k, minimo, maximo)
        else:
            n[k] = numero(nuevos.get(k), k)
            if not minimo <= n[k] <= maximo:
                raise ValueError(f"{k}: entre {minimo} y {maximo}")
    if not n["cutmin"] <= n["setmin"] < n["setmax"] <= n["cutmax"]:
        raise ValueError("tiene que ser: corte min <= setpoint min < setpoint max <= corte max")
    if not n["setmin"] <= actual["set"] <= n["setmax"]:
        raise ValueError(f"el ultimo setpoint ({actual['set']}) queda fuera del rango nuevo")
    if n["smin"] >= n["smax"]:
        raise ValueError("el pulso minimo del servo tiene que ser menor que el maximo")

    cambio = lambda k: abs(n[k] - actual[k]) > 1e-6
    if cambio("cutmin") or cambio("cutmax"):
        mandar(f"CUT {texto(n['cutmin'])} {texto(n['cutmax'])}")
    if cambio("setmin") or cambio("setmax"):
        mandar(f"SETRANGE {texto(n['setmin'])} {texto(n['setmax'])}")
    orden = list(COMANDOS)
    if n["smin"] >= actual["smax"]:  # primero agrandar el maximo
        orden.remove("smax")
        orden.insert(orden.index("smin"), "smax")
    for k in orden:
        if cambio(k):
            mandar(f"{COMANDOS[k]} {texto(n[k])}")


def guardar():
    no_durante_rutina()
    mandar("L 0")  # asi no queda guardado un brillo que se prenda al arrancar
    mandar("SAVE", espera=3.0)


def valores_de_fabrica():
    no_durante_rutina()
    mandar("T OFF")
    mandar("RESETCFG")
    mandar("L 0")
