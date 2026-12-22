#!/usr/bin/env python3
"""Google Maps Platform helper (Routes / Places (New) / Geocoding v4).

Credential: GOOGLE_MAPS_API_KEY env var, or custom.google-maps in Muse
Secure Vault (X-Goog-Api-Key header either way). Never hard-code the key.

Usage:
  google_maps.py place-search "豊洲PIT" [--limit 5] [--raw] [--no-cache]
  google_maps.py place-details <place_id> [--full] [--raw]
  google_maps.py geocode "宮城県仙台市青葉区中央1-1-1" [--raw] [--no-cache]
  google_maps.py reverse 38.260132,140.882436 [--raw] [--no-cache]
  google_maps.py route --from 35.681236,139.767125 --to "渋谷駅" --mode WALK
                 [--departure 2026-12-22T12:00:00+09:00] [--raw]
  google_maps.py matrix --from A --from B --to C --mode DRIVE [--raw]

--from/--to accept "lat,lon" or a free-text address/place name.
Place/geocode results are cached on disk (venues and stations do not move).
Monthly call counts per API are kept in state/usage.json.
"""
import argparse
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _auth import attach_key, read_json

CONNECTOR = "custom.google-maps"
HOSTS = ["routes.googleapis.com", "places.googleapis.com", "geocode.googleapis.com"]
BASE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(BASE, "state")
CACHE = os.path.join(STATE, "cache")
CACHE_TTL = 30 * 24 * 3600  # places/geocodes: 30 days


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise RuntimeError("redirect refused, verify the endpoint")


def bump_usage(api):
    os.makedirs(STATE, exist_ok=True)
    path = os.path.join(STATE, "usage.json")
    data = {}
    if os.path.exists(path):
        with open(path) as f:
            data = json.load(f)
    month = time.strftime("%Y-%m")
    data.setdefault(month, {})
    data[month][api] = data[month].get(api, 0) + 1
    with open(path, "w") as f:
        json.dump(data, f)
    return data[month][api]


def cache_get(key):
    path = os.path.join(CACHE, hashlib.sha256(key.encode()).hexdigest() + ".json")
    if os.path.exists(path) and time.time() - os.path.getmtime(path) < CACHE_TTL:
        with open(path) as f:
            return json.load(f)
    return None


def cache_put(key, value):
    os.makedirs(CACHE, exist_ok=True)
    path = os.path.join(CACHE, hashlib.sha256(key.encode()).hexdigest() + ".json")
    with open(path, "w") as f:
        json.dump(value, f, ensure_ascii=False)


def call(api, method, url, body=None, field_mask=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if field_mask:
        req.add_header("X-Goog-FieldMask", field_mask)
    attach_key(req, "GOOGLE_MAPS_API_KEY", "X-Goog-Api-Key", CONNECTOR, HOSTS)
    count = bump_usage(api)
    try:
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=30) as resp:
            return read_json(resp), count
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:2000]
        print(json.dumps({"error": f"HTTP {e.code}", "detail": detail,
                          "hint": "403ならAPI有効化・キー制限・請求先リンクを確認。同じリクエストを無変更で再送しない"},
                         ensure_ascii=False, indent=2))
        sys.exit(1)


def waypoint(text):
    parts = text.split(",")
    if len(parts) == 2:
        try:
            return {"location": {"latLng": {"latitude": float(parts[0]),
                                            "longitude": float(parts[1])}}}
        except ValueError:
            pass
    return {"address": text}


def cmd_place_search(args):
    key = f"place-search:{args.query}:{args.limit}"
    if not args.no_cache and not args.raw:
        hit = cache_get(key)
        if hit:
            hit["cached"] = True
            print(json.dumps(hit, ensure_ascii=False, indent=2))
            return
    body = {"textQuery": args.query, "languageCode": "ja",
            "maxResultCount": args.limit}
    mask = ("places.id,places.displayName,places.formattedAddress,"
            "places.location,places.types,places.googleMapsUri")
    raw, count = call("places", "POST",
                      "https://places.googleapis.com/v1/places:searchText",
                      body, mask)
    if args.raw:
        print(json.dumps(raw, ensure_ascii=False, indent=2))
        return
    out = {"source": "Google Places (New)", "query": args.query,
           "usage_this_month": count, "cached": False, "places": []}
    for p in raw.get("places", []):
        loc = p.get("location", {})
        out["places"].append({
            "name": p.get("displayName", {}).get("text"),
            "address": p.get("formattedAddress"),
            "lat": loc.get("latitude"), "lon": loc.get("longitude"),
            "place_id": p.get("id"), "types": p.get("types"),
            "google_maps_uri": p.get("googleMapsUri")})
    cache_put(key, out)
    print(json.dumps(out, ensure_ascii=False, indent=2))


