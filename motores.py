import time
import RPi.GPIO as GPIO

# Numeracao BCM. O enable do TMC2208 liga em nivel baixo.
MOTORES = (
    {"step": 20, "dir": 21, "en": 16},  # motor 1
    {"step": 17, "dir": 18, "en": 27},  # motor 2
    {"step": 22, "dir": 23, "en": 24},  # motor 3
)
SUBIDA = 300        # 300 micropassos equivalem a 67,5 graus
PULSO_S = 0.00005   # largura do pulso de passo
CRUZEIRO_S = 0.004  # 4 ms no trecho central
RAMPA_S = 0.010     # 10 ms na partida e na parada
ESPERA_S = 0.3      # tempo parado para o driver ajustar a corrente


def configurar():
    GPIO.setmode(GPIO.BCM)
    GPIO.setwarnings(False)
    for motor in MOTORES:
        GPIO.setup(motor["en"], GPIO.OUT, initial=GPIO.HIGH)
        GPIO.setup(motor["dir"], GPIO.OUT, initial=GPIO.HIGH)
        GPIO.setup(motor["step"], GPIO.OUT, initial=GPIO.LOW)


def habilitar(ligado):
    nivel = GPIO.LOW if ligado else GPIO.HIGH
    for motor in MOTORES:
        GPIO.output(motor["en"], nivel)


def sentido(valor):
    # Nivel alto sobe a plataforma. Nivel baixo desce.
    nivel = GPIO.HIGH if valor > 0 else GPIO.LOW
    for motor in MOTORES:
        GPIO.output(motor["dir"], nivel)
    time.sleep(0.005)


def pulsar():
    for motor in MOTORES:
        GPIO.output(motor["step"], GPIO.HIGH)
    time.sleep(PULSO_S)
    for motor in MOTORES:
        GPIO.output(motor["step"], GPIO.LOW)


def mover(passos, direcao):
    # A rampa evita que a plataforma perca o passo na saida e na chegada.
    total = abs(passos)
    rampa = max(8, total // 5)
    sentido(direcao)
    for i in range(total):
        if i < rampa:
            t = i / rampa
        elif i > total - rampa:
            t = (total - 1 - i) / rampa
        else:
            t = 1.0
        pulsar()
        time.sleep(RAMPA_S + (CRUZEIRO_S - RAMPA_S) * t)


def mover_continuo(passos, direcao):
    mover(passos, direcao)


def descer(passos):
    mover(passos, -1)


def segurar(segundos):
    # Um passo para cada lado mantem a corrente e deixa o eixo no lugar.
    fim = time.monotonic() + segundos
    direcao = 1
    while time.monotonic() < fim:
        sentido(direcao)
        pulsar()
        direcao = -direcao
        time.sleep(0.04)
    if direcao == -1:
        sentido(-1)
        pulsar()


def main():
    configurar()
    try:
        habilitar(True)
        time.sleep(0.05)
        sentido(1)
        pulsar()
        sentido(-1)
        pulsar()
        time.sleep(ESPERA_S)
        mover(SUBIDA, 1)   # sobe os tres motores
        segurar(2.0)       # permanece 2 s no alto
        mover(SUBIDA, -1)  # desce pelo mesmo perfil
        segurar(1.0)
    finally:
        habilitar(False)
        GPIO.cleanup()


if __name__ == "__main__":
    main()
