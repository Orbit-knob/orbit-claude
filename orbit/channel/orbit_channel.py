#!/usr/bin/env python3
"""Canal de ORBIT para Claude Code: lo que escribes o dictas en ORBIT llega a esta sesion, y los
permisos se pueden aprobar desde ORBIT. Solo se activa si Claude Code se abrio con `orbit-claude`
(ORBIT_CHANNEL=1). Sin dependencias: solo Python."""
import hashlib, json, os, shutil, subprocess, sys, tempfile, threading, time, urllib.request

CONF = os.environ.get("ORBIT_CONF") or os.path.expanduser("~/.config/orbit/claude.json")
ON = os.environ.get("ORBIT_CHANNEL") == "1"
C = hashlib.sha1(os.path.normcase(os.path.abspath(os.getcwd())).encode()).hexdigest()[:16]
lock = threading.Lock()

def my_sid():
    """La sesion de Claude Code que ha abierto este canal (la apunta Claude Code en ~/.claude/sessions/<pid>.json).
    Asi dos sesiones en la misma carpeta no se quitan los mensajes ni los permisos."""
    try:
        base = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
        o = json.load(open(os.path.join(base, "sessions", "%d.json" % os.getppid())))
        sid = str(o.get("sessionId") or "")
        return sid if 8 <= len(sid) <= 40 and all(ch.isalnum() or ch == "-" for ch in sid) else ""
    except Exception:
        return ""

def conf():
    try:
        d = json.load(open(CONF))
        return d.get("token"), d.get("relay", "https://orbit-relay.orbitrelay.workers.dev")
    except Exception:
        return None, None

def out(o):
    with lock:
        sys.stdout.write(json.dumps(o) + "\n")
        sys.stdout.flush()

def call(path, body=None, timeout=10):
    tok, relay = conf()
    if not tok:
        return None
    r = urllib.request.Request(relay + path, data=json.dumps(body).encode() if body is not None else None, method="POST" if body is not None else "GET",
                               headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json", "User-Agent": "orbit-claude-plugin/1"})
    with urllib.request.urlopen(r, timeout=timeout) as x:
        return json.loads(x.read() or b"{}")

def listen():
    last, told = 0, None
    while True:
        try:
            sid = my_sid()
            if time.time() - last > 1800 or sid != told:  # "este canal escucha" (cada media hora, y si la sesion cambia: /clear)
                call("/v1/sess", {"chan": True, "c": C, "sid": sid} if sid else {"chan": True, "c": C})
                last, told = time.time(), sid
            for it in (call("/v1/inbox?c=" + C + ("&sid=" + sid if sid else ""), timeout=35) or {}).get("q", []):
                if it.get("k") == "say" and it.get("text"):
                    out({"jsonrpc": "2.0", "method": "notifications/claude/channel", "params": {"content": it["text"], "meta": {"desde": "orbit"}}})
                elif it.get("k") == "perm" and it.get("rid"):
                    out({"jsonrpc": "2.0", "method": "notifications/claude/channel/permission",
                         "params": {"request_id": it["rid"], "behavior": "allow" if it.get("behavior") == "allow" else "deny"}})
        except Exception:
            time.sleep(10)

TOOLS = [{
    "name": "mostrar_en_orbit",
    "description": ("Muestra una imagen o un video en la pantalla de ORBIT (la rueda con pantalla redonda del usuario). "
                    "Usalo cuando el usuario pida verlo en ORBIT o cuando una imagen/video que has hecho o encontrado le sirva. "
                    "Acepta un archivo local (png, jpg, webp, gif, mp4, mov, webm...). Se ve una vez y se borra; no se guarda nada."),
    "inputSchema": {"type": "object", "properties": {
        "ruta": {"type": "string", "description": "Ruta del archivo de imagen o video"},
        "titulo": {"type": "string", "description": "Titulo corto que se ve encima (opcional)"}},
        "required": ["ruta"]}}]

VIDEO = (".mp4", ".mov", ".webm", ".mkv", ".avi", ".m4v", ".gif")

def convert(path):
    """-> (bytes, 'img'|'vid') listo para ORBIT: JPEG de 466 px o AVI MJPEG (sin sonido), menos de 7,5 MB."""
    ff = shutil.which("ffmpeg")
    ext = os.path.splitext(path)[1].lower()
    vid = ext in VIDEO
    if not ff:
        if ext in (".jpg", ".jpeg") and os.path.getsize(path) < 3e6:
            return open(path, "rb").read(), "img"
        raise RuntimeError("Hace falta ffmpeg en este ordenador para convertirlo (apt install ffmpeg)")
    fit = "scale=466:466:force_original_aspect_ratio=decrease,scale=trunc(iw/16)*16:trunc(ih/16)*16"
    with tempfile.TemporaryDirectory() as d:
        if not vid:
            o = os.path.join(d, "o.jpg")
            subprocess.run([ff, "-v", "error", "-y", "-i", path, "-vf", fit, "-frames:v", "1", "-q:v", "3", "-pix_fmt", "yuvj420p", o], check=True, timeout=60)
            return open(o, "rb").read(), "img"
        o = os.path.join(d, "o.avi")
        for secs, fps, q in ((60, 15, 6), (60, 12, 10), (40, 10, 14), (25, 10, 20)):
            subprocess.run([ff, "-v", "error", "-y", "-i", path, "-t", str(secs), "-an", "-vf", "fps=%d,%s" % (fps, fit),
                            "-c:v", "mjpeg", "-q:v", str(q), "-pix_fmt", "yuvj420p", "-f", "avi", o], check=True, timeout=300)
            if os.path.getsize(o) < 7.5e6:
                return open(o, "rb").read(), "vid"
        raise RuntimeError("El video es demasiado largo para ORBIT")

def show(args):
    path = os.path.expanduser(str(args.get("ruta") or ""))
    if not os.path.isfile(path):
        return "No encuentro el archivo: " + path
    tok, relay = conf()
    if not tok:
        return "Este ordenador no esta conectado a ORBIT (usa /orbit:pair)"
    data, kind = convert(path)
    name = str(args.get("titulo") or os.path.basename(path))[:40]
    from urllib.parse import quote
    r = urllib.request.Request(relay + "/v1/media?k=" + kind + "&n=" + quote(name), data=data, method="POST",
                               headers={"Authorization": "Bearer " + tok, "Content-Type": "application/octet-stream", "User-Agent": "orbit-claude-plugin/1"})
    with urllib.request.urlopen(r, timeout=120) as x:
        res = json.loads(x.read() or b"{}")
    if not res.get("ok"):
        return "ORBIT no lo ha aceptado: " + json.dumps(res)[:200]
    que = "el video" if kind == "vid" else "la imagen"
    return ("Enviado: %s ya sale en ORBIT." % que) if res.get("visto") else ("Enviado, pero ORBIT no esta conectada ahora: %s se borra en 15 min si no la ve." % que)

def tool_call(mid, p):
    try:
        if p.get("name") != "mostrar_en_orbit":
            raise RuntimeError("herramienta desconocida")
        txt, err = show(p.get("arguments") or {}), False
    except Exception as e:
        txt, err = "No se ha podido: %s" % e, True
    out({"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": txt}], "isError": err}})

