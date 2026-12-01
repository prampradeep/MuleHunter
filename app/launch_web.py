"""Cloudera AI Application entry point for the React Command Center (Script: app/launch_web.py).

Serves the FastAPI backend and the pre-built web app (web/dist) on the application port. Reads Iceberg through
Trino when TRINO_HOST is set. The Streamlit app (app/launch_app.py) keeps working alongside.

The backend package is loaded from <project>/api by file path under a private module name, so another package
called `api` in the runtime (or ~/.local) cannot shadow it. The server runs in a subprocess because Cloudera AI
executes this script inside a kernel that already has an event loop.
"""
import os
import subprocess
import sys

try:
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
except NameError:                                   # Cloudera AI may exec the file without __file__
    root = os.environ.get("MH_HOME", "/home/cdsw")
port = os.environ.get("CDSW_APP_PORT", "8100")
missing = [p for p in ("web/dist/index.html", "api/__init__.py", "api/main.py", "src/mulehunter/config.py",
                       "config/config.yaml") if not os.path.exists(os.path.join(root, p))]
if missing:
    raise SystemExit(f"Project root {root} is missing {', '.join(missing)}. Upload api/ and web/dist/ (from the "
                     "bundle built by scripts/package_cloudera.sh) to the top level of the project, next to src/.")
os.environ.setdefault("MH_MODE", "trino" if os.environ.get("TRINO_HOST") else "local")

SERVE = f"""
import importlib, importlib.util, os, sys
root = {root!r}
sys.path.insert(0, os.path.join(root, "src"))
spec = importlib.util.spec_from_file_location(
    "mulehunter_web_api", os.path.join(root, "api", "__init__.py"),
    submodule_search_locations=[os.path.join(root, "api")])
pkg = importlib.util.module_from_spec(spec)
sys.modules["mulehunter_web_api"] = pkg
spec.loader.exec_module(pkg)
app = importlib.import_module("mulehunter_web_api.main").app
print("MuleHunter Command Center: api from", os.path.join(root, "api"), "| mode", os.environ.get("MH_MODE"), flush=True)
import uvicorn
uvicorn.run(app, host="127.0.0.1", port={int(port)})
"""
subprocess.run([sys.executable, "-c", SERVE], cwd=root, check=True)
