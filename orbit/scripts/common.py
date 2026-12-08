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
