#!/usr/bin/env python3
"""Live camera page with detection and the motor commands it would send.

Open http://<pi>:8080/ on another computer on the same network.
The Arduino is not used. Pass --gravar to also write a video file:

    python3 ferramentas/camera.py --gravar apresentacao.mp4

Stop this before running equilibrio.py. Both use the camera.
"""

import argparse
import os
import signal
import sys
import threading
import time
from http import server
from pathlib import Path
from socketserver import ThreadingTCPServer

import cv2
import numpy as np

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from controle.decisao import Estado, planejar
from visao.esfera import abrir_camera, analisar

ESCALA = 3
QUADROS_POR_SEGUNDO = 10
PAGE = b"""<html><body style="margin:0;background:#111">
<img id="v" style="width:100%;max-width:960px">
<script>
const i=document.getElementById("v");
function tick(){i.src="/snap.jpg?t="+Date.now()}
i.onload=function(){setTimeout(tick,30)}
i.onerror=function(){setTimeout(tick,200)}
tick();
</script></body></html>"""


class Quadro:
    def __init__(self):
        self.jpeg = None
        self.frame = None
        self.trava = threading.Lock()
        self.video = threading.Lock()
        self.gravador = None
        self.seguir = True


quadro = Quadro()


def verbo(passos):
    if passos > 0:
        return "sobe", (0, 220, 0)
    if passos < 0:
        return "desce", (0, 0, 255)
    return "mantem", (255, 255, 255)


def escrever(imagem, texto, x, y, cor, escala=0.7):
    fonte = cv2.FONT_HERSHEY_SIMPLEX
    cv2.putText(imagem, texto, (x, y), fonte, escala, (0, 0, 0), 5, cv2.LINE_AA)
    cv2.putText(imagem, texto, (x, y), fonte, escala, cor, 2, cv2.LINE_AA)


def desenhar(imagem, leitura, acao):
    if leitura is None:
        escrever(imagem, "sem mesa", 16, 40, (255, 255, 255), 0.9)
        return
    bola_x, bola_y, centro_x, centro_y, cantos = leitura
    borda = np.array(
        [[int(round(x * ESCALA)), int(round(y * ESCALA))] for x, y in cantos],
        np.int32,
    )
    cv2.polylines(imagem, [borda], True, (0, 220, 0), 2, cv2.LINE_AA)
    centro = (int(round(centro_x * ESCALA)), int(round(centro_y * ESCALA)))
    cv2.drawMarker(imagem, centro, (0, 220, 0), cv2.MARKER_CROSS, 28, 2)
    if bola_x is not None:
        bola = (int(round(bola_x * ESCALA)), int(round(bola_y * ESCALA)))
        cv2.circle(imagem, bola, 18 * ESCALA, (0, 0, 255), 2)
        cv2.line(imagem, centro, bola, (0, 220, 255), 2)
    linhas = []
    if acao.erros is None:
        linhas.append(("sem esfera, nivelando", (255, 255, 255)))
    else:
        linhas.append(
            (f"erro {acao.erros[0]:+.0f}, {acao.erros[1]:+.0f}", (255, 255, 255))
        )
    for indice, passos in enumerate(acao.alvo):
        palavra, cor = verbo(passos)
        linhas.append((f"M{indice + 1} {palavra} {passos:+d}", cor))
    for indice, (texto, cor) in enumerate(linhas):
        escrever(imagem, texto, 16, 36 + indice * 34, cor, 0.75)


def capturar(camera):
    while quadro.seguir:
        try:
            frame = camera.capture_array()
        except Exception:
            break
        with quadro.trava:
            quadro.frame = frame


def produzir():
    estado = Estado()
    while quadro.seguir:
        with quadro.trava:
            frame = None if quadro.frame is None else quadro.frame.copy()
        if frame is None:
            time.sleep(0.02)
            continue
        leitura = analisar(frame)
        acao = planejar(estado, leitura)
        for indice in range(3):
            estado.atual[indice] += acao.deltas[indice]
        imagem = cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)
        imagem = cv2.resize(
            imagem,
            None,
            fx=ESCALA,
            fy=ESCALA,
            interpolation=cv2.INTER_LINEAR,
        )
        desenhar(imagem, leitura, acao)
        with quadro.video:
            if quadro.seguir and quadro.gravador is not None:
                quadro.gravador.write(imagem)
        ok, codificado = cv2.imencode(
            ".jpg",
            imagem,
            [int(cv2.IMWRITE_JPEG_QUALITY), 80],
        )
        if not ok:
            continue
        with quadro.trava:
            quadro.jpeg = codificado.tobytes()


class Handler(server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/snap"):
            with quadro.trava:
                data = quadro.jpeg
            if not data:
                self.send_error(503)
                return
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(PAGE)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(PAGE)

    def log_message(self, fmt, *args):
        return


def abrir_gravador(caminho, tamanho):
    quatro = cv2.VideoWriter_fourcc(*"mp4v")
    gravador = cv2.VideoWriter(str(caminho), quatro, QUADROS_POR_SEGUNDO, tamanho)
    if not gravador.isOpened():
        gravador.release()
        return None
    return gravador


def main():
    analise = argparse.ArgumentParser(description="camera com a correcao prevista")
    analise.add_argument("--gravar", default="", help="arquivo de video .mp4")
    args = analise.parse_args()
    camera = abrir_camera()
    imagem = cv2.cvtColor(camera.capture_array(), cv2.COLOR_RGB2BGR)
    tamanho = (imagem.shape[1] * ESCALA, imagem.shape[0] * ESCALA)
    if args.gravar:
        quadro.gravador = abrir_gravador(args.gravar, tamanho)
        if quadro.gravador is None:
            print(f"nao abriu o video {args.gravar}", flush=True)
            soltar(camera)
        print(f"gravando {args.gravar}", flush=True)

    def parar(_sinal, _pilha):
        quadro.seguir = False
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, parar)
    threading.Thread(target=capturar, args=(camera,), daemon=True).start()
    threading.Thread(target=produzir, daemon=True).start()
    try:
        ThreadingTCPServer.allow_reuse_address = True
        ThreadingTCPServer(("", 8080), Handler).serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        soltar(camera)
    return 0


def soltar(camera):
    quadro.seguir = False
    with quadro.video:
        if quadro.gravador is not None:
            quadro.gravador.release()
            quadro.gravador = None

    def fechar():
        try:
            camera.stop()
            camera.close()
        except Exception:
            pass

    fio = threading.Thread(target=fechar, daemon=True)
    fio.start()
    fio.join(2)
    os._exit(0)


if __name__ == "__main__":
    sys.exit(main())
