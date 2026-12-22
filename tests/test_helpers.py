"""Offline unit tests (no API calls, no keys needed).

Run: python3 -m pytest tests/  (or plain python3 tests/test_helpers.py)
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import google_maps as gm


def test_waypoint_coords():
    w = gm.waypoint("35.681236,139.767125")
    assert w["location"]["latLng"]["latitude"] == 35.681236


def test_waypoint_address():
    assert gm.waypoint("東京駅") == {"address": "東京駅"}


def test_duration_min():
    assert gm._duration_min("294s") == 4.9
    assert gm._duration_min(None) is None


if __name__ == "__main__":
    test_waypoint_coords()
    test_waypoint_address()
    test_duration_min()
    print("ok")
