"""Lo comun de los scripts de ORBIT: ajustes, envio al puente y lectura de las conversaciones."""
import time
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

# ---- nada de comandos, rutas ni codigo en la pantalla de ORBIT: frases que se entienden ----
_PATH = re.compile(r"(?<![\w:])(?:~|\.{1,2})?/(?:[\w.@+-]+/)+([\w.@+-]*)")
_CODEY = re.compile(r"[|&;$<>{}\\=`]|\s--?\w|^\s*(cd|ls|cat|git|sudo|python3?|bash|sh|curl|grep|sed|awk|ssh|rm|cp|mv|docker|npm|pip|make|echo|export|timeout)\s")

def is_human(t):
    """Una frase normal (no un comando ni una ruta)."""
    t = str(t or "").strip()
    return bool(t) and len(t) <= 140 and not _CODEY.search(t) and not _PATH.search(t) and " " in t

def no_paths(t):
    """Las rutas se quedan en el nombre del archivo."""
    return _PATH.sub(lambda m: m.group(1) or "una carpeta", str(t or ""))

def _inline(m):
    x = m.group(1).strip()
    if _PATH.fullmatch(x) or (("/" in x) and " " not in x):
        return os.path.basename(x.rstrip("/")) or "una carpeta"
    if len(x) <= 40 and not _CODEY.search(x):
        return x
    return "(código)"

def prose(t, n=1500):
    """Lo que escribe Claude, para leerlo en ORBIT: sin bloques de codigo, sin rutas, sin marcas; las tablas, en lineas."""
    t = str(t or "")
    t = re.sub(r"```.*?(```|\Z)", "\n(código)\n", t, flags=re.S)
    t = re.sub(r"`([^`\n]*)`", _inline, t)
    out = []
    for ln in t.split("\n"):
        s = ln.strip()
        if s.startswith("|"):
            cells = [c.strip() for c in s.strip("|").split("|")]
            if all(re.fullmatch(r":?-{2,}:?", c or "--") for c in cells):
                continue
            ln = " · ".join(c for c in cells if c)
        ln = re.sub(r"^(\s*)[-*] ", "\\1• ", ln)
        ln = re.sub(r"^#{1,6} ", "", ln)
        out.append(ln.rstrip())
    t = "\n".join(out).replace("**", "").replace("__", "")
    t = re.sub(r"\[([^\]]+)\]\((?:https?://)?[^)]*\)", r"\1", t)
    t = re.sub(r"https?://(?:www\.)?([\w.-]+)\S*", r"\1", t)
    t = no_paths(t)
    t = re.sub(r"[ \t]{2,}", " ", t)
    t = re.sub(r"\n{3,}", "\n\n", t).strip()
    t = re.sub(r"(\n?\(código\)\n?){2,}", "\n(código)\n", t).strip()
    return t if len(t) <= n else t[: n - 1].rstrip() + "…"

def short_prose(t, n=160):
    t = " ".join(prose(t, 4000).split())
    return t if len(t) <= n else t[: n - 1] + "…"

def _fname(ti):
    return os.path.basename(str(ti.get("file_path") or ti.get("path") or ti.get("notebook_path") or "").rstrip("/"))

def tool_kind(tn):
    if tn in ("Edit", "MultiEdit", "Write", "NotebookEdit"):
        return "edit"
    if tn in ("Read", "NotebookRead"):
        return "read"
    if tn in ("Bash", "bash", "BashOutput", "KillShell", "KillBash", "Monitor", "TaskStop"):
        return "cmd"
    if tn in ("Grep", "Glob", "LS", "ToolSearch"):
        return "find"
    if tn in ("WebFetch", "WebSearch"):
        return "web"
    if tn in ("Task", "Agent", "SendMessage", "ListAgents"):
        return "agent"
    if tn == "AskUserQuestion":
        return "ask"
    if tn == "SendUserFile":
        return "file"
    if tn in ("TodoWrite", "TaskCreate", "TaskUpdate", "TaskList"):
        return "plan"
    return "other"

