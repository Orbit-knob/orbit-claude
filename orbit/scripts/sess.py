#!/usr/bin/env python3
"""Cuenta a ORBIT que hace esta sesion de Claude Code (lo llaman los hooks, en segundo plano).
Manda: nombre, estado, una frase corta y, al terminar, la respuesta (para leerla o escucharla en ORBIT)."""
import json, os, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import send_chat, CACHE, call, folder_key, short, clean, tool_text, read_tail, title_of, name_for, last_reply, mark_hooked, conf

try:
    ev = json.load(sys.stdin)
except Exception:
    sys.exit(0)
if not conf()[0]:
    sys.exit(0)
name = ev.get("hook_event_name", "")
cwd = ev.get("cwd") or os.getcwd()
sid = ev.get("session_id") or folder_key(cwd)
lines = read_tail(ev.get("transcript_path")) if name in ("SessionStart", "Stop", "Notification", "UserPromptSubmit") else []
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
    s, t = "trabajando", tool_text(ev.get("tool_name", ""), ev.get("tool_input"))
elif name == "Notification":
    m = str(ev.get("message", ""))
    nt = ev.get("notification_type", "")
    s = "permiso" if nt == "permission_prompt" or "permission" in m.lower() else "esperando"
    if "waiting for your input" in m:
        t = "Te está esperando"
    elif "permission to use" in m:
        t = "Pide permiso para usar " + m.split("permission to use", 1)[1].strip()
    else:
        t = short(m)
elif name == "Stop":
    r = ev.get("last_assistant_message") or last_reply(lines)
    s, t, f = "listo", short(r), clean(r)
elif name == "SessionEnd":
    s = "end"
if not s:
    sys.exit(0)
mark_hooked(sid)
body = {"sid": sid, "s": s, "t": t, "c": folder_key(cwd)}
title = title_of(lines) if lines else ""
if title or name != "PreToolUse":
    body["n"] = name_for(cwd, title)
else:  # sin leer el archivo (va rapido): el nombre que ya tenia
    body["n"] = name_for(cwd, title_of(read_tail(ev.get("transcript_path"), 60000)))
if f:
    body["f"] = f
call("/v1/sess", body, timeout=4)
# la conversacion (como en /rc); mientras trabaja, como mucho cada 6 s
try:
    st = os.path.join(CACHE, "chat", "t-" + "".join(ch for ch in sid if ch.isalnum() or ch == "-")[:60])
    if name != "PreToolUse" or not os.path.exists(st) or time.time() - os.path.getmtime(st) > 6:
        os.makedirs(os.path.dirname(st), exist_ok=True)
        open(st, "w").close()
        send_chat(sid, lines or read_tail(ev.get("transcript_path")))
except Exception:
    pass
