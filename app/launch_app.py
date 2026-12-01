"""Cloudera AI Application entry point (Script: app/launch_app.py)."""
import os
import subprocess

try:
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
except NameError:                                   # Cloudera AI may exec the file without __file__
    root = os.environ.get("MH_HOME", "/home/cdsw")
port = os.environ.get("CDSW_APP_PORT", "8100")
subprocess.run(["streamlit", "run", os.path.join(root, "app", "Home.py"), "--server.port", port,
                "--server.address", "127.0.0.1", "--server.headless", "true",
                "--browser.gatherUsageStats", "false"], cwd=root, check=True)
