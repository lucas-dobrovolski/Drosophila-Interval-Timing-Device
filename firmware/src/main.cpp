#include <Arduino.h>
#include <FastAccelStepper.h>
#include <DHT.h>
#include <math.h>

// ============================================================
//  Firmware ESP32-S3 — Lucas Dobrovolski 2026
// ============================================================
//  UART0 (PC) ........ 43 TX / 44 RX  (NO TOCAR)
//  UART1 (TMC2209) ... 41 TX / 42 RX
//  NTC + REF ......... 1,2,4,5,6 + 7
//  DHT22 ............. 18
//  Servo ............. 8
//  Peltier ........... 21
//  LEDs .............. 48
//  Free .............. 47
// ============================================================
//  COMANDOS (una linea cada uno)
//    M1 12800   mover motor 1..4 (pasos, con signo)
//    V 200000   velocidad de motores (pasos/s)
//    A 5000     aceleracion de motores (pasos/s2)
//    SV 90      servo a 0..180 grados
//    E          que esta funcionando
//    D          datos de sensores y peltier
//    T 22.5     controlar temperatura a ese valor
//    T OFF      apagar peltier
//    P 512      potencia de la peltier (0..1023)
//    L 100      LEDs (todavia sin implementar)
//    S          STOP: apaga todo
// ============================================================
//  >>> REVISAR ANTES DE USAR: supuestos sobre el circuito <<<
//  NTC:     GPIO_REF -> resistencia 10k -> pin ADC -> NTC -> GND
//  Peltier: pin 21 a un driver/MOSFET, HIGH = encendida
//  Servo:   alimentacion propia, GND comun con la ESP32
// ============================================================
#define PELTIER_ENFRIA      true    // false si el montaje calienta
#define NTC_CONTROL         0       // sensor que controla: 0 = NTC1
#define TEMP_CORTE_MIN      5.0f    // fuera de este rango se apaga sola
#define TEMP_CORTE_MAX      40.0f
#define SETPOINT_MIN        10.0f
#define SETPOINT_MAX        35.0f
#define NTC_VREF_MV         3300.0f
#define SERVO_TIEMPO_MS     1000    // tiempo que se le da para llegar

// ---------- UART1 ----------
#define TMC_UART_TX   41
#define TMC_UART_RX   42

// ---------- NTC ----------
#define NTC1_PIN    1
#define NTC2_PIN    2
#define NTC3_PIN    4
#define NTC4_PIN    5
#define NTC5_PIN    6
#define GPIO_REF    7
#define NUM_NTC     5

// ---------- DHT22 ----------
#define DHT_PIN     18

// ---------- Servo ----------
#define SERVO_PIN   8

// ---------- Peltier ----------
#define PELTIER_PIN 21

// ---------- LEDs ----------
#define LED_PIN     48

// ---------- Motores ----------
#define M1_STEP  40
#define M1_DIR   39
#define M1_EN    38
#define M2_STEP  15
#define M2_DIR  16
#define M2_EN   17
#define M3_STEP  9
#define M3_DIR   10
#define M3_EN    11
#define M4_STEP  12
#define M4_DIR   13
#define M4_EN    14

// ---------- PWM (LEDC) ----------
#define SERVO_CANAL     0
#define SERVO_FREQ      50
#define SERVO_BITS      14
#define PELTIER_CANAL   2          // usa otro timer que el servo
#define PELTIER_FREQ    1000
#define PELTIER_BITS    10

// ============================================================
//  CONFIG
// ============================================================
#define NUM_MOTORES   4

struct Config {
    uint32_t motorSpeedHz;
    uint32_t motorAccel;

    float    peltierSetpoint;
    float    peltierHyst;
    uint16_t peltierPwmMax;

    uint16_t servoMinUs;
    uint16_t servoMaxUs;

    float    ntcBeta;
    float    ntcR0;
    float    ntcRseries;

    uint16_t ledBrightness;
};