def cmd_place_details(args):
    mask = "id,displayName,formattedAddress,location,types,googleMapsUri"
    if args.full:  # opening hours / rating are higher SKUs; opt-in only
        mask += ",regularOpeningHours,rating,userRatingCount,nationalPhoneNumber,websiteUri"
    pid = urllib.parse.quote(args.place_id, safe="")
    raw, count = call("places", "GET",
                      f"https://places.googleapis.com/v1/places/{pid}?languageCode=ja",
                      None, mask)
    if args.raw:
        print(json.dumps(raw, ensure_ascii=False, indent=2))
        return
    loc = raw.get("location", {})
    out = {"source": "Google Places (New)", "usage_this_month": count,
           "name": raw.get("displayName", {}).get("text"),
           "address": raw.get("formattedAddress"),
           "lat": loc.get("latitude"), "lon": loc.get("longitude"),
           "place_id": raw.get("id"), "types": raw.get("types"),
           "google_maps_uri": raw.get("googleMapsUri")}
    if args.full:
        out["rating"] = raw.get("rating")
        out["user_rating_count"] = raw.get("userRatingCount")
        out["opening_hours"] = raw.get("regularOpeningHours", {}).get("weekdayDescriptions")
        out["phone"] = raw.get("nationalPhoneNumber")
        out["website"] = raw.get("websiteUri")
    print(json.dumps(out, ensure_ascii=False, indent=2))


def _geocode_out(raw, count, query):
    results = raw.get("results") or raw.get("geocodeResults") or []
    out = {"source": "Google Geocoding v4", "query": query,
           "usage_this_month": count, "cached": False, "results": []}
    for r in results:
        loc = (r.get("location") or r.get("geometry", {}).get("location") or {})
        out["results"].append({
            "address": r.get("formattedAddress") or r.get("formatted_address"),
            "lat": loc.get("latitude", loc.get("lat")),
            "lon": loc.get("longitude", loc.get("lng")),
            "place_id": r.get("placeId") or r.get("place_id"),
            "types": r.get("types")})
    return out


def cmd_geocode(args):
    key = f"geocode:{args.address}"
    if not args.no_cache and not args.raw:
        hit = cache_get(key)
        if hit:
            hit["cached"] = True
            print(json.dumps(hit, ensure_ascii=False, indent=2))
            return
    addr = urllib.parse.quote(args.address, safe="")
    raw, count = call("geocoding", "GET",
                      f"https://geocode.googleapis.com/v4/geocode/address/{addr}"
                      "?languageCode=ja&regionCode=JP")
    if args.raw:
        print(json.dumps(raw, ensure_ascii=False, indent=2))
        return
    out = _geocode_out(raw, count, args.address)
    cache_put(key, out)
    print(json.dumps(out, ensure_ascii=False, indent=2))


def cmd_reverse(args):
    key = f"reverse:{args.latlon}"
    if not args.no_cache and not args.raw:
        hit = cache_get(key)
        if hit:
            hit["cached"] = True
            print(json.dumps(hit, ensure_ascii=False, indent=2))
            return
    raw, count = call("geocoding", "GET",
                      f"https://geocode.googleapis.com/v4/geocode/location/{args.latlon}"
                      "?languageCode=ja")
    if args.raw:
        print(json.dumps(raw, ensure_ascii=False, indent=2))
        return
    out = _geocode_out(raw, count, args.latlon)
    cache_put(key, out)
    print(json.dumps(out, ensure_ascii=False, indent=2))


def _duration_min(text):
    if not text:
        return None
    return round(int(text.rstrip("s")) / 60, 1)


