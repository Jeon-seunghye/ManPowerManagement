"""Settings kept in the .env file beside run.bat: values such as an API key that must stay out of the code."""
import os
from pathlib import Path

DEFAULT_PATH = Path(__file__).resolve().parent.parent / '.env'


def load(path=DEFAULT_PATH):
    """Read NAME=value lines into the environment. A variable that is already set is left alone."""
    try:
        text = Path(path).read_text(encoding='utf-8-sig')
    except OSError:
        return
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        name, value = line.split('=', 1)
        name, value = name.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in '"\'':
            value = value[1:-1]
        if name and name not in os.environ:
            os.environ[name] = value
