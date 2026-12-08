#!/usr/bin/env python3
"""Cuando Claude te pregunta algo con opciones (AskUserQuestion), sale en ORBIT y eliges tocando.
Espera unos segundos (ORBIT_ASK_WAIT, 8 s de serie): si en ese rato tocas la pregunta en ORBIT, espera a
que elijas; si no, sale en el terminal como siempre (y en ORBIT se quita)."""
import json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import call, folder_key, conf, read_tail, title_of, name_for

try:
    ev = json.load(sys.stdin)
except Exception:
    sys.exit(0)
if not conf()[0] or ev.get("tool_name") != "AskUserQuestion":
    sys.exit(0)
ti = ev.get("tool_input") or {}
qs = []
for q in (ti.get("questions") or [])[:4]:
    opts = [str(o.get("label") if isinstance(o, dict) else o) for o in (q.get("options") or [])][:4]
    if q.get("question") and opts:
        qs.append({"q": str(q["question"])[:200], "o": [o[:40] for o in opts]})
if not qs:
    sys.exit(0)
cwd = ev.get("cwd") or os.getcwd()
sid = ev.get("session_id") or folder_key(cwd)
r = call("/v1/ask", {"sid": sid, "c": folder_key(cwd), "qs": qs, "n": name_for(cwd, title_of(read_tail(ev.get("transcript_path"), 60000)))})
if not r or not r.get("rid") or not r.get("delivered"):
    sys.exit(0)  # ORBIT no esta: como siempre
rid = r["rid"]
try:
    wait = max(3, min(600, int(os.environ.get("ORBIT_ASK_WAIT", "8"))))
except ValueError:
    wait = 8
end = time.time() + wait
ans, held = None, False
while time.time() < end:
    a = call("/v1/askwait?rid=" + rid + ("&h=1" if held else ""), timeout=max(5, min(30, end - time.time() + 3)))
    if a is None:
        time.sleep(2)
        continue
    if a.get("gone"):
        break
    if a.get("ans"):
        ans = a["ans"]
        break
    if a.get("hold") and not held:  # la estas mirando en ORBIT: espera a que elijas
        held = True
        end = time.time() + 600
if not ans:
    call("/v1/ask", {"done": rid})
if not ans or ans.get("pc") or not ans.get("a"):
    sys.exit(0)  # se contesta en el terminal
lines = []
for q, a in zip(qs, ans["a"]):
    lines.append("«" + q["q"] + "» → «" + str(a) + "»")
reason = ("El usuario ya ha contestado desde su ORBIT (no hace falta volver a preguntar). Sus respuestas: "
          + "; ".join(lines) + ". Sigue con eso.")
print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                         "permissionDecisionReason": reason}}, ensure_ascii=False))
