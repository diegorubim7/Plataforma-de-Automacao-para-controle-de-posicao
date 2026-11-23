#!/usr/bin/env python3
"""Teste dos motores de passo ligados aos TMC2208.

Numeração BCM. ENABLE é ativo em nível baixo. Nos três motores o pulso
sai no STEP e o sentido no DIR.

    motor 1  ENABLE GPIO 16  pino 36    STEP GPIO 20  pino 38    DIR GPIO 21  pino 40
    motor 2  ENABLE GPIO 27  pino 13    STEP GPIO 17  pino 11    DIR GPIO 18  pino 12
    motor 3  ENABLE GPIO 24  pino 18    STEP GPIO 22  pino 15    DIR GPIO 23  pino 16

MS1 e MS2 ficam soltos. O pull-down interno do TMC2208 deixa os dois em 0,
o que seleciona 1/8 de micropasso. Num motor de 1,8° isso dá 1600 pulsos
por volta.
"""

import argparse
import signal
import sys
import time

import gpiod
from gpiod.line import Direction, Value

CHIP = "/dev/gpiochip0"

# ENABLE em baixo liga a ponte. STEP é o pulso, DIR é o sentido.
MOTORES = {
    1: {"enable": 16, "step": 20, "dir": 21, "enable_fis": 36, "step_fis": 38, "dir_fis": 40},
    2: {"enable": 27, "step": 17, "dir": 18, "enable_fis": 13, "step_fis": 11, "dir_fis": 12},
    3: {"enable": 24, "step": 22, "dir": 23, "enable_fis": 18, "step_fis": 15, "dir_fis": 16},
}

# 200 passos inteiros × 8 micropassos.
PULSOS_POR_VOLTA = 1600

# Todo movimento parte deste período, acelera até o período pedido e
# desacelera de volta antes de parar. Arrancar parado direto em 2 ms faz
# o motor perder o passo com a mesa montada.
PERIODO_RAMPA_S = 0.010

# O TMC2208 em StealthChop faz o ajuste automático de corrente (AT#1)
# parado, logo que o driver liga, e leva até 130 ms. Pulsar antes disso
# dá tranco.
ESPERA_HABILITAR_S = 0.5

ALTO = Value.ACTIVE
BAIXO = Value.INACTIVE

parar = False


def ao_interromper(_signum, _frame):
    global parar
    parar = True


def pulsar(req, motores, periodo_s):
    """Um micropasso na borda de subida de STEP, nos motores ao mesmo tempo."""
    alto_s = min(50e-6, periodo_s / 2)
    req.set_values({motor["step"]: ALTO for motor in motores})
    time.sleep(alto_s)
    req.set_values({motor["step"]: BAIXO for motor in motores})
    restante = periodo_s - alto_s
    if restante > 0:
        time.sleep(restante)


