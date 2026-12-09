"""Manually seeded from G510 firmware RE (fw V4.5.20_0118, 2026-07-11), NOT the V3 catalogue.

lumi.camera.agl017 (G510) is not yet in the cloud catalogue; the AI-sensor traits in data.json
are cross-model-consensus wire_paths (see docs/dev/camera_agl017_rid_identifications.json).
Loader boilerplate matches the auto-generated model packages.
"""
from pathlib import Path
from custom_components.aqara_lanlink.device.models._loader import load_model_data
globals().update(load_model_data(Path(__file__).parent))
