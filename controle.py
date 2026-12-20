# controle.py
# Erro e posicoes em pixels. A saida u e a inclinacao, em mm.

LARGURA = 181   # pixels da plataforma no eixo X
ALTURA = 221    # pixels da plataforma no eixo Y
LIMITE = 6.35   # mm. A saida nao passa deste valor

KP_X = 2.25e-2  # mm por pixel. Tabela 3.4
KI_X = 1.12e-4  # mm por pixel
KD_X = 0.393    # mm por pixel
KP_Y = 1.84e-2  # KP_X vezes 181/221
KI_Y = 9.19e-5  # KI_X vezes 181/221
KD_Y = 0.322    # KD_X vezes 181/221


def saida_pid(erro, anterior, integral, kp, ki, kd):
    # erro e anterior estao em pixels. saida sai em mm.
    # Uma chamada para o eixo X e outra para o eixo Y.
    integral += erro + anterior              # Equacao 3.4
    derivada = erro - anterior               # Equacao 3.5
    saida = kp * erro + ki * integral + kd * derivada
    # Equacao 3.6. Pixel vezes mm/pixel resulta em mm.
    if saida > LIMITE:
        saida = LIMITE                      # teto de +6,35 mm
    elif saida < -LIMITE:
        saida = -LIMITE                     # teto de -6,35 mm
    return saida, integral
