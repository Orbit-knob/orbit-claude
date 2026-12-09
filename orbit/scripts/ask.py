#!/usr/bin/env python3
"""Cuando Claude te pregunta algo con opciones (AskUserQuestion), sale en ORBIT Y en el terminal a la vez.
- Si la sesion esta en tmux: la pregunta sale en el terminal como siempre y tambien en ORBIT. Contestes donde
  contestes, el otro se entera: si eliges en ORBIT, se pulsa la opcion en el terminal; si eliges en el terminal,
  en ORBIT se quita.
- Si no esta en tmux: se contesta en ORBIT (espera hasta 10 min, ORBIT_ASK_WAIT); "En el ordenador" la pasa al
  terminal."""
import json, os, re, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, call, folder_key, conf, read_tail, title_of, name_for

def rid_file(sid):
    d = os.path.join(CACHE, "ask")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, re.sub(r"[^0-9a-zA-Z-]", "", sid)[:60])

def tmux_answer(pane, qs, ans):
    """Pulsa en el terminal las opciones elegidas en ORBIT (1, 2, 3... una por pregunta)."""
    def screen():
        return subprocess.run(["tmux", "capture-pane", "-p", "-t", pane], capture_output=True, text=True, timeout=5).stdout
    for q, a in zip(qs, ans):
        # exacta primero; si el puente la corto ("…"), la que empiece igual
        idx = next((i for i, o in enumerate(q["o"]) if o == a), None)
        if idx is None and a.endswith("…"):
            idx = next((i for i, o in enumerate(q["o"]) if o.startswith(a.rstrip("…"))), None)
        if idx is None:
            return False
        for _ in range(20):  # que la pregunta este en pantalla
            if q["q"][:30] in screen():
                break
            time.sleep(0.3)
        else:
            return False
        subprocess.run(["tmux", "send-keys", "-t", pane, str(idx + 1)], timeout=5)
        time.sleep(0.6)
    sc = screen()
    if "Submit" in sc or "Enviar" in sc:  # varias preguntas: pantalla de repaso
        subprocess.run(["tmux", "send-keys", "-t", pane, "Enter"], timeout=5)
    return True

def wait_loop(rid, qs, pane, limit):
    end = time.time() + limit
    while time.time() < end:
        a = call("/v1/askwait?rid=" + rid + "&h=1", timeout=30)
        if a is None:
            time.sleep(2)
            continue
        if a.get("gone"):
            return None
        if a.get("ans"):
            return a["ans"]
    return None

ev = None
if len(sys.argv) > 1 and sys.argv[1] == "--tmux":  # ayudante en segundo plano
    rid, pane, sid = sys.argv[2], sys.argv[3], sys.argv[4]
    qs = json.loads(sys.argv[5])
    ans = wait_loop(rid, qs, pane, 3600)
    if ans and not ans.get("pc") and ans.get("a"):
        tmux_answer(pane, qs, ans["a"])
    try:
        os.remove(rid_file(sid))
    except Exception:
        pass
    sys.exit(0)

try:
    ev = json.load(sys.stdin)
except Exception:
    sys.exit(0)
if not conf()[0] or ev.get("tool_name") != "AskUserQuestion":
    sys.exit(0)
cwd = ev.get("cwd") or os.getcwd()
sid = ev.get("session_id") or folder_key(cwd)

if ev.get("hook_event_name") == "PostToolUse":  # ya contestada (en el terminal o donde sea): fuera de ORBIT
    try:
        rid = open(rid_file(sid)).read().strip()
        os.remove(rid_file(sid))
        call("/v1/ask", {"done": rid})
    except Exception:
        pass
    sys.exit(0)

ti = ev.get("tool_input") or {}
qs = []
for q in (ti.get("questions") or [])[:4]:
    opts = [str(o.get("label") if isinstance(o, dict) else o) for o in (q.get("options") or [])][:4]
    if q.get("question") and opts:
        qs.append({"q": str(q["question"])[:200], "o": [o[:40] for o in opts]})
if not qs or any(q.get("multiSelect") for q in (ti.get("questions") or [])):
    sys.exit(0)  # varias opciones a la vez: en el terminal
r = call("/v1/ask", {"sid": sid, "c": folder_key(cwd), "qs": qs, "n": name_for(cwd, title_of(read_tail(ev.get("transcript_path"), 60000)))})
if not r or not r.get("rid") or not r.get("delivered"):
    if r and r.get("rid"):
        call("/v1/ask", {"done": r["rid"]})
    sys.exit(0)  # ORBIT no esta: como siempre
rid = r["rid"]
open(rid_file(sid), "w").write(rid)

pane = os.environ.get("TMUX_PANE")
if pane:  # en los dos sitios a la vez: el terminal sigue normal y un ayudante espera a ORBIT
    subprocess.Popen([sys.executable, os.path.abspath(__file__), "--tmux", rid, pane, sid, json.dumps(qs)],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    sys.exit(0)

try:
    wait = max(10, min(600, int(os.environ.get("ORBIT_ASK_WAIT", "600"))))
except ValueError:
    wait = 600
ans = wait_loop(rid, qs, None, wait)
try:
    os.remove(rid_file(sid))
except Exception:
    pass
if not ans:
    call("/v1/ask", {"done": rid})
if not ans or ans.get("pc") or not ans.get("a"):
    sys.exit(0)  # se contesta en el terminal
lines = ["«" + q["q"] + "» → «" + str(a) + "»" for q, a in zip(qs, ans["a"])]
reason = ("El usuario ya ha contestado desde su ORBIT (no hace falta volver a preguntar). Sus respuestas: "
          + "; ".join(lines) + ". Sigue con eso.")
print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                         "permissionDecisionReason": reason}}, ensure_ascii=False))
