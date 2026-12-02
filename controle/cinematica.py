"""Leg angles for a given table tilt. No hardware."""

import math

from controle.pid import PASSOS_POR_GRAU

D, E, F, G = 2.0, 3.125, 1.75, 3.669291339
ALTURA_NIVEL = 4.25
ANGULOS_PERNA = (-math.pi / 2, math.radians(30), math.radians(150))
LIMITE_PASSOS = 80
SUBIDA = 300
PERIODO_SUBIDA_US = 4000
PERIODO_DESCIDA_US = 8000
PASSO_POR_QUADRO = 3


def normal(nx, ny):
    """Unit table normal. nx and ny follow his sketch, magnitude up to 0.25."""
    soma = nx * nx + ny * ny
    if soma >= 1.0:
        modulo = math.sqrt(soma + 1.0)
        return nx / modulo, ny / modulo, 1.0 / modulo
    return nx, ny, math.sqrt(1.0 - soma)


def rotacao_do_normal(nx, ny, nz):
    """Smallest rotation that takes the z axis onto the table normal."""
    eixo_x, eixo_y = -ny, nx
    seno = math.hypot(eixo_x, eixo_y)
    if seno < 1e-12:
        return ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
    eixo_x /= seno
    eixo_y /= seno
    cosseno = nz
    complemento = 1.0 - cosseno
    return (
        (
            cosseno + eixo_x * eixo_x * complemento,
            eixo_x * eixo_y * complemento,
            eixo_y * seno,
        ),
        (
            eixo_y * eixo_x * complemento,
            cosseno + eixo_y * eixo_y * complemento,
            -eixo_x * seno,
        ),
        (-eixo_y * seno, eixo_x * seno, cosseno),
    )


def aplicar(rotacao, vetor):
    return tuple(
        rotacao[i][0] * vetor[0]
        + rotacao[i][1] * vetor[1]
        + rotacao[i][2] * vetor[2]
        for i in range(3)
    )


def angulos(nx, ny, altura=ALTURA_NIVEL):
    """Leg angle in degrees for this height and this tilt."""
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
    """Steps of each motor away from the level table.

    Positive steps raise that corner. Raising the table reduces the
    leg angle, so (level - angle) is positive.
    """
    thetas = angulos(nx, ny)
    passos = []
    for indice, theta in enumerate(thetas):
        bruto = round((ANGULO_NIVEL[indice] - theta) * PASSOS_POR_GRAU)
        if bruto > LIMITE_PASSOS:
            bruto = LIMITE_PASSOS
        elif bruto < -LIMITE_PASSOS:
            bruto = -LIMITE_PASSOS
        passos.append(bruto)
    return passos


def delta_do_quadro(atual, alvo, maximo=PASSO_POR_QUADRO):
    """At most `maximo` microsteps per motor toward the target."""
    deltas = []
    for indice in range(3):
        falta = alvo[indice] - atual[indice]
        if falta > maximo:
            falta = maximo
        elif falta < -maximo:
            falta = -maximo
        deltas.append(falta)
    return deltas
