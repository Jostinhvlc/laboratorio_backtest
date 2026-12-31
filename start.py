"""Iniciador del dashboard Lab Backtest.

Equivalente a iniciar_dashboard.ps1 pero en Python puro:
- Inicia uvicorn en http://127.0.0.1:8000
- Espera a que /api/health responda 200 (máx. 30 s)
- Abre el navegador automáticamente
- Se detiene con Ctrl+C
"""

from __future__ import annotations

import subprocess
import sys
import time
import webbrowser
from threading import Thread

import requests

HOST = "127.0.0.1"
PORT = 8000
HEALTH_URL = f"http://{HOST}:{PORT}/api/health"
DASHBOARD_URL = f"http://{HOST}:{PORT}/"
TIMEOUT_SECONDS = 30
POLL_INTERVAL = 0.3


def wait_for_server() -> None:
    """Espera a que el servidor responda en /api/health."""
    deadline = time.time() + TIMEOUT_SECONDS
    while time.time() < deadline:
        try:
            resp = requests.get(HEALTH_URL, timeout=2)
            if resp.status_code == 200:
                return
        except Exception:
            # El servidor aún está cargando dependencias.
            pass
        time.sleep(POLL_INTERVAL)


def open_browser() -> None:
    """Abre el navegador una vez el servidor está listo."""
    wait_for_server()
    try:
        webbrowser.open(DASHBOARD_URL)
    except Exception:
        pass


def main() -> None:
    print(f"Iniciando dashboard en {DASHBOARD_URL} ...")
    print("Esperando a que el servidor responda antes de abrir el navegador...")
    print("Presiona Ctrl+C para detener el servidor.\n")

    # Hilo que abre el navegador cuando el servidor esté listo
    browser_thread = Thread(target=open_browser, daemon=True)
    browser_thread.start()

    try:
        subprocess.run(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "laboratorio.web.app:app",
                "--host",
                HOST,
                "--port",
                str(PORT),
            ],
            check=False,
        )
    except KeyboardInterrupt:
        print("\nServidor detenido por el usuario.")
    except Exception as exc:
        print(f"\nError inesperado: {exc}")
    finally:
        print("Servidor finalizado.")


if __name__ == "__main__":
    main()