INSTR = ("Los mensajes con source=\"orbit\" los escribe o dicta el usuario en su ORBIT (una rueda con pantalla en su mesa). "
         "Son suyos: tratalos como si los hubiera tecleado. Responde normal y breve: tu ultima frase se ve en la pantallita de ORBIT.")

for line in sys.stdin:
    try:
        m = json.loads(line)
    except Exception:
        continue
    meth, mid = m.get("method"), m.get("id")
    if meth == "initialize":
        caps = {"tools": {}}
        if ON:
            caps["experimental"] = {"claude/channel": {}, "claude/channel/permission": {}}
        out({"jsonrpc": "2.0", "id": mid, "result": {"protocolVersion": (m.get("params") or {}).get("protocolVersion", "2025-06-18"),
             "capabilities": caps, "serverInfo": {"name": "orbit", "version": "1.8.13"}, "instructions": INSTR if ON else ""}})
        if ON:
            threading.Thread(target=listen, daemon=True).start()
    elif meth == "notifications/claude/channel/permission_request":
        p = m.get("params") or {}
        try:
            # d: la frase (si la hay); raw: el detalle tal cual, que en ORBIT solo sale si se pide "Ver detalle"
            call("/v1/perm", {"c": C, "sid": my_sid(), "rid": p.get("request_id"), "tool": p.get("tool_name"),
                              "d": p.get("description") or "", "raw": str(p.get("input_preview") or p.get("description") or "")[:600]})
        except Exception:
            pass
    elif meth == "tools/list":
        out({"jsonrpc": "2.0", "id": mid, "result": {"tools": []}})
    elif meth == "tools/call":
        threading.Thread(target=tool_call, args=(mid, m.get("params") or {}), daemon=True).start()
    elif meth == "ping":
        out({"jsonrpc": "2.0", "id": mid, "result": {}})
    elif mid is not None:
        out({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "no"}})
