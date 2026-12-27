"""The tests of booktools. Run them from the repository's main folder:  python -m unittest"""
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
# So the tests can import booktools (one folder up) and each other's helpers (this folder).
for _folder in (os.path.dirname(_HERE), _HERE):
    if _folder not in sys.path:
        sys.path.insert(0, _folder)
