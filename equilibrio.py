#!/usr/bin/env python3
"""Balance a ball with the camera and three steppers behind the Arduino.

The Pi finds the ball and computes the tilt. The Arduino pulses the
three TMC2208 drivers together. Run on the Pi:

    python3 equilibrio.py
    python3 equilibrio.py 30
"""

import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from controle.cinematica import (
    ANGULO_NIVEL,
    PASSO_POR_QUADRO,
    PERIODO_DESCIDA_US,
    PERIODO_SUBIDA_US,
    SUBIDA,
    delta_do_quadro,
)
from controle.decisao import Estado, planejar
from movimento.ponte import PORTA, Ponte
from visao.esfera import abrir_camera, ler_esfera

DURACAO_S = 18.0


def dizer(texto=""):
    print(texto, flush=True)


def aproximar(ponte, atual, deltas):
    if deltas == [0, 0, 0]:
        return True
    periodo = PERIODO_SUBIDA_US
    if any(item < 0 for item in deltas):
        periodo = PERIODO_DESCIDA_US
    if not ponte.mover(deltas, periodo, False):
        return False
    for indice in range(3):
        atual[indice] += deltas[indice]
    return True


def controlar(ponte, camera, segundos, atual):
    estado = Estado()
    estado.atual = atual
    ultima_corrente = time.monotonic()
    fim = time.monotonic() + segundos
    proximo_relato = 0.0
    while time.monotonic() < fim:
        quadro = camera.capture_array()
        acao = planejar(estado, ler_esfera(quadro))
        andou = any(acao.deltas)
        if not aproximar(ponte, atual, acao.deltas):
            dizer("o Arduino não confirmou o passo")
        texto = acao.texto
        if not andou and time.monotonic() - ultima_corrente > 0.08:
            ponte.segurar()
            ultima_corrente = time.monotonic()
        elif andou:
            ultima_corrente = time.monotonic()
        agora = time.monotonic()
        if agora >= proximo_relato:
            dizer(f"{texto}  passos {atual}")
            proximo_relato = agora + 0.5


def voltar_ao_nivel(ponte, atual):
    dizer(f"voltando ao nivel desde {atual}")
    alvo = [0, 0, 0]
    while any(atual[i] != alvo[i] for i in range(3)):
        if not aproximar(ponte, atual, delta_do_quadro(atual, alvo, PASSO_POR_QUADRO)):
            dizer("o Arduino não confirmou a volta ao nível")
            return
    dizer("nivelado")


def subir(ponte):
    return ponte.mover((SUBIDA, SUBIDA, SUBIDA), PERIODO_SUBIDA_US, True)


def descer(ponte):
    return ponte.mover((-SUBIDA, -SUBIDA, -SUBIDA), PERIODO_SUBIDA_US, True)


def main():
    segundos = DURACAO_S
    if len(sys.argv) > 1:
        segundos = float(sys.argv[1])
    dizer("equilibrio.py: camera, PID e tres motores pelo Arduino")
    dizer(
        "angulo nivelado das pernas: "
        f"{ANGULO_NIVEL[0]:.2f}, {ANGULO_NIVEL[1]:.2f}, {ANGULO_NIVEL[2]:.2f}"
    )
    ponte = Ponte(porta=PORTA)
    camera = None
    no_alto = False
    descendo = False
    atual = [0, 0, 0]
    try:
        dizer("ligando os drivers")
        erro = ponte.ligar()
        if erro:
            dizer(erro)
            return 1
        camera = abrir_camera()
        dizer(f"subindo {SUBIDA} passos")
        if not subir(ponte):
            dizer("a subida não foi confirmada")
            return 1
        no_alto = True
        dizer(f"controlando por {segundos:.0f} s")
        controlar(ponte, camera, segundos, atual)
        voltar_ao_nivel(ponte, atual)
        atual[:] = [0, 0, 0]
        dizer(f"descendo {SUBIDA} passos")
        descendo = True
        if not descer(ponte):
            dizer("a descida não foi confirmada")
        no_alto = False
        time.sleep(0.4)
        dizer("soltando")
    except KeyboardInterrupt:
        dizer("")
        dizer("interrompido")
    finally:
        if no_alto and not descendo:
            try:
                voltar_ao_nivel(ponte, atual)
                descer(ponte)
            except Exception:
                dizer("não deu para descer na saída")
        ponte.desligar()
        if camera is not None:
            camera.stop()
            camera.close()
    dizer("drivers desligados")
    return 0


if __name__ == "__main__":
    sys.exit(main())
