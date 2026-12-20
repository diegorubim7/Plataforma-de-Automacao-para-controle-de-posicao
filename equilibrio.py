# equilibrio.py
# Quadro de 320 por 240. Toda posicao desta funcao esta em pixels.

import math
import time

import numpy as np
import RPi.GPIO as GPIO
from picamera2 import Picamera2

import controle
import motores

# Medidas do mecanismo, em milimetros.
# d base, e plataforma, f braco do motor, g haste.
D, E, F, G = 50.8, 79.4, 44.5, 93.2
ALTURA_NIVEL = 107.95                 # mm, plataforma nivelada
# Bracos 1, 2 e 3, a 120 graus.
ANGULOS_BRACO = (-math.pi / 2, math.radians(30), math.radians(150))
PASSOS_POR_VOLTA = 1600               # 1/8 de passo no TMC2208
PASSOS_POR_GRAU = PASSOS_POR_VOLTA / 360
LIMITE_PASSOS = 80                    # 18 graus; segura cada motor
PERIODO_SUBIR_S = 0.004
PERIODO_DESCER_S = 0.008
ESCALAS = ((40, 12), (64, 18))

ganhos = (
    (controle.KP_X, controle.KI_X, controle.KD_X),
    (controle.KP_Y, controle.KI_Y, controle.KD_Y),
)


def somas(imagem, lado):
    # Soma de cada janela lado por lado, pela imagem integral.
    altura, largura = imagem.shape
    integral = np.zeros((altura + 1, largura + 1), np.float32)
    integral[1:, 1:] = np.cumsum(np.cumsum(imagem.astype(np.float32), axis=0), axis=1)
    return (
        integral[lado:, lado:]
        - integral[:-lado, lado:]
        - integral[lado:, :-lado]
        + integral[:-lado, :-lado]
    )


def centro_do_miolo(janela):
    # Centro dos pixels do miolo com brilho menor que 110.
    escuros_y, escuros_x = np.nonzero(janela < 110)
    if escuros_y.size == 0:
        return 0.0, 0.0, 0
    return float(escuros_x.mean()), float(escuros_y.mean()), int(escuros_y.size)


def ler_esfera(quadro):
    # Devolve x e y da esfera e x e y do centro da plataforma, em pixels.
    # Sem esfera, devolve None e a plataforma volta ao nivel.
    luma = quadro.astype(np.int16).sum(axis=2) // 3
    clara = luma > 170                       # pixel que pertence a plataforma
    if int(clara.sum()) < 4000:
        return None                          # poucos pixels de plataforma
    linhas, colunas = np.nonzero(clara)
    centro_x = float(colunas.mean())
    centro_y = float(linhas.mean())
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
        na_plataforma = somas(clara.astype(np.float32), lado) / (lado * lado)
        candidatos = (media_nucleo < 85) & (media_anel > 145) & (na_plataforma > 0.35)
        if not np.any(candidatos):
            continue
        nota = np.where(candidatos, media_nucleo, 1e9)
        linha, coluna = np.unravel_index(int(np.argmin(nota)), nota.shape)
        y0 = int(linha + deslocamento)
        x0 = int(coluna + deslocamento)
        janela = luma[y0:y0 + nucleo, x0:x0 + nucleo]
        miolo_x, miolo_y, pontos = centro_do_miolo(janela)
        if pontos < 20:
            continue                         # miolo com poucos pixels
        achado = (float(nota[linha, coluna]), x0 + miolo_x, y0 + miolo_y)
        if melhor is None or achado[0] < melhor[0]:
            melhor = achado
    if melhor is None:
        return None
    return melhor[1], melhor[2], centro_x, centro_y


def normal(nx, ny):
    # nx e ny sao o deslocamento pedido, em mm.
    # O vetor normal da plataforma e unitario.
    soma = nx * nx + ny * ny
    if soma >= 1.0:
        modulo = math.sqrt(soma + 1.0)
        return nx / modulo, ny / modulo, 1.0 / modulo
    return nx, ny, math.sqrt(1.0 - soma)


