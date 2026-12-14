"""Drop this file into the Maya viewport to launch, or execute it with runpy."""
import os
import sys

FOLDER = os.path.dirname(os.path.realpath(__file__))


def launch():
    if FOLDER not in sys.path:
        sys.path.insert(0, FOLDER)
    import clumpkit
    return clumpkit.show()


def onMayaDroppedPythonFile(*args):
    launch()


if __name__ == "__main__":
    launch()

