#!/usr/bin/env python3
"""Raise one motor slowly, then lower that same motor.

    python3 ferramentas/subir.py 1

Positive steps raise that corner. The shared ENABLE wire turns all three
drivers on for the test. Only the chosen motor is stepped. A rise that
the Arduino does not confirm is not sent again.
"""

import argparse
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from movimento.ponte import PASSO_MAXIMO, PORTA, Ponte

PASSOS = 80
PERIODO_US = 20000


def dizer(texto=""):
    print(texto, flush=True)


def principal():
    analise = argparse.ArgumentParser(description="sobe um motor devagar e depois desce")
    analise.add_argument("motor", type=int, choices=(1, 2, 3))
    analise.add_argument("--passos", type=int, default=PASSOS)
    analise.add_argument("--periodo-us", type=int, default=PERIODO_US)
    analise.add_argument("--porta", default=PORTA)
    args = analise.parse_args()
    if args.passos < 1 or args.passos > PASSO_MAXIMO:
        analise.error(f"--passos fica entre 1 e {PASSO_MAXIMO}")
    if args.periodo_us < 200:
        analise.error("--periodo-us mínimo é 200")

    subir = [0, 0, 0]
    subir[args.motor - 1] = args.passos
    descer = [0, 0, 0]
    descer[args.motor - 1] = -args.passos
    ponte = Ponte(porta=args.porta)
    erro = ponte.ligar()
    if erro:
        dizer(erro)
        return 1
    try:
        dizer(f"Subindo o motor {args.motor}, {args.passos} passos.")
        dizer("Os três drivers ligam juntos. Só este motor recebe passos.")
        if not ponte.mover(subir, args.periodo_us, True):
            dizer("O Arduino não confirmou a subida.")
            return 1
        dizer("Segurando. Olhe o canto e pressione Enter para descer.")
        input()
        dizer(f"Descendo o motor {args.motor}.")
        if not ponte.mover(descer, args.periodo_us, True):
            dizer("O Arduino não confirmou a descida.")
            return 1
    except KeyboardInterrupt:
        dizer("")
        dizer("Interrompido.")
        return 1
    finally:
        ponte.desligar()
    dizer("Motores desligados.")
    return 0


if __name__ == "__main__":
    sys.exit(principal())
