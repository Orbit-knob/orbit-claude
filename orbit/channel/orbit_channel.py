#!/usr/bin/env python3
"""Canal de ORBIT para Claude Code: lo que escribes o dictas en ORBIT llega a esta sesion, y los
permisos se pueden aprobar desde ORBIT. Solo se activa si Claude Code se abrio con `orbit-claude`
(ORBIT_CHANNEL=1). Sin dependencias: solo Python."""
import hashlib, json, os, sys, threading, time, urllib.request

CONF = os.environ.get("ORBIT_CONF") or os.path.expanduser("~/.config/orbit/claude.json")
ON = os.environ.get("ORBIT_CHANNEL") == "1"
C = hashlib.sha1(os.path.normcase(os.path.abspath(os.getcwd())).encode()).hexdigest()[:16]
lock = threading.Lock()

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
    last = 0
    while True:
        try:
            if time.time() - last > 1800:  # "este canal escucha" (y cada media hora)
                call("/v1/sess", {"chan": True, "c": C})
                last = time.time()
            for it in (call("/v1/inbox?c=" + C, timeout=35) or {}).get("q", []):
                if it.get("k") == "say" and it.get("text"):
                    out({"jsonrpc": "2.0", "method": "notifications/claude/channel", "params": {"content": it["text"], "meta": {"desde": "orbit"}}})
                elif it.get("k") == "perm" and it.get("rid"):
                    out({"jsonrpc": "2.0", "method": "notifications/claude/channel/permission",
                         "params": {"request_id": it["rid"], "behavior": "allow" if it.get("behavior") == "allow" else "deny"}})
        except Exception:
            time.sleep(10)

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
             "capabilities": caps, "serverInfo": {"name": "orbit", "version": "1.4.0"}, "instructions": INSTR if ON else ""}})
        if ON:
            threading.Thread(target=listen, daemon=True).start()
    elif meth == "notifications/claude/channel/permission_request":
        p = m.get("params") or {}
        try:
            call("/v1/perm", {"c": C, "rid": p.get("request_id"), "tool": p.get("tool_name"), "d": p.get("description") or p.get("input_preview")})
        except Exception:
            pass
    elif meth == "tools/list":
        out({"jsonrpc": "2.0", "id": mid, "result": {"tools": []}})
    elif meth == "ping":
        out({"jsonrpc": "2.0", "id": mid, "result": {}})
    elif mid is not None:
        out({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "no"}})
