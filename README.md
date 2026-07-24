# STRIKEHOP Backend v3 — Panel administrativo

## Novedades
- Resumen administrativo.
- Lista de usuarios y saldos.
- Bloquear/desbloquear usuarios.
- Ajustar saldo demo.
- Ver todas las apuestas.
- Marcar apuestas demo como ganadas, perdidas o anuladas.
- Crédito automático del premio demo al marcar una apuesta como ganada.

## Activar tu cuenta como administrador
En Render → Backend → Environment agrega:

ADMIN_EMAIL = el correo exacto de tu cuenta STRIKEHOP

Luego pulsa Save, rebuild, and deploy.

## Actualizar GitHub desde iPad
Reemplaza estos cuatro archivos:
- app.py
- requirements.txt
- render.yaml
- README.md

Después Render desplegará automáticamente o puedes usar Manual Deploy.

IMPORTANTE: sigue siendo un sistema demo. No procesa dinero real.
