"""The project's one configuration file, ``config/okg.json``.

It holds the base IRI of the graph's names (``base_iri``) and the paths of the
Java tools (``tools.java``, ``tools.jena_home``); a relative path starts at the
file. Code and tests read both from here and nowhere else. The environment
variable ``OKG_CONFIG`` names another file of the same form (on the Windows PC
``config/okg_windows.json``); without it the file in this repository is used,
which is the server's.
"""

import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_PATH = os.path.join(ROOT, "config", "okg.json")


class ConfigError(Exception):
    pass


class Config:
    def __init__(self, data, path):
        self.path = path
        base = data.get("base_iri")
        if not isinstance(base, str) or not re.fullmatch(r"https?://[^\s<>\"{}|\\^`#]+/", base):
            raise ConfigError(f"{path}: base_iri must be an http(s) IRI ending in '/', got {base!r}")
        self.base = base
        tools = data.get("tools")
        if not isinstance(tools, dict):
            raise ConfigError(f"{path}: 'tools' missing")
        for key in ("java", "jena_home"):
            if not isinstance(tools.get(key), str) or not tools[key]:
                raise ConfigError(f"{path}: tools.{key} missing")
        self.java, self.jena_home = (
            os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(path)), tools[key]))
            for key in ("java", "jena_home"))


def load(path=None):
    path = path or os.environ.get("OKG_CONFIG") or DEFAULT_PATH
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        raise ConfigError(f"cannot read configuration {path}: {e}") from e
    return Config(data, path)
