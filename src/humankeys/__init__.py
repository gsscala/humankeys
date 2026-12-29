"""Human-like typing from real recorded keystrokes."""

from importlib.metadata import PackageNotFoundError, version

from .library import Person
from .typist import Event, Keystroke, Typing, choose_person, generate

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
