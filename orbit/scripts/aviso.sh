#!/bin/sh
# Hook de Claude Code (Stop / Notification): manda el aviso a la ORBIT emparejada a traves del puente.
# Nunca bloquea a Claude: si no hay emparejamiento o no hay red, no hace nada.
CONF="${ORBIT_CONF:-$HOME/.config/orbit/claude.json}"
[ -r "$CONF" ] || exit 0
command -v python3 >/dev/null 2>&1 || exit 0
command -v curl >/dev/null 2>&1 || exit 0
OUT=$(CONF="$CONF" SCRIPTS="$(dirname "$0")" python3 -c '
import sys, json, os
try: d = json.load(sys.stdin)
except Exception: d = {}
try: c = json.load(open(os.environ["CONF"]))
except Exception: sys.exit(0)
ev = d.get("hook_event_name", "")
nt = d.get("notification_type", "")
msg = d.get("message") or ""
low = msg.lower()
proj = os.path.basename(d.get("cwd") or "") or "Claude"
if ev == "Stop":
    k, t = "stop", "Ha terminado"
    # lo ultimo que ha dicho Claude, resumido (si se quiere: "detalle": false lo quita)
    # (lo da el propio aviso: el archivo de la conversacion aun no tiene la respuesta nueva y saldria la anterior)
    lam = d.get("last_assistant_message")
    lim = None
    try:
        sys.path.insert(0, os.environ.get("SCRIPTS", ""))
        import common
        lim = common.limit_from_text(lam)
    except Exception:
        pass
    if lim:  # no ha terminado: se ha quedado sin cupo. Una vez por limite (lo comparte con el vigilante)
        if not common.limit_once(lim): sys.exit(0)
        k, t = "limit", lim
    elif c.get("detalle", True) and isinstance(lam, str) and lam.strip():
        t = " ".join(lam.split())[:160]
    elif c.get("detalle", True) and d.get("transcript_path"):
        try:
            with open(d["transcript_path"], "rb") as f:
                f.seek(0, 2); n = f.tell(); f.seek(max(0, n - 200000))
                lines = f.read().decode("utf-8", "ignore").splitlines()
            for ln in reversed(lines):
                try: e = json.loads(ln)
                except Exception: continue
                if e.get("type") != "assistant": continue
                parts = [x.get("text", "") for x in (e.get("message", {}).get("content") or []) if isinstance(x, dict) and x.get("type") == "text"]
                txt = " ".join(" ".join(parts).split())
                if txt:
                    t = txt[:160]
                    break
        except Exception: pass
elif nt == "permission_prompt" or "permission" in low:
    k, t = "perm", "Necesita tu permiso"
    if msg: t = "Permiso: " + msg[:140]
elif nt == "idle_prompt" or "waiting" in low:
    k, t = "idle", "Te está esperando"
else:
    k, t = "other", (msg or "Aviso")[:160]
print(c.get("relay", "https://orbit-relay.orbitrelay.workers.dev").rstrip("/"))
print(c.get("token", ""))
print(json.dumps({"t": proj[:40], "m": t, "k": k, "sid": str(d.get("session_id") or "")[:40]}, ensure_ascii=False))
')
[ -n "$OUT" ] || exit 0
RELAY=$(printf '%s\n' "$OUT" | sed -n 1p)
TOKEN=$(printf '%s\n' "$OUT" | sed -n 2p)
BODY=$(printf '%s\n' "$OUT" | sed -n 3p)
[ -n "$TOKEN" ] || exit 0
( curl -s -m 5 -o /dev/null -A "orbit-claude-plugin/1" -X POST -H "Authorization: Bearer $TOKEN" \
    -H "Content-Type: application/json" --data-binary "$BODY" "$RELAY/v1/event" & ) >/dev/null 2>&1
exit 0
