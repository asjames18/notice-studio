"""Imported first by every test: points Notice Studio's data folder at a throwaway temp folder and puts app/ on sys.path."""
import os, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "app"))
sys.path.insert(0, HERE)
if not os.environ.get("NOTICESTUDIO_DATA_DIR"):
    os.environ["NOTICESTUDIO_DATA_DIR"] = tempfile.mkdtemp(prefix="ns-test-")
TMP = os.environ["NOTICESTUDIO_DATA_DIR"]
