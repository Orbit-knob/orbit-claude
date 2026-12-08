#!/usr/bin/env python3
"""Cuenta a ORBIT que hace esta sesion de Claude Code (lo llaman los hooks, en segundo plano).
Manda: nombre de la carpeta, estado y una frase corta (max. 160 letras). Nada mas."""
import hashlib, json, os, sys, urllib.request

CONF = os.environ.get("ORBIT_CONF") or os.path.expanduser("~/.config/orbit/claude.json")
try:
    conf = json.load(open(CONF))
    ev = json.load(sys.stdin)
except Exception:
    sys.exit(0)
tok, relay = conf.get("token"), conf.get("relay", "https://orbit-relay.orbitrelay.workers.dev")
if not tok:
    sys.exit(0)
name = ev.get("hook_event_name", "")
cwd = ev.get("cwd") or os.getcwd()
c = hashlib.sha1(os.path.normcase(os.path.abspath(cwd)).encode()).hexdigest()[:16]

def short(t, n=160):
    t = str(t or "")
    for a in ("**", "__", "`", "### ", "## ", "# "):  # sin marcas de formato: en ORBIT se ve mejor
        t = t.replace(a, "")
    t = " ".join(t.split())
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
    return "Usando " + tn

def last_reply(path):  # lo ultimo que dijo Claude (si el aviso no lo trae)
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 200000))
            lines = f.read().decode("utf-8", "replace").splitlines()
        for ln in reversed(lines):
            try:
                o = json.loads(ln)
            except Exception:
                continue
            m = o.get("message") or {}
            if o.get("type") == "assistant" and isinstance(m.get("content"), list):
                tx = " ".join(x.get("text", "") for x in m["content"] if x.get("type") == "text").strip()
                if tx:
                    return tx
    except Exception:
        pass
    return ""

s, t = None, ""
if name == "SessionStart":
    s = "abierta"
elif name == "UserPromptSubmit":
    s, t = "pensando", short(ev.get("prompt"))
elif name == "PreToolUse":
    s, t = "trabajando", tool_text(ev.get("tool_name", ""), ev.get("tool_input"))
elif name == "Notification":
    nt = ev.get("notification_type", "")
    s = "permiso" if nt == "permission_prompt" or "permission" in str(ev.get("message", "")).lower() else "esperando"
    m = str(ev.get("message", ""))
    if "waiting for your input" in m:
        t = "Te está esperando"
    elif "permission to use" in m:
        t = "Pide permiso para usar " + m.split("permission to use", 1)[1].strip()
    else:
        t = short(m)
elif name == "Stop":
    s, t = "listo", short(ev.get("last_assistant_message") or last_reply(ev.get("transcript_path")))
elif name == "SessionEnd":
    s = "end"
if not s:
    sys.exit(0)
body = json.dumps({"sid": ev.get("session_id", c), "n": ((os.path.basename(cwd.rstrip("/\\")) or "Claude Code") + " · " + (os.environ.get("ORBIT_HOST") or __import__("socket").gethostname().split(".")[0]))[:30], "s": s, "t": t, "c": c}).encode()
try:
    r = urllib.request.Request(relay + "/v1/sess", data=body, method="POST",
                               headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json", "User-Agent": "orbit-claude-plugin/1"})
    urllib.request.urlopen(r, timeout=4).read()
except Exception:
    pass
