#!/usr/bin/env python3
"""Teste dos tres motores na Raspberry Pi 3 B.
Cada TMC2208 recebe STEP, DIR e EN. A fonte de 24 V alimenta os motores
pelo driver. O enable do TMC2208 e ativo em nivel baixo.
Ligacao, numeracao BCM:
    Motor 1: STEP GPIO20 (pino 38), DIR GPIO21 (pino 40), EN GPIO16 (pino 36)
    Motor 2: STEP GPIO17 (pino 11), DIR GPIO18 (pino 12), EN GPIO27 (pino 13)
    Motor 3: STEP GPIO22 (pino 15), DIR GPIO23 (pino 16), EN GPIO24 (pino 18)
Rode na placa, nao neste computador:
    python3 motores.py
"""
import time
import RPi.GPIO as GPIO
MOTORES = (
    {"nome": "1", "step": 20, "dir": 21, "en": 16, "inverter": False},
    {"nome": "2", "step": 17, "dir": 18, "en": 27, "inverter": False},
    {"nome": "3", "step": 22, "dir": 23, "en": 24, "inverter": False},
)
# Com MS1 e MS2 soltos, o TMC2208 fica em 8 micropassos.
# Motor de 1,8 grau: 1600 passos fecham uma volta.
# Uma subida continua e a mesma quantidade na descida.
# O cruzeiro fica perto de 4 ms: devagar o bastante para nao
# bater, rapido o bastante para o peso nao passar na frente.
# 300 micropassos sao 67 graus, no mesmo ritmo da subida curta.
SUBIDA = 300
PULSO_S = 0.00005
PERIODO_CRUZEIRO_S = 0.004
PERIODO_RAMPA_S = 0.010
SEGURA_ALTO_S = 2.0
SEGURA_BAIXO_S = 1.0
# O TMC2208 em StealthChop faz o ajuste automatico de corrente (AT#1)
# parado, logo que o driver liga, e leva ate 130 ms. Pulsar antes disso
# move o motor com a corrente ainda desajustada e da o tranco.
ESPERA_HABILITAR_S = 0.5
def pinos(chave):
    return [motor[chave] for motor in MOTORES]
def configurar():
    GPIO.setmode(GPIO.BCM)
    GPIO.setwarnings(False)
    GPIO.setup(pinos("en"), GPIO.OUT, initial=GPIO.HIGH)
    GPIO.setup(pinos("dir"), GPIO.OUT, initial=GPIO.HIGH)
    GPIO.setup(pinos("step"), GPIO.OUT, initial=GPIO.LOW)
def habilitar(ligado):
    nivel = GPIO.LOW if ligado else GPIO.HIGH
    GPIO.output(pinos("en"), nivel)
def definir_sentido(sentido):
    nivel = []
    for motor in MOTORES:
        direcao = sentido
        if motor["inverter"]:
            direcao = -direcao
        nivel.append(GPIO.HIGH if direcao > 0 else GPIO.LOW)
    GPIO.output(pinos("dir"), nivel)
    time.sleep(0.005)
def pulsar():
    for motor in MOTORES:
        GPIO.output(motor["step"], GPIO.HIGH)
    time.sleep(PULSO_S)
    for motor in MOTORES:
        GPIO.output(motor["step"], GPIO.LOW)
def periodo_suave(i, total, lento_s, rapido_s):
    rampa = max(1, total // 4)
    if i < rampa:
        t = i / rampa
    elif i > total - rampa:
        t = (total - 1 - i) / rampa
    else:
        t = 1.0
    return lento_s + (rapido_s - lento_s) * t
def mover_suave(passos, sentido, lento_s, rapido_s):
    total = abs(passos)
    definir_sentido(sentido)
    for i in range(total):
        pulsar()
        time.sleep(periodo_suave(i, total, lento_s, rapido_s))
def mover_continuo(passos, sentido, cruzeiro_s, rampa_s, trocar_sentido=True):
    total = abs(passos)
    rampa = max(8, total // 5)
    if trocar_sentido:
        definir_sentido(sentido)
    for i in range(total):
        if i < rampa:
            t = i / rampa
        elif i > total - rampa:
            t = (total - 1 - i) / rampa
        else:
            t = 1.0
        pulsar()
        time.sleep(rampa_s + (cruzeiro_s - rampa_s) * t)
def direcao_rapida(sentido):
    for motor in MOTORES:
        direcao = sentido
        if motor["inverter"]:
            direcao = -direcao
        GPIO.output(motor["dir"], GPIO.HIGH if direcao > 0 else GPIO.LOW)
    time.sleep(0.0002)
def descer(passos):
    """Volta pelo mesmo perfil da subida: rampa de 10 ms ate 4 ms e de volta.

    Antes a descida partia parada direto em 2 ms, sem rampa e com o dobro
    da velocidade do cruzeiro. Com o peso da mesa o motor perdia o passo,
    vibrava no lugar e a plataforma so caia quando o driver era desligado.
    """
    mover_continuo(passos, -1, PERIODO_CRUZEIRO_S, PERIODO_RAMPA_S)
def main():
    configurar()
    try:
        habilitar(True)
        time.sleep(ESPERA_HABILITAR_S)
        print(f"subindo {SUBIDA} passos")
        mover_continuo(SUBIDA, 1, PERIODO_CRUZEIRO_S, PERIODO_RAMPA_S, trocar_sentido=True)
        print(f"segurando {SEGURA_ALTO_S:.0f} s")
        time.sleep(SEGURA_ALTO_S)
        print(f"descendo {SUBIDA} passos")
        descer(SUBIDA)
        print("apoiado, ainda segurando")
        time.sleep(SEGURA_BAIXO_S)
        print("soltando")
        habilitar(False)
    except KeyboardInterrupt:
        pass
    finally:
        habilitar(False)
        GPIO.cleanup()
if __name__ == "__main__":
    main()