"""ClumpKit for Maya. Geometry and motion also run under standard Python."""
__version__ = "0.1.0"


def show():
    from .panel import show as open_panel
    return open_panel()

