"""Proveedor de IA falso en 127.0.0.1:9090 para CP-05 sobre los servicios en marcha (sin costo).

El modo se cambia con  GET /modo/<nombre>  (ver fallos_proveedor.FALLOS; «ok» responde bien).
"""
import json
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from fallos_proveedor import CUERPOS, FALLOS

modo = {"actual": sys.argv[1] if len(sys.argv) > 1 else "red"}


class Manejador(BaseHTTPRequestHandler):
    def log_message(self, *_a):
        pass

    def responder(self, estado, cuerpo):
        datos = json.dumps(cuerpo).encode()
        self.send_response(estado)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(datos)))
        self.end_headers()
        self.wfile.write(datos)

    def do_GET(self):
        nuevo = self.path.rsplit("/", 1)[-1]
        if self.path.startswith("/modo/") and (nuevo in FALLOS or nuevo == "ok"):
            modo["actual"] = nuevo
        self.responder(200, {"modo": modo["actual"]})

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        actual = modo["actual"]
        if actual == "red":              # corta la conexión sin responder
            self.close_connection = True
            self.connection.shutdown(2)
            return
        if actual == "tiempo":           # responde tarde: el cliente ya habrá desistido
            time.sleep(10)
        if actual in ("ok", "tiempo"):
            estado, cuerpo = 200, {"choices": [{"message": {"role": "assistant", "content": "Listo."}}]}
        else:
            estado = FALLOS[actual][1]
            cuerpo = CUERPOS[estado]
        try:
            self.responder(estado, cuerpo)
        except (BrokenPipeError, ConnectionError):
            pass


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 9090), Manejador).serve_forever()
