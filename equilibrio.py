#!/usr/bin/env python3
"""Controle da esfera com a camera, no lugar da mesa touch do Aaed Musa.

A camera acha a esfera escura sobre a mesa clara. O PID e o mesmo
formato do programa dele, com os ganhos ja passados para pixel. A
cinematica usa as medidas dele (d, e, f, g) e devolve o angulo de cada
perna. Os motores recebem a diferenca desse angulo para a mesa nivelada.

O micropasso daqui e 1/8 (1600 passos por volta), nao 1/16. A subida
ate a altura de trabalho e a descida final usam a rampa ja testada em
motores.py. Cada motor so pode se afastar 80 micropassos do nivel:
inclinacao visivel, sem repetir a queda longa do motor 1.
"""
import math
import sys
import time

import numpy as np
import RPi.GPIO as GPIO
from picamera2 import Picamera2

import controle
import motores
from motores import (
    ESPERA_HABILITAR_S,
    MOTORES,
    PERIODO_CRUZEIRO_S,
    PERIODO_RAMPA_S,
    PULSO_S,
    SUBIDA,
    configurar,
    definir_sentido,
    descer,
    direcao_rapida,
    habilitar,
    mover_continuo,
    pulsar,
)

# Medidas do mecanismo, em polegadas, como no programa dele.
# d base, e mesa, f braco do motor, g haste.
D, E, F, G = 2.0, 3.125, 1.75, 3.669291339
ALTURA_NIVEL = 4.25
# Pernas A, B e C, na ordem dos motores 1, 2 e 3.
ANGULOS_PERNA = (-math.pi / 2, math.radians(30), math.radians(150))
# 80 micropassos sao 18 graus. O PID pode pedir mais; o teto segura.
LIMITE_PASSOS = 80
PERIODO_SUBIR_S = 0.004
PERIODO_DESCER_S = 0.008
DURACAO_S = 18.0
ESCALAS = ((40, 12), (64, 18))


def normal(nx, ny):
    """nx e ny entram como no programa dele, com modulo ate 0,25.

    O vetor da mesa e unitario. Se os dois componentes nao couberem
    num vetor unitario, trata o par como inclinacao (nx, ny, 1).
    """
    soma = nx * nx + ny * ny
    if soma >= 1.0:
        modulo = math.sqrt(soma + 1.0)
        return nx / modulo, ny / modulo, 1.0 / modulo
    return nx, ny, math.sqrt(1.0 - soma)


def rotacao_do_normal(nx, ny, nz):
    """Menor rotacao que leva o eixo z ao normal da mesa."""
    eixo_x, eixo_y = -ny, nx
    seno = math.hypot(eixo_x, eixo_y)
    if seno < 1e-12:
        return ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
    eixo_x /= seno
    eixo_y /= seno
    cosseno = nz
    complemento = 1.0 - cosseno
    return (
        (cosseno + eixo_x * eixo_x * complemento,
         eixo_x * eixo_y * complemento,
         eixo_y * seno),
        (eixo_y * eixo_x * complemento,
         cosseno + eixo_y * eixo_y * complemento,
         -eixo_x * seno),
        (-eixo_y * seno, eixo_x * seno, cosseno),
    )


def aplicar(rotacao, vetor):
    return tuple(
        rotacao[i][0] * vetor[0] + rotacao[i][1] * vetor[1] + rotacao[i][2] * vetor[2]
        for i in range(3)
    )


def angulos(nx, ny, altura=ALTURA_NIVEL):
    """Angulo de cada perna, em graus, para essa altura e essa inclinacao."""
    nx, ny, nz = normal(nx, ny)
    rotacao = rotacao_do_normal(nx, ny, nz)
    saida = []
    for phi in ANGULOS_PERNA:
        cosseno, seno = math.cos(phi), math.sin(phi)
        local = (E * cosseno, E * seno, 0.0)
        base = (D * cosseno, D * seno, 0.0)
        ponto = aplicar(rotacao, local)
        vetor = (ponto[0] - base[0], ponto[1] - base[1], ponto[2] + altura)
        radial = vetor[0] * cosseno + vetor[1] * seno
        distancia = math.hypot(radial, vetor[2])
        if distancia < 1e-6:
            saida.append(0.0)
            continue
        cateto = max(-1.0, min(1.0, -radial / distancia))
        fechamento = (distancia * distancia + F * F - G * G) / (2.0 * distancia * F)
        fechamento = max(-1.0, min(1.0, fechamento))
        saida.append(math.degrees(math.acos(cateto) + math.acos(fechamento)))
    return saida