def rotacao_do_normal(nx, ny, nz):
    # Menor rotacao que leva o eixo z ao normal da plataforma.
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
    # Angulo de cada braco, em graus, para essa altura e essa inclinacao.
    nx, ny, nz = normal(nx, ny)
    rotacao = rotacao_do_normal(nx, ny, nz)
    saida = []
    for phi in ANGULOS_BRACO:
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
    # nx e ny sao o deslocamento pedido da plataforma, em mm.
    thetas = angulos(nx, ny)  # angulo de cada braco, em graus
    passos = []
    for i, theta in enumerate(thetas):
        n = round((ANGULO_NIVEL[i] - theta) * PASSOS_POR_GRAU)
        # Positivo sobe a plataforma. 1600 micropassos fecham uma volta.
        if n > LIMITE_PASSOS:
            n = LIMITE_PASSOS
        elif n < -LIMITE_PASSOS:
            n = -LIMITE_PASSOS
        passos.append(n)
    return passos                     # alvo do motor 1, do 2 e do 3


def pulsar_motor(indice):
    pino = motores.MOTORES[indice]["step"]
    GPIO.output(pino, GPIO.HIGH)
    time.sleep(motores.PULSO_S)
    GPIO.output(pino, GPIO.LOW)


def preparar_sentidos(atual, alvo):
    for indice, motor in enumerate(motores.MOTORES):
        if atual[indice] == alvo[indice]:
            continue
        direcao = 1 if alvo[indice] > atual[indice] else -1
        GPIO.output(motor["dir"], GPIO.HIGH if direcao > 0 else GPIO.LOW)
    time.sleep(0.0002)


def aproximar(atual, alvo, maximo):
    # Da no maximo `maximo` micropassos em cada motor, rumo ao alvo.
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
    integral = [0.0, 0.0]             # integral de X e de Y, Equacao 3.4
    anterior = [0.0, 0.0]             # ainda nao ha amostra anterior
    falhas = 0
    fim = time.monotonic() + segundos
    while time.monotonic() < fim:
        leitura = ler_esfera(camera.capture_array())
        if leitura is None:
            falhas += 1
            if falhas >= 8:
                integral = [0.0, 0.0]  # zera o PID
                anterior = [0.0, 0.0]
            alvo = [0, 0, 0]           # sem esfera, nivela
        else:
            falhas = 0
            esfera_x, esfera_y, cx, cy = leitura
            erros = [cx - esfera_x, cy - esfera_y]  # erro, em pixels
            saidas = []
            for eixo in (0, 1):        # um PID para X, outro para Y
                saida, integral[eixo] = controle.saida_pid(
                    erros[eixo], anterior[eixo],
                    integral[eixo], *ganhos[eixo])
                saidas.append(saida)
                anterior[eixo] = erros[eixo]
            alvo = passos_da_inclinacao(-saidas[0], -saidas[1])
            # O sinal menos inclina a plataforma para trazer a esfera ao centro.
        aproximar(atual, alvo, 3)  # no maximo 3 micropassos


def voltar_ao_nivel(atual):
    alvo = [0, 0, 0]
    while any(atual[i] != alvo[i] for i in range(3)):
        aproximar(atual, alvo, 1)


def main():
    camera = abrir_camera()
    motores.configurar()
    atual = [0, 0, 0]
    try:
        motores.habilitar(True)       # enable em nivel baixo liga o TMC2208
        motores.mover_continuo(300, 1)  # sobe 300 passos; este trecho foi ensaiado
        controlar(camera, 18, atual)  # malha com a esfera; nao foi ensaiada
        voltar_ao_nivel(atual)        # desfaz a inclinacao
        motores.descer(300)           # desce os mesmos 300 micropassos
        motores.habilitar(False)      # solta os tres motores
    finally:
        motores.habilitar(False)
        GPIO.cleanup()
        camera.stop()
        camera.close()


if __name__ == "__main__":
    main()