def tool_text(tn, ti):
    """Lo que esta haciendo ahora (una frase; nunca el comando ni la ruta)."""
    ti = ti if isinstance(ti, dict) else {}
    k = tool_kind(tn)
    f = _fname(ti)
    if k == "edit":
        return "Editando " + (f or "un archivo")
    if k == "read":
        return "Leyendo " + (f or "un archivo")
    if k == "cmd":  # la descripcion que pone Claude se lee mejor que el comando (si es una frase)
        d = " ".join(str(ti.get("description") or "").split())
        return d[:120] if tn in ("Bash", "bash") and is_human(d) else "Ejecutando un comando"
    if k == "find":
        return "Buscando en los archivos"
    if k == "web":
        return "Mirando en internet"
    if k == "agent":
        d = " ".join(str(ti.get("description") or ti.get("summary") or "").split())
        return ("Con un ayudante: " + d[:80]) if is_human(d) else "Trabajando con un ayudante"
    if k == "ask":
        return "Te hace una pregunta"
    if k == "file":
        return "Te envía un archivo"
    if k == "plan":
        return "Organizando las tareas"
    return "Usando una herramienta"

def _n(n, uno, varios):
    return uno if n == 1 else varios % n

def tools_line(tools):
    """Varias herramientas seguidas en una linea, como en /rc: 'Ejecutó 3 comandos, leyó un archivo'."""
    c, edited = {}, []
    for tn, ti in tools:
        k = tool_kind(tn)
        c[k] = c.get(k, 0) + 1
        if k == "edit":
            f = _fname(ti if isinstance(ti, dict) else {})
            if f and f not in edited:
                edited.append(f)
    parts = []
    if c.get("cmd"):
        parts.append(_n(c["cmd"], "ejecutó un comando", "ejecutó %d comandos"))
    if c.get("read"):
        parts.append(_n(c["read"], "leyó un archivo", "leyó %d archivos"))
    if c.get("edit"):
        parts.append("editó " + edited[0] if len(edited) == 1 else _n(max(len(edited), 1), "editó un archivo", "editó %d archivos"))
    if c.get("find"):
        parts.append("buscó en los archivos")
    if c.get("web"):
        parts.append("miró en internet")
    if c.get("agent"):
        parts.append(_n(c["agent"], "usó un ayudante", "usó %d ayudantes"))
    if c.get("plan"):
        parts.append("organizó las tareas")
    if c.get("ask"):
        parts.append("te hizo una pregunta")
    if c.get("other"):
        parts.append(_n(c["other"], "usó una herramienta", "usó %d herramientas"))
    t = ", ".join(parts[:4])
    return t[:1].upper() + t[1:]

def read_tail(path, size=400000):
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - size))
            return f.read().decode("utf-8", "replace").splitlines()[1:]
    except Exception:
        return []

