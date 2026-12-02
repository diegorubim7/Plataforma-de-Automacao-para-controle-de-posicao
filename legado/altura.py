#!/usr/bin/env python3
"""Keyboard control to mark height 0 and the maximum table height.

Run on the Pi: python3 altura.py
The span is written to referencia_altura.json.
"""

import argparse
import select
import sys
import termios
import tty

from referencia import ARQUIVO, MOTORES, Eixo, graus, ler_referencia

PASSOS = (1, 5, 10, 20, 40, 80, 160)
PASSO_INICIAL = 10


def dizer(texto=""):
    print(texto, flush=True)


def texto_dir(curso):
    if curso > 0:
        return "DIR alto sobe"
    return "DIR baixo sobe"


def ler_tecla():
    tecla = sys.stdin.read(1)
    if tecla != "\x1b":
        return tecla
    if not select.select([sys.stdin], [], [], 0.03)[0]:
        return tecla
    segundo = sys.stdin.read(1)
    if segundo not in ("[", "O"):
        return tecla
    if not select.select([sys.stdin], [], [], 0.03)[0]:
        return tecla
    terceiro = sys.stdin.read(1)
    return {"A": "up", "B": "down"}.get(terceiro, "")


def esperar_tecla(timeout):
    if not select.select([sys.stdin], [], [], timeout)[0]:
        return None
    return ler_tecla()


def ajuda(eixo, salvo):
    pinos = eixo.pinos
    dizer(f"Motor {eixo.motor}")
    dizer(
        f"ENABLE GPIO{pinos['enable']} pino {pinos['enable_fis']}  "
        f"STEP GPIO{pinos['step']} pino {pinos['step_fis']}  "
        f"DIR GPIO{pinos['dir']} pino {pinos['dir_fis']}"
    )
    dizer("Driver ligado. O ajuste inicial foram dois micropassos, ida e volta.")
    dizer("")
    dizer("a  anti-horário                  b  horário")
    dizer("A  anti-horário até uma tecla   B  horário até uma tecla")
    dizer("seta cima   em direção à altura máxima, quando as duas marcas existem")
    dizer("seta baixo  em direção à altura 0")
    dizer("n  troca o tamanho do passo    p  digita o tamanho")
    dizer("0  marca a altura 0            m  marca a altura máxima")
    dizer("c  adota o curso salvo         g  vai para uma altura")
    dizer("f  libera ou trava os limites  h  liga ou desliga o segurar")
    dizer("q  desliga o driver e sai")
    dizer("")
    dizer(
        f"O passo começa em {PASSO_INICIAL} micropassos "
        f"({graus(PASSO_INICIAL):.1f}°), curto de propósito."
    )
    if salvo is None:
        dizer(f"Ainda não há referência em {ARQUIVO.name}.")
    else:
        dizer(
            f"Referência salva: {abs(salvo)} micropassos "
            f"({graus(abs(salvo)):.1f}°), {texto_dir(salvo)}."
        )
    dizer("Com os limites ativos, o motor para nas marcas. f libera.")
    dizer("h liga um micropasso de ida e volta para a corrente não cair.")
    dizer("Ctrl+C desliga o driver.")
    dizer("")


def linha_estado(eixo, passo, livre, segurar, salvo):
    marcas = eixo.marcas
    curso = marcas.curso_assinado()
    partes = [f"m{eixo.motor}", f"posição {marcas.posicao}"]
    if curso is None:
        if marcas.zero is None:
            partes.append("altura 0 não marcada")
        else:
            partes.append(f"desde o zero {marcas.posicao - marcas.zero}")
        if marcas.topo is None:
            partes.append("altura máxima não marcada")
    else:
        partes.append(
            f"altura {marcas.altura()}/{abs(curso)} "
            f"({graus(marcas.altura()):.1f}°/{graus(abs(curso)):.1f}°)"
        )
        partes.append(texto_dir(curso))
    partes.append(f"passo {passo} ({graus(passo):.1f}°)")
    partes.append("livre" if livre else "limites ativos")
    partes.append("segurando" if segurar else "sem segurar")
    if salvo is not None and curso != salvo:
        partes.append(f"salva {salvo}")
    dizer("  ".join(partes))


