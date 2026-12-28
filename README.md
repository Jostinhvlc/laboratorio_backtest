# Laboratorio Local de Backtesting Algorítmico

Entorno local reproducible orientado a la **falsificación** de estrategias de trading multi-activo (acciones, cripto, forex, futuros, índices) antes de considerar capital real.

## Reglas no negociables
1. **Causalidad estricta:** señal en el cierre de `t` → ejecución en `open[t+1]`.
2. **Pesimismo por defecto:** ante colisión SL/TP intra-barra sin datos menores, se ejecuta SL primero; los gaps se ejecutan al `open` con slippage.
3. **Holdout Vault:** el tramo final (20–30%) no se usa para optimizar y se evalúa una sola vez (bloqueado en `registry.sqlite`).
4. **Cero amnesia (`N_trials`):** cada corrida se registra en `resultados/registry.sqlite` para calcular DSR y PBO.
5. **Reproducibilidad:** semilla fija, hash SHA-256 de datos, commit de Git y carpeta autocontenida `resultados/exp_<id>/`.

## Instalación con conda
```bash
conda env create -f environment.yml
conda activate laboratorio-backtest
```

Si prefieres instalar en un entorno Python existente:
```bash
pip install -e ".[dev]"
```

## Estructura
```text
laboratorio_backtest/
├── environment.yml
├── pyproject.toml
├── configuracion/
│   ├── mercados/           # acciones.yaml, cripto.yaml, forex.yaml
│   └── experimentos/       # Pre-registro YAML por estrategia
├── datos/
│   ├── crudo/              # CSV, XLSX, Parquet originales
│   ├── procesado/          # Parquet normalizados en UTC
│   ├── holdout/            # Cortes del Holdout Vault
│   └── metadata/           # SHA-256, TZ, ajustes, periods_per_year
├── src/laboratorio/        # Código fuente modular
├── resultados/             # registry.sqlite y exp_<id>/
├── cuadernos/              # Exploración de solo lectura
└── tests/                  # Suite pytest (truncation, contabilidad, etc.)
```

## Uso rápido
```bash
# Iniciar el dashboard web local (doble clic en iniciar_dashboard.bat o por consola)
.\iniciar_dashboard.ps1
# o:
python -m laboratorio.web

# Ejecutar pruebas automáticas
pytest

# Ejecutar demo completa de falsificación sobre datos sintéticos multi-activo
lab-backtest --demo

# Ingestar un archivo real local (CSV, XLSX o Parquet)
lab-backtest --ingest datos/crudo/BTCUSDT.csv --symbol BTCUSDT --market cripto

# Correr un experimento pre-registrado con datos reales
lab-backtest --config configuracion/experimentos/demo_cruce_medias.yaml

# Evaluar Holdout Vault (solo una vez por experimento)
lab-backtest --config configuracion/experimentos/mi_experimento.yaml --holdout

# Ver historial de intentos registrados (N_trials)
lab-backtest --list-runs
```

## Datos sintéticos (sin datos propios)

La plataforma funciona íntegramente con datos sintéticos deterministas (misma semilla → mismo dataset), tanto en modo demo como respaldo automático en modo local:

```bash
# Demo con preset y numero de barras personalizados
lab-backtest --demo --preset trend --bars 1200

# Experimento "real" aunque falten los Parquet locales: genera respaldo sintetico y lo avisa
lab-backtest --config configuracion/experimentos/demo_cruce_medias.yaml --preset regime --bars 900
```

Presets disponibles (`SYNTHETIC_PRESETS` en `laboratorio.ingesta.sintetica`):

| Preset | Comportamiento |
| --- | --- |
| `random_walk` | Paseo aleatorio GBM (referencia nula) |
| `regime` | Regímenes Markov persistentes (alcista/lateral/bajista) con saltos de volatilidad y colas Student-t |
| `trend` | Tendencia persistente AR(1) con volatilidad agrupada |
| `mean_reversion` | Reversión a la media con reversión de shocks |
| `vol_clustering` | Agrupamiento GARCH-like de volatilidad |
| `crisis` | Colas gruesas, saltos y episodios de crash |

- La frecuencia del calendario depende del perfil de mercado (`acciones`/`forex` → días hábiles `B`; `cripto` → diario `1D`).
- `correlation` controla la correlación entre activos (por defecto 0.35).
- El manifiesto del experimento (`manifest.json`) y la respuesta de la API incluyen `data_source`: `local`, `synthetic` o `synthetic_fallback`.

## API y dashboard web

El dashboard (`python -m laboratorio.web` o `iniciar_dashboard.ps1`) expone además:

- `POST /api/synthetic/preview`: estadísticas de un dataset sintético sin persistirlo (retorno, volatilidad anual, MDD, skew, curtosis, correlación media realizada).
- `POST /api/synthetic/materialize`: genera y guarda Parquet + metadata SHA-256 en `datos/procesado` y `datos/metadata` (útil para trabajar sin CSV propios).
- `POST /api/experiments/run`: acepta `synthetic_preset`, `synthetic_correlation` y `auto_fallback_synthetic`. En modo `real`, si falta algún Parquet local y el fallback está activo, genera un dataset sintético completo y responde `data_source="synthetic_fallback"`; si se desactiva, devuelve 400 con los símbolos faltantes.
- `GET /api/overview`: incluye `synthetic_presets` y `has_local_data`.

En la interfaz: selector de preset y correlación en «Ejecutar», previsualización tabular del dataset sintético, selector de datasets locales con fallback automático, generación de Parquet sintético en «Datos locales», barra de progreso por fases y nuevas tarjetas de validación.

## Validación y métricas añadidas

- **PSR y MinTRL** (Bailey & López de Prado): `risk_adjusted.psr`, `psr_z_stat` y `min_track_record_length_bars` (puede ser `null` si el Sharpe es muy débil o negativo).
- **Errores HAC (Newey-West)** en benchmark OLS: `alpha_hac_pvalue`, `beta_hac_pvalue`, `hac_maxlags` y `aligned_bars`.
- **Regímenes GMM causales** (`validation.regimes_gmm`): `GaussianMixture` + `StandardScaler` ajustados solo en la primera mitad (train) con features desplazadas (t-1); regímenes `risk_on`/`neutral`/`risk_off` con barras, peso, Sharpe, retorno total y medio. Se conserva `validation.regimes` sin cambios.
- **Diagnóstico de calidad de datos** (`validation.data_quality` por símbolo): ADF de retornos y precio, Ljung-Box, Jarque-Bera, asimetría/curtosis y outliers con `IsolationForest`.
- **Walk-forward purgado** (`TimeSeriesSplit` con `gap=purge+embargo`) y **cache de backtests por corrida** (clave: estrategia, parámetros, `allow_short`, motor y barras) reutilizado por sensibilidad, heatmap y matriz PBO sin alterar resultados.

Gráficos generados (11 PNG en `resultados/exp_<id>/graficos/`): se añaden `10_regimenes_gmm.png` y `11_diagnostico_datos.png` junto a los nueve existentes.

