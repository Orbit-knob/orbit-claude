"""Lo comun de los scripts de ORBIT: ajustes, envio al puente y lectura de las conversaciones."""
import hashlib, json, os, re, socket, urllib.request

CONF = os.environ.get("ORBIT_CONF") or os.path.expanduser("~/.config/orbit/claude.json")
CACHE = os.path.expanduser("~/.cache/orbit")
HOST = (os.environ.get("ORBIT_HOST") or socket.gethostname().split(".")[0])[:14]

def conf():
    try:
        c = json.load(open(CONF))
        return c.get("token"), c.get("relay", "https://orbit-relay.orbitrelay.workers.dev")
    except Exception:
        return None, None

def call(path, body=None, timeout=6):
    tok, relay = conf()
    if not tok:
        return None
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(relay + path, data=data, method="POST" if data is not None else "GET",
                               headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json", "User-Agent": "orbit-claude-plugin/1"})
    try:
        return json.loads(urllib.request.urlopen(r, timeout=timeout).read() or b"{}")
    except Exception:
        return None

def folder_key(cwd):
    return hashlib.sha1(os.path.normcase(os.path.abspath(cwd)).encode()).hexdigest()[:16]

def short(t, n=160):
    t = str(t or "")
    for a in ("**", "__", "`", "### ", "## ", "# "):  # sin marcas de formato: en ORBIT se ve mejor
        t = t.replace(a, "")
    t = " ".join(t.split())
    return t if len(t) <= n else t[: n - 1] + "…"

def clean(t, n=3000):  # texto largo legible (con saltos de linea)
    t = str(t or "").replace("**", "").replace("__", "")
    t = re.sub(r"^#{1,6} ", "", t, flags=re.M)
    t = re.sub(r"\n{3,}", "\n\n", t).strip()
    return t if len(t) <= n else t[: n - 1] + "…"

def tool_text(tn, ti):
    ti = ti if isinstance(ti, dict) else {}
    f = os.path.basename(str(ti.get("file_path") or ti.get("path") or ti.get("notebook_path") or ""))
    if tn in ("Edit", "MultiEdit", "Write", "NotebookEdit"):
        return "Editando " + (f or "un archivo")
    if tn == "Read":
        return "Leyendo " + (f or "un archivo")
    if tn == "Bash":  # la descripcion que pone Claude se lee mejor que el comando
        return short(ti.get("description"), 120) if ti.get("description") else "Ejecutando un comando"
    if tn in ("Grep", "Glob"):
        return "Buscando " + short(ti.get("pattern"), 60)
    if tn in ("WebFetch", "WebSearch"):
        return "Mirando en internet"
    if tn in ("Task", "Agent"):
        return "Con un ayudante: " + short(ti.get("description"), 80)
    if tn == "AskUserQuestion":
        return "Te hace una pregunta"
    return "Usando " + tn

def read_tail(path, size=400000):
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - size))
            return f.read().decode("utf-8", "replace").splitlines()[1:]
    except Exception:
        return []

def title_of(lines):  # el titulo que Claude Code pone a la conversacion
    for ln in reversed(lines):
        if '"ai-title"' in ln or '"summary"' in ln:
            try:
                o = json.loads(ln)
                t = o.get("aiTitle") or (o.get("summary") if o.get("type") == "summary" else None)
                if t:
                    return t
            except Exception:
                pass
    return ""

def name_for(cwd, title=""):
    base = title or os.path.basename(str(cwd).rstrip("/\\")) or "Claude Code"
    return short(base, 47 - len(HOST) - 3).rstrip("…") + " · " + HOST

def last_reply(lines):  # lo ultimo que dijo Claude
    for ln in reversed(lines):
        try:
            o = json.loads(ln)
        except Exception:
            continue
        m = o.get("message") or {}
        if o.get("type") == "assistant" and isinstance(m.get("content"), list):
            tx = "\n".join(x.get("text", "") for x in m["content"] if x.get("type") == "text").strip()
            if tx:
                return tx
    return ""

def mark_hooked(sid):  # esta sesion ya la cuentan los hooks: el vigilante no la toca
    try:
        os.makedirs(os.path.join(CACHE, "hooked"), exist_ok=True)
        open(os.path.join(CACHE, "hooked", re.sub(r"[^0-9a-zA-Z-]", "", sid)[:60]), "w").close()
    except Exception:
        pass