Config cfg = {
    .motorSpeedHz     = 200000,
    .motorAccel       = 5000,
    .peltierSetpoint  = 25.0f,
    .peltierHyst      = 0.5f,
    .peltierPwmMax    = 1023,
    .servoMinUs       = 500,
    .servoMaxUs       = 2500,
    .ntcBeta          = 3950.0f,
    .ntcR0            = 10000.0f,
    .ntcRseries       = 10000.0f,
    .ledBrightness    = 512
};

// ============================================================
//  OBJETOS Y ESTADO
// ============================================================
FastAccelStepperEngine engine = FastAccelStepperEngine();
DHT dht(DHT_PIN, DHT22);

// Los 4 motores y el servo se turnan: solo uno a la vez.
// Peltier y LEDs no entran en el turno.
enum ActiveDevice {
    DEV_NONE,
    DEV_MOTOR1, DEV_MOTOR2, DEV_MOTOR3, DEV_MOTOR4,
    DEV_SERVO
};
ActiveDevice activeDevice = DEV_NONE;

const char* activeDeviceToString(ActiveDevice d) {
    switch (d) {
        case DEV_NONE:    return "NONE";
        case DEV_MOTOR1:  return "MOTOR1";
        case DEV_MOTOR2:  return "MOTOR2";
        case DEV_MOTOR3:  return "MOTOR3";
        case DEV_MOTOR4:  return "MOTOR4";
        case DEV_SERVO:   return "SERVO";
        default:          return "UNKNOWN";
    }
}

struct Motor {
    FastAccelStepper* stepper;
    uint8_t stepPin, dirPin, enPin;
};
Motor motores[NUM_MOTORES];

const uint8_t motorPins[NUM_MOTORES][3] = {
    { M1_STEP, M1_DIR, M1_EN },
    { M2_STEP, M2_DIR, M2_EN },
    { M3_STEP, M3_DIR, M3_EN },
    { M4_STEP, M4_DIR, M4_EN }
};

const uint8_t ntcPins[NUM_NTC] = { NTC1_PIN, NTC2_PIN, NTC3_PIN, NTC4_PIN, NTC5_PIN };

float tempNTC[NUM_NTC] = { NAN, NAN, NAN, NAN, NAN };
float humedad = NAN;
float tempDHT = NAN;

bool        peltierControl  = false;   // arranca apagada
bool        peltierPrendida = false;
const char* peltierError    = "NO";

unsigned long servoInicio = 0;
unsigned long ultimoNTC   = 0;
unsigned long ultimoDHT   = 0;

// ============================================================
//  PWM (sirve para Arduino core 2.x y 3.x)
// ============================================================
void iniciarPWM(int pin, int canal, int freq, int bits) {
#if ESP_ARDUINO_VERSION_MAJOR >= 3
    ledcAttachChannel(pin, freq, bits, canal);
#else
    ledcSetup(canal, freq, bits);
    ledcAttachPin(pin, canal);
#endif
}

void salidaPWM(int pin, int canal, uint32_t duty) {
#if ESP_ARDUINO_VERSION_MAJOR >= 3
    ledcWrite(pin, duty);
#else
    ledcWrite(canal, duty);
#endif
}

// ============================================================
//  PELTIER
// ============================================================
void peltierSalida(bool prender) {
    peltierPrendida = prender && cfg.peltierPwmMax > 0;
    salidaPWM(PELTIER_PIN, PELTIER_CANAL, prender ? cfg.peltierPwmMax : 0);
}

void peltierOff() {
    peltierControl = false;
    peltierSalida(false);
}

// se llama despues de cada lectura de los NTC
void controlarPeltier() {
    if (!peltierControl) return;

    float t = tempNTC[NTC_CONTROL];

    if (isnan(t)) {
        peltierError = "SENSOR";
    } else if (t < TEMP_CORTE_MIN || t > TEMP_CORTE_MAX) {
        peltierError = "TEMPERATURA";
    } else {
        float diferencia = t - cfg.peltierSetpoint;
        if (!PELTIER_ENFRIA) diferencia = -diferencia;
        if (diferencia > cfg.peltierHyst)       peltierSalida(true);
        else if (diferencia < -cfg.peltierHyst) peltierSalida(false);
        return;
    }

    peltierOff();   // falla: queda apagada hasta un nuevo "T x"
    Serial.print("ALARMA peltier ");
    Serial.println(peltierError);
}

