"""Find the dark ball on the light table. No motor access."""

import time

import cv2
import numpy as np

LIMIAR_MESA = 160
AREA_MINIMA_MESA = 4000
FOLGA_ESCURA = 55
_ABERTURA = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
_FECHO = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11, 11))


def ler_esfera(quadro):
    """Ball center and table center, in pixels.

    None when the white plate or the ball is not visible.
    """
    cena = analisar(quadro)
    if cena is None or cena[0] is None:
        return None
    return cena


def analisar(quadro):
    """Plate corners and, when visible, the ball.

    None when the white plate is not visible. Ball coordinates are None
    when the plate is visible and the ball is not.
    """
    luma = (quadro.astype(np.int16).sum(axis=2) // 3).astype(np.uint8)
    clara = (luma > LIMIAR_MESA).astype(np.uint8)
    clara = cv2.morphologyEx(clara, cv2.MORPH_CLOSE, _ABERTURA)
    quantidade, rotulos, medidas, _ = cv2.connectedComponentsWithStats(clara, 8)
    if quantidade < 2:
        return None
    indice = 1 + int(np.argmax(medidas[1:, cv2.CC_STAT_AREA]))
    if int(medidas[indice, cv2.CC_STAT_AREA]) < AREA_MINIMA_MESA:
        return None
    placa = (rotulos == indice).astype(np.uint8)
    limites = _limites_da_placa(placa)
    if limites is None:
        return None
    centro, cantos = limites
    bola = _centro_da_bola(luma, cantos)
    if bola is None:
        return None, None, centro[0], centro[1], cantos
    return bola[0], bola[1], centro[0], centro[1], cantos


def _segmentos(placa):
    linhas = []
    for y in range(placa.shape[0]):
        xs = np.flatnonzero(placa[y])
        if xs.size < 8:
            continue
        largura = int(xs[-1] - xs[0])
        if largura < 8:
            continue
        linhas.append((y, int(xs[0]), int(xs[-1]), largura))
    return linhas


def _moda(valores):
    grupos = (np.asarray(valores) // 4) * 4
    opcoes, contagens = np.unique(grupos, return_counts=True)
    return int(opcoes[int(np.argmax(contagens))])


def _corpo(linhas):
    """Rows of the rectangle. The side tab and a clipped tip fall outside."""
    esquerda = _moda([linha[1] for linha in linhas])
    direita = _moda([linha[2] for linha in linhas])
    corpo = [
        linha
        for linha in linhas
        if abs(linha[1] - esquerda) <= 14 and abs(linha[2] - direita) <= 14
    ]
    if len(corpo) < 10:
        return None
    return corpo


def _limites_da_placa(placa):
    linhas = _segmentos(placa)
    if len(linhas) < 10:
        return None
    corpo = _corpo(linhas)
    if corpo is None or corpo[-1][0] - corpo[0][0] < 40:
        return None
    alturas = np.array([linha[0] for linha in corpo], dtype=np.float64)
    esquerda = np.polyfit(alturas, [linha[1] for linha in corpo], 1)
    direita = np.polyfit(alturas, [linha[2] for linha in corpo], 1)
    topo = float(alturas[0])
    base = float(alturas[-1])
    cantos = (
        (float(np.polyval(esquerda, topo)), topo),
        (float(np.polyval(direita, topo)), topo),
        (float(np.polyval(direita, base)), base),
        (float(np.polyval(esquerda, base)), base),
    )
    centro = _cruzamento(cantos[0], cantos[2], cantos[1], cantos[3])
    return centro, cantos


def _cruzamento(a, b, c, d):
    ax, ay = a
    bx, by = b
    cx, cy = c
    dx, dy = d
    denominador = (bx - ax) * (dy - cy) - (by - ay) * (dx - cx)
    if abs(denominador) < 1e-6:
        return ((ax + bx) / 2.0, (ay + by) / 2.0)
    t = ((cx - ax) * (dy - cy) - (cy - ay) * (dx - cx)) / denominador
    return (ax + t * (bx - ax), ay + t * (by - ay))


def _centro_da_bola(luma, cantos):
    mascara = np.zeros(luma.shape, np.uint8)
    pontos = np.array([[[int(round(x)), int(round(y))] for x, y in cantos]], np.int32)
    cv2.fillConvexPoly(mascara, pontos, 1)
    dentro = mascara.astype(bool)
    if int(dentro.sum()) < AREA_MINIMA_MESA:
        return None
    base = float(np.median(luma[dentro]))
    escura = (dentro & (luma < base - FOLGA_ESCURA)).astype(np.uint8)
    escura = cv2.morphologyEx(escura, cv2.MORPH_OPEN, _ABERTURA)
    escura = cv2.morphologyEx(escura, cv2.MORPH_CLOSE, _FECHO)
    distancia = cv2.distanceTransform(escura, cv2.DIST_L2, 5)
    pico = float(distancia.max())
    if pico < 4.0:
        return None
    linha, coluna = np.unravel_index(int(np.argmax(distancia)), distancia.shape)
    return float(coluna), float(linha)


def abrir_camera():
    from picamera2 import Picamera2

    camera = Picamera2()
    configuracao = camera.create_video_configuration(
        main={"size": (320, 240), "format": "RGB888"},
        buffer_count=2,
    )
    camera.configure(configuracao)
    camera.start()
    time.sleep(0.4)
    return camera