def read_events(path, texts=150, max_bytes=64 << 20):
    """Lee la conversacion desde el final, a trozos, hasta tener bastantes mensajes (los archivos pesan cientos
    de megas y casi todo son registros internos e imagenes). -> (objetos user/assistant en orden, titulo)"""
    objs, title, ctitle, got = [], "", "", 0
    try:
        f = open(path, "rb")
    except Exception:
        return [], ""
    with f:
        f.seek(0, 2)
        pos = f.tell()
        rest = b""
        read = 0
        while pos > 0 and got < texts and read < max_bytes:
            n = min(1 << 20, pos)
            pos -= n
            f.seek(pos)
            buf = f.read(n) + rest
            read += n
            parts = buf.split(b"\n")
            rest = parts[0] if pos > 0 else b""
            for ln in reversed(parts[1:] if pos > 0 else parts):
                if len(ln) < 20:
                    continue
                if ln.startswith(b'{"type":"'):
                    if not ctitle and ln.startswith(b'{"type":"custom-title"'):
                        try:
                            ctitle = json.loads(ln).get("customTitle") or ""
                        except Exception:
                            pass
                    elif not title and (ln.startswith(b'{"type":"ai-title"') or ln.startswith(b'{"type":"summary"')):
                        try:
                            o = json.loads(ln)
                            title = o.get("aiTitle") or o.get("summary") or ""
                        except Exception:
                            pass
                    if not (ln.startswith(b'{"type":"user"') or ln.startswith(b'{"type":"assistant"')) and b'"queued_command"' not in ln:
                        continue
                elif b'"type":"user"' not in ln and b'"type":"assistant"' not in ln and b'"queued_command"' not in ln:
                    continue
                try:
                    o = json.loads(ln)
                except Exception:
                    continue
                at = o.get("attachment") if o.get("type") == "attachment" else None
                if isinstance(at, dict):  # lo que mandas mientras Claude trabaja (desde ORBIT o escrito): tambien es tuyo
                    pr = at.get("prompt") if at.get("type") == "queued_command" else None
                    if not isinstance(pr, str) or not pr.strip():
                        continue
                    o = {"type": "user", "message": {"role": "user", "content": pr}, "timestamp": o.get("timestamp")}
                c0 = (o.get("message") or {}).get("content")
                orbit_msg = isinstance(c0, str) and c0.startswith('<channel source="plugin:orbit')  # lo que mandas desde ORBIT (va como meta)
                if o.get("type") not in ("user", "assistant") or o.get("isSidechain") or (o.get("isMeta") and not orbit_msg) or o.get("isCompactSummary"):
                    continue
                objs.append(o)
                c = (o.get("message") or {}).get("content")
                if isinstance(c, str):
                    got += not c.startswith("<") or c.startswith("<channel")
                elif isinstance(c, list) and any(isinstance(x, dict) and x.get("type") == "text" for x in c):
                    got += 1
    objs.reverse()
    return objs, (ctitle or title)

def title_of(lines):  # el titulo que Claude Code pone a la conversacion
    for key in ('"custom-title"', '"ai-title"', '"summary"'):
        for ln in reversed(lines):
            if key in ln[:40]:
                try:
                    o = json.loads(ln)
                    t = o.get("customTitle") or o.get("aiTitle") or (o.get("summary") if o.get("type") == "summary" else None)
                    if t:
                        return t
                except Exception:
                    pass
    return ""

def name_for(cwd, title=""):
    base = title or os.path.basename(str(cwd).rstrip("/\\")) or "Claude Code"
    return short(base, 47 - len(HOST) - 3).rstrip("…") + " · " + HOST

def last_reply(objs):  # lo ultimo que dijo Claude (objs: de read_events, o lineas sin leer)
    for o in reversed(objs):
        if isinstance(o, str):
            try:
                o = json.loads(o)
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

# ---- la conversacion para verla en ORBIT como en /rc: tus mensajes, lo que dice Claude, lo que hace, y las fotos y videos ----
VIDEO_EXT = (".mp4", ".mov", ".webm", ".mkv", ".avi", ".m4v", ".gif")
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp", ".bmp")

def _thumb(src, video=False):
    """Miniatura RGB565 (max 240 px) de un archivo de imagen, o del primer segundo de un video: (bytes, w, h) o None."""
    import shutil, subprocess, tempfile
    ff = shutil.which("ffmpeg")
    if not ff:
        return None
    try:
        with tempfile.TemporaryDirectory() as d:
            png = os.path.join(d, "o.png")
            vf = "scale=240:240:force_original_aspect_ratio=decrease:flags=lanczos,scale=trunc(iw/2)*2:trunc(ih/2)*2,unsharp=3:3:0.6"
            pr = None
            for ss in (["-ss", "1"], []) if video else ([],):
                pr = subprocess.run([ff, "-v", "error", "-y"] + ss + ["-i", src, "-vf", vf, "-frames:v", "1", "-f", "image2", "-c:v", "png", png],
                                    capture_output=True, timeout=40)
                if not pr.returncode and os.path.exists(png):
                    break
            if pr is None or pr.returncode or not os.path.exists(png):
                return None
            raw = subprocess.run([ff, "-v", "error", "-i", png, "-f", "rawvideo", "-pix_fmt", "rgb565le", "-"], capture_output=True, timeout=30)
            hd = open(png, "rb").read(24)
            w, h = int.from_bytes(hd[16:20], "big"), int.from_bytes(hd[20:24], "big")
            if raw.returncode or len(raw.stdout) != w * h * 2 or w < 2 or h < 2:
                return None
            return raw.stdout, w, h
    except Exception:
        return None

