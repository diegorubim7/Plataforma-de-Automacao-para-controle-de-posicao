"""PID and step scale adapted from Aaed Musa's ball balancer.

The mechanism is his. The microstepping is not: floating MS1 and MS2
put each TMC2208 in 1/8 mode, 1600 steps per revolution. His sketch
uses 1/16, 3200 steps per revolution. Without this change the same
angle would turn twice as far.
"""

PASSOS_POR_VOLTA = 1600
PASSOS_POR_GRAU = PASSOS_POR_VOLTA / 360
ANGULO_INICIAL = 206.662752199
VELOCIDADE_MAX_PASSOS_S = 400
LIMITE_INCLINACAO = 0.25
CONTAGENS_NA_LARGURA = 400
PIXELS_LARGURA = 181
PIXELS_ALTURA = 221
ESCALA_X = CONTAGENS_NA_LARGURA / PIXELS_LARGURA
ESCALA_Y = CONTAGENS_NA_LARGURA / PIXELS_ALTURA
KP_MESA = 4e-4
KI_MESA = 2e-6
KD_MESA = 7e-3
KP_X = KP_MESA * ESCALA_X
KI_X = KI_MESA * ESCALA_X
KD_X = KD_MESA * ESCALA_X
KP_Y = KP_MESA * ESCALA_Y
KI_Y = KI_MESA * ESCALA_Y
KD_Y = KD_MESA * ESCALA_Y


def passos_do_angulo(angulo_graus):
    """Steps to a leg angle, using his angle zero."""
    return round((ANGULO_INICIAL - angulo_graus) * PASSOS_POR_GRAU)


def saida_pid(erro_px, erro_anterior_px, integral, kp, ki, kd):
    """PID in his form: the integral adds both samples and ignores dt.

    The loop stays at 20 ms. The output is the requested tilt, in
    inches, clamped to ±0.25 as in the original sketch.
    """
    integral += erro_px + erro_anterior_px
    derivada = erro_px - erro_anterior_px
    saida = kp * erro_px + ki * integral + kd * derivada
    if saida > LIMITE_INCLINACAO:
        saida = LIMITE_INCLINACAO
    elif saida < -LIMITE_INCLINACAO:
        saida = -LIMITE_INCLINACAO
    return saida, integral
