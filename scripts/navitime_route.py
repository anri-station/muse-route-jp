#!/usr/bin/env python3
"""NAVITIME Route(totalnavi) via RapidAPI: Japan door-to-door transit routing.

Usage:
  navitime_route.py --start 38.2601,140.8824 --goal 35.6812,139.7671 \
      [--start-time 2026-12-22T12:00:00 | --goal-time ...] [--limit 3] [--raw]

start/goal accept "lat,lon" (WGS84) or a NAVITIME node ID.
Free Basic plan: 500 requests/month hard limit. A local counter + cache
(state/usage.json, state/cache/) guard the quota; cache hits don't call the API.
Note: RapidAPI edition is average-travel-time based, not timetable based.
Last-train / specific-train answers must be browser-verified.
"""
import argparse, hashlib, json, sys, time, urllib.parse, urllib.request
from datetime import datetime, timezone
from pathlib import Path

import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _auth import attach_key, read_json

HOST = "navitime-route-totalnavi.p.rapidapi.com"
STATE = Path(__file__).resolve().parent / "state"
MONTHLY_LIMIT = 500
WARN_AT = 400


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise RuntimeError("redirect refused, verify the endpoint")


def bump_counter():
    STATE.mkdir(parents=True, exist_ok=True)
    f = STATE / "usage.json"
    data = json.loads(f.read_text()) if f.exists() else {}
    month = datetime.now(timezone.utc).strftime("%Y-%m")
    data[month] = data.get(month, 0) + 1
    f.write_text(json.dumps(data))
    return data[month]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--start", required=True, help="lat,lon or node ID")
    p.add_argument("--goal", required=True, help="lat,lon or node ID")
    p.add_argument("--start-time")
    p.add_argument("--goal-time")
    p.add_argument("--limit", type=int, default=3)
    p.add_argument("--order", default="time_optimized")
    p.add_argument("--via")
    p.add_argument("--raw", action="store_true", help="print full API JSON")
    p.add_argument("--no-cache", action="store_true")
    a = p.parse_args()

    params = {"start": a.start, "goal": a.goal, "limit": str(a.limit),
              "order": a.order, "format": "json"}
    if a.start_time: params["start_time"] = a.start_time
    if a.goal_time: params["goal_time"] = a.goal_time
    if a.via: params["via"] = a.via

    cache_key = hashlib.sha256(
        json.dumps(params, sort_keys=True).encode()).hexdigest()[:24]
    cache_file = STATE / "cache" / f"{cache_key}.json"
    if not a.no_cache and cache_file.exists() and time.time() - cache_file.stat().st_mtime < 6 * 3600:
        result = json.loads(cache_file.read_text())
        result["_cache"] = "hit"
        print(json.dumps(result, ensure_ascii=False, indent=1))
        return

    url = f"https://{HOST}/route_transit?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"X-RapidAPI-Host": HOST})
    attach_key(req, "RAPIDAPI_KEY", "X-RapidAPI-Key", "custom.rapidapi-navitime", [HOST])
    count = bump_counter()
    try:
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=30) as r:
            body = read_json(r)
    except urllib.error.HTTPError as e:
        print(json.dumps({"error": e.code, "body": e.read().decode(errors="replace")[:500],
                          "usage_this_month": count}, ensure_ascii=False))
        sys.exit(1)

    if a.raw:
        print(json.dumps(body, ensure_ascii=False, indent=1))
        return

    routes = []
    for item in body.get("items", []):
        s = item.get("summary", {})
        move = s.get("move", {})
        ref = move.get("reference_fare", {})
        legs, pending_from = [], None
        for sec in item.get("sections", []):
            if sec.get("type") == "point":
                if legs and "to" not in legs[-1]:
                    legs[-1]["to"] = sec.get("name")
                pending_from = sec.get("name")
            elif sec.get("type") == "move":
                legs.append({
                    "from": pending_from, "mode": sec.get("move"),
                    "line_name": sec.get("line_name"),
                    "from_time": sec.get("from_time"), "to_time": sec.get("to_time"),
                    "time_min": sec.get("time"), "distance_m": sec.get("distance"),
                })
        routes.append({
            # reference_fare is the payable total; move.fare.unit_0 is base fare only
            "fare_yen": ref.get("lowest_total_ic", ref.get("lowest_total_ticket")),
            "time_min": move.get("time"),
            "transit_count": move.get("transit_count"),
            "walk_distance_m": move.get("walk_distance"),
            "distance_m": move.get("distance"),
            "from_time": move.get("from_time"),
            "to_time": move.get("to_time"),
            "legs": legs,
        })
    result = {"source": "NAVITIME totalnavi (average-time estimate)",
              "usage_this_month": count, "monthly_limit": MONTHLY_LIMIT,
              "routes": routes}
    if count >= WARN_AT:
        result["warning"] = f"NAVITIME free quota: {count}/{MONTHLY_LIMIT} this month"
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(json.dumps(result, ensure_ascii=False))
    print(json.dumps(result, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