// ============================================================
//  SENSORES
// ============================================================
float leerNTC(int pin) {
    uint32_t suma = 0;
    for (int k = 0; k < 8; k++) suma += analogReadMilliVolts(pin);
    float mv = suma / 8.0f;
    if (mv < 100.0f || mv > 3100.0f) return NAN;   // desconectado o en corto

    float r = cfg.ntcRseries * mv / (NTC_VREF_MV - mv);
    float invT = 1.0f / 298.15f + log(r / cfg.ntcR0) / cfg.ntcBeta;
    return 1.0f / invT - 273.15f;
}

// ============================================================
//  TURNO
// ============================================================
bool ocupado() {
    if (activeDevice != DEV_NONE) return true;
    for (int i = 0; i < NUM_MOTORES; i++) {   // por si alguno todavia esta frenando
        if (motores[i].stepper != nullptr && motores[i].stepper->isRunning()) return true;
    }
    return false;
}

void leerSensores() {
    if (millis() - ultimoNTC >= 1000) {
        ultimoNTC = millis();
        digitalWrite(GPIO_REF, HIGH);      // alimenta los NTC solo al medir
        delayMicroseconds(500);
        for (int i = 0; i < NUM_NTC; i++) tempNTC[i] = leerNTC(ntcPins[i]);
        digitalWrite(GPIO_REF, LOW);
        controlarPeltier();
    }
    // El DHT22 frena las interrupciones unos ms: no se lee durante un movimiento
    if (!ocupado() && millis() - ultimoDHT >= 2500) {
        ultimoDHT = millis();
        humedad = dht.readHumidity();
        tempDHT = dht.readTemperature();
    }
}

void imprimirDatos() {
    Serial.print("OK");
    for (int i = 0; i < NUM_NTC; i++) {
        Serial.print(" t");
        Serial.print(i + 1);
        Serial.print("=");
        Serial.print(tempNTC[i], 2);
    }
    Serial.print(" hr=");
    Serial.print(humedad, 1);
    Serial.print(" tdht=");
    Serial.print(tempDHT, 1);
    Serial.print(" set=");
    if (peltierControl) Serial.print(cfg.peltierSetpoint, 1);
    else                Serial.print("OFF");
    Serial.print(" peltier=");
    Serial.print(peltierPrendida ? 1 : 0);
    Serial.print(" error=");
    Serial.println(peltierError);
}

// ============================================================
//  SERVO
// ============================================================
void servoOff() {
    salidaPWM(SERVO_PIN, SERVO_CANAL, 0);   // sin pulsos: queda suelto
}

bool servoSet(int angle) {
    if (angle < 0 || angle > 180 || ocupado()) return false;

    uint32_t us = cfg.servoMinUs +
                  (uint32_t)(cfg.servoMaxUs - cfg.servoMinUs) * angle / 180;
    uint32_t duty = us * (1UL << SERVO_BITS) / (1000000UL / SERVO_FREQ);

    activeDevice = DEV_SERVO;
    servoInicio = millis();
    salidaPWM(SERVO_PIN, SERVO_CANAL, duty);
    return true;
}

// ============================================================
//  MOTORES
// ============================================================
void initMotores() {
    for (int i = 0; i < NUM_MOTORES; i++) {
        motores[i].stepPin = motorPins[i][0];
        motores[i].dirPin = motorPins[i][1];
        motores[i].enPin = motorPins[i][2];
        motores[i].stepper = engine.stepperConnectToPin(motores[i].stepPin);

        if (motores[i].stepper == nullptr) {
            Serial.print("ERR init M");
            Serial.println(i + 1);
            continue;
        }

        motores[i].stepper->setDirectionPin(motores[i].dirPin);
        motores[i].stepper->setEnablePin(motores[i].enPin);
        motores[i].stepper->setAutoEnable(true);
        motores[i].stepper->setSpeedInHz(cfg.motorSpeedHz);
        motores[i].stepper->setAcceleration(cfg.motorAccel);

        Serial.print("M");
        Serial.print(i + 1);
        Serial.println(" ready");
    }
}

