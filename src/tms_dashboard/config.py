#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Configuration settings for TMS Experiment Dashboard"""

from pathlib import Path

# Project paths
PROJECT_ROOT = Path(__file__).parent.parent.parent
DATA_DIR = PROJECT_ROOT / "data"
STATIC_DIR = PROJECT_ROOT / "src" / "tms_dashboard" / "static"
IMAGES_DIR = STATIC_DIR / "images"
OBJECTS_DIR = STATIC_DIR / "objects"

# Socket connection settings
DEFAULT_HOST = 'localhost'
DEFAULT_PORT = 5000

# NiceGUI settings
NICEGUI_PORT = 8084
NICEGUI_RELOAD = False

# CSV output settings
CSV_FILE = 'nice_details.csv'
CSV_PATH = DATA_DIR / CSV_FILE

# Ensure data directory exists
DATA_DIR.mkdir(exist_ok=True)

NEURONE_IP = '192.168.200.220'
NEURONE_PORT = 50000

# EMG backend: 'neuroone' or 'brainproducts'.
EMG_BACKEND = 'neuroone'
BRAINPRODUCTS_HOST = '127.0.0.1'
BRAINPRODUCTS_PORT = 51244  # BrainVision Recorder RDA float32; enable Remote Data Access.
BRAINPRODUCTS_CHANNEL = 'EMG'  # Match the channel name configured in Recorder.
BRAINPRODUCTS_TMS_MARKERS = ('S 10',)  # Match the TMS marker descriptions in Recorder.

# MEP times relative to the TMS pulse, in milliseconds.
MEP_BASELINE_START_MS = -50
MEP_BASELINE_END_MS = -10
MEP_WINDOW_START_MS = MEP_BASELINE_START_MS
MEP_WINDOW_END_MS = 40

