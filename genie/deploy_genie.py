#!/usr/bin/env python3
"""
Deploy the HR Attrition Insights Genie agent from genie/hr_attrition_insights.space.yml.

Modes
  --check       Read-only drift check + API capability report for the DEV space.
                Exits 1 if the space metadata drifted from the YAML. Used for PR validation.
  --apply-dev   Applies the YAML to the DEV space (space.display_name).
  --apply-prod  Applies the YAML to the PROD space (space.prod_display_name), creating it
                on first run, with every hr_dev.* reference rewritten to hr_prod.*.

Auth
  DATABRICKS_HOST / DATABRICKS_TOKEN env vars — the same secrets the bundle deploy uses.

IMPORTANT — first run is a contract-verification run
  The Genie Spaces REST surface (POST/GET/PATCH /api/2.0/genie/spaces and its sub-resources)
  evolves between releases. Every corpus-sync step below is guarded: if an endpoint is
  unavailable or its payload shape differs, the step is reported as [skip] with the
  HTTP error, and the deploy continues. Run --check first, read the capability report,
  and reconcile any [skip] lines before trusting the pipeline end to end.
"""
from __future__ import annotations

import argparse
import copy
import os
import sys

import requests
import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
DEFN_PATH = os.path.join(HERE, "hr_attrition_insights.space.yml")
CATALOG_DEV = "hr_dev"
CATALOG_PROD = "hr_prod"
API = "/api/2.0/genie/spaces"


class Api:
    def __init__(self):
        host = os.environ.get("DATABRICKS_HOST", "").rstrip("/")
        token = os.environ.get("DATABRICKS_TOKEN", "")
        if not host or not token:
            sys.exit("DATABRICKS_HOST and DATABRICKS_TOKEN must be set.")
        self.base = host
        self.http = requests.Session()
        self.http.headers["Authorization"] = f"Bearer {token}"

    def call(self, method: str, path: str, body=None, ok=(200, 201)):
        r = self.http.request(method, self.base + path, json=body, timeout=120)
        if r.status_code not in ok:
            raise RuntimeError(f"HTTP {r.status_code} {r.text[:200]}")
        return r.json() if r.text else {}


# ── definition loading / catalog rewrite ─────────────────────────────────────

def load_defn(env: str) -> dict:
    with open(DEFN_PATH) as f:
        d = yaml.safe_load(f)
    if env == "prod":
        d = rewrite_catalog(d, CATALOG_DEV, CATALOG_PROD)
    return d


def rewrite_catalog(obj, src: str, dst: str):
    if isinstance(obj, str):
        return obj.replace(f"{src}.", f"{dst}.")
    if isinstance(obj, list):
        return [rewrite_catalog(o, src, dst) for o in obj]
    if isinstance(obj, dict):
        return {k: rewrite_catalog(v, src, dst) for k, v in obj.items()}
    return obj


# ── space lookup / lifecycle ─────────────────────────────────────────────────

def list_spaces(api: Api):
    spaces, token = [], None
    while True:
        path = API + (f"?page_token={token}" if token else "")
        res = api.call("GET", path)
        spaces.extend(res.get("spaces", []))
        token = res.get("next_page_token")
        if not token:
            return spaces


def find_space(api: Api, name: str):
    for s in list_spaces(api):
        if s.get("display_name") == name:
            return s
    return None


def ensure_space(api: Api, name: str, description: str, run_as: str) -> dict:
    body = {"display_name": name, "description": description, "run_as_type": run_as}
    existing = find_space(api, name)
    if existing is None:
        created = api.call("POST", API, body)
        print(f"[space] created '{name}' (id={created.get('id')})")
        return created
    api.call("PATCH", f"{API}/{existing['id']}", body)
    print(f"[space] updated '{name}' (id={existing['id']})")
    return existing


# ── corpus sync (guarded — see module docstring) ────────────────────────────

def guarded(label: str, fn):
    try:
        fn()
        print(f"[ok]    {label}")
    except Exception as e:  # noqa: BLE001 — deliberate: report and continue
        print(f"[skip]  {label} -> {e}")


def sync_corpus(api: Api, space_id: str, d: dict):
    sid = space_id

    def tables():
        res = api.call("GET", f"{API}/{sid}/tables")
        current = {
            (t.get("table_full_name") or t.get("table", {}).get("table_full_name"))
            for t in res.get("tables", res if isinstance(res, list) else [])
        }
        for t in d["tables"]:
            if t not in current:
                api.call("POST", f"{API}/{sid}/tables", {"table_full_name": t})

    guarded("attached tables", tables)

    def instructions():
        api.call("POST", f"{API}/{sid}/instructions",
                 {"text": d["text_instructions"].strip()})

    guarded("text instructions", instructions)

    def examples():
        # replace-style sync to stay idempotent: delete, then recreate
        res = api.call("GET", f"{API}/{sid}/examples")
        items = res.get("examples", res if isinstance(res, list) else [])
        for it in items:
            api.call("DELETE", f"{API}/{sid}/examples/{it['id']}")
        for ex in d.get("examples", []):
            api.call("POST", f"{API}/{sid}/examples",
                     {"question": ex["question"], "sql": ex["sql"]})

    guarded("example SQL", examples)

    def starters():
        res = api.call("GET", f"{API}/{sid}/starters")
        items = res.get("starters", res if isinstance(res, list) else [])
        for it in items:
            api.call("DELETE", f"{API}/{sid}/starters/{it['id']}")
        for q in d.get("starter_questions", []):
            api.call("POST", f"{API}/{sid}/starters", {"question": q})

    guarded("starter questions", starters)


# ── drift check ──────────────────────────────────────────────────────────────

def check(api: Api, d: dict) -> int:
    name = d["space"]["display_name"]
    print(f"Genie drift check — source of truth: {DEFN_PATH}")
    sp = find_space(api, name)
    if sp is None:
        print(f"[drift] DEV space '{name}' not found")
        return 1
    print(f"[space] found '{name}' (id={sp.get('id')})")
    drift = False
    if sp.get("description") != d["space"]["description"]:
        drift = True
        print("[drift] space description differs from YAML")
    for label, path in [("tables", "tables"), ("instructions", "instructions"),
                        ("examples", "examples"), ("starters", "starters")]:
        try:
            api.call("GET", f"{API}/{sp['id']}/{path}")
            print(f"[ok]    endpoint available: {path}")
        except Exception as e:  # noqa: BLE001
            print(f"[skip]  endpoint unavailable: {path} -> {e}")
    print("[drift] drift detected — reapply via deploy job or update the YAML"
          if drift else "[ok]    no metadata drift detected")
    return 1 if drift else 0


# ── entry point ──────────────────────────────────────────────────────────────

def main():
    p = argparse.ArgumentParser(description=__doc__)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply-dev", action="store_true")
    g.add_argument("--apply-prod", action="store_true")
    args = p.parse_args()

    api = Api()
    if args.check:
        sys.exit(check(api, load_defn("dev")))

    env = "prod" if args.apply_prod else "dev"
    d = load_defn(env)
    name = d["space"]["display_name"] if env == "dev" else d["space"]["prod_display_name"]
    sp = ensure_space(api, name, d["space"]["description"], d["space"]["run_as_type"])
    sync_corpus(api, sp["id"], d)
    print(f"Done ({env}). Any [skip] lines above need endpoint-contract verification.")


if __name__ == "__main__":
    main()
