from pathlib import Path

import yaml

CONFIG_DIR = Path(__file__).parent


def load_yaml(name: str) -> dict:
    with (CONFIG_DIR / name).open(encoding="utf-8") as file:
        return yaml.safe_load(file) or {}


def load_entities() -> dict:
    return load_yaml("entities.yaml")["entities"]


def load_products() -> dict:
    data = load_yaml("products.yaml")
    data.setdefault("overrides", {})
    data["overrides"] = data["overrides"] or {}
    data["product_links"] = data.get("product_links") or {}
    return data


def load_savings() -> dict:
    data = load_yaml("savings.yaml")
    data["overrides"] = data.get("overrides") or {}
    return data