def _img_thumb(b64, mt=None):
    """Lo mismo, de una imagen que va dentro de la conversacion (base64)."""
    import base64, tempfile
    try:
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "i")
            open(src, "wb").write(base64.b64decode(b64))
            return _thumb(src)
    except Exception:
        return None

DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]

def limit_text(at, kind=""):
    """'Límite alcanzado · se renueva a las 23:20' (hora de España) a partir de cuando se renueva (segundos Unix)."""
    import datetime
    try:
        from zoneinfo import ZoneInfo
        tz = ZoneInfo("Europe/Madrid")
    except Exception:
        tz = None
    d = datetime.datetime.fromtimestamp(float(at), tz)
    now = datetime.datetime.now(tz)
    head = "Límite semanal alcanzado" if kind in ("seven_day", "weekly") or "seven_day" in str(kind) else "Límite alcanzado"
    hm = "%d:%02d" % (d.hour, d.minute)
    art = "a la" if d.hour == 1 else "a las"
    days = (d.date() - now.date()).days
    if days <= 0:
        when = "%s %s" % (art, hm)
    elif days == 1:
        when = "mañana %s %s" % (art, hm)
    elif days < 7:
        when = "el %s %s %s" % (DIAS[d.weekday()], art, hm)
    else:
        when = "el %d/%d %s %s" % (d.day, d.month, art, hm)
    return "%s · se renueva %s" % (head, when)

def limit_once(text):
    """True la primera vez que se va a avisar de este limite (el hook y el vigilante comparten la marca)."""
    d = os.path.join(CACHE, "limit")
    try:
        os.makedirs(d, exist_ok=True)
        for fn in os.listdir(d):
            fp = os.path.join(d, fn)
            if time.time() - os.path.getmtime(fp) > 86400:
                os.remove(fp)
        mark = os.path.join(d, hashlib.sha1(str(text).encode()).hexdigest()[:16])
        if os.path.exists(mark):
            return False
        open(mark, "w").close()
    except Exception:
        pass
    return True

def limit_of(objs):
    """Si la sesion se ha quedado parada por el limite de uso (lo ultimo es ese error y aun no se ha renovado):
    {'at': segundos Unix en que se renueva, 'k': 'five_hour'|'seven_day', 't': texto}. Si no, None."""
    for o in reversed(objs or []):
        if not isinstance(o, dict) or o.get("type") not in ("user", "assistant") or o.get("isMeta") or o.get("isSidechain"):
            continue
        if o.get("type") == "assistant" and o.get("isApiErrorMessage") and o.get("error") == "rate_limit":
            q = o.get("quotaLimits") or (o.get("apiErrorParams") or {}).get("rate_limit_info") or {}
            try:
                at = float(q.get("resetsAt") or 0)
            except Exception:
                at = 0
            if at > time.time():
                k = str(q.get("rateLimitType") or "")
                return {"at": int(at), "k": k, "t": limit_text(at, k)}
        return None
    return None

