"""Installs project dependencies into the Cloudera AI project (used by the AMP setup and notebook 00)."""
import os
import subprocess
import sys

try:
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
except NameError:                                   # Cloudera AI may exec the file without __file__
    root = os.environ.get("MH_HOME", "/home/cdsw")
subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "-r", os.path.join(root, "requirements.txt"),
                       "-c", os.path.join(root, "constraints-cloudera.txt")])
print("dependencies installed")
