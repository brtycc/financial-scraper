
import json
from pathlib import Path


def export_json(data, output_path):
    """
    Exporta información a JSON y crea
    automáticamente las carpetas necesarias.
    """

    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8") as file:
        json.dump(
            data,
            file,
            ensure_ascii=False,
            indent=2
        )

    print(f"Archivo exportado: {path}")

