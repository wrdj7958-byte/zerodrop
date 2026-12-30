import os, re, time, json, secrets, threading
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import unquote

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
D = os.path.join(BASE_DIR, "uploads")
META_FILE = os.path.join(BASE_DIR, "meta.json")
TTL_SECONDS = 60 * 24 * 60 * 60
DELETE_AFTER_DOWNLOAD = False
PORT = int(os.environ.get("PORT", "8080"))

os.makedirs(D, exist_ok=True)
lock = threading.Lock()

def load_meta():
    if not os.path.exists(META_FILE):
        return {}
    try:
        with open(META_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}

def save_meta(data):
    with open(META_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f)

def cleanup_expired():
    now = time.time()
    with lock:
        meta = load_meta()
        changed = False
        for token, info in list(meta.items()):
            path = os.path.join(D, info["stored"])
            if now - info["created"] > TTL_SECONDS or not os.path.exists(path):
                if os.path.exists(path):
                    try: os.remove(path)
                    except OSError: pass
                del meta[token]
                changed = True
        if changed:
            save_meta(meta)

HTML = """<!doctype html>
<html lang="ar" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>ZeroDrop</title>
<style>
:root{--bg1:#09090d;--bg2:#1b090c;--glass:rgba(24,24,32,.66);--line:rgba(255,208,0,.28);--red:#ff1e2d;--red2:#b30813;--gold:#ffd000;--txt:#f6f7fb;--mut:#a9acb8}
*{box-sizing:border-box}
body{margin:0;min-height:100vh;padding:22px 14px;display:grid;place-items:center;font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;color:var(--txt);background:radial-gradient(420px 260px at 88% 12%,rgba(255,30,45,.26),transparent 65%),radial-gradient(360px 240px at 14% 88%,rgba(255,208,0,.18),transparent 65%),linear-gradient(160deg,var(--bg1),var(--bg2))}
.c{width:100%;max-width:560px;position:relative;overflow:hidden;background:var(--glass);backdrop-filter:blur(18px);border:1px solid var(--line);border-radius:24px;padding:24px 20px;box-shadow:0 24px 60px rgba(0,0,0,.55)}
.c::before{content:"";position:absolute;inset:0 0 auto 0;height:3px;background:linear-gradient(90deg,var(--red),var(--gold),var(--red))}
h1{margin:0 0 18px;font-size:1.45rem;font-weight:800;background:linear-gradient(90deg,#fff,var(--gold));-webkit-background-clip:text;-webkit-text-fill-color:transparent}
.drop{border:1.5px dashed rgba(255,208,0,.45);border-radius:18px;padding:20px 14px;text-align:center;background:rgba(8,8,12,.45);margin-bottom:14px}
input[type=file]{width:100%;color:var(--mut);font-size:.92rem}
button{width:100%;padding:14px 16px;border-radius:15px;border:0;cursor:pointer;font-size:1rem;font-weight:800;color:#fff;background:linear-gradient(135deg,var(--red),var(--red2))}
.box{margin-top:16px;padding:14px;border-radius:16px;background:rgba(9,9,13,.68);border:1px solid rgba(255,208,0,.28);word-break:break-all;font-size:.9rem;line-height:1.6}
a{color:var(--gold);text-decoration:none}
</style></head><body><div class="c">
<h1>ZeroDrop</h1>
<form method="post" action="/upload" enctype="multipart/form-data">
  <div class="drop"><input type="file" name="file" required></div>
  <button type="submit">رفع وتوليد رابط</button>
</form>
__R__
</div></body></html>"""

class H(BaseHTTPRequestHandler):
    def log_message(self, *args): pass
    def page(self, r=""):
        cleanup_expired()
        b = HTML.replace("__R__", r).encode("utf-8")
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
        except BrokenPipeError:
            pass
    def do_GET(self):
        cleanup_expired()
        if self.path.startswith("/f/"):
            token = os.path.basename(unquote(self.path[3:]))
            with lock:
                meta = load_meta()
                info = meta.get(token)
            if not info:
                self.send_error(404, "Link expired or invalid")
                return
            path = os.path.join(D, info["stored"])
            if not os.path.isfile(path):
                self.send_error(404, "File not found")
                return
            try:
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Disposition", f'attachment; filename="download.bin"; filename*=UTF-8''{__import__("urllib.parse").parse.quote(info["name"])}')
                self.send_header("Content-Length", str(os.path.getsize(path)))
                self.end_headers()
                with open(path, "rb") as fp:
                    while c := fp.read(65536):
                        self.wfile.write(c)
                if DELETE_AFTER_DOWNLOAD:
                    with lock:
                        meta = load_meta()
                        meta.pop(token, None)
                        save_meta(meta)
                    try: os.remove(path)
                    except OSError: pass
            except BrokenPipeError:
                pass
            return
        self.page()
    def do_POST(self):
        if self.path != "/upload":
            return self.page()
        m = re.search(r"boundary=([^\s;]+)", self.headers.get("Content-Type", ""))
        n = int(self.headers.get("Content-Length", "0"))
        if not m or n <= 0:
            return self.page('<div class="box">خطأ في الطلب</div>')
        tmp = os.path.join(D, f".tmp_{secrets.token_hex(6)}")
        rem = n
        try:
            with open(tmp, "wb") as tf:
                while rem > 0:
                    ch = self.rfile.read(min(65536, rem))
                    if not ch: break
                    tf.write(ch)
                    rem -= len(ch)
            with open(tmp, "rb") as tf:
                data = tf.read()
        finally:
            if os.path.exists(tmp):
                try: os.remove(tmp)
                except OSError: pass
        bnd = ("--" + m.group(1)).encode("utf-8")
        for pt in data.split(bnd):
            if b'filename="' in pt:
                h, _, d = pt.partition(b"\r\n\r\n")
                fn = re.search(rb'filename="([^"]+)"', h)
                if fn:
                    orig = os.path.basename(fn.group(1).decode("utf-8", "ignore")).replace(" ", "_") or "file.bin"
                    d = re.sub(rb"(\r\n)?--$", b"", d.rstrip(b"\r\n"))
                    token = secrets.token_urlsafe(18)
                    stored = f"{token}.bin"
                    with open(os.path.join(D, stored), "wb") as out:
                        out.write(d)
                    with lock:
                        meta = load_meta()
                        meta[token] = {"name": orig, "stored": stored, "created": time.time()}
                        save_meta(meta)
                    host = self.headers.get("Host", f"localhost:{PORT}")
                    link = f"http://{host}/f/{token}"
                    return self.page(f'<div class="box"><a href="/f/{token}">{link}</a></div>')
        self.page('<div class="box">لم يتم العثور على ملف</div>')

print(f"ZeroDrop running on http://localhost:{PORT}")
ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()
