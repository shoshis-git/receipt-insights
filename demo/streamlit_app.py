"""The entry file of the public demo, for Streamlit Community Cloud.

On your own computer run the demo with DEMO=1 and app.py instead: the settings next
to this file open the app to the network, as the cloud needs.
"""
import os
import runpy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

os.environ["DEMO"] = "1"
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))  # the package itself is not installed there
runpy.run_path(str(ROOT / "app.py"))
