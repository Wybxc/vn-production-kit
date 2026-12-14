"""Tools for offline visual novel production. Importing the package never opens a project."""

# For an end-to-end example, run `python -m vnkit demo build/demo`.
# For a single clock, import Clock here without loading the render backends.
from .clock import Clock

__all__ = ["Clock"]
__version__ = "0.1.0"
