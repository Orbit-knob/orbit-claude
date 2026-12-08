#!/bin/sh
# Empareja este Claude Code con una ORBIT.
#   pair.sh          -> sin codigo: tu ORBIT (en la misma red) pregunta "¿Conectar?" y tocas Si
#   pair.sh <codigo> -> con el codigo de 6 cifras que sale en ORBIT (para servidores u otras redes)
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
NAME="${2:-$(hostname 2>/dev/null | cut -c1-30)}"
NAME=$(printf '%s' "${NAME:-Claude Code}" | tr -d '"\\' )
if [ -z "$1" ] || [ "$1" = "auto" ]; then
  # sin codigo: se pregunta a las ORBIT de esta misma red (por IPv4, como ORBIT)
  R=$(curl -4 -s -m 10 -A "orbit-claude-plugin/1" -X POST -H "Content-Type: application/json" \
      --data-binary "{\"name\":\"$NAME\"}" "$RELAY/v1/near")
  RID=$(printf '%s' "$R" | python3 -c 'import json,sys
try: print(json.load(sys.stdin).get("rid",""))
except Exception: print("")')
  if [ -z "$RID" ]; then
    echo "No encuentro ninguna ORBIT en esta red. Si Claude Code está en otro sitio (un servidor, otra casa),"
    echo "usa el código: en ORBIT, Ajustes > Conectar Claude Code, y luego /orbit:pair <código>."
    exit 1
  fi
  MATCH=$(printf '%s' "$R" | python3 -c 'import json,sys
try: print(json.load(sys.stdin).get("match",""))
except Exception: print("")')
  echo "Mira tu ORBIT: pregunta «¿Conectar Claude Code? $NAME»."
  [ -n "$MATCH" ] && echo "Si en ORBIT sale el número $MATCH, toca Sí." || echo "Toca Sí."
  TOKEN=""; i=0
  while [ $i -lt 50 ]; do
    sleep 2; i=$((i+1))
    S=$(curl -4 -s -m 8 -A "orbit-claude-plugin/1" "$RELAY/v1/near/$RID")
    case "$S" in
      *'"state":"ok"'*) TOKEN=$(printf '%s' "$S" | python3 -c 'import json,sys; print(json.load(sys.stdin)["token"])'); break ;;
      *'"state":"no"'*) echo "Has dicho que no en ORBIT. No se ha conectado."; exit 1 ;;
      *'"state":"caducado"'*) break ;;
    esac
  done
  [ -n "$TOKEN" ] || { echo "No se ha contestado a tiempo en ORBIT. Vuelve a probar con /orbit:pair."; exit 1; }
  R='{"token":"'"$TOKEN"'"}'
else
  if [ ${#CODE} -ne 6 ]; then
    echo "Uso: /orbit:pair (y tocas Sí en ORBIT) o /orbit:pair <código de 6 cifras>."
    exit 1
  fi
  R=$(curl -s -m 10 -A "orbit-claude-plugin/1" -X POST -H "Content-Type: application/json" \
      --data-binary "{\"code\":\"$CODE\",\"name\":\"$NAME\"}" "$RELAY/v1/claim")
fi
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