def periodo_na_rampa(i, pulsos, periodo_s):
    """Período do pulso i: acelera no primeiro quinto, desacelera no último.

    Em movimentos curtos as duas rampas se encontram no meio, sem salto.
    Se o período pedido já for mais lento que a rampa, não há rampa.
    """
    inicio_s = max(PERIODO_RAMPA_S, periodo_s)
    rampa = max(8, pulsos // 5)
    t = min(1.0, i / rampa, (pulsos - 1 - i) / rampa)
    return inicio_s + (periodo_s - inicio_s) * t


def duracao_s(pulsos, periodo_s):
    return sum(periodo_na_rampa(i, pulsos, periodo_s) for i in range(pulsos))


def mover(req, motores, voltas, sentido_alto, periodo_s):
    pulsos = int(round(voltas * PULSOS_POR_VOLTA))
    for motor in motores:
        req.set_value(motor["dir"], ALTO if sentido_alto else BAIXO)
    time.sleep(0.001)
    for i in range(pulsos):
        if parar:
            return i
        pulsar(req, motores, periodo_na_rampa(i, pulsos, periodo_s))
    return pulsos


def main():
    parser = argparse.ArgumentParser(
        description="Gira o motor no TMC2208 e desliga a ponte no final."
    )
    parser.add_argument(
        "--motor",
        type=int,
        choices=sorted(MOTORES),
        default=1,
        help="qual motor girar (padrão: 1)",
    )
    parser.add_argument(
        "--todos",
        action="store_true",
        help="gira os três motores ao mesmo tempo",
    )
    parser.add_argument(
        "--voltas",
        type=float,
        default=1.0,
        help="voltas em cada sentido (padrão: 1)",
    )
    parser.add_argument(
        "--periodo-ms",
        type=float,
        default=2.0,
        help=(
            "intervalo entre micropassos no cruzeiro, depois da rampa "
            "de 10 ms, em ms (padrão: 2 → 500 passos/s)"
        ),
    )
    parser.add_argument(
        "--agora",
        action="store_true",
        help="começa sem esperar Enter",
    )
    parser.add_argument(
        "--graus",
        type=float,
        help="gira este ângulo e volta ao ponto inicial (ex.: 90)",
    )
    parser.add_argument(
        "--anti-horario",
        action="store_true",
        help="com --graus: primeiro movimento anti-horário (DIR baixo)",
    )
    parser.add_argument(
        "--segurar",
        type=float,
        default=0,
        metavar="S",
        help="segundos com driver ligado após o movimento (teste de fixação)",
    )
    args = parser.parse_args()

    if args.graus is not None:
        if args.graus <= 0 or args.graus > 360:
            parser.error("--graus deve estar entre 0 e 360 (exclusivo 0)")
    elif args.voltas <= 0:
        parser.error("--voltas precisa ser maior que zero")
    if args.periodo_ms < 0.2:
        parser.error("--periodo-ms mínimo é 0,2")
    if args.segurar < 0:
        parser.error("--segurar não pode ser negativo")

    if args.todos:
        motores = [MOTORES[n] for n in sorted(MOTORES)]
        nomes = "Motores 1, 2 e 3"
    else:
        motores = [MOTORES[args.motor]]
        nomes = f"Motor {args.motor}"
    periodo_s = args.periodo_ms / 1000.0
    if args.graus is not None:
        voltas_angulo = args.graus / 360.0
        pulsos_angulo = int(round(voltas_angulo * PULSOS_POR_VOLTA))
        duracao = duracao_s(pulsos_angulo, periodo_s)
        sentido_ida = not args.anti_horario
        rotulo_ida = "DIR alto" if sentido_ida else "DIR baixo (anti-horário)"
        rotulo_volta = "DIR baixo" if sentido_ida else "DIR alto"
    else:
        duracao = duracao_s(int(round(args.voltas * PULSOS_POR_VOLTA)), periodo_s)

    print(f"{nomes}  ENABLE ativo em baixo")
    for motor in motores:
        print(
            f"            ENABLE=GPIO{motor['enable']} pino {motor['enable_fis']}  "
            f"STEP=GPIO{motor['step']} pino {motor['step_fis']}  "
            f"DIR=GPIO{motor['dir']} pino {motor['dir_fis']}"
        )
    if args.graus is not None:
        print(
            f"Movimento: {args.graus:g}° ({pulsos_angulo} micropassos), "
            f"{rotulo_ida} → volta ({rotulo_volta}), "
            f"~{duracao:.1f} s por trecho, período {args.periodo_ms:g} ms."
        )
    else:
        print(
            f"Movimento: {args.voltas:g} volta(s) para cada lado, "
            f"cerca de {duracao:.1f} s por sentido."
        )
    print("Ctrl+C desliga o driver (EN em alto) e encerra.")

    if not args.agora:
        try:
            input("Enter para girar, ou Ctrl+C para cancelar. ")
        except (EOFError, KeyboardInterrupt):
            print("\nCancelado, motor permanece desligado.")
            return 0

    signal.signal(signal.SIGINT, ao_interromper)
    signal.signal(signal.SIGTERM, ao_interromper)

    # EN começa em alto: ponte desligada. STEP e DIR em baixo.
    settings = gpiod.LineSettings(
        direction=Direction.OUTPUT, output_value=ALTO
    )
    baixo = gpiod.LineSettings(
        direction=Direction.OUTPUT, output_value=BAIXO
    )
    config = {}
    for motor in motores:
        config[motor["enable"]] = settings
        config[motor["step"]] = baixo
        config[motor["dir"]] = baixo
    req = gpiod.request_lines(
        CHIP,
        consumer="motor-teste",
        config=config,
    )

    try:
        print("Habilitando o driver (EN baixo).")
        for motor in motores:
            req.set_value(motor["enable"], BAIXO)
        time.sleep(ESPERA_HABILITAR_S)

        if args.graus is not None:
            print(f"Ida: {rotulo_ida}.")
            feitos = mover(req, motores, voltas_angulo, sentido_ida, periodo_s)
            print(f"  {feitos} micropassos.")
            if parar:
                print("Interrompido.")
                return 130

            time.sleep(0.3)
            print(f"Volta: {rotulo_volta}.")
            feitos = mover(req, motores, voltas_angulo, not sentido_ida, periodo_s)
            print(f"  {feitos} micropassos.")
            if parar:
                print("Interrompido.")
                return 130
        else:
            print("Sentido DIR baixo.")
            feitos = mover(req, motores, args.voltas, False, periodo_s)
            print(f"  {feitos} micropassos.")
            if parar:
                print("Interrompido.")
                return 130

            time.sleep(0.3)
            print("Sentido DIR alto.")
            feitos = mover(req, motores, args.voltas, True, periodo_s)
            print(f"  {feitos} micropassos.")
            if parar:
                print("Interrompido.")
                return 130

        if args.segurar > 0:
            print(
                f"Driver ligado por {args.segurar:g} s — "
                "tente girar a plataforma à mão (deve resistir)."
            )
            fim = time.monotonic() + args.segurar
            while time.monotonic() < fim:
                if parar:
                    break
                time.sleep(0.05)

        print("Concluído.")
        return 0
    finally:
        for motor in motores:
            req.set_value(motor["step"], BAIXO)
            req.set_value(motor["enable"], ALTO)
        time.sleep(0.02)
        req.release()
        print("Driver desligado (EN alto).")


if __name__ == "__main__":
    sys.exit(main())
