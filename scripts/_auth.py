"""Credential handling for muse-route-jp helpers.

Two supported routes, checked in order:
1. Environment variable (GOOGLE_MAPS_API_KEY / RAPIDAPI_KEY) for plain
   CLI / Claude Code / script use.
2. Muse Secure Vault surrogate (custom.google-maps /
   custom.rapidapi-navitime) when running inside Muse, so the real
   key never appears in files, args, or chat.

Never hard-code a key in this package.
"""
import json
import os
import sys


def attach_key(request, env_var, header, muse_connector, allowed_hosts):
    key = os.environ.get(env_var)
    if key:
        request.add_header(header, key)
        return
    muse_bin = "/opt/muse/skills/custom-connector-setup/bin"
    if os.path.isdir(muse_bin):
        if muse_bin not in sys.path:
            sys.path.insert(0, muse_bin)
        try:
            from dynamic_credentials import add_surrogate_to_request
            add_surrogate_to_request(request, muse_connector,
                                     allowed_hosts=allowed_hosts)
            return
        except Exception:
            pass
    raise SystemExit(
        f"No credential found. Set the {env_var} environment variable, "
        f"or connect {muse_connector} in Muse Secure Vault. "
        "See README.md for key setup.")


def read_json(response):
    if "/opt/muse/skills/custom-connector-setup/bin" in sys.path:
        try:
            from dynamic_credentials import read_json_response
            return read_json_response(response)
        except Exception:
            pass
    return json.loads(response.read().decode("utf-8"))
