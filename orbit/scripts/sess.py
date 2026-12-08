#!/usr/bin/env python3
"""Cuenta a ORBIT que hace esta sesion de Claude Code (lo llaman los hooks, en segundo plano).
Manda: nombre, estado, una frase corta y, al terminar, la respuesta (para leerla o escucharla en ORBIT)."""
import json, os, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import limit_of, limit_from_text, send_chat, CACHE, call, folder_key, short, prose, short_prose, tool_text, read_events, name_for, last_reply, mark_hooked, conf, context_of

try:
    ev = json.load(sys.stdin)
except Exception:
    sys.exit(0)
if not conf()[0]:
    sys.exit(0)
name = ev.get("hook_event_name", "")
cwd = ev.get("cwd") or os.getcwd()
sid = ev.get("session_id") or folder_key(cwd)
tp = ev.get("transcript_path")
safe = "".join(ch for ch in sid if ch.isalnum() or ch == "-")[:60]
st = os.path.join(CACHE, "chat", "t-" + safe)
tf = os.path.join(CACHE, "chat", "title-" + safe)
# mientras trabaja, la conversacion se lee (y se manda) como mucho cada 6 s
due = name != "PreToolUse" or not os.path.exists(st) or time.time() - os.path.getmtime(st) > 6
objs, title = read_events(tp) if tp and due and name != "SessionEnd" else ([], "")
try:
    os.makedirs(os.path.dirname(st), exist_ok=True)
    if title:
        open(tf, "w").write(title)
    else:
        title = open(tf).read()
except Exception:
    pass
s, t, f = None, "", ""
if name == "SessionStart":
    s = "abierta"
    # el vigilante: hace que salgan tambien las sesiones abiertas sin el plugin (y las de antes)
    try:
        subprocess.Popen([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "watch.py")],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    except Exception:
        pass
elif name == "UserPromptSubmit":
    s, t = "pensando", short(ev.get("prompt"))
elif name == "PreToolUse":
    # lo que hace un ayudante (subagente) no se detalla: una sola linea
    s, t = "trabajando", ("Un ayudante está trabajando" if ev.get("agent_id") else tool_text(ev.get("tool_name", ""), ev.get("tool_input")))
elif name == "Notification":
    m = str(ev.get("message", ""))
    nt = ev.get("notification_type", "")
    s = "permiso" if nt == "permission_prompt" or "permission" in m.lower() else "esperando"
    if "waiting for your input" in m:
        t = "Te está esperando"
    elif "permission to use" in m:
        t = "Pide permiso para usar " + short_prose(m.split("permission to use", 1)[1].strip(), 40)
    else:
        t = short_prose(m)
elif name == "Stop":
    lam = ev.get("last_assistant_message")
    r = lam or last_reply(objs)
    s, t, f = "listo", short_prose(r), prose(r, 3000)
    # la respuesta nueva puede no estar aun en el archivo: se anade para que la conversacion de ORBIT la tenga ya
    if isinstance(lam, str) and lam.strip() and objs is not None and (last_reply(objs) or "").strip()[:80] != lam.strip()[:80]:
        objs = list(objs) + [{"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": lam}]}}]
    due = True
    lim = limit_of(objs) or ({"t": limit_from_text(lam)} if limit_from_text(lam) else None)
    if lim:  # no ha terminado: se ha quedado sin cupo
        s, t, f = "limite", lim["t"], ""
elif name == "SessionEnd":
    s = "end"
if not s:
    sys.exit(0)
mark_hooked(sid)
body = {"sid": sid, "s": s, "t": t, "c": folder_key(cwd), "n": name_for(cwd, title)}
if f:
    body["f"] = f
ctx = context_of(objs) if objs else None
if ctx:
    body["ctx"] = ctx
call("/v1/sess", body, timeout=4)
try:
    if due and objs:
        open(st, "w").close()
        send_chat(sid, objs)
except Exception:
    pass
