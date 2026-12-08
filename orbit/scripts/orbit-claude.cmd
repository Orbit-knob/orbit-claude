@echo off
rem Abre Claude Code con el canal de ORBIT (escribir/dictar y aprobar desde la rueda)
set ORBIT_CHANNEL=1
claude --dangerously-load-development-channels plugin:orbit@orbit %*