ANGULO_NIVEL = angulos(0.0, 0.0)


def passos_da_inclinacao(nx, ny):
    """Passos de cada motor a partir da mesa nivelada.

    O sentido positivo sobe, como no teste dos motores: subir a mesa
    diminui o angulo da perna, e a conta (nivel - angulo) fica positiva.
    """
    thetas = angulos(nx, ny)
    passos = []
    for indice, theta in enumerate(thetas):
        bruto = round((ANGULO_NIVEL[indice] - theta) * controle.PASSOS_POR_GRAU)
        if bruto > LIMITE_PASSOS:
            bruto = LIMITE_PASSOS
        elif bruto < -LIMITE_PASSOS:
            bruto = -LIMITE_PASSOS
        passos.append(bruto)
    return passos


def somas(imagem, lado):
    altura, largura = imagem.shape
    integral = np.zeros((altura + 1, largura + 1), np.float32)
    integral[1:, 1:] = np.cumsum(np.cumsum(imagem.astype(np.float32), axis=0), axis=1)
    return (
        integral[lado:, lado:]
        - integral[:-lado, lado:]
        - integral[lado:, :-lado]
        + integral[:-lado, :-lado]
    )


def ler_esfera(quadro):
    """Centro da esfera e centro da mesa, em pixels.

    A esfera e um nucleo escuro com anel claro em volta. Sem isso a
    funcao devolve None e a mesa fica nivelada.
    """
    luma = quadro.astype(np.int16).sum(axis=2) // 3
    clara = luma > 170
    if int(clara.sum()) < 4000:
        return None
    linhas, colunas = np.nonzero(clara)
    centro_mesa = (float(colunas.mean()), float(linhas.mean()))
    melhor = None
    for lado, nucleo in ESCALAS:
        deslocamento = (lado - nucleo) // 2
        soma_lado = somas(luma, lado)
        soma_nucleo = somas(luma, nucleo)
        soma_alinhada = soma_nucleo[
            deslocamento:deslocamento + soma_lado.shape[0],
            deslocamento:deslocamento + soma_lado.shape[1],
        ]
        media_nucleo = soma_alinhada / (nucleo * nucleo)
        media_anel = (soma_lado - soma_alinhada) / (lado * lado - nucleo * nucleo)
        fracao_mesa = somas(clara.astype(np.float32), lado) / (lado * lado)
        candidatos = (media_nucleo < 85) & (media_anel > 145) & (fracao_mesa > 0.35)
        if not np.any(candidatos):
            continue
        nota = np.where(candidatos, media_nucleo, 1e9)
        linha, coluna = np.unravel_index(int(np.argmin(nota)), nota.shape)
        y0 = int(linha + deslocamento)
        x0 = int(coluna + deslocamento)
        janela = luma[y0:y0 + nucleo, x0:x0 + nucleo]
        escuros_y, escuros_x = np.nonzero(janela < 110)
        if escuros_y.size < 20:
            continue
        achado = (
            float(nota[linha, coluna]),
            x0 + float(escuros_x.mean()),
            y0 + float(escuros_y.mean()),
        )
        if melhor is None or achado[0] < melhor[0]:
            melhor = achado
    if melhor is None:
        return None
    return melhor[1], melhor[2], centro_mesa[0], centro_mesa[1]


def pulsar_motor(indice):
    pino = MOTORES[indice]["step"]
    GPIO.output(pino, GPIO.HIGH)
    time.sleep(PULSO_S)
    GPIO.output(pino, GPIO.LOW)


def preparar_sentidos(atual, alvo):
    for indice, motor in enumerate(MOTORES):
        if atual[indice] == alvo[indice]:
            continue
        direcao = 1 if alvo[indice] > atual[indice] else -1
        if motor["inverter"]:
            direcao = -direcao
        GPIO.output(motor["dir"], GPIO.HIGH if direcao > 0 else GPIO.LOW)
    time.sleep(0.0002)


def aproximar(atual, alvo, maximo):
    """Da no maximo `maximo` micropassos em cada motor, rumo ao alvo."""
    for _ in range(maximo):
        if all(atual[i] == alvo[i] for i in range(3)):
            return
        preparar_sentidos(atual, alvo)
        for indice in range(3):
            if atual[indice] == alvo[indice]:
                continue
            direcao = 1 if alvo[indice] > atual[indice] else -1
            pulsar_motor(indice)
            atual[indice] += direcao
            time.sleep(PERIODO_DESCER_S if direcao < 0 else PERIODO_SUBIR_S)


