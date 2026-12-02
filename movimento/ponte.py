"""USB bridge to the three-axis Arduino sketch.

Positive steps raise the table. Motor 1 has DIR wired the other way.
ENABLE on every TMC2208 is active low.
"""

import fcntl
import os
import select
import struct
import termios
import time

PORTA = "/dev/ttyUSB0"
PASSO_MAXIMO = 2000
PERIODO_RAMPA_US = 10000
SENTIDO = (-1, 1, 1)


def latencia_baixa(caminho):
    nome = os.path.basename(caminho)
    arquivo = f"/sys/bus/usb-serial/devices/{nome}/latency_timer"
    try:
        with open(arquivo, "w", encoding="ascii") as saida:
            saida.write("1")
    except OSError:
        pass


class Ponte:
    """One serial link. Motor 1 is axis 0."""

    def __init__(self, periodo_s=0.004, porta=PORTA):
        self.periodo_s = periodo_s
        self.porta = porta
        self.posicao = 0
        self.fd = None
        self._sobra = b""

    def ligar(self):
        try:
            self.fd = os.open(self.porta, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        except OSError:
            return f"Não achei o Arduino em {self.porta}."
        self._configurar()
        latencia_baixa(self.porta)
        self._reiniciar_placa()
        if not self._esperar("RDY", 4.0):
            self._fechar()
            return "O Arduino não respondeu. Grave firmware/ponte/ponte.ino nele."
        if not self._comando("H", 2.0):
            self._fechar()
            return "O Arduino não habilitou os drivers."
        return None

    def desligar(self):
        if self.fd is None:
            return
        try:
            self._comando("X", 1.0)
        finally:
            self._fechar()

    def girar(self, delta, rampa):
        if delta == 0:
            return 0
        if not self.mover((delta, 0, 0), self._periodo_us(), rampa, recuperar=True):
            return 0
        self.posicao += delta
        return delta

    def mover(self, deltas, periodo_us, rampa, recuperar=False):
        if len(deltas) != 3:
            raise ValueError(deltas)
        valores = [int(deltas[i]) * SENTIDO[i] for i in range(3)]
        if any(abs(item) > PASSO_MAXIMO for item in valores):
            raise ValueError(deltas)
        if valores == [0, 0, 0]:
            return True
        maior = max(abs(item) for item in valores)
        intervalo = max(periodo_us, PERIODO_RAMPA_US if rampa else periodo_us)
        texto = "M {} {} {} {} {}".format(
            valores[0],
            valores[1],
            valores[2],
            int(periodo_us),
            1 if rampa else 0,
        )
        return self._comando(texto, maior * intervalo / 1_000_000 + 1.0, recuperar)

    def segurar(self):
        return self._comando("K", 0.5)

    def _periodo_us(self):
        return int(round(self.periodo_s * 1_000_000))

    def _configurar(self):
        attrs = termios.tcgetattr(self.fd)
        attrs[0] = 0
        attrs[1] = 0
        attrs[2] = termios.CS8 | termios.CLOCAL | termios.CREAD
        attrs[3] = 0
        attrs[4] = termios.B115200
        attrs[5] = termios.B115200
        attrs[6][termios.VMIN] = 0
        attrs[6][termios.VTIME] = 0
        termios.tcsetattr(self.fd, termios.TCSANOW, attrs)
        termios.tcflush(self.fd, termios.TCIOFLUSH)

    def _reiniciar_placa(self):
        sinal = struct.pack("I", termios.TIOCM_DTR)
        fcntl.ioctl(self.fd, termios.TIOCMBIC, sinal)
        time.sleep(0.05)
        fcntl.ioctl(self.fd, termios.TIOCMBIS, sinal)

    def _fechar(self):
        if self.fd is None:
            return
        os.close(self.fd)
        self.fd = None
        self._sobra = b""

    def _comando(self, texto, timeout, recuperar=False):
        self._sobra = b""
        termios.tcflush(self.fd, termios.TCIFLUSH)
        self._escrever(texto + "\n")
        resposta = self._linha(timeout)
        if resposta == "OK":
            return True
        if not recuperar or resposta not in ("RDY", "ERR"):
            return False
        self._escrever("H\n")
        if self._linha(2.0) != "OK":
            return False
        self._escrever(texto + "\n")
        return self._linha(timeout) == "OK"

    def _escrever(self, texto):
        dados = texto.encode("ascii")
        prazo = time.monotonic() + 1.0
        while dados and time.monotonic() < prazo:
            try:
                escrito = os.write(self.fd, dados)
            except BlockingIOError:
                select.select([], [self.fd], [], 0.05)
                continue
            dados = dados[escrito:]

    def _esperar(self, alvo, timeout):
        prazo = time.monotonic() + timeout
        while time.monotonic() < prazo:
            linha = self._linha(prazo - time.monotonic())
            if linha == alvo:
                return True
            if linha is None:
                return False
        return False

    def _linha(self, timeout):
        prazo = time.monotonic() + timeout
        buf = self._sobra
        self._sobra = b""
        while time.monotonic() < prazo:
            if b"\n" in buf:
                linha, _, buf = buf.partition(b"\n")
                self._sobra = buf
                texto = linha.decode("ascii", "replace").strip()
                if texto:
                    return texto
                continue
            espera = prazo - time.monotonic()
            if espera <= 0 or not select.select([self.fd], [], [], espera)[0]:
                break
            try:
                bloco = os.read(self.fd, 64)
            except BlockingIOError:
                continue
            if not bloco:
                time.sleep(0.01)
                continue
            buf += bloco
        self._sobra = buf
        return None
