# camera.py
# Pagina ao vivo. Quadro de 320 por 240.

import io
from http import server
import socketserver
from threading import Condition
from picamera2 import Picamera2
from picamera2.encoders import JpegEncoder
from picamera2.outputs import FileOutput

PAGE = b"""<html><body style="margin:0;background:#111">
<img id="v" style="max-width:100%">
<script>
const i=document.getElementById("v");
function tick(){i.src="/snap.jpg?t="+Date.now()}
i.onload=function(){setTimeout(tick,30)}
i.onerror=function(){setTimeout(tick,200)}
tick();
</script></body></html>"""

class Out(io.BufferedIOBase):
    def __init__(self):
        self.frame = None
        self.cond = Condition()
    def write(self, buf):
        with self.cond:
            self.frame = buf
            self.cond.notify_all()

out = Out()

class Handler(server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/snap"):
            with out.cond:
                if out.frame is None:
                    out.cond.wait(timeout=1)
                frame = out.frame
            if not frame:
                self.send_error(503)
                return
            data = bytes(frame)
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)
        else:
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(PAGE)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(PAGE)
    def log_message(self, fmt, *args):
        return

cam = Picamera2()
cfg = cam.create_video_configuration(
    main={"size": (320, 240)},
    sensor={"output_size": (640, 480), "bit_depth": 10},
    buffer_count=2,
    queue=False,
    controls={"FrameRate": 30},
)
cam.configure(cfg)
cam.start_recording(JpegEncoder(q=20), FileOutput(out))
socketserver.ThreadingTCPServer.allow_reuse_address = True
socketserver.ThreadingTCPServer(("", 8080), Handler).serve_forever()