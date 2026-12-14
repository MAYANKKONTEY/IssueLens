"""Allow ``python -m issuelens``."""
import sys

from .cli import main

sys.exit(main())
