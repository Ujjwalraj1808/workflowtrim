"""Entry point of the free public demo (Streamlit Community Cloud): runs ../app.py without a GitHub token.
Deploy with "Main file path" demo/streamlit_app.py; the packages come from demo/requirements.txt."""
import os
import pathlib
import runpy
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("WORKFLOWTRIM_DEMO", "1")
runpy.run_path(str(ROOT / "app.py"), run_name="__main__")