def limit_from_text(txt):
    """Lo mismo cuando solo se tiene la frase ("You've hit your 5-hour limit · resets 10:20pm (UTC)"): texto en espanol o None."""
    import datetime
    m = re.search(r"hit your ([\w -]+?) limit\b.*?resets\s+(?:([A-Z][a-z]{2})\s+(\d{1,2}),\s*)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)\s*\(UTC\)", str(txt or ""))
    if not m:
        return None
    kind = "seven_day" if "week" in m.group(1) else "five_hour"
    h = int(m.group(4)) % 12 + (12 if m.group(6) == "pm" else 0)
    mi = int(m.group(5) or 0)
    now = datetime.datetime.now(datetime.timezone.utc)
    d = now.replace(hour=h, minute=mi, second=0, microsecond=0)
    if m.group(2):
        MES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
        try:
            d = d.replace(month=MES.index(m.group(2)) + 1, day=int(m.group(3)))
            if d < now - datetime.timedelta(days=2):
                d = d.replace(year=d.year + 1)
        except Exception:
            return None
    elif d < now:
        d += datetime.timedelta(days=1)
    return limit_text(d.timestamp(), kind)

def chat_items(objs, maxn=80):
    """Lo ultimo de la conversacion, en orden: [{k:'u'|'a'|'x', t} | {k:'i', img|file, me, v, n}]"""
    out = []
    tools = []

    def flush():
        if tools:
            t = tools_line(tools)
            if t:
                out.append({"k": "x", "t": t})
            tools.clear()

    for o in objs:
        if isinstance(o, str):
            try:
                o = json.loads(o)
            except Exception:
                continue
        ty = o.get("type")
        c0 = (o.get("message") or {}).get("content")
        orbit_msg = ty == "user" and isinstance(c0, str) and c0.startswith('<channel source="plugin:orbit')  # (va marcado como meta)
        if ty not in ("user", "assistant") or (o.get("isMeta") and not orbit_msg) or o.get("isSidechain") or o.get("isCompactSummary"):
            continue
        c = (o.get("message") or {}).get("content")
        if ty == "user":
            blocks = [{"type": "text", "text": c}] if isinstance(c, str) else (c or [])
            for x in blocks:
                if not isinstance(x, dict):
                    continue
                if x.get("type") == "text":
                    tx = str(x.get("text") or "").strip()
                    m = re.match(r'<channel source="[^"]*orbit[^"]*"[^>]*>\s*(.*?)\s*</channel>', tx, re.S)
                    if m:  # lo que dictas o escribes en ORBIT tambien es tuyo: se ve como mensaje
                        tx = m.group(1)
                    if not tx or tx.startswith("<"):
                        continue
                    flush()
                    if tx.startswith("[Request interrupted"):
                        out.append({"k": "x", "t": "Lo paraste"})
                    else:
                        out.append({"k": "u", "t": clean(tx, 600)})
                elif x.get("type") == "image":
                    flush()
                    out.append({"k": "i", "img": x.get("source") or {}, "me": True})
                elif x.get("type") == "tool_result" and isinstance(x.get("content"), list):
                    # una imagen que Claude abre (captura, foto...): en /rc se ve, asi que en ORBIT tambien
                    for y in x["content"][:2]:
                        if isinstance(y, dict) and y.get("type") == "image" and (y.get("source") or {}).get("type") == "base64":
                            flush()
                            out.append({"k": "i", "img": y.get("source"), "me": False})
        elif o.get("isApiErrorMessage"):  # un error del servicio (p. ej. el limite de uso): dicho en claro
            flush()
            tx = " ".join(str(x.get("text") or "") for x in (c if isinstance(c, list) else []) if isinstance(x, dict))
            lim = None
            if o.get("error") == "rate_limit":
                q = o.get("quotaLimits") or {}
                try:
                    lim = limit_text(float(q["resetsAt"]), str(q.get("rateLimitType") or "")) if q.get("resetsAt") else limit_from_text(tx)
                except Exception:
                    lim = limit_from_text(tx)
            out.append({"k": "x", "t": lim or "Se paró por un error del servicio"})
        else:
            for x in c if isinstance(c, list) else []:
                if not isinstance(x, dict):
                    continue
                if x.get("type") == "text" and str(x.get("text") or "").strip():
                    t = prose(x["text"], 1500)
                    if t:
                        flush()
                        out.append({"k": "a", "t": t})
                elif x.get("type") == "tool_use":
                    ti = x.get("input") if isinstance(x.get("input"), dict) else {}
                    if x.get("name") == "SendUserFile":  # lo que te manda: fotos y videos, con su pie
                        flush()
                        cap = prose(ti.get("caption"), 400)
                        if cap:
                            out.append({"k": "a", "t": cap})
                        for p in (ti.get("files") or [])[:6]:
                            out.append({"k": "i", "file": str(p)})
                    else:
                        tools.append((x.get("name", ""), ti))
    flush()
    return out[-maxn:]

