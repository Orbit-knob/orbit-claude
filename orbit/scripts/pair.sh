#!/bin/sh
# Empareja este Claude Code con una ORBIT. Uso: pair.sh <codigo de 6 cifras que sale en ORBIT> [nombre]
#   pair.sh test    -> manda un aviso de prueba
#   pair.sh off     -> deja de avisar (borra el emparejamiento de este ordenador)
CONF="${ORBIT_CONF:-$HOME/.config/orbit/claude.json}"
RELAY="${ORBIT_RELAY:-https://orbit-relay.orbitrelay.workers.dev}"
CODE=$(printf '%s' "$1" | tr -cd '0-9')
case "$1" in
  off) rm -f "$CONF"; echo "Listo: este ordenador ya no avisa a ORBIT."; exit 0 ;;
  test)
    [ -r "$CONF" ] || { echo "Todavía no está emparejado. En ORBIT: Ajustes > Claude Code > Emparejar, y luego /orbit:pair <código>."; exit 1; }
    TOKEN=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["token"])' "$CONF")
    RELAY=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("relay",sys.argv[2]))' "$CONF" "$RELAY")
    R=$(curl -s -m 8 -A "orbit-claude-plugin/1" -X POST -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
        --data-binary '{"t":"Prueba","m":"Claude Code está conectado a tu ORBIT","k":"test"}' "$RELAY/v1/event")
    case "$R" in
      *'"delivered":true'*) echo "Enviado: mira tu ORBIT." ;;
      *'"ok":true'*) echo "Enviado, pero ORBIT no está conectada ahora mismo: lo verá al conectarse." ;;
      *) echo "No ha funcionado ($R). Vuelve a emparejar con un código nuevo."; exit 1 ;;
    esac
    exit 0 ;;
esac
if [ ${#CODE} -ne 6 ]; then
  echo "Uso: /orbit:pair <código de 6 cifras>. El código sale en ORBIT: Ajustes > Claude Code > Emparejar."
  exit 1
fi
NAME="${2:-$(hostname 2>/dev/null | cut -c1-30)}"
R=$(curl -s -m 10 -A "orbit-claude-plugin/1" -X POST -H "Content-Type: application/json" \
    --data-binary "{\"code\":\"$CODE\",\"name\":\"${NAME:-Claude Code}\"}" "$RELAY/v1/claim")
TOKEN=$(printf '%s' "$R" | python3 -c 'import json,sys
try: print(json.load(sys.stdin).get("token",""))
except Exception: print("")')
if [ -z "$TOKEN" ]; then
  echo "No se ha podido emparejar: $(printf '%s' "$R" | python3 -c 'import json,sys
try: print(json.load(sys.stdin).get("error","sin respuesta"))
except Exception: print("sin respuesta del puente")'). Pide un código nuevo en ORBIT (dura 10 minutos)."
  exit 1
fi
mkdir -p "$(dirname "$CONF")"
umask 077
python3 -c 'import json,sys; json.dump({"relay":sys.argv[1],"token":sys.argv[2],"detalle":True}, open(sys.argv[3],"w"))' "$RELAY" "$TOKEN" "$CONF"
chmod 600 "$CONF"
echo "¡Emparejado! A partir de ahora ORBIT te avisa cuando Claude termina o necesita tu permiso."
echo "(Qué avisos quieres se elige en ORBIT: Ajustes > Claude Code.)"