def manter_corrente():
    """Um micropasso de ida e volta, saldo zero, para o driver nao dormir."""
    direcao_rapida(1)
    pulsar()
    direcao_rapida(-1)
    pulsar()


def abrir_camera():
    camera = Picamera2()
    configuracao = camera.create_video_configuration(
        main={"size": (320, 240), "format": "RGB888"},
        buffer_count=2,
    )
    camera.configure(configuracao)
    camera.start()
    time.sleep(0.4)
    return camera


def controlar(camera, segundos, atual):
    integral = [0.0, 0.0]
    erro_anterior = [0.0, 0.0]
    ganhos = (
        (controle.KP_X, controle.KI_X, controle.KD_X),
        (controle.KP_Y, controle.KI_Y, controle.KD_Y),
    )
    falhas = 0
    ultima_corrente = time.monotonic()
    fim = time.monotonic() + segundos
    proximo_relato = 0.0
    while time.monotonic() < fim:
        quadro = camera.capture_array()
        leitura = ler_esfera(quadro)
        if leitura is None:
            falhas += 1
            if falhas >= 8:
                integral = [0.0, 0.0]
                erro_anterior = [0.0, 0.0]
            alvo = [0, 0, 0]
            texto = "sem esfera, nivelando"
        else:
            falhas = 0
            bola_x, bola_y, centro_x, centro_y = leitura
            erros = [centro_x - bola_x, centro_y - bola_y]
            saidas = []
            for eixo in range(2):
                saida, integral[eixo] = controle.saida_pid(
                    erros[eixo],
                    erro_anterior[eixo],
                    integral[eixo],
                    *ganhos[eixo],
                )
                saidas.append(saida)
                erro_anterior[eixo] = erros[eixo]
            # O programa dele chama moveTo(altura, -saida_x, -saida_y).
            alvo = passos_da_inclinacao(-saidas[0], -saidas[1])
            texto = (
                f"esfera {bola_x:5.0f},{bola_y:5.0f}  "
                f"erro {erros[0]:6.1f},{erros[1]:6.1f}  "
                f"inclinacao {saidas[0]:7.4f},{saidas[1]:7.4f}"
            )
        andou = any(atual[i] != alvo[i] for i in range(3))
        aproximar(atual, alvo, 3)
        if not andou and time.monotonic() - ultima_corrente > 0.08:
            manter_corrente()
            ultima_corrente = time.monotonic()
        elif andou:
            ultima_corrente = time.monotonic()
        agora = time.monotonic()
        if agora >= proximo_relato:
            print(f"{texto}  passos {atual}", flush=True)
            proximo_relato = agora + 0.5


def voltar_ao_nivel(atual):
    print(f"voltando ao nivel desde {atual}", flush=True)
    alvo = [0, 0, 0]
    while any(atual[i] != alvo[i] for i in range(3)):
        aproximar(atual, alvo, 1)
    print("nivelado", flush=True)


def main():
    segundos = DURACAO_S
    if len(sys.argv) > 1:
        segundos = float(sys.argv[1])
    print("equilibrio.py: camera, PID e tres motores", flush=True)
    print(
        f"angulo nivelado das pernas: "
        f"{ANGULO_NIVEL[0]:.2f}, {ANGULO_NIVEL[1]:.2f}, {ANGULO_NIVEL[2]:.2f}",
        flush=True,
    )
    camera = abrir_camera()
    configurar()
    no_alto = False
    descendo = False
    atual = [0, 0, 0]
    try:
        print("ligando o driver", flush=True)
        habilitar(True)
        time.sleep(0.05)
        definir_sentido(1)
        pulsar()
        definir_sentido(-1)
        pulsar()
        time.sleep(ESPERA_HABILITAR_S)
        print(f"subindo {SUBIDA} passos", flush=True)
        mover_continuo(SUBIDA, 1, PERIODO_CRUZEIRO_S, PERIODO_RAMPA_S)
        no_alto = True
        print(f"controlando por {segundos:.0f} s", flush=True)
        controlar(camera, segundos, atual)
        voltar_ao_nivel(atual)
        atual[:] = [0, 0, 0]
        print(f"descendo {SUBIDA} passos", flush=True)
        descendo = True
        descer(SUBIDA)
        no_alto = False
        time.sleep(0.4)
        print("soltando", flush=True)
        habilitar(False)
    except KeyboardInterrupt:
        print("interrompido", flush=True)
    finally:
        if no_alto and not descendo:
            try:
                voltar_ao_nivel(atual)
                descer(SUBIDA)
            except Exception:
                pass
        habilitar(False)
        GPIO.cleanup()
        camera.stop()
        camera.close()


if __name__ == "__main__":
    main()