bool moveMotor(int idx, long steps) {
    if (idx < 0 || idx >= NUM_MOTORES) return false;
    if (motores[idx].stepper == nullptr) return false;
    if (ocupado()) return false;

    activeDevice = (ActiveDevice)(DEV_MOTOR1 + idx);
    motores[idx].stepper->enableOutputs();

    if (motores[idx].stepper->move(steps) != MOVE_OK) {
        motores[idx].stepper->disableOutputs();
        activeDevice = DEV_NONE;
        return false;
    }
    return true;
}

bool setMotorParam(char tipo, long valor) {
    if (valor <= 0) return false;
    for (int i = 0; i < NUM_MOTORES; i++) {
        if (motores[i].stepper == nullptr) continue;
        int8_t res = (tipo == 'V') ? motores[i].stepper->setSpeedInHz(valor)
                                   : motores[i].stepper->setAcceleration(valor);
        if (res != 0) return false;
    }
    if (tipo == 'V') cfg.motorSpeedHz = valor;
    else             cfg.motorAccel   = valor;
    return true;
}

// ============================================================
//  PLACEHOLDERS (pendientes)
// ============================================================
void initTMCUart() { /* TODO: Serial1.begin + config TMC */ }
void loadConfig()  { /* TODO: NVS. Por ahora la RPi manda los valores */ }
bool ledSet(int brightness) { return false; /* TODO */ }
void ledsOff()     { digitalWrite(LED_PIN, LOW); }

// ============================================================
//  STOP
// ============================================================
void stopTodo() {
    for (int i = 0; i < NUM_MOTORES; i++) {
        if (motores[i].stepper != nullptr) {
            motores[i].stepper->forceStop();
            motores[i].stepper->disableOutputs();
        }
    }
    servoOff();
    peltierOff();
    ledsOff();
    activeDevice = DEV_NONE;
}

// ============================================================
//  COMANDOS SERIE
// ============================================================
String inputBuffer = "";

bool esNumero(const String &s) {
    bool hayDigito = false;
    for (unsigned int i = 0; i < s.length(); i++) {
        char c = s.charAt(i);
        if (isDigit(c)) hayDigito = true;
        else if (!(c == '.' || (c == '-' && i == 0))) return false;
    }
    return hayDigito;
}

void responder(bool bien, const String &cmd, const char* motivo) {
    if (bien) {
        Serial.print("OK ");
        Serial.println(cmd);
    } else {
        Serial.print("ERR ");
        Serial.println(motivo);
    }
}

