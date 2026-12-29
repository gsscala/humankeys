"""Human-like typing from real recorded keystrokes."""

from importlib.metadata import PackageNotFoundError, version

from .keystrokes import Event, Keystroke, Typing
from .library import Person
from .typist import choose_person, generate

try:
    __version__ = version("humankeys")
except PackageNotFoundError:
    __version__ = "0+unknown"

__all__ = [
    "Event",
    "Keystroke",
    "Person",
    "Typing",
    "__version__",
    "choose_person",
    "generate",
]