def confirmar_grande(delta, perguntar):
    if abs(delta) <= 80:
        return True
    resposta = perguntar(
        f"Vai andar {abs(delta)} micropassos ({graus(abs(delta)):.1f}°). Enter confirma: "
    )
    return resposta.strip() == ""


def interpretar_altura(texto, curso_abs):
    texto = texto.strip().lower().replace(",", ".")
    if texto in ("max", "m", "topo"):
        return curso_abs
    if texto.endswith("%"):
        valor = float(texto[:-1])
        return int(round(curso_abs * valor / 100.0))
    return int(round(float(texto)))


def mover_continuo(eixo, delta, limitar):
    sinal = 1 if delta > 0 else -1
    tamanho = abs(delta)
    while True:
        if select.select([sys.stdin], [], [], 0)[0]:
            ler_tecla()
            dizer("")
            return
        andou = eixo.mover(sinal * tamanho, limitar=limitar)
        marcas = eixo.marcas
        altura = marcas.altura()
        if altura is None:
            texto = f"posição {marcas.posicao}"
        else:
            texto = f"altura {altura}"
        print(f"\r{texto}   ", end="", flush=True)
        if andou == 0:
            dizer("")
            dizer("No limite.")
            return


def principal():
    parser = argparse.ArgumentParser(
        description="Controla um motor e marca a altura 0 e a altura máxima."
    )
    parser.add_argument("--motor", type=int, choices=sorted(MOTORES), default=1)
    parser.add_argument(
        "--periodo-ms",
        type=float,
        default=4.0,
        help="intervalo entre micropassos no cruzeiro, em ms (padrão: 4)",
    )
    args = parser.parse_args()
    if args.periodo_ms < 0.2:
        parser.error("--periodo-ms mínimo é 0,2")
    if not sys.stdin.isatty():
        dizer("Rode num terminal, para as teclas chegarem uma a uma.")
        return 1

    eixo = Eixo(args.motor, args.periodo_ms / 1000.0)
    salvo = ler_referencia(args.motor)
    passo = PASSO_INICIAL
    livre = True
    segurar = False
    fd = sys.stdin.fileno()
    antigo = termios.tcgetattr(fd)

    def perguntar(prompt):
        termios.tcsetattr(fd, termios.TCSADRAIN, antigo)
        try:
            return input(prompt)
        except EOFError:
            return ""
        finally:
            tty.setcbreak(fd)

    def gravar_se_completo():
        nonlocal salvo
        caminho = eixo.gravar()
        curso = eixo.marcas.curso_assinado()
        if caminho is None or curso is None:
            return
        salvo = curso
        dizer(
            f"Referência gravada em {caminho.name}: "
            f"{abs(curso)} micropassos ({graus(abs(curso)):.1f}°), {texto_dir(curso)}."
        )

    try:
        dizer("Ligando o driver.")
        eixo.ligar()
        tty.setcbreak(fd)
        ajuda(eixo, salvo)
        linha_estado(eixo, passo, livre, segurar, salvo)
        ocioso = 0
        while True:
            tecla = esperar_tecla(0.04)
            if tecla is None:
                ocioso += 1
                if segurar and ocioso >= 1:
                    eixo.segurar()
                    ocioso = 0
                continue
            ocioso = 0
            if tecla in ("", "q", "Q"):
                break
            if tecla in ("a", "b", "A", "B", "up", "down"):
                if tecla in ("up", "down"):
                    curso = eixo.marcas.curso_assinado()
                    para_cima = tecla == "up"
                    if curso is None or curso > 0:
                        sinal = 1 if para_cima else -1
                    else:
                        sinal = -1 if para_cima else 1
                else:
                    sinal = 1 if tecla in ("a", "A") else -1
                if tecla in ("A", "B"):
                    dizer("Qualquer tecla interrompe.")
                    mover_continuo(eixo, sinal * passo, limitar=not livre)
                else:
                    pedido = sinal * passo
                    dizer("Anti-horário." if sinal > 0 else "Horário.")
                    andou = eixo.mover(pedido, limitar=not livre)
                    if andou == 0:
                        dizer("No limite.")
                    elif abs(andou) < abs(pedido):
                        dizer(f"Parou no limite. Andou {abs(andou)} micropassos.")
                linha_estado(eixo, passo, livre, segurar, salvo)
                continue
            if tecla == "n":
                indice = PASSOS.index(passo) if passo in PASSOS else -1
                passo = PASSOS[(indice + 1) % len(PASSOS)]
                linha_estado(eixo, passo, livre, segurar, salvo)
                continue
            if tecla == "p":
                texto = perguntar("Micropassos por tecla: ")
                try:
                    novo = int(texto.strip())
                except ValueError:
                    dizer("Número inválido.")
                    continue
                if novo < 1 or novo > 200:
                    dizer("Use de 1 a 200 micropassos por tecla.")
                    continue
                passo = novo
                linha_estado(eixo, passo, livre, segurar, salvo)
                continue
            if tecla == "0":
                if not eixo.marcas.marcar_zero():
                    dizer("A altura 0 ficou em cima da altura máxima. Afaste o braço.")
                    continue
                dizer("Altura 0 marcada nesta posição.")
                if eixo.marcas.curso_assinado() is not None:
                    livre = False
                    gravar_se_completo()
                    dizer("Limites ativos. f libera de novo.")
                linha_estado(eixo, passo, livre, segurar, salvo)
                continue
            if tecla == "m":
                if not eixo.marcas.marcar_topo():
                    dizer("A altura máxima ficou em cima da altura 0. Afaste o braço.")
                    continue
                dizer("Altura máxima marcada nesta posição.")
                if eixo.marcas.curso_assinado() is not None:
                    livre = False
                    gravar_se_completo()
                    dizer("Limites ativos. f libera de novo.")
                linha_estado(eixo, passo, livre, segurar, salvo)
                continue
            if tecla == "c":
                if salvo is None:
                    dizer("Ainda não há curso salvo.")
                    continue
                if eixo.marcas.zero is None:
                    dizer("Marque a altura 0 antes, com o braço nesse ponto.")
                    continue
                eixo.marcas.adotar(salvo)
                livre = False
                gravar_se_completo()
                dizer("Altura máxima adotada sem mover o motor. Limites ativos.")
                linha_estado(eixo, passo, livre, segurar, salvo)
                continue
            if tecla == "g":
                curso = eixo.marcas.curso_assinado()
                if curso is None:
                    dizer("Marque a altura 0 e a altura máxima antes.")
                    continue
                texto = perguntar(
                    f"Altura de 0 a {abs(curso)} micropassos, ou com %: "
                )
                if texto.strip() == "":
                    continue
                try:
                    altura = interpretar_altura(texto, abs(curso))
                except ValueError:
                    dizer("Número inválido.")
                    continue
                if altura < 0 or altura > abs(curso):
                    dizer(f"Fora da faixa. Use 0 a {abs(curso)}.")
                    continue
                sinal = 1 if curso > 0 else -1
                destino = eixo.marcas.zero + sinal * altura
                delta = destino - eixo.marcas.posicao
                if delta == 0:
                    dizer("Já está nessa altura.")
                    continue
                if not confirmar_grande(delta, perguntar):
                    dizer("Cancelado.")
                    continue
                eixo.mover(delta, limitar=True)
                linha_estado(eixo, passo, livre, segurar, salvo)
                continue
            if tecla == "f":
                livre = not livre
                if livre:
                    dizer("Limites liberados. O motor pode passar das marcas.")
                else:
                    dizer("Limites ativos.")
                linha_estado(eixo, passo, livre, segurar, salvo)
                continue
            if tecla == "h":
                segurar = not segurar
                dizer("Segurando a corrente." if segurar else "Sem o micropasso de segurar.")
                continue
            if tecla == "\x1b":
                continue
    except KeyboardInterrupt:
        dizer("")
        dizer("Interrompido.")
    finally:
        try:
            eixo.desligar()
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, antigo)
    dizer("Driver desligado (EN alto).")
    if eixo.marcas.curso_assinado() is not None:
        dizer(f"Referência em {ARQUIVO}.")
    return 0


if __name__ == "__main__":
    sys.exit(principal())
