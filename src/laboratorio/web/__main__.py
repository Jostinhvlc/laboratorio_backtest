"""Permite iniciar el servidor con `python -m laboratorio.web` sin warnings."""

from laboratorio.web.app import run_server

if __name__ == "__main__":
    run_server()
