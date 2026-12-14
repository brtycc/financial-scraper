# Financial scraper

Genera el catálogo (`catalog.json`) que consume la app comparadora, a partir de
las tasas activas que publica la SBS, y lo publica en GitHub Pages.

```
SBS (HTML) ─► collectors/ ─► normalizer ─► quality ─┐
                                                    ├─► mapping/to_catalog ─► validate ─► catalog.json
config/entities.yaml + config/products.yaml ────────┘
```

## Qué es y qué no es este catálogo

La SBS publica **una cosa**: la TEA *promedio de las operaciones de los últimos 30
días útiles* (no de la cartera total) por entidad y tipo de
crédito. **No es una oferta ni la tasa que una persona recibiría.** Todo lo demás
(rangos de monto y plazo, seguro, comisiones, requisitos) NO sale de la SBS y
viene de `src/config/products.yaml`. Mientras un producto no tenga
`terms_verified_at`, se publica con `verifiedAt: null` y una condición visible
que lo advierte. Cada producto lleva `rateBasis: "sbs_portfolio_average"`.

Los préstamos personales se publican en **dos productos por plazo** (hasta 12
meses / más de 12 meses) porque la SBS los separa y las tasas difieren mucho.

## Ahorros (tasas pasivas)

Fuente: páginas de tasas pasivas de la SBS, bancos (`tip=B`) y cajas municipales
(`tip=C`). Por entidad y moneda dan la TEA de **cuenta de ahorro** y de **depósito
a plazo por tramos** (hasta 30, 31-90, 91-180, 181-360, más de 360 días).

- Cuenta de ahorro: tasa "Depósitos de Ahorro" (todos los depositantes).
- Depósito a plazo: tasa de **personas naturales** (la de "todos" la dominan los
  depósitos de empresas, con montos mucho mayores). CTS no se usa.
- Cada tramo es un producto con sus meses (1 / 2-3 / 4-6 / 7-12 / 13-60).
- **Periodos distintos:** bancos = últimos 30 días útiles; cajas = el último mes
  publicado (con rezago). Cada producto lleva su fecha en `source.publishedAt`.
- La SBS **no publica** comisión de mantenimiento, saldo mínimo, capitalización ni
  retiro anticipado: son supuestos de `src/config/savings.yaml`, marcados como sin
  verificar. La app no los cuenta en el filtro "Sin comisión".
- Si la SBS no responde, se reutilizan los últimos datos guardados
  (`data/processed/sbs_passive_rates.json`) con una advertencia; si tienen más de 3
  veces su antigüedad normal, el proceso falla.

Para probar sin red: `python -m src.main --from-file data/processed/sbs_active_rates.json
--passive-banks bancos.html --passive-cajas cajas.html`. Los HTML de ejemplo están
en `tests/fixtures/`.

## Tarifas registradas (portal Retasas de la SBS) — la fuente preferida para ahorros en soles

Los promedios de las tasas pasivas **no sirven para decidir una cuenta**: mezclan todas las
cuentas del banco (Ripley: 0.11 % de promedio frente a 4.5 % de su cuenta Ahorro Plus).
Por eso, para soles, se usan las tarifas que cada entidad registra en la SBS
(`/download/TipoTasa/files/`):

- `00049_2_15`: la cuenta de ahorro con cobro de mantenimiento **que más clientes tiene**
  (por entidad). Trae monto de apertura, saldo mínimo para rendir, TEA (a veces por tramos
  de saldo) y comisión. Se publica el tramo del saldo mínimo (la tasa más baja que ya rinde);
  los demás tramos se informan en las condiciones.
- `00091_2_15`: depósito a plazo de S/ 10,000 a 360 días (producto de exactamente 12 meses).

Detalles que importan:
- **La fecha "Actualizado al" de esos archivos es la de hoy del navegador, no la del dato.**
  Se guarda la fecha de consulta (`source.collectedAt`) y así se etiqueta.
- La comisión viene en texto ("S/ 8 para saldos menores a S/ 500") o en una nota al pie; se
  convierte a `monthlyFee` + `feeWaivedFrom` (saldo desde el cual no se cobra). Si no se
  entiende la condición, se cobra siempre y se avisa.
- La TREA puede ser negativa (incluye comisiones sobre un saldo de ejemplo): nunca se usa
  como tasa; se usa la TEA.
- Solo cubre la cuenta **con** cobro de mantenimiento (faltan Caja Huancayo y Caja Piura,
  que usan el promedio) y solo soles. Los archivos están en cp1252, no UTF-8.
- Si la lectura falla se reutilizan los datos guardados con su fecha original
  (`data/processed/sbs_retasas.json`); a los 90 días el proceso falla.

Sin red: `--retasas-accounts tests/fixtures/sbs_retasas_ahorros_pen.htm
--retasas-terms tests/fixtures/sbs_retasas_plazo_pen.htm`.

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

- Cuentas de ahorro SIN cobro de mantenimiento y tablas en dólares de Retasas.
- Cajas en créditos (la página activa `tip=C` existe) y financieras (`tip=F`).
- Más cajas: solo están Huancayo, Arequipa y Piura (las de la app).
- Categorías sin equivalente en la SBS (`improvement`, `agreement`, `other`).
- `src/scrapers/bank_scraper.py` es un experimento que solo imprime; no
  alimenta el catálogo.
