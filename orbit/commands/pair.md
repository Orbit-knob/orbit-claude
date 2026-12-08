---
description: Empareja Claude Code con tu ORBIT (código de 6 cifras), "test" para probar, "off" para desconectar
argument-hint: <código> | test | off
allowed-tools: Bash(*/orbit/scripts/pair.sh:*)
---
Ejecuta exactamente este comando y enséñale al usuario lo que responda, sin añadir nada más:

!`"${CLAUDE_PLUGIN_ROOT}/scripts/pair.sh" $ARGUMENTS`
