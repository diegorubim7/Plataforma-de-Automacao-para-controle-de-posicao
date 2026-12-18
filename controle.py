#!/usr/bin/env python3
"""Adaptacao do Ball Balancer do Aaed Musa para esta plataforma.

O modelo mecanico e o dele. O micropasso nao: MS1 e MS2 soltos deixam
o TMC2208 em 1/8, 1600 passos por volta. O codigo original usa 1/16,
3200 passos por volta. Sem esta troca, o mesmo angulo gira o dobro.
"""
PASSOS_POR_VOLTA = 1600
PASSOS_POR_GRAU = PASSOS_POR_VOLTA / 360
ANGULO_INICIAL = 206.662752199
# 800 passos/s no codigo dele, em 1/16. Em 1/8 a mesma velocidade
# angular pede a metade dos passos.
VELOCIDADE_MAX_PASSOS_S = 400
LIMITE_INCLINACAO = 0.25
# Meio percurso documentado no linePattern: rx de 0 a 200 contagens.
# A largura inteira desse percurso sao 400 contagens da mesa touch.
CONTAGENS_NA_LARGURA = 400
# Medido em camera_alto.jpg (1296x972, mesmo campo do video) e
# levado ao quadro de 320x240. A mesa cabe inteira, um pouco
# mais alta do que larga porque a camera ainda esta diagonal.
PIXELS_LARGURA = 181
PIXELS_ALTURA = 221
ESCALA_X = CONTAGENS_NA_LARGURA / PIXELS_LARGURA
ESCALA_Y = CONTAGENS_NA_LARGURA / PIXELS_ALTURA
# Ganhos originais, por contagem da mesa, no laco de 20 ms.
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
    """Passos ate o angulo da perna, com o mesmo zero do codigo dele."""
    return round((ANGULO_INICIAL - angulo_graus) * PASSOS_POR_GRAU)


def saida_pid(erro_px, erro_anterior_px, integral, kp, ki, kd):
    """PID no formato dele: integral soma as duas amostras, sem dt.

    O laco continua de 20 ms. A saida e a inclinacao pedida, em
    polegadas, limitada a ±0,25 como no codigo original.
    No eixo X use KP_X, KI_X e KD_X. No eixo Y, os ganhos _Y.
    """
    integral += erro_px + erro_anterior_px
    derivada = erro_px - erro_anterior_px
    saida = kp * erro_px + ki * integral + kd * derivada
    if saida > LIMITE_INCLINACAO:
        saida = LIMITE_INCLINACAO
    elif saida < -LIMITE_INCLINACAO:
        saida = -LIMITE_INCLINACAO
    return saida, integral
