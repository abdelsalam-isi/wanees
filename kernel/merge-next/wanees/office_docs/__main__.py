"""`python -m wanees.office_docs` entry point (see cli.py)."""
from .cli import main
import sys

if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