def _mark(h):
    return os.path.join(CACHE, "chat", "img-" + h)

# en grande: hasta 1280 px (ORBIT la encaja en pantalla y, al hacer zoom, usa el detalle de verdad)
FIT = "scale='min(1280,iw)':'min(1280,ih)':force_original_aspect_ratio=decrease:flags=lanczos,scale=trunc(iw/16)*16:trunc(ih/16)*16"

def _keep_full(h, src):
    """Guarda la imagen a 466 px (JPEG) para verla en grande en ORBIT aunque el original ya no este."""
    import shutil, subprocess
    ff = shutil.which("ffmpeg")
    if not ff:
        return
    try:
        subprocess.run([ff, "-v", "error", "-y", "-i", src, "-vf", FIT, "-frames:v", "1", "-q:v", "2", "-pix_fmt", "yuvj420p",
                        os.path.join(CACHE, "chat", "fullhd-" + h + ".jpg")], capture_output=True, timeout=40)
    except Exception:
        pass

def big_media(h):
    """Para verlo en grande en ORBIT: (bytes, 'img'|'vid', nombre) o None. Imagen: JPEG de 466 px. Video: AVI MJPEG sin sonido."""
    import shutil, subprocess, tempfile
    h = re.sub(r"[^0-9a-f]", "", str(h))[:16]
    d = os.path.join(CACHE, "chat")
    path = ""
    try:
        path = open(os.path.join(d, "src-" + h)).read()
    except Exception:
        pass
    name = os.path.basename(path)[:40]
    full = os.path.join(d, "fullhd-" + h + ".jpg")
    if os.path.splitext(path)[1].lower() not in VIDEO_EXT:
        if not os.path.exists(full) and path and os.path.exists(path):
            _keep_full(h, path)
        if not os.path.exists(full):  # de antes (a 466 px)
            full = os.path.join(d, "full-" + h + ".jpg")
        return (open(full, "rb").read(), "img", name) if os.path.exists(full) else None
    avi = os.path.join(d, "big-" + h + ".avi")
    if not os.path.exists(avi) and not make_video(h):
        return None
    return open(avi, "rb").read(), "vid", name

VFIT = "scale=416:416:force_original_aspect_ratio=decrease,scale=trunc(iw/16)*16:trunc(ih/16)*16"

