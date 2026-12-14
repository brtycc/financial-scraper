"""Punto de entrada.

    python -m src.main                          # descarga de la SBS y publica el catálogo
    python -m src.main --from-file data/processed/sbs_active_rates.json   # sin red
    python -m src.main --dry-run                # valida sin escribir archivos
    python -m src.main --from-file data/processed/sbs_active_rates.json \
        --passive-banks bancos.html --passive-cajas cajas.html   # todo sin red
    python -m src.main --force                  # ignora errores de calidad (con cuidado)
"""

import argparse
import sys
from pathlib import Path

from src.pipeline import RunOptions, run


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Genera el catálogo financiero desde la SBS.")
    parser.add_argument("--from-file", type=Path, help="usa un staging existente en vez de la SBS")
    parser.add_argument("--dry-run", action="store_true", help="no escribe archivos")
    parser.add_argument("--force", action="store_true", help="publica aunque haya errores")
    parser.add_argument("--passive-banks", type=Path, help="HTML guardado de tasas pasivas (bancos)")
    parser.add_argument("--passive-cajas", type=Path, help="HTML guardado de tasas pasivas (cajas)")
    parser.add_argument("--retasas-accounts", type=Path, help="HTML guardado de Retasas (cuentas de ahorro)")
    parser.add_argument("--retasas-terms", type=Path, help="HTML guardado de Retasas (depósitos a plazo)")
    args = parser.parse_args(argv)

    return run(
        RunOptions(
            from_file=args.from_file,
            dry_run=args.dry_run,
            force=args.force,
            passive_banks=args.passive_banks,
            passive_cajas=args.passive_cajas,
            retasas_accounts=args.retasas_accounts,
            retasas_terms=args.retasas_terms,
        )
    )


if __name__ == "__main__":
    sys.exit(main())