void processCommand(String cmd) {
    cmd.trim();
    if (cmd.length() == 0) return;

    // ---------- comandos sin valor ----------
    if (cmd == "E") {
        Serial.print("ACTIVE: ");
        Serial.println(activeDeviceToString(activeDevice));
        return;
    }
    if (cmd == "S") {
        stopTodo();
        Serial.println("STOP");
        return;
    }
    if (cmd == "D") {
        imprimirDatos();
        return;
    }

    // ---------- comandos con valor: "NOMBRE VALOR" ----------
    int sp = cmd.indexOf(' ');
    if (sp < 0) { Serial.println("ERR command"); return; }

    String nombre = cmd.substring(0, sp);
    String arg = cmd.substring(sp + 1);
    arg.trim();

    if (nombre == "T" && arg == "OFF") {
        peltierOff();
        peltierError = "NO";
        responder(true, cmd, "");
        return;
    }
    if (!esNumero(arg)) { Serial.println("ERR numero"); return; }
    long entero = arg.toInt();

    if (nombre.length() == 2 && nombre.charAt(0) == 'M') {
        int idx = nombre.charAt(1) - '1';
        if (idx < 0 || idx >= NUM_MOTORES) { Serial.println("ERR motor"); return; }
        if (ocupado()) { Serial.println("ERR ocupado"); return; }
        responder(moveMotor(idx, entero), cmd, "no se pudo mover");

    } else if (nombre == "V" || nombre == "A") {
        responder(setMotorParam(nombre.charAt(0), entero), cmd, "valor");

    } else if (nombre == "SV") {
        if (ocupado()) { Serial.println("ERR ocupado"); return; }
        responder(servoSet(entero), cmd, "angulo 0..180");

    } else if (nombre == "T") {
        float t = arg.toFloat();
        if (t < SETPOINT_MIN || t > SETPOINT_MAX) {
            Serial.println("ERR temperatura fuera de rango");
            return;
        }
        if (isnan(tempNTC[NTC_CONTROL])) {
            Serial.println("ERR sin sensor de control");
            return;
        }
        cfg.peltierSetpoint = t;
        peltierError = "NO";
        peltierControl = true;
        responder(true, cmd, "");

    } else if (nombre == "P") {
        bool bien = entero >= 0 && entero <= 1023;
        if (bien) {
            cfg.peltierPwmMax = entero;
            if (peltierPrendida) peltierSalida(true);
        }
        responder(bien, cmd, "potencia 0..1023");

    } else if (nombre == "L") {
        responder(ledSet(entero), cmd, "leds sin implementar");

    } else {
        Serial.println("ERR command");
    }
}

void readSerial() {
    while (Serial.available()) {
        char c = Serial.read();
        if (c == '\n' || c == '\r') {
            if (inputBuffer.length() > 0) {
                processCommand(inputBuffer);
                inputBuffer = "";
            }
        } else {
            inputBuffer += c;
            if (inputBuffer.length() > 64) inputBuffer = "";
        }
    }
}

// avisa cuando termina el motor o el servo, y libera el turno
void revisarTurno() {
    if (activeDevice >= DEV_MOTOR1 && activeDevice <= DEV_MOTOR4) {
        int i = activeDevice - DEV_MOTOR1;
        if (!motores[i].stepper->isRunning()) {
            motores[i].stepper->disableOutputs();
            activeDevice = DEV_NONE;
            Serial.print("DONE M");
            Serial.println(i + 1);
        }
    } else if (activeDevice == DEV_SERVO && millis() - servoInicio >= SERVO_TIEMPO_MS) {
        servoOff();
        activeDevice = DEV_NONE;
        Serial.println("DONE SERVO");
    }
}

// ============================================================
//  SETUP / LOOP
// ============================================================
void setup() {
    // 1) Salidas a estado seguro, antes que nada
    pinMode(GPIO_REF, OUTPUT);    digitalWrite(GPIO_REF, LOW);
    pinMode(PELTIER_PIN, OUTPUT); digitalWrite(PELTIER_PIN, LOW);
    pinMode(SERVO_PIN, OUTPUT);   digitalWrite(SERVO_PIN, LOW);
    pinMode(LED_PIN, OUTPUT);     digitalWrite(LED_PIN, LOW);

    // 2) Serial
    Serial.begin(115200);
    delay(500);
    Serial.println("esp32 starting...");

    // 3) ADC
    analogReadResolution(12);

    // 4) Motores
    engine.init();
    initMotores();

    // 5) PWM de servo y peltier
    iniciarPWM(SERVO_PIN, SERVO_CANAL, SERVO_FREQ, SERVO_BITS);
    iniciarPWM(PELTIER_PIN, PELTIER_CANAL, PELTIER_FREQ, PELTIER_BITS);
    servoOff();
    peltierOff();

    // 6) Sensores
    dht.begin();

    Serial.println("READY");
}

void loop() {
    readSerial();
    revisarTurno();
    leerSensores();
}
