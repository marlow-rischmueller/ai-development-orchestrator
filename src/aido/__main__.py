"""Allow ``python -m aido`` as an alternative to the ``aido`` entry point."""

from aido.cli import app

if __name__ == "__main__":
    app(prog_name="aido")