# ---- la conversacion para verla en ORBIT como en /rc: tus mensajes, lo que dice Claude, lo que hace y las fotos ----
def _img_thumb(b64, mt):
    """Miniatura RGB565 (max 240 px) para la pantalla de ORBIT: (bytes, w, h) o None. Necesita ffmpeg."""
    import base64, shutil, subprocess, tempfile
    ff = shutil.which("ffmpeg")
    if not ff:
        return None
    try:
        raw = base64.b64decode(b64)
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "i")
            open(src, "wb").write(raw)
            pr = subprocess.run([ff, "-v", "error", "-i", src, "-vf", "scale=240:240:force_original_aspect_ratio=decrease,scale=trunc(iw/2)*2:trunc(ih/2)*2",
                                 "-frames:v", "1", "-f", "image2", "-c:v", "png", os.path.join(d, "o.png")], capture_output=True, timeout=30)
            if pr.returncode:
                return None
            info = subprocess.run([ff, "-v", "error", "-i", os.path.join(d, "o.png"), "-f", "rawvideo", "-pix_fmt", "rgb565le", "-"], capture_output=True, timeout=30)
            # tamano: lo leemos de la cabecera del png
            png = open(os.path.join(d, "o.png"), "rb").read()
            w, h = int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big")
            if info.returncode or len(info.stdout) != w * h * 2:
                return None
            return info.stdout, w, h
    except Exception:
        return None

def chat_items(lines, maxn=40):
    """Lo ultimo de la conversacion, en orden: [{k:'u'|'a'|'x'|'i', t, ...}]"""
    out = []
    tools = []

    def flush():
        if tools:
            t = tools[0] if len(tools) == 1 else "%s y %d más" % (tools[-1], len(tools) - 1)
            out.append({"k": "x", "t": short(t, 90)})
            tools.clear()

    for ln in lines:
        try:
            o = json.loads(ln)
        except Exception:
            continue
        ty = o.get("type")
        if ty not in ("user", "assistant") or o.get("isMeta") or o.get("isSidechain"):
            continue
        c = (o.get("message") or {}).get("content")
        if ty == "user":
            if isinstance(c, str):
                if c.startswith("<") or not c.strip():
                    continue
                flush()
                out.append({"k": "u", "t": clean(c, 600)})
                continue
            for x in c or []:
                if not isinstance(x, dict):
                    continue
                if x.get("type") == "text" and x.get("text", "").strip() and not x["text"].startswith("<"):
                    flush()
                    out.append({"k": "u", "t": clean(x["text"], 600)})
                elif x.get("type") == "image":
                    flush()
                    out.append({"k": "i", "img": x.get("source") or {}, "me": True})
                elif x.get("type") == "tool_result" and isinstance(x.get("content"), list):
                    for y in x["content"]:
                        if isinstance(y, dict) and y.get("type") == "image":
                            flush()
                            out.append({"k": "i", "img": y.get("source") or {}})
        else:
            for x in c if isinstance(c, list) else []:
                if x.get("type") == "text" and x.get("text", "").strip():
                    flush()
                    out.append({"k": "a", "t": clean(x["text"], 1500)})
                elif x.get("type") == "tool_use":
                    tools.append(tool_text(x.get("name", ""), x.get("input")))
    flush()
    return out[-maxn:]

def send_chat(sid, lines):
    """Manda la conversacion a ORBIT si ha cambiado (las fotos, una vez cada una)."""
    items = chat_items(lines)
    if not items:
        return
    d = os.path.join(CACHE, "chat")
    os.makedirs(d, exist_ok=True)
    for it in items:
        if it["k"] != "i":
            continue
        src = it.pop("img")
        data = src.get("data") or ""
        h = hashlib.sha1(data.encode()).hexdigest()[:16]
        it["h"] = h
        mark = os.path.join(d, "img-" + h)
        if os.path.exists(mark):
            try:
                it["w"], it["hh"] = json.load(open(mark))
            except Exception:
                pass
            continue
        th = _img_thumb(data, src.get("media_type")) if data else None
        if not th:
            it["k"], it["t"] = "x", "Imagen (no se puede ver aquí)"
            continue
        raw, w, hh = th
        if call_raw("/v1/chatimg?h=%s&w=%d&hh=%d" % (h, w, hh), raw) is not None:
            json.dump([w, hh], open(mark, "w"))
            it["w"], it["hh"] = w, hh
        else:
            it["k"], it["t"] = "x", "Imagen"
    body = {"sid": sid, "items": items}
    while len(json.dumps(body, ensure_ascii=False).encode()) > 28000 and len(items) > 4:
        items.pop(0)
    sig = hashlib.sha1(json.dumps(items, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    sf = os.path.join(d, re.sub(r"[^0-9a-zA-Z-]", "", sid)[:60])
    try:
        if open(sf).read() == sig:
            return
    except Exception:
        pass
    if call("/v1/chat", body, timeout=8) is not None:
        open(sf, "w").write(sig)

def call_raw(path, data, timeout=20):
    tok, relay = conf()
    if not tok:
        return None
    r = urllib.request.Request(relay + path, data=data, method="POST",
                               headers={"Authorization": "Bearer " + tok, "Content-Type": "application/octet-stream", "User-Agent": "orbit-claude-plugin/1"})
    try:
        return json.loads(urllib.request.urlopen(r, timeout=timeout).read() or b"{}")
    except Exception:
        return None
