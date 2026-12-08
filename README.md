# ORBIT para Claude Code

Tu ORBIT vibra y te avisa cuando **Claude Code termina** o **necesita tu permiso**, esté Claude en tu ordenador o en un servidor.

## Instalar (una vez por ordenador)

Dentro de Claude Code:

```
/plugin marketplace add orbit-knob/orbit-claude
/plugin install orbit@orbit
```

Después, en Claude Code:

```
/orbit:pair
```

Tu ORBIT vibra y pregunta **«¿Conectar Claude Code?»**: toca **Sí**. Listo. (Tiene que estar en la misma red que el ordenador.)

## Ver y contestar tus sesiones desde ORBIT

En ORBIT, la app **Claude** enseña las sesiones abiertas y qué está haciendo cada una (trabajando, pide permiso, ha terminado…).

Para **aprobar permisos y contestarles** desde la rueda, abre Claude Code con:

```
orbit-claude
```

(en vez de `claude`; acepta lo mismo). Usa una función en pruebas de Claude Code (*channels*): la primera vez te pide confirmarlo.

**Qué se envía a ORBIT:** el nombre de la carpeta, el estado y una frase corta (máx. 160 letras: lo que pediste, el comando o archivo que usa, o su última respuesta). Pasa cifrado por el puente de ORBIT y solo lo ve tu ORBIT.

## Claude normal (claude.ai, app de escritorio y móvil)

En claude.ai: **Ajustes → Conectores → Añadir conector personalizado**, y pega:

```
https://orbit-relay.orbitrelay.workers.dev/mcp
```

Pulsa **Conectar**: tu ORBIT pregunta «¿Conectar Claude?» (o pones el código de ORBIT si estás fuera). Luego puedes decirle a Claude «avísame en ORBIT…» o «recuérdame en 20 minutos…». Solo puede mandar avisos y recordatorios a tu ORBIT; nada más.

## Otra red

¿Claude Code está en un servidor o en otra red? En ORBIT, **Ajustes → Conectar Claude Code** te da un código: `/orbit:pair 123456`.

Para probar: `/orbit:pair test` (ORBIT vibra). Para desconectar este ordenador: `/orbit:pair off`.

### Sin Claude Code abierto

En un terminal (Mac, Linux o WSL en Windows):

```
curl -fsSL https://orbit-relay.orbitrelay.workers.dev/i | sh -s 123456
```

## Qué envía

El nombre de la carpeta del proyecto, el tipo de aviso ("Necesita tu permiso"…) y, al terminar, las primeras palabras (hasta 160 letras) de la última respuesta de Claude, para que sepas qué ha hecho sin ir al ordenador. Va por el puente de ORBIT hasta tu ORBIT y no se guarda (solo si ORBIT está apagada, los 10 últimos avisos hasta que se conecte). Para no mandar ese texto, pon `"detalle": false` en `~/.config/orbit/claude.json`, donde también está la clave de emparejado.

---

**English:** ORBIT plugin for Claude Code — your ORBIT buzzes when Claude finishes or needs permission. Install with `/plugin marketplace add orbit-knob/orbit-claude` and `/plugin install orbit@orbit`, then pair with `/orbit:pair <code>` (code shown on ORBIT under Settings → Connect Claude Code).

---
© 2026 ORBIT. Todos los derechos reservados — ver [LICENSE](LICENSE). El firmware de ORBIT no es público.
