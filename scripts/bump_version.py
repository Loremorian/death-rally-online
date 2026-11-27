"""Advance the published client revision, carrying after 17."""
from pathlib import Path
import argparse
import re

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("component", choices=("client", "server"), nargs="?", default="client")
component = parser.parse_args().component
path = Path(__file__).resolve().parents[1] / ("VERSION" if component == "client" else "SERVER_VERSION")
value = path.read_text(encoding="ascii").strip()
match = re.fullmatch(r"(0|[1-9][0-9]*)\.([0-9]|1[0-7])\.([0-9]|1[0-7])-r([1-9]|1[0-7])", value)
if not match:
    raise SystemExit("Invalid VERSION")
major, minor, patch, revision = map(int, match.groups())
revision += 1
if revision > 17:
    revision = 1
    patch += 1
    if patch > 17:
        patch = 0
        minor += 1
        if minor > 17:
            minor = 0
            major += 1
version = f"{major}.{minor}.{patch}-r{revision}"
path.write_text(version + "\n", encoding="ascii")
print(version)
