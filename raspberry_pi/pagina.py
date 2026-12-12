"""Lo que se ve en el navegador (HTML y JavaScript)."""

PAGINA = r"""<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Setup moscas</title>
<style>
  body { font-family: sans-serif; max-width: 1100px; margin: auto; padding: 0 12px 90px; }
  section { border: 1px solid #ccc; border-radius: 8px; padding: 0 12px 12px; margin: 12px 0; }
  input { width: 70px; }
  button, input, select { font-size: 1rem; padding: 5px; margin: 2px; }
  #stop { position: fixed; bottom: 12px; right: 12px; background: #c00; color: white;
          font-size: 1.4rem; padding: 16px 32px; border: 0; border-radius: 8px; }
  .camara { background: #eee; color: #777; text-align: center; padding: 40px 0; }
  .camara.hay { padding: 0; background: none; display: flex; gap: 12px; flex-wrap: wrap; }
  .camara .cam { flex: 1 1 320px; min-width: 0; }
  .camara img, .camara .vacio { display: block; width: 100%; aspect-ratio: 4 / 3; object-fit: contain; background: #222; margin-top: 4px; }
  .camara .vacio { color: #aaa; display: flex; align-items: center; justify-content: center; }
  li { margin: 4px 0; }
</style>
</head>
<body>
<h1>Setup moscas</h1>

<section>
  <h2>Diagnóstico</h2>
  <div>ESP32: <b id="esp">...</b></div>
  <div>Cámaras detectadas: <b id="ncam">...</b></div>
  <div>Funcionando ahora: <b id="activo">...</b></div>
  <div>Estado: <b id="mensaje">...</b></div>
  <div>Sensores NTC (°C): <b id="ntc">...</b></div>
  <div>DHT22: <b id="dht">...</b></div>
  <div>Peltier: <b id="peltier">...</b></div>
  <div id="aviso" style="color:#c00"></div>
</section>

<section>
  <h2>Cámaras</h2>
  <div id="vista" class="camara">Buscando cámaras...</div>
</section>

<section>
  <h2>Comandos</h2>
  Motor <select id="motor"><option>1</option><option>2</option><option>3</option><option>4</option></select>
  Distancia <input id="mm" type="number" step="any" value="1"> mm
  <button onclick="moverUno()">Mover</button>
  <p>Servo <input id="angulo" type="number" min="0" max="180" value="90"> °
    <button onclick="pedir('/api/servo', {angulo: $('angulo').value})">Mover servo</button></p>
  <p>Luz, brillo (0-1023) <input id="brillo" type="number" min="0" max="1023" value="100">
    <button onclick="pedir('/api/luz', {brillo: $('brillo').value})">Prender</button>
    <button onclick="pedir('/api/luz', {brillo: 0})">Apagar</button></p>
  <p>Temperatura <input id="temp" type="number" step="0.1" value="25"> °C
    <button onclick="pedir('/api/temperatura', {valor: $('temp').value})">Controlar</button>
    <button onclick="pedir('/api/temperatura', {valor: null})">Apagar peltier</button></p>
</section>

<section>
  <h2>Rutina</h2>
  <ol id="lista"></ol>
  <button onclick="agregar({orden:'mover', motor:1, mm:1})">+ Mover</button>
  <button onclick="agregar({orden:'esperar', segundos:5})">+ Esperar</button>
  <button onclick="agregar({orden:'servo', angulo:90})">+ Servo</button>
  <button onclick="agregar({orden:'luz', brillo:100, segundos:1})">+ Luz</button>
  <p>Repetir <input id="rep" type="number" min="1" value="1"> veces</p>
  <button onclick="guardarRutina()">Guardar</button>
  <button onclick="ejecutar()">▶ Ejecutar</button>
</section>

<section>
  <h2>Parámetros de motores</h2>
  <div>Pasos por mm <input id="pasos_por_mm" type="number" step="any"></div>
  <div>Velocidad (mm/s) <input id="velocidad_mm_s" type="number" step="any"></div>
  <div>Aceleración (mm/s²) <input id="aceleracion_mm_s2" type="number" step="any"></div>
  <div>Máximo por orden (mm) <input id="max_mm" type="number" step="any"></div>
  <button onclick="guardarParametros()">Guardar</button>
</section>

<section>
  <h2>Configuración de la ESP32</h2>
  <div id="config"></div>
  <button onclick="leerConfig(true)">Leer de la ESP32</button>
  <button onclick="aplicarConfig()">Aplicar</button>
  <button onclick="guardarConfig()">Guardar en la ESP32</button>
  <button onclick="fabrica()">Valores de fábrica</button>
  <p>Aplicar cambia los valores hasta que la placa se reinicie. Guardar los deja fijos.</p>
</section>

<button id="stop" onclick="pedir('/api/stop', {})">STOP</button>

<script>
const $ = id => document.getElementById(id);
const PARAMETROS = ['pasos_por_mm', 'velocidad_mm_s', 'aceleracion_mm_s2', 'max_mm'];
let pasos = [];

// manda datos a Python y muestra el error si lo hay
async function pedir(url, datos) {
  try {
    const r = await fetch(url, {method: 'POST',
      headers: {'Content-Type': 'application/json'}, body: JSON.stringify(datos)});
    const d = await r.json();
    $('aviso').textContent = d.error || '';
    if (d.error) alert(d.error);
    return !d.error;
  } catch (e) {
    alert('No se pudo hablar con la app');
    return false;
  }
}

function moverUno() { pedir('/api/mover', {motor: $('motor').value, mm: $('mm').value}); }
function datosRutina() { return {pasos: pasos, repeticiones: $('rep').value}; }
function ejecutar() { pedir('/api/ejecutar', datosRutina()); }
async function guardarRutina() {
  if (await pedir('/api/rutina', datosRutina())) alert('Rutina guardada');
}
async function guardarParametros() {
  const d = {};
  PARAMETROS.forEach(k => d[k] = $(k).value);
  if (await pedir('/api/parametros', d)) alert('Parámetros guardados');
}

// ---------- lista de ordenes ----------
function agregar(paso) { pasos.push(paso); dibujar(); }
function borrar(i) { pasos.splice(i, 1); dibujar(); }
function subirBajar(i, d) {
  const j = i + d;
  if (j < 0 || j >= pasos.length) return;
  [pasos[i], pasos[j]] = [pasos[j], pasos[i]];
  dibujar();
}
function campo(i, nombre) {
  return `<input type="number" step="any" value="${pasos[i][nombre]}"
           onchange="pasos[${i}].${nombre} = this.value">`;
}
function textoPaso(p, i) {
  if (p.orden === 'mover') return `Mover motor ${campo(i, 'motor')} ${campo(i, 'mm')} mm`;
  if (p.orden === 'servo') return `Servo a ${campo(i, 'angulo')} °`;
  if (p.orden === 'luz') return `Luz brillo ${campo(i, 'brillo')} durante ${campo(i, 'segundos')} s`;
  return `Esperar ${campo(i, 'segundos')} s`;
}
function dibujar() {
  $('lista').innerHTML = pasos.map((p, i) => '<li>' +
    textoPaso(p, i) +
    ` <button onclick="subirBajar(${i},-1)">↑</button>
      <button onclick="subirBajar(${i},1)">↓</button>
      <button onclick="borrar(${i})">✕</button></li>`).join('');
}

// ---------- configuracion de la ESP32 ----------
const CONFIG = {
  hyst: 'Histéresis (°C)', power: 'Potencia peltier (0-1023)', cool: 'Peltier: 1 enfría, 0 calienta',
  nc: 'Sensor de control (0 = NTC1)', cutmin: 'Corte mínimo (°C)', cutmax: 'Corte máximo (°C)',
  setmin: 'Setpoint mínimo (°C)', setmax: 'Setpoint máximo (°C)',
  smin: 'Servo pulso mínimo (µs)', smax: 'Servo pulso máximo (µs)', svt: 'Tiempo del servo (ms)',
  beta: 'NTC Beta', r0: 'NTC R a 25 °C (ohm)', rs: 'Resistencia serie (ohm)', vref: 'Vref (mV)',
  ntci: 'Lectura NTC cada (ms)', dhti: 'Lectura DHT22 cada (ms)'
};
$('config').innerHTML = Object.entries(CONFIG).map(([k, t]) =>
  `<div>${t} <input id="cfg_${k}" type="number" step="any"></div>`).join('');

async function leerConfig(avisar) {
  try {
    const c = await (await fetch('/api/config')).json();
    if (c.error) { if (avisar) alert(c.error); return; }
    Object.keys(CONFIG).forEach(k => $('cfg_' + k).value = c[k]);
  } catch (e) { if (avisar) alert('No se pudo leer la configuración'); }
}
async function aplicarConfig() {
  const d = {};
  Object.keys(CONFIG).forEach(k => d[k] = $('cfg_' + k).value);
  if (await pedir('/api/config', d)) { await leerConfig(true); alert('Configuración aplicada'); }
}
async function guardarConfig() {
  if (await pedir('/api/config/guardar', {})) alert('Guardado en la ESP32');
}
async function fabrica() {
  if (!confirm('¿Volver a los valores de fábrica?')) return;
  if (await pedir('/api/config/fabrica', {})) leerConfig(true);
}

function mostrarDatos(d) {
  const v = x => (x === null || x === undefined) ? '--' : x;
  $('ntc').textContent = [1,2,3,4,5].map(i => `${i}: ${v(d['t' + i])}`).join('  |  ');
  $('dht').textContent = `${v(d.tdht)} °C, humedad ${v(d.hr)} %`;
  $('peltier').textContent = d.set === undefined ? '--'
    : (d.set === 'OFF' ? 'sin control' : `objetivo ${d.set} °C, ${d.peltier === '1' ? 'encendida' : 'en espera'}`)
      + (d.error && d.error !== 'NO' ? `  ⚠ ALARMA: ${d.error}` : '');
}

// ---------- camaras en vivo ----------
let estadoCamaras = '';
function dibujarCamaras(lista) {  // lista = [true, false]: hay camara en cada lugar
  const clave = JSON.stringify(lista);
  if (clave === estadoCamaras) return;
  estadoCamaras = clave;
  const v = $('vista');
  v.className = 'camara hay';
  v.textContent = '';
  lista.forEach((hay, k) => {
    const i = k + 1;
    const cel = document.createElement('div'); cel.className = 'cam'; v.appendChild(cel);
    const t = document.createElement('div'); t.textContent = 'Cámara ' + i; cel.appendChild(t);
    if (!hay) {
      const vacio = document.createElement('div'); vacio.className = 'vacio';
      vacio.textContent = 'Sin señal'; cel.appendChild(vacio);
      return;
    }
    const im = document.createElement('img'); im.dataset.n = i; im.alt = 'Cámara ' + i;
    im.onerror = () => setTimeout(() => { if (!document.hidden) im.src = '/camara/' + i + '?' + Date.now(); }, 3000);
    cel.appendChild(im);
  });
  conectarCamaras();
}
function conectarCamaras() {  // solo transmite mientras la pestaña se ve
  document.querySelectorAll('#vista img').forEach(im => {
    if (document.hidden) im.removeAttribute('src');
    else if (!im.getAttribute('src')) im.src = '/camara/' + im.dataset.n + '?' + Date.now();
  });
}
document.addEventListener('visibilitychange', conectarCamaras);

// ---------- al abrir y cada 1 segundo ----------
async function cargar() {
  const r = await (await fetch('/api/rutina')).json();
  pasos = r.pasos; $('rep').value = r.repeticiones; dibujar();
  const p = await (await fetch('/api/parametros')).json();
  PARAMETROS.forEach(k => $(k).value = p[k]);
}
async function actualizar() {
  try {
    const e = await (await fetch('/api/estado')).json();
    $('esp').textContent = e.esp ? '🟢 conectada' : '🔴 no responde';
    $('mensaje').textContent = e.mensaje;
    $('activo').textContent = e.activo || '?';
    mostrarDatos(e.datos);
    $('ncam').textContent = e.camaras.filter(Boolean).length + ' de ' + e.camaras.length;
    dibujarCamaras(e.camaras);
  } catch (err) {
    $('esp').textContent = '?';
    $('mensaje').textContent = 'La app no responde';
  }
  setTimeout(actualizar, 1000);
}
cargar().then(() => leerConfig(false));
actualizar();
</script>
</body>
</html>"""
