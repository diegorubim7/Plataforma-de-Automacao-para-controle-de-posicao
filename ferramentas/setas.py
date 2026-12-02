#!/usr/bin/env python3
"""Jog motor 1 from the terminal arrow keys.

The Pi sends batches over USB. The Arduino pulses motor 1:
    ENABLE pin 8, active low
    STEP   pin 2
    DIR    pin 3

Up arrow is counterclockwise (DIR high). Down arrow is clockwise.
Hold the arrow to keep turning; release it to stop.
Enabling the bridge also enables motors 2 and 3. The arrows do not step them.
"""

import argparse
import select
import sys
import termios
import time
import tty
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from movimento.ponte import PASSO_MAXIMO, PORTA, Ponte

PULSOS_POR_VOLTA = 1600
LOTE = 10
PERIODO_CRUZEIRO_S = 0.004
ESPERA_REPETICAO_S = 0.12
SENTIDO = {"up": 1, "down": -1}


def graus(passos):
    return passos * 360.0 / PULSOS_POR_VOLTA


def dizer(texto=""):
    print(texto, flush=True)


def byte_pronto(timeout):
    if timeout <= 0:
        return False
    return bool(select.select([sys.stdin], [], [], timeout)[0])


def sequencia_seta():
    prazo = time.monotonic() + 0.15
    seq = ""
    while len(seq) < 8 and time.monotonic() < prazo:
        if not byte_pronto(prazo - time.monotonic()):
            break
        seq += sys.stdin.read(1)
        if seq[0] in ("[", "O") and seq[-1] in "AB":
            if seq[-1] == "A":
                return "up"
            return "down"
    return None


def ler_tecla():
    tecla = sys.stdin.read(1)
    if tecla == "\x1b":
        tecla = sequencia_seta()
    elif tecla not in ("q", "Q"):
        tecla = None
    while byte_pronto(0):
        extra = sys.stdin.read(1)
        if extra == "\x1b":
            extra = sequencia_seta()
        elif extra not in ("q", "Q"):
            extra = None
        if extra:
            tecla = extra
    return tecla


def esperar_tecla(timeout):
    if not select.select([sys.stdin], [], [], timeout)[0]:
        return None
    return ler_tecla()


def texto_sentido(sinal):
    if sinal > 0:
        return "anti-horário"
    return "horário"


def mostrar(driver, sinal):
    texto = f"{texto_sentido(sinal)}  posição {driver.posicao} ({graus(driver.posicao):.1f}°)"
    print(f"\r{texto:<48}", end="", flush=True)


def ajuda(lote, periodo_ms):
    dizer("Motor 1: EN pino 8   STEP pino 2   DIR pino 3")
    dizer("Motor 2: EN pino 9   STEP pino 4   DIR pino 5")
    dizer("Motor 3: EN pino 10  STEP pino 6   DIR pino 7")
    dizer("Os três drivers ligam. As setas mexem só o motor 1.")
    dizer("")
    dizer("seta cima   anti-horário, segure para continuar")
    dizer("seta baixo  horário, segure para continuar")
    dizer("q           desliga os drivers e sai")
    dizer("")
    dizer(
        f"Cada toque anda {lote} micropassos ({graus(lote):.1f}°), "
        f"a {periodo_ms:g} ms no cruzeiro."
    )
    dizer("Ctrl+C também desliga os drivers.")
    dizer("")


def correr(driver, sinal, lote):
    """Step while the same arrow keeps repeating. Return the key that stopped it."""
    seguindo = False
    while True:
        if driver.girar(sinal * lote, rampa=not seguindo) == 0:
            dizer("")
            dizer("O Arduino não confirmou o movimento.")
            return None
        seguindo = True
        mostrar(driver, sinal)
        if not select.select([sys.stdin], [], [], ESPERA_REPETICAO_S)[0]:
            dizer("")
            return None
        tecla = ler_tecla()
        if SENTIDO.get(tecla) == sinal:
            continue
        dizer("")
        return tecla


def principal():
    parser = argparse.ArgumentParser(description="Gira o motor 1 com as setas do teclado.")
    parser.add_argument("--porta", default=PORTA, help="porta serial do Arduino")
    parser.add_argument("--lote", type=int, default=LOTE, help="micropassos por toque")
    parser.add_argument(
        "--periodo-ms",
        type=float,
        default=PERIODO_CRUZEIRO_S * 1000.0,
        help="intervalo entre micropassos no cruzeiro, em ms",
    )
    args = parser.parse_args()
    if args.lote < 1 or args.lote > PASSO_MAXIMO:
        parser.error(f"--lote fica entre 1 e {PASSO_MAXIMO}")
    if args.periodo_ms < 0.2:
        parser.error("--periodo-ms mínimo é 0,2")
    if not sys.stdin.isatty():
        dizer("Rode num terminal, para as teclas chegarem uma a uma.")
        return 1

    driver = Ponte(args.periodo_ms / 1000.0, args.porta)
    fd = sys.stdin.fileno()
    antigo = termios.tcgetattr(fd)
    pendente = None
    try:
        dizer("Ligando os drivers.")
        erro = driver.ligar()
        if erro:
            dizer(erro)
            return 1
        tty.setcbreak(fd)
        ajuda(args.lote, args.periodo_ms)
        while True:
            tecla = pendente
            pendente = None
            if tecla is None:
                tecla = esperar_tecla(0.2)
            if tecla is None:
                continue
            if tecla in ("q", "Q"):
                break
            sinal = SENTIDO.get(tecla)
            if sinal is None:
                continue
            pendente = correr(driver, sinal, args.lote)
            if pendente in ("q", "Q"):
                break
            if SENTIDO.get(pendente) is None:
                pendente = None
    except KeyboardInterrupt:
        dizer("")
        dizer("Interrompido.")
    finally:
        try:
            driver.desligar()
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, antigo)
    dizer("Drivers desligados (EN alto).")
    return 0


if __name__ == "__main__":
    sys.exit(principal())
