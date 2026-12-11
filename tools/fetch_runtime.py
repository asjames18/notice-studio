"""Downloads the official Python 'embeddable package' that the installer bundles, and checks its pinned SHA-256.
Usage: python tools/fetch_runtime.py        (writes packaging/runtime/python-3.13.17-embed-amd64.zip)"""
import hashlib, json, os, sys, urllib.request
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
cfg = json.load(open(os.path.join(ROOT, "packaging", "dist.json"), encoding="utf-8"))["runtime"]
dest = os.path.join(ROOT, "packaging", "runtime", cfg["file"])
ver = cfg["file"].split("-")[1]
url = f"https://www.python.org/ftp/python/{ver}/{cfg['file']}"
os.makedirs(os.path.dirname(dest), exist_ok=True)
if not os.path.exists(dest):
    print("downloading", url)
    urllib.request.urlretrieve(url, dest)
h = hashlib.sha256(open(dest, "rb").read()).hexdigest()
if h != cfg["sha256"]:
    os.remove(dest)
    sys.exit(f"checksum mismatch ({h}); deleted the download")
print("ok", dest, h)
