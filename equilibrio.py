# equilibrio.py
# Quadro de 320 por 240. Toda posicao desta funcao esta em pixels.

def ler_esfera(quadro):
    # Devolve x e y da esfera e x e y do centro da mesa, em pixels.
    # Sem esfera, devolve None e a mesa volta ao nivel.
    luma = quadro.sum(axis=2) // 3          # brilho do pixel, de 0 a 255
    clara = luma > 170                       # pixel que pertence a mesa
    if int(clara.sum()) < 4000:
        return None                          # poucos pixels de mesa
    linhas, colunas = np.nonzero(clara)
    centro_x = float(colunas.mean())        # coluna do centro, em pixels
    centro_y = float(linhas.mean())         # linha do centro, em pixels
    melhor = None
    for lado, nucleo in ((40, 12), (64, 18)):
        # lado e nucleo: tamanho da janela, em pixels
        media_nucleo = somas(luma, nucleo) / (nucleo * nucleo)
        anel = lado * lado - nucleo * nucleo
        media_anel = (somas(luma, lado) - somas(luma, nucleo)) / anel
        na_mesa = somas(clara, lado) / (lado * lado)
        serve = media_nucleo < 85 and media_anel > 145 and na_mesa > 0.35
        # Miolo escuro, anel claro, janela sobre a mesa.
        if not serve:
            continue
        bola_x, bola_y, pontos = centro_do_miolo(nucleo)
        # bola_x e bola_y: pixels do miolo com brilho menor que 110
        if pontos < 20:
            continue                         # miolo com poucos pixels
        if melhor is None or media_nucleo < melhor[0]:
            melhor = (media_nucleo, bola_x, bola_y)
    if melhor is None:
        return None
    return melhor[1], melhor[2], centro_x, centro_y


# equilibrio.py. Da inclinacao pedida ate o pulso dos tres motores.

D, E, F, G = 50.8, 79.4, 44.5, 93.2  # mm, medidas da plataforma
ALTURA_NIVEL = 107.95                 # mm, mesa reta
PASSOS_POR_VOLTA = 1600               # 1/8 de passo no TMC2208
PASSOS_POR_GRAU = PASSOS_POR_VOLTA / 360
LIMITE_PASSOS = 80                    # 18 graus; segura cada motor


def passos_da_inclinacao(nx, ny):
    # nx e ny sao o deslocamento pedido da mesa, em mm.
    thetas = angulos(nx, ny)  # angulo de cada braco, em graus
    passos = []
    for i, theta in enumerate(thetas):
        n = round((ANGULO_NIVEL[i] - theta) * PASSOS_POR_GRAU)
        # Positivo sobe a mesa. 1600 micropassos fecham uma volta.
        if n > LIMITE_PASSOS:
            n = LIMITE_PASSOS
        elif n < -LIMITE_PASSOS:
            n = -LIMITE_PASSOS
        passos.append(n)
    return passos                     # alvo do motor 1, do 2 e do 3


def controlar(camera, segundos, atual):
    integral = [0.0, 0.0]             # integral de X e de Y, Equacao 3.2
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
            bola_x, bola_y, cx, cy = leitura
            erros = [cx - bola_x, cy - bola_y]  # erro, em pixels
            saidas = []
            for eixo in (0, 1):        # um PID para X, outro para Y
                saida, integral[eixo] = controle.saida_pid(
                    erros[eixo], anterior[eixo],
                    integral[eixo], *ganhos[eixo])
                saidas.append(saida)
                anterior[eixo] = erros[eixo]
            alvo = passos_da_inclinacao(-saidas[0], -saidas[1])
            # 0 menos inclina a mesa para trazer a esfera ao centro.
            aproximar(atual, alvo, 3)  # no maximo 3 micropassos


def main():
    habilitar(True)            # enable em nivel baixo liga o TMC2208
    mover_continuo(300, 1)     # sobe 300 passos; este trecho foi ensaiado
    controlar(camera, 18, atual)  # malha com a esfera; nao foi ensaiada
    voltar_ao_nivel(atual)     # desfaz a inclinacao
    descer(300)                # desce os mesmos 300 micropassos
    habilitar(False)           # solta os tres motores