def make_video(h):
    """Deja el video listo para ORBIT (chat/big-<h>.avi): pequeno y ligero para su wifi (416 px, 15 fps, MJPEG) con el
    sonido en MP3. Se hace en cuanto aparece en la conversacion: al tocarlo ya esta."""
    import shutil, subprocess
    h = re.sub(r"[^0-9a-f]", "", str(h))[:16]
    d = os.path.join(CACHE, "chat")
    avi = os.path.join(d, "big-" + h + ".avi")
    if os.path.exists(avi):
        return True
    try:
        path = open(os.path.join(d, "src-" + h)).read()
    except Exception:
        return False
    ff = shutil.which("ffmpeg")
    if not ff or not os.path.exists(path):
        return False
    tmp = avi + ".%d.tmp" % os.getpid()
    try:
        for secs, fps, q in ((90, 15, 13), (90, 15, 18), (60, 12, 22), (45, 10, 26)):
            for audio in (["-c:a", "libmp3lame", "-b:a", "64k", "-ar", "22050", "-ac", "1", "-af", "loudnorm=I=-18:TP=-3"], ["-an"]):
                pr = subprocess.run([ff, "-v", "error", "-y", "-i", path, "-t", str(secs), "-vf", "fps=%d,%s" % (fps, VFIT),
                                     "-c:v", "mjpeg", "-q:v", str(q), "-pix_fmt", "yuvj420p"] + audio + ["-f", "avi", tmp], capture_output=True, timeout=600)
                if not pr.returncode:
                    break
            if pr.returncode:
                return False
            dur = 0.0
            try:
                dur = float(subprocess.run([shutil.which("ffprobe") or "ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", tmp],
                                           capture_output=True, timeout=30).stdout.decode().strip() or 0)
            except Exception:
                pass
            size = os.path.getsize(tmp)
            if size < 7.5e6 and (not dur or size / dur < 125000):  # que quepa y que el wifi pueda con el
                os.replace(tmp, avi)
                return True
        if os.path.exists(tmp) and os.path.getsize(tmp) < 7.5e6:
            os.replace(tmp, avi)
            return True
        return False
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)

def prepare_videos():
    """Convierte ya los videos recientes de las conversaciones (y borra los convertidos de hace mas de un dia)."""
    d = os.path.join(CACHE, "chat")
    try:
        names = os.listdir(d)
    except Exception:
        return
    now = time.time()
    for fn in names:
        fp = os.path.join(d, fn)
        try:
            if fn.startswith("big-") and now - os.path.getmtime(fp) > 86400:
                os.remove(fp)
            elif fn.startswith("src-") and now - os.path.getmtime(fp) < 6 * 3600:
                if os.path.splitext(open(fp).read())[1].lower() in VIDEO_EXT:
                    make_video(fn[4:])
        except Exception:
            pass

def send_big(h):
    """ORBIT ha pedido ver esto en grande: se convierte y se manda (sale solo en su pantalla)."""
    from urllib.parse import quote
    try:
        m = big_media(h)
    except Exception:
        m = None
    if not m:
        call("/v1/event", {"t": "Claude", "m": "Ese archivo ya no está en el ordenador", "k": "test"})
        return False
    data, kind, name = m
    return call_raw("/v1/media?k=%s&n=%s" % (kind, quote(name)), data, timeout=120) is not None

