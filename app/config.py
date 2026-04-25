from pathlib import Path
import yaml

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_DIR = BASE_DIR / "configs"

def load_yaml(name: str) -> dict:
    with open(CONFIG_DIR / name, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)

def load_settings() -> dict:
    return {
        "assets": load_yaml("assets.yaml"),
        "risk": load_yaml("risk.yaml"),
    }
