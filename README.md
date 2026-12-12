# Financial scraper

Genera el catálogo (`catalog.json`) que consume la app comparadora, a partir de
las tasas activas que publica la SBS, y lo publica en GitHub Pages.

```
SBS (HTML) ─► collectors/ ─► normalizer ─► quality ─┐
                                                    ├─► mapping/to_catalog ─► validate ─► catalog.json
config/entities.yaml + config/products.yaml ────────┘
```

## Qué es y qué no es este catálogo

La SBS publica **una cosa**: la TEA *promedio de cartera* por entidad y tipo de
crédito. **No es una oferta ni la tasa que una persona recibiría.** Todo lo demás
(rangos de monto y plazo, seguro, comisiones, requisitos) NO sale de la SBS y
viene de `src/config/products.yaml`. Mientras un producto no tenga
`terms_verified_at`, se publica con `verifiedAt: null` y una condición visible
que lo advierte. Cada producto lleva `rateBasis: "sbs_portfolio_average"`.

Los préstamos personales se publican en **dos productos por plazo** (hasta 12
meses / más de 12 meses) porque la SBS los separa y las tasas difieren mucho.

## Uso

```sh
pip install -r requirements.txt

python -m src.main                         # descarga de la SBS y genera el catálogo
python -m src.main --dry-run               # valida sin escribir nada
python -m src.main --from-file data/processed/sbs_active_rates.json   # sin red
python -m unittest discover -s tests       # pruebas
```

Si un control de calidad falla (caída de registros, tasas desalineadas, catálogo
fuera de contrato) el proceso termina con error y **no publica**. `--force`
omite los errores; úsalo solo después de revisarlos.

## Verificar un producto (el trabajo manual importante)

1. Abre la web oficial del producto y confirma monto, plazo, seguro, comisiones
   y requisitos.
2. Agrega una entrada en `overrides` de `src/config/products.yaml` (hay un
   ejemplo comentado) con `terms_verified_at` y los valores reales.
3. Ejecuta `python -m src.main --dry-run` y haz commit. El workflow republica.

`verifiedAt` pasa a ser `terms_verified_at`; la app marca "Desactualizado" a los
90 días, así que hay que re-verificar periódicamente.

## Publicación (GitHub Pages)

`.github/workflows/publish.yml` corre cada lunes, ejecuta pruebas y pipeline,
hace commit de `data/` y despliega. En *Settings → Pages* elige **Source:
GitHub Actions**. El catálogo queda en:

```
https://<usuario>.github.io/<repo>/api/v1/catalog
```

GitHub Pages responde con `Access-Control-Allow-Origin: *`, así que el
navegador de la app puede leerlo. En la app:

```
VITE_CATALOG_API_URL=https://<usuario>.github.io/<repo>/api/v1
```

## Pendiente (fases siguientes)

- Ahorros y depósitos: hoy `savings` sale vacío.
- Cajas y financieras (la URL de la SBS usa `tip=B`, banca múltiple).
- Categorías sin equivalente en la SBS (`improvement`, `agreement`, `other`).
- `src/scrapers/bank_scraper.py` es un experimento que solo imprime; no
  alimenta el catálogo.