def context_of(objs):
    """Cuanto lleva gastado de su ventana de contexto: {'p': tanto por ciento, 'm': modelo} o None.
    Los tokens salen del ultimo mensaje de Claude; el tamano de la ventana, del catalogo de modelos que guarda
    Claude Code en este ordenador (no se supone: si no esta, no se manda)."""
    import glob
    for o in reversed(objs):
        if isinstance(o, dict) and o.get("type") == "assistant":
            m = o.get("message") or {}
            u = m.get("usage") or {}
            used = sum(int(u.get(k) or 0) for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
            model = str(m.get("model") or "")
            if not used or not model or model.startswith("<"):
                continue
            base = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
            files = [f for f in glob.glob(os.path.join(base, "cache", "model-catalog", "*-cc.json"))]
            for fp in sorted(files, key=lambda f: -os.path.getmtime(f)):
                try:
                    for e in json.load(open(fp))["catalog"]["config"]["models"]:
                        if e.get("id") == model and int(e["runtime"]["max_input_tokens"]) > 0:
                            return {"p": min(100, round(used * 100 / int(e["runtime"]["max_input_tokens"]))),
                                    "m": str(e.get("short_name") or e.get("name") or model)[:24]}
                except Exception:
                    pass
            return None
    return None

def _media_item(it):
    """Prepara una foto o un video: sube la miniatura (una vez) y deja {k:'i',h,w,hh,v,n,me}; si no se puede, una linea."""
    if "img" in it:
        src = it.pop("img")
        data = src.get("data") or ""
        if not data:
            return {"k": "x", "t": "Una imagen"}
        h = hashlib.sha1(data.encode()).hexdigest()[:16]
        make = lambda: _img_thumb(data)
        name, video, path = "", False, ""

        def keep():
            import base64, tempfile
            with tempfile.TemporaryDirectory() as td:
                open(os.path.join(td, "i"), "wb").write(base64.b64decode(data))
                _keep_full(h, os.path.join(td, "i"))
    else:
        path = it.pop("file")
        name = os.path.basename(path)
        ext = os.path.splitext(name)[1].lower()
        video = ext in VIDEO_EXT
        if not video and ext not in IMAGE_EXT:
            return {"k": "x", "t": "Te envió un archivo: " + name[:50]}
        try:
            st = os.stat(path)
            h = hashlib.sha1(("%s|%d|%d" % (path, st.st_size, int(st.st_mtime))).encode()).hexdigest()[:16]
        except Exception:
            h = ""
            for fn in os.listdir(os.path.join(CACHE, "chat")):  # ya no esta el archivo: si se subio antes, sigue saliendo
                if fn.startswith("src-"):
                    try:
                        if open(os.path.join(CACHE, "chat", fn)).read() == path:
                            h = fn[4:]
                    except Exception:
                        pass
            if not h or not os.path.exists(_mark(h)):
                return {"k": "x", "t": ("Te envió un vídeo: " if video else "Te envió una imagen: ") + name[:50]}
        make = lambda: _thumb(path, video)
        keep = (lambda: None) if video else (lambda: _keep_full(h, path))
    out = {"k": "i", "h": h, "me": bool(it.get("me"))}
    if video:
        out["v"] = 1
    if name:
        out["n"] = name[:40]
    if os.path.exists(_mark(h)):
        try:
            out["w"], out["hh"] = json.load(open(_mark(h)))
            return out
        except Exception:
            pass
    th = make()
    if not th:
        return {"k": "x", "t": ("Un vídeo: " if video else "Una imagen: ") + name[:50] if name else "Una imagen"}
    raw, w, hh = th
    if call_raw("/v1/chatimg?h=%s&w=%d&hh=%d" % (h, w, hh), raw) is None:
        return {"k": "x", "t": "Una imagen (no ha llegado a ORBIT)"}
    json.dump([w, hh], open(_mark(h), "w"))
    try:
        keep()
    except Exception:
        pass
    if path:
        open(os.path.join(CACHE, "chat", "src-" + h), "w").write(path)
    out["w"], out["hh"] = w, hh
    return out

def send_chat(sid, objs):
    """Manda la conversacion a ORBIT si ha cambiado (las fotos, una vez cada una). objs: de read_events."""
    items = chat_items(objs)
    if not items:
        return
    d = os.path.join(CACHE, "chat")
    os.makedirs(d, exist_ok=True)
    items = [_media_item(it) if it["k"] == "i" else it for it in items]
    body = {"sid": sid, "items": items}
    # historia de verdad: muchos mensajes; los de mas atras, si son muy largos, resumidos (lo ultimo va entero)
    for it in items[:-24]:
        if it.get("k") == "a" and len(it.get("t", "")) > 700:
            it["t"] = it["t"][:700].rsplit(" ", 1)[0] + "…"
    while len(json.dumps(body, ensure_ascii=False).encode()) > 88000 and len(items) > 4:
        items.pop(0)
    sig = hashlib.sha1(json.dumps(items, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    sf = os.path.join(d, re.sub(r"[^0-9a-zA-Z-]", "", sid)[:60])
    try:
        # igual que la ultima vez: no se manda (pero cada 10 min si, por si el puente la ha perdido)
        if open(sf).read() == sig and time.time() - os.path.getmtime(sf) < 600:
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
