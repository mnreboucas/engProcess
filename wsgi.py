"""Ponto de entrada WSGI (gunicorn `wsgi:app`) e do comando `flask`."""

from dotenv import load_dotenv

load_dotenv()

from app import create_app  # noqa: E402

app = create_app()