def cmd_route(args):
    body = {"origin": waypoint(args.from_), "destination": waypoint(args.to),
            "travelMode": args.mode, "languageCode": "ja", "units": "METRIC",
            "computeAlternativeRoutes": True}
    if args.mode == "DRIVE":
        body["routingPreference"] = "TRAFFIC_AWARE"
    if args.departure:
        body["departureTime"] = args.departure
    mask = ("routes.duration,routes.distanceMeters,routes.description,"
            "routes.legs.steps.travelMode,routes.legs.steps.distanceMeters,"
            "routes.legs.steps.staticDuration,"
            "routes.legs.steps.navigationInstruction,"
            "routes.legs.steps.transitDetails")
    raw, count = call("routes", "POST",
                      "https://routes.googleapis.com/directions/v2:computeRoutes",
                      body, mask)
    if args.raw:
        print(json.dumps(raw, ensure_ascii=False, indent=2))
        return
    out = {"source": "Google Routes", "mode": args.mode,
           "usage_this_month": count, "routes": []}
    for r in raw.get("routes", []):
        steps = []
        for leg in r.get("legs", []):
            for s in leg.get("steps", []):
                step = {"mode": s.get("travelMode"),
                        "distance_m": s.get("distanceMeters"),
                        "duration_min": _duration_min(s.get("staticDuration")),
                        "instruction": s.get("navigationInstruction", {}).get("instructions")}
                td = s.get("transitDetails")
                if td:
                    line = td.get("transitLine", {})
                    step["transit"] = {
                        "line": line.get("name") or line.get("nameShort"),
                        "from": td.get("stopDetails", {}).get("departureStop", {}).get("name"),
                        "to": td.get("stopDetails", {}).get("arrivalStop", {}).get("name"),
                        "departure": td.get("stopDetails", {}).get("departureTime"),
                        "arrival": td.get("stopDetails", {}).get("arrivalTime"),
                        "stops": td.get("stopCount")}
                steps.append(step)
        out["routes"].append({
            "duration_min": _duration_min(r.get("duration")),
            "distance_m": r.get("distanceMeters"),
            "summary": r.get("description"), "steps": steps})
    if not out["routes"]:
        out["note"] = ("経路なし。日本国内の公共交通はGoogle対象外"
                       "（NAVITIME側を使うこと）")
    print(json.dumps(out, ensure_ascii=False, indent=2))


def cmd_matrix(args):
    body = {"origins": [{"waypoint": waypoint(o)} for o in args.from_],
            "destinations": [{"waypoint": waypoint(d)} for d in args.to],
            "travelMode": args.mode, "languageCode": "ja", "units": "METRIC"}
    if args.mode == "DRIVE":
        body["routingPreference"] = "TRAFFIC_AWARE"
    if args.departure:
        body["departureTime"] = args.departure
    mask = "originIndex,destinationIndex,duration,distanceMeters,status,condition"
    raw, count = call("routes", "POST",
                      "https://routes.googleapis.com/distanceMatrix/v2:computeRouteMatrix",
                      body, mask)
    if args.raw:
        print(json.dumps(raw, ensure_ascii=False, indent=2))
        return
    elements = raw if isinstance(raw, list) else raw.get("elements", [])
    out = {"source": "Google Route Matrix", "mode": args.mode,
           "usage_this_month": count, "elements": []}
    for e in elements:
        out["elements"].append({
            "origin": args.from_[e.get("originIndex", 0)],
            "destination": args.to[e.get("destinationIndex", 0)],
            "duration_min": _duration_min(e.get("duration")),
            "distance_m": e.get("distanceMeters"),
            "condition": e.get("condition")})
    print(json.dumps(out, ensure_ascii=False, indent=2))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("place-search")
    s.add_argument("query")
    s.add_argument("--limit", type=int, default=5)
    s.add_argument("--raw", action="store_true")
    s.add_argument("--no-cache", action="store_true")
    s.set_defaults(fn=cmd_place_search)

    s = sub.add_parser("place-details")
    s.add_argument("place_id")
    s.add_argument("--full", action="store_true",
                   help="営業時間・評価など上位SKUフィールドも取る")
    s.add_argument("--raw", action="store_true")
    s.set_defaults(fn=cmd_place_details)

    s = sub.add_parser("geocode")
    s.add_argument("address")
    s.add_argument("--raw", action="store_true")
    s.add_argument("--no-cache", action="store_true")
    s.set_defaults(fn=cmd_geocode)

    s = sub.add_parser("reverse")
    s.add_argument("latlon", help="lat,lon")
    s.add_argument("--raw", action="store_true")
    s.add_argument("--no-cache", action="store_true")
    s.set_defaults(fn=cmd_reverse)

    s = sub.add_parser("route")
    s.add_argument("--from", dest="from_", required=True)
    s.add_argument("--to", required=True)
    s.add_argument("--mode", default="WALK",
                   choices=["WALK", "DRIVE", "BICYCLE", "TRANSIT", "TWO_WHEELER"])
    s.add_argument("--departure", help="RFC3339 例 2026-12-22T12:00:00+09:00")
    s.add_argument("--raw", action="store_true")
    s.set_defaults(fn=cmd_route)

    s = sub.add_parser("matrix")
    s.add_argument("--from", dest="from_", action="append", required=True)
    s.add_argument("--to", action="append", required=True)
    s.add_argument("--mode", default="DRIVE",
                   choices=["WALK", "DRIVE", "BICYCLE", "TRANSIT", "TWO_WHEELER"])
    s.add_argument("--departure")
    s.add_argument("--raw", action="store_true")
    s.set_defaults(fn=cmd_matrix)

    args = p.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
