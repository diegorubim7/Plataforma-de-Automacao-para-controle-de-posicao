#!/usr/bin/env python3
"""Height reference and motion for one stepper on a TMC2208.

Height 0 and the maximum table height are marks in microsteps.
The saved reference is the signed span between them: a positive span
means DIR high moves from height 0 toward the maximum.
"""

import json
import time
from datetime import datetime
from pathlib import Path

import RPi.GPIO as GPIO

ARQUIVO = Path(__file__).with_name("referencia_altura.json")

MOTORES = {
    1: {"enable": 16, "step": 20, "dir": 21, "enable_fis": 36, "step_fis": 38, "dir_fis": 40},
    2: {"enable": 27, "step": 17, "dir": 18, "enable_fis": 13, "step_fis": 11, "dir_fis": 12},
    3: {"enable": 24, "step": 22, "dir": 23, "enable_fis": 18, "step_fis": 15, "dir_fis": 16},
}

PULSOS_POR_VOLTA = 1600
PERIODO_RAMPA_S = 0.010
PERIODO_CRUZEIRO_S = 0.004
PULSO_ALTO_S = 50e-6
ESPERA_HABILITAR_S = 0.3


def graus(passos):
    return passos * 360.0 / PULSOS_POR_VOLTA


def periodo_na_rampa(i, pulsos, periodo_s):
    inicio_s = max(PERIODO_RAMPA_S, periodo_s)
    rampa = max(8, pulsos // 5)
    t = min(1.0, i / rampa, (pulsos - 1 - i) / rampa)
    return inicio_s + (periodo_s - inicio_s) * t


def ler_referencia(motor, caminho=ARQUIVO):
    """Signed microsteps from height 0 up to the maximum table height.

    Positive means DIR high raises the table. None when this motor has
    no saved span yet.
    """
    if not caminho.exists():
        return None
    try:
        dados = json.loads(caminho.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    item = dados.get("motores", {}).get(str(motor))
    if not isinstance(item, dict) or "curso_passos" not in item:
        return None
    curso = int(item["curso_passos"])
    if curso == 0:
        return None
    return curso


def salvar_referencia(motor, curso_passos, caminho=ARQUIVO):
    dados = {"motores": {}}
    if caminho.exists():
        try:
            carregado = json.loads(caminho.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            carregado = {}
        motores = carregado.get("motores")
        if isinstance(motores, dict):
            dados["motores"] = motores
    dados["motores"][str(motor)] = {
        "curso_passos": int(curso_passos),
        "atualizado": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    caminho.write_text(json.dumps(dados, indent=2) + "\n", encoding="utf-8")
    return caminho


class Marcas:
    """Microstep position and the two table-height marks. No GPIO."""

    def __init__(self):
        self.posicao = 0
        self.zero = None
        self.topo = None

    def curso_assinado(self):
        if self.zero is None or self.topo is None:
            return None
        curso = self.topo - self.zero
        if curso == 0:
            return None
        return curso

    def faixa(self):
        curso = self.curso_assinado()
        if curso is None:
            return None
        return (min(self.zero, self.topo), max(self.zero, self.topo))

    def altura(self):
        """Steps above height 0, increasing toward the maximum."""
        curso = self.curso_assinado()
        if curso is None:
            return None
        sinal = 1 if curso > 0 else -1
        return (self.posicao - self.zero) * sinal

    def delta_permitido(self, delta, limitar):
        if delta == 0 or not limitar:
            return delta
        faixa = self.faixa()
        if faixa is None:
            return delta
        destino = min(faixa[1], max(faixa[0], self.posicao + delta))
        return destino - self.posicao

    def aplicar(self, delta):
        self.posicao += delta

    def marcar_zero(self):
        if self.topo is not None and self.posicao == self.topo:
            return False
        self.zero = self.posicao
        return True

    def marcar_topo(self):
        if self.zero is not None and self.posicao == self.zero:
            return False
        self.topo = self.posicao
        return True

    def adotar(self, curso):
        if self.zero is None or curso == 0:
            return False
        self.topo = self.zero + curso
        return True


class Eixo:
    """One TMC2208 axis. ENABLE is active low."""

    def __init__(self, motor, periodo_s=PERIODO_CRUZEIRO_S):
        if motor not in MOTORES:
            raise ValueError(motor)
        self.motor = motor
        self.pinos = MOTORES[motor]
        self.periodo_s = periodo_s
        self.marcas = Marcas()
        self.ligado = False

    def ligar(self):
        pinos = self.pinos
        GPIO.setmode(GPIO.BCM)
        GPIO.setwarnings(False)
        GPIO.setup(pinos["enable"], GPIO.OUT, initial=GPIO.HIGH)
        GPIO.setup(pinos["step"], GPIO.OUT, initial=GPIO.LOW)
        GPIO.setup(pinos["dir"], GPIO.OUT, initial=GPIO.LOW)
        self.ligado = True
        GPIO.output(pinos["enable"], GPIO.LOW)
        time.sleep(0.05)
        self._pulso_sentido(True)
        self._pulso_sentido(False)
        time.sleep(ESPERA_HABILITAR_S)

    def desligar(self):
        if not self.ligado:
            return
        pinos = self.pinos
        try:
            GPIO.output(pinos["step"], GPIO.LOW)
            GPIO.output(pinos["enable"], GPIO.HIGH)
            time.sleep(0.02)
        finally:
            GPIO.cleanup((pinos["enable"], pinos["step"], pinos["dir"]))
            self.ligado = False

    def mover(self, delta, limitar=True):
        delta = self.marcas.delta_permitido(delta, limitar)
        if delta == 0:
            return 0
        self._girar(delta)
        return delta

    def segurar(self):
        ida = self.marcas.delta_permitido(1, True)
        if ida == 0:
            ida = self.marcas.delta_permitido(-1, True)
        if ida == 0:
            return
        self._pulso_contado(ida)
        self._pulso_contado(-ida)

    def gravar(self, caminho=ARQUIVO):
        curso = self.marcas.curso_assinado()
        if curso is None:
            return None
        return salvar_referencia(self.motor, curso, caminho)

    def _girar(self, delta):
        alto = delta > 0
        GPIO.output(self.pinos["enable"], GPIO.LOW)
        GPIO.output(self.pinos["dir"], GPIO.HIGH if alto else GPIO.LOW)
        time.sleep(0.001)
        pulsos = abs(delta)
        for i in range(pulsos):
            GPIO.output(self.pinos["dir"], GPIO.HIGH if alto else GPIO.LOW)
            self._step(periodo_na_rampa(i, pulsos, self.periodo_s))
        self.marcas.aplicar(delta)

    def _pulso_contado(self, delta):
        self._pulso_sentido(delta > 0)
        self.marcas.aplicar(1 if delta > 0 else -1)

    def _pulso_sentido(self, dir_alto):
        GPIO.output(self.pinos["dir"], GPIO.HIGH if dir_alto else GPIO.LOW)
        time.sleep(0.0002)
        self._step(0)

    def _step(self, periodo_s):
        GPIO.output(self.pinos["step"], GPIO.HIGH)
        time.sleep(PULSO_ALTO_S)
        GPIO.output(self.pinos["step"], GPIO.LOW)
        restante = periodo_s - PULSO_ALTO_S
        if restante > 0:
            time.sleep(restante)
