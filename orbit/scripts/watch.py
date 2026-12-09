#!/usr/bin/env python3
"""Vigilante de ORBIT: mira que sesiones de Claude Code hay abiertas en esta maquina (tambien las que se
abrieron antes de instalar el plugin) y le cuenta a ORBIT en que estan. Solo lee las conversaciones de
~/.claude/projects; manda el nombre, el estado y la ultima frase. Se va solo si no hay sesiones en 30 min.
Uno por usuario (con cerrojo)."""
import fcntl, glob, json, os, re, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import HOST, limit_of, limit_once, prepare_videos, send_chat, CACHE, call, conf, folder_key, short, prose, short_prose, tool_text, read_events, name_for, last_reply, context_of, send_big

PROJ = os.path.join(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude"), "projects")
os.makedirs(CACHE, exist_ok=True)
lock = open(os.path.join(CACHE, "watch.lock"), "w")
try:
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
except OSError:
    sys.exit(0)  # ya hay uno
lock.write(str(os.getpid()))
lock.flush()
UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")

def procs():
    """[(pid, cwd, args)] de las sesiones de Claude Code abiertas (no las de -p)."""
    out = []
    if os.path.isdir("/proc"):
        for p in os.listdir("/proc"):
            if not p.isdigit():
                continue
            try:
                comm = open(f"/proc/{p}/comm").read().strip()
                args = open(f"/proc/{p}/cmdline", "rb").read().decode("utf-8", "replace").split("\0")
                if comm != "claude" and not (args and os.path.basename(args[0]) == "claude") and not any("@anthropic-ai/claude-code" in a for a in args[:2]):
                    continue
                if any(a in ("-p", "--print", "-v", "--version", "-h", "--help") for a in args) or (len(args) > 1 and args[1] in ("plugin", "mcp", "config", "update", "doctor", "install")):
                    continue
                out.append((int(p), os.readlink(f"/proc/{p}/cwd"), args))
            except Exception:
                pass
    else:  # macOS
        try:
            ps = subprocess.run(["ps", "-axo", "pid=,args="], capture_output=True, text=True, timeout=5).stdout
            for ln in ps.splitlines():
                pid, _, a = ln.strip().partition(" ")
                args = a.split()
                if not args or os.path.basename(args[0]) != "claude" or any(x in ("-p", "--print") for x in args):
                    continue
                cw = subprocess.run(["lsof", "-a", "-p", pid, "-d", "cwd", "-Fn"], capture_output=True, text=True, timeout=5).stdout
                cwd = next((x[1:] for x in cw.splitlines() if x.startswith("n")), None)
                if cwd:
                    out.append((int(pid), cwd, args))
        except Exception:
            pass
    return out

SESS = os.path.join(os.path.dirname(PROJ), "sessions")

STATUS = {}
BG = "Trabajando en segundo plano"

def sessions_exact():
    """Claude Code deja ~/.claude/sessions/<pid>.json con el id de la sesion: lo fiable (no se repiten)."""
    res = {}
    for fp in glob.glob(os.path.join(SESS, "*.json")):
        try:
            o = json.load(open(fp))
            pid, sid = int(o.get("pid")), str(o.get("sessionId") or "")
            if o.get("kind", "interactive") != "interactive" or not UUID.match(sid):
                continue
            st = open(f"/proc/{pid}/stat").read()
            if o.get("procStart") is not None and str(o["procStart"]) != st.rsplit(")", 1)[1].split()[19]:
                continue  # ese pid ya es de otro proceso
            f = glob.glob(os.path.join(PROJ, "*", sid + ".jsonl"))
            if f:
                res[sid] = (o.get("cwd") or os.readlink(f"/proc/{pid}/cwd"), f[0])
                STATUS[sid] = str(o.get("status") or "")  # busy / idle: lo que dice el propio Claude Code
        except Exception:
            pass
    return res

def sessions():
    """{sid: (cwd, ruta)} de las sesiones vivas."""
    if os.path.isdir(SESS) and os.path.isdir("/proc"):
        return sessions_exact()
    by = {}
    for pid, cwd, args in procs():
        by.setdefault(cwd, []).append(args)
    res = {}
    now = time.time()
    for cwd, lst in by.items():
        d = os.path.join(PROJ, re.sub(r"[^A-Za-z0-9]", "-", cwd))
        files = sorted(glob.glob(os.path.join(d, "*.jsonl")), key=lambda f: -os.path.getmtime(f))
        files = [f for f in files if now - os.path.getmtime(f) < 14 * 86400]
        want = []
        for args in lst:  # --resume <id>: esa
            for i, a in enumerate(args):
                if a in ("--resume", "-r") and i + 1 < len(args) and UUID.match(args[i + 1]):
                    want.append(os.path.join(d, args[i + 1] + ".jsonl"))
        for f in files:
            if len(want) >= len(lst):
                break
            if f not in want:
                want.append(f)
        for f in want[: len(lst)]:
            if os.path.exists(f):
                res[os.path.basename(f)[:-6]] = (cwd, f)
    return res

def state(objs, age):
    s, t, f = "abierta", "", ""
    for o in reversed(objs):
        c = (o.get("message") or {}).get("content")
        if o["type"] == "assistant" and isinstance(c, list):
            tools = [x for x in c if x.get("type") == "tool_use"]
            if tools:
                tu = tools[-1]
                if age < 90:
                    s, t = "trabajando", tool_text(tu.get("name", ""), tu.get("input"))
                else:
                    s, t = "esperando", "Esperando (quizá te pide algo en el terminal)"
            elif any(x.get("type") == "text" for x in c):
                r = last_reply([o])
                s, t, f = "listo", short_prose(r), prose(r, 3000)
            else:
                continue  # solo pensaba
            break
        if o["type"] == "user":
            if isinstance(c, list) and any(isinstance(x, dict) and x.get("type") == "tool_result" for x in c):
                s, t = ("trabajando", "Trabajando") if age < 90 else ("esperando", "Esperando")
            else:
                txt = c if isinstance(c, str) else " ".join(x.get("text", "") for x in (c or []) if isinstance(x, dict))
                if txt.startswith("<") or not txt.strip():
                    continue  # avisos internos, no lo que escribiste
                s, t = ("pensando", short(txt)) if age < 600 else ("esperando", short(txt))
            break
    return s, t, f

def hooked(sid):
    p = os.path.join(CACHE, "hooked", sid)
    return os.path.exists(p) and time.time() - os.path.getmtime(p) < 7 * 86400

def limit_notice(sid, name, lim):
    """El aviso de 'limite alcanzado', una sola vez por limite (si ya lo mando el hook, no se repite)."""
    if limit_once(lim["t"]):
        call("/v1/event", {"t": name.split(" · ")[0][:40], "m": lim["t"], "k": "limit", "sid": sid})

def wyoming_stt(wav, host, port=10300, lang="es"):
    """Pasa un WAV (16 kHz, mono, 16 bits) a texto con un Whisper por Wyoming (el de Home Assistant)."""
    import socket
    pcm = wav[44:] if wav[:4] == b"RIFF" else wav
    s = socket.create_connection((host, port), timeout=20)
    def ev(t, data=None, payload=b""):
        d = json.dumps(data or {}).encode()
        h = {"type": t, "data_length": len(d), "payload_length": len(payload)}
        s.sendall(json.dumps(h).encode() + b"\n" + d + payload)
    ev("transcribe", {"language": lang})
    fmt = {"rate": 16000, "width": 2, "channels": 1}
    ev("audio-start", fmt)
    for i in range(0, len(pcm), 8000):
        ev("audio-chunk", fmt, pcm[i:i + 8000])
    ev("audio-stop", {})
    f = s.makefile("rb")
    try:
        while True:
            line = f.readline()
            if not line:
                return None
            h = json.loads(line)
            d = json.loads(f.read(h.get("data_length", 0)) or b"{}") if h.get("data_length") else h.get("data", {})
            if h.get("payload_length"):
                f.read(h["payload_length"])
            if h.get("type") == "transcript":
                return str((d or {}).get("text", "")).strip()
    finally:
        s.close()

def stt_hosts():
    """Donde hay un Whisper por Wyoming: el de este ordenador (ORBIT_WHISPER=host[:puerto]) o los de siempre."""
    env = os.environ.get("ORBIT_WHISPER", "")
    out = []
    if env:
        h, _, pt = env.partition(":")
        out.append((h, int(pt or 10300)))
    out += [("127.0.0.1", 10300), ("100.108.88.36", 10300)]
    return out

def stt_job(jid):
    import urllib.request
    tok, relay = conf()
    try:
        r = urllib.request.Request(relay + "/v1/sttget?id=" + jid, headers={"Authorization": "Bearer " + tok, "User-Agent": "orbit-claude-plugin/1"})
        wav = urllib.request.urlopen(r, timeout=15).read()
    except Exception:
        return
    for h, pt in stt_hosts():
        try:
            t = wyoming_stt(wav, h, pt)
            if t is not None:
                call("/v1/sttres", {"id": jid, "text": t}, timeout=10)
                return
        except Exception:
            continue

def wants():
    """ORBIT pide ver en grande una foto o un video de la conversacion (al tocarlo): se convierte y se le manda."""
    while True:
        r = call("/v1/wants", timeout=35)
        if r is None:
            time.sleep(15)
            continue
        for w in r.get("q", []):
            try:
                if w.get("stt"):  # voz de ORBIT para pasar a texto (se acabo el cupo gratis de la nube)
                    threading.Thread(target=stt_job, args=(w["stt"],), daemon=True).start()
                else:
                    send_big(w.get("h"))
            except Exception:
                pass

def videos():
    """Los videos de las conversaciones se dejan convertidos antes de que los pidas."""
    while True:
        try:
            prepare_videos()
        except Exception:
            pass
        time.sleep(20)

import threading
threading.Thread(target=wants, daemon=True).start()
threading.Thread(target=videos, daemon=True).start()
sent, seen, idle_since = {}, {}, None
bgc, bgsent = {}, {}
limc, limsent = {}, {}
usage_sent = [None, 0]
def usage_now():
    """{p5, r5, p7, r7} de la linea de estado mas reciente (ventana de 5 h y semana), si es de hace menos de 6 h."""
    best = None
    for f in glob.glob(os.path.expanduser("~/.cache/orbit/statusline/*.json")):
        try:
            if best is None or os.path.getmtime(f) > os.path.getmtime(best):
                best = f
        except OSError:
            pass
    if not best or time.time() - os.path.getmtime(best) > 6 * 3600:
        return None
    rl = (json.load(open(best)).get("rate_limits") or {})
    a, b = rl.get("five_hour") or {}, rl.get("seven_day") or {}
    if "used_percentage" not in a:
        return None
    return {"p5": a.get("used_percentage"), "r5": a.get("resets_at"), "p7": b.get("used_percentage"), "r7": b.get("resets_at")}

while True:
    if not conf()[0]:
        sys.exit(0)  # desconectado
    live = sessions()
    if live:
        idle_since = None
    elif idle_since is None:
        idle_since = time.time()
    elif time.time() - idle_since > 1800:
        sys.exit(0)
    busy = False
    for sid, (cwd, path) in live.items():
        try:
            mt = os.path.getmtime(path)
        except OSError:
            continue
        age = time.time() - mt
        live_busy = STATUS.get(sid) == "busy"
        if hooked(sid):
            # de estas se ocupan los hooks, salvo una cosa: Claude ya contesto ("Ha terminado") pero sigue ocupado
            # (ayudantes o tareas en segundo plano). Eso los hooks no lo dicen: se mira aqui y se corrige.
            try:
                lc = limc.get(sid)
                if not lc or lc[0] != mt:
                    lo, ltitle = read_events(path)
                    lc = limc[sid] = (mt, limit_of(lo), ltitle, context_of(lo))
                if lc[1] and lc[1]["at"] > time.time():  # parada por el limite de uso: se dice (y se avisa una vez)
                    if limsent.get(sid) != lc[1]["at"]:
                        body = {"sid": sid, "n": name_for(cwd, lc[2]), "s": "limite", "t": lc[1]["t"], "c": folder_key(cwd)}
                        if lc[3]:
                            body["ctx"] = lc[3]
                        if call("/v1/sess", body) is not None:
                            limsent[sid] = lc[1]["at"]
                            limit_notice(sid, name_for(cwd, lc[2]), lc[1])
                    continue
                if live_busy and age > 15:
                    c = bgc.get(sid)
                    if not c or c[0] != mt:
                        objs, title = read_events(path)
                        c = bgc[sid] = (mt, state(objs, age), title, context_of(objs))
                    if c[1][0] == "listo" and bgsent.get(sid) != mt:
                        body = {"sid": sid, "n": name_for(cwd, c[2]), "s": "trabajando", "t": BG, "c": folder_key(cwd)}
                        if c[3]:
                            body["ctx"] = c[3]
                        if call("/v1/sess", body) is not None:
                            bgsent[sid] = mt
                elif sid in bgsent and not live_busy:  # ahora si ha terminado
                    del bgsent[sid]
                    objs, title = read_events(path)
                    s, t, f = state(objs, age)
                    if s == "listo":
                        body = {"sid": sid, "n": name_for(cwd, title), "s": s, "t": t, "c": folder_key(cwd)}
                        if f:
                            body["f"] = f
                        call("/v1/sess", body)
                elif sid in bgsent and age <= 15:
                    del bgsent[sid]  # vuelve a moverse: los hooks lo cuentan
            except Exception:
                pass
            continue
        busy = busy or age < 120
        # solo se lee si el archivo ha cambiado (o para pasar de "trabajando" a "esperando" cuando lleva rato quieto)
        last = seen.get(sid)
        if last and last[0] == mt and not (last[1] < 90 <= age) and not (last[1] <= 15 < age) and last[2] == live_busy and time.time() - sent.get(sid, (None, 0))[1] < 600:
            continue
        objs, title = read_events(path)
        s, t, f = state(objs, age)
        if s == "listo" and live_busy and age > 15:  # contesto, pero sigue con cosas en segundo plano
            s, t, f = "trabajando", BG, ""
        lim = limit_of(objs)
        if lim:
            s, t, f = "limite", lim["t"], ""
            if limsent.get(sid) != lim["at"]:
                limsent[sid] = lim["at"]
                limit_notice(sid, name_for(cwd, title), lim)
        seen[sid] = (mt, age, live_busy)
        ctx = context_of(objs)
        key = (s, t, title, (ctx or {}).get("p"))
        if sent.get(sid, (None, 0))[0] != key or time.time() - sent[sid][1] >= 600:
            body = {"sid": sid, "n": name_for(cwd, title), "s": s, "t": t, "c": folder_key(cwd)}
            if f:
                body["f"] = f
            if ctx:
                body["ctx"] = ctx
            if call("/v1/sess", body) is None:
                seen.pop(sid, None)
                continue
            sent[sid] = (key, time.time())
        try:
            send_chat(sid, objs)
        except Exception:
            pass
    for sid in [k for k in sent if k not in live]:  # se cerro
        if call("/v1/sess", {"sid": sid, "s": "end", "c": ""}) is None:
            continue  # sin conexion: se reintenta en la siguiente vuelta
        del sent[sid]
        seen.pop(sid, None)
    try:  # cuanto lleva gastado la cuenta (lo deja la linea de estado de Claude Code)
        u = usage_now()
        if u and (u != usage_sent[0] or time.time() - usage_sent[1] > 600):
            if call("/v1/usage", dict(u, h=HOST)) is not None:
                usage_sent[:] = [u, time.time()]
    except Exception:
        pass
    time.sleep(4 if busy else 10)
