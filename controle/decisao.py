"""Turn a camera reading into the three motor commands. No hardware."""

from controle.cinematica import PASSO_POR_QUADRO, delta_do_quadro, passos_da_inclinacao
from controle.pid import KD_X, KD_Y, KI_X, KI_Y, KP_X, KP_Y, saida_pid

GANHOS = ((KP_X, KI_X, KD_X), (KP_Y, KI_Y, KD_Y))
FALHAS_PARA_NIVELAR = 8


class Estado:
    """PID memory and the pose the controller has already commanded."""

    def __init__(self):
        self.integral = [0.0, 0.0]
        self.erro_anterior = [0.0, 0.0]
        self.falhas = 0
        self.atual = [0, 0, 0]


class Acao:
    """One control step.

    alvo is the pose in microsteps from level. Positive raises that corner.
    deltas is the slice of that pose to send on this frame.
    """

    def __init__(self, erros, saidas, alvo, deltas, texto):
        self.erros = erros
        self.saidas = saidas
        self.alvo = alvo
        self.deltas = deltas
        self.texto = texto


def planejar(estado, leitura):
    """Next motor command for this reading. Does not move estado.atual."""
    if leitura is None or leitura[0] is None:
        estado.falhas += 1
        if estado.falhas >= FALHAS_PARA_NIVELAR:
            estado.integral = [0.0, 0.0]
            estado.erro_anterior = [0.0, 0.0]
        erros = None
        saidas = None
        alvo = [0, 0, 0]
        texto = "sem esfera, nivelando"
    else:
        estado.falhas = 0
        bola_x, bola_y, centro_x, centro_y = leitura[:4]
        erros = [centro_x - bola_x, centro_y - bola_y]
        saidas = []
        for eixo in range(2):
            saida, estado.integral[eixo] = saida_pid(
                erros[eixo],
                estado.erro_anterior[eixo],
                estado.integral[eixo],
                *GANHOS[eixo],
            )
            saidas.append(saida)
            estado.erro_anterior[eixo] = erros[eixo]
        alvo = passos_da_inclinacao(-saidas[0], -saidas[1])
        texto = (
            f"esfera {bola_x:5.0f},{bola_y:5.0f}  "
            f"erro {erros[0]:6.1f},{erros[1]:6.1f}  "
            f"inclinacao {saidas[0]:7.4f},{saidas[1]:7.4f}"
        )
    deltas = delta_do_quadro(estado.atual, alvo, PASSO_POR_QUADRO)
    return Acao(erros, saidas, alvo, deltas, texto)
