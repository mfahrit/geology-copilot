from pathlib import Path

# Proje kökü
ROOT_DIR = Path(__file__).resolve().parent.parent

# Klasörler
DATA_DIR = ROOT_DIR / "data"
SAMPLES_DIR = ROOT_DIR / "samples"
DOCS_DIR = ROOT_DIR / "docs"
FRONTEND_DIR = ROOT_DIR / "frontend"
SERVER_HOST = "127.0.0.1"
SERVER_PORT = 8080
DATA_MODEL_VERSION = "0.4"
ANALYSIS_VERSION = "0.4"

# DXF Dosyaları
FAULT_DXF = SAMPLES_DIR / "fay_gruplu.dxf"
CONTACT_DXF = SAMPLES_DIR / "kontak_gruplu.dxf"

# JSON Dosyaları
FAULTS_JSON = DATA_DIR / "faults.json"
CONTACTS_JSON = DATA_DIR / "contacts.json"
DATABASE_PATH = DATA_DIR / "geology.sqlite3"

# Spatial reference supplied for the current mine data.
SPATIAL_REFERENCE = {
    "crs": "ITRF96 / TM30",
    "horizontal_units": "m",
    "vertical_units": "m",
    "elevation_reference": "sea level (specific datum unspecified)",
    "sources_share_reference": True,
    "axes": {
        "x": "easting",
        "y": "northing",
        "z": "elevation",
        "positive_x": "east",
        "positive_y": "north",
        "positive_z": "up",
    },
}