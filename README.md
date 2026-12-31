# Laboratorio Local de Backtesting Algorítmico

Entorno local reproducible orientado a la **falsificación** de estrategias de trading multi-activo (acciones, cripto, forex, futuros, índices) antes de considerar capital real.

## Reglas no negociables
1. **Causalidad estricta:** señal en el cierre de `t` → ejecución en `open[t+1]`.
2. **Pesimismo por defecto:** ante colisión SL/TP intra-barra sin datos menores, se ejecuta SL primero; los gaps se ejecutan al `open` con slippage.
3. **Holdout Vault:** el tramo final (20–30%) no se usa para optimizar y se evalúa una sola vez (bloqueado en `registry.sqlite`).
4. **Cero amnesia (`N_trials`):** cada corrida se registra en `resultados/registry.sqlite` para calcular DSR y PBO.
5. **Reproducibilidad:** semilla fija, hash SHA-256 de datos, commit de Git y carpeta autocontenida `resultados/exp_<id>/`.

## Instalación (Python 3.12–3.14)

### Con conda
```bash
conda env create -f environment.yml
conda activate laboratorio-backtest
```

### Con pip en un entorno existente
```bash
pip install -e ".[dev]"            # dashboard + tests; motor interno (sin NautilusTrader)
pip install -e ".[dev,nautilus]"   # añade NautilusTrader 1.231.0 (opcional)
```

Extras disponibles: `nautilus` (motor NautilusTrader), `dev` (pytest, ruff, duckdb), `web` (FastAPI/uvicorn) e `ibkr` (`ibapi`, solo para broker real).

### Motor de backtest: NautilusTrader (opcional)

El proyecto puede usar [`nautilus_trader==1.231.0`](https://nautechsystems.io/) para la definición de instrumentos (`Instrument`, `BarType`) y metadatos del venue, manteniendo intactas las capas de métricas, validación, registro y reportes. La lógica de ejecución (causalidad `t → open[t+1]`, colisión SL/TP pesimista, costes) es equivalente en ambos motores.

- Si `nautilus_trader` está instalado (extra `nautilus`), `NautilusBacktestEngine` lo reporta en la metadata (`"engine": "nautilus_trader"`, `nautilus_version: "1.231.0"`).
- Si no está instalado, el dashboard y la CLI funcionan igual con el **motor interno equivalente** (`"engine": "laboratorio_engine"`, `nautilus_version: null`); los módulos de live/paper hacen import diferido y responden con un error claro.
- `nautilus_trader==1.231.0` publica wheels Linux `manylinux_2_35` (glibc ≥ 2.35) y sdist que requiere Rust ≥ 1.97.1 + Cython; no es instalable en entornos con glibc antigua ni en Vercel (Amazon Linux 2023, glibc 2.34).

## Estructura
```text
laboratorio_backtest/
├── environment.yml
├── pyproject.toml
├── app.py                  # Entrypoint de Vercel (root efímero en /tmp + export de la app FastAPI)
├── vercel.json             # Configuración de la función Python (maxDuration 300, excludeFiles)
├── .python-version         # 3.14 (runtime de Vercel)
├── deploy_seed/            # Semilla opcional: datasets sintéticos + experimento demo
├── scripts/                # Utilidades (generar_deploy_seed.py)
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

El dashboard (`python -m laboratorio.web`, `iniciar_dashboard.ps1` o `iniciar_dashboard.bat`) es una aplicación local con cuatro vistas (Experimento, Ejecutar, Datos locales y Registro) y tipografías **empaquetadas en local** (`Instrument Sans`, `Instrument Serif`, `Geist Mono` en `src/laboratorio/web/static/fonts/*.woff2`), sin peticiones a CDNs externos.

Endpoints principales:

- `GET /api/overview`: mercados, estrategias/esquemas, runs, presets sintéticos y catálogo de datasets enriquecido (`quality`, `sparkline`, `coverage_strip`, `source_type`, `total_return_pct`, `bars_per_year`, `parquet_exists`).
- `POST /api/synthetic/preview`: estadísticas y `sparkline` de un dataset sintético sin persistirlo (retorno, volatilidad anual, MDD, skew, curtosis, correlación media realizada).
- `POST /api/synthetic/materialize`: genera y guarda Parquet + metadata SHA-256 en `datos/procesado` y `datos/metadata`. Acepta `overwrite=true` para reemplazar símbolos existentes (si no, responde 409).
- `POST /api/data/inspect`: inspecciona un CSV/XLSX/Parquet antes de persistir (columnas crudas, filas, `suggested_map`, validación OHLCV y diagnóstico de calidad) sin escribir nada.
- `POST /api/data/upload`: ingesta definitiva con `symbol`, `market`, `source_timezone`, `splits_dividends_adjusted` y `column_map_json` (`{columna_origen: canonico}`).
- `GET /api/data/{symbol}/detail`: ficha completa (serie, resumen, calidad, huecos, esquema, primeras/últimas filas, metadata y tamaño).
- `DELETE /api/data/{symbol}`: elimina el Parquet procesado y su metadata del catálogo.
- `GET /api/experiments/{id}`: incluye `period_returns_pct`, `benchmark_points`, `side_breakdown`, `equity_series` y `monthly_returns` para los gráficos interactivos.
- `GET /api/experiments/{id}/report`: exportación HTML autocontenida y **100 % gráfica** (12 figuras PNG embebidas en base64, sin tablas ni resúmenes de métricas en texto).

### Interfaz web

- **Experimento**: resumen sin resúmenes de métricas en texto plano. KPI strip de titulares + equity/drawdown interactivo (`$` / `%`, benchmark y readout), heatmap mensual, y seis paneles SVG generados en cliente: distribución de retornos y evidencia estadística (VaR/CVaR/Cornish-Fisher, PSR, MinTRL, HAC, CAGR recortado), ratios con IC bootstrap 95 %, benchmark/captura/costes (scatter α/β OLS+HAC, captura alcista/bajista, composición de fricción, turnover), episodios de drawdown y retorno anual, distribución de PnL por operación (colas, Pareto, rachas, Kelly) y desglose direccional Total/Long/Short. Subpestañas de falsificación, galería de gráficos y operaciones.
- **Ejecutar**: modos demo/local, presets de validación, previsualización sintética y clonado de experimentos.
- **Datos locales**: catálogo con KPIs, buscador, filtros por origen/mercado, ordenación, tarjetas con sparkline/insignia de origen/nota de calidad/cobertura/avisos; ficha lateral con pestañas Resumen, Calidad, Esquema, Metadatos y Muestras; asistente de carga de 5 pasos (Archivo → Mapeo → Validación → Identidad → Resultado) con autodetección de columnas, mapeo manual, errores de integridad y confirmación de reemplazo; generador sintético con vista previa en vivo; borrado con diálogo de confirmación propio; «Usar en backtest» carga el dataset en el formulario de ejecución.
- **Registro**: comparación de dos experimentos con curva normalizada y contraste de métricas, filtros y tabla histórica de intentos.

## Validación y métricas añadidas

- **PSR y MinTRL** (Bailey & López de Prado): `risk_adjusted.psr`, `psr_z_stat` y `min_track_record_length_bars` (puede ser `null` si el Sharpe es muy débil o negativo).
- **Errores HAC (Newey-West)** en benchmark OLS: `alpha_hac_pvalue`, `beta_hac_pvalue`, `alpha_hac_tstat`, `hac_maxlags` y `aligned_bars`.
- **Regímenes GMM causales** (`validation.regimes_gmm`): `GaussianMixture` + `StandardScaler` ajustados solo en la primera mitad (train) con features desplazadas (t-1); regímenes `risk_on`/`neutral`/`risk_off` con barras, peso, Sharpe, retorno total y medio. Se conserva `validation.regimes` sin cambios.
- **Diagnóstico de calidad de datos** (`validation.data_quality` por símbolo): ADF de retornos y precio, Ljung-Box, Jarque-Bera, asimetría/curtosis y outliers con `IsolationForest`.
- **Walk-forward purgado** (`TimeSeriesSplit` con `gap=purge+embargo`) y **cache de backtests por corrida** (clave: estrategia, parámetros, `allow_short`, motor y barras) reutilizado por sensibilidad, heatmap y matriz PBO sin alterar resultados.
- **Riesgo y colas** (`metrics.risk`): `ulcer_index_pct`, `pain_index_pct`, `var_cf_95/99` (Cornish-Fisher), `top_drawdowns` (episodios pico→valle con duración y recuperación), `downside_deviation_annual`, `down_capture` y drawdown medio/recuperación.
- **Ratios ajustados** (`metrics.risk_adjusted`): `calmar`, `omega`, `martin_ratio`, `sterling_ratio`, `recovery_factor`, `gain_to_pain_ratio`, `tail_ratio` y `sharpe_ci_95_low/high` + `sortino_ci_95_low/high` (block bootstrap), además de `skewness`, `excess_kurtosis` y `hac_mean_t_stat`/`hac_mean_se` en `metrics.distribution_and_trades`.
- **Benchmark** (`metrics.benchmark`): `alpha_annual`, `beta`, `alpha_tstat`, `r_squared`, `correlation`, `tracking_error_annual`, `information_ratio`, `active_return_annual`, `treynor_ratio`, `batting_average_pct`, `beat_rate_12m_pct`, `upside_capture_pct`, `downside_capture_pct`, `capture_ratio`, `benchmark_total_return`, `benchmark_volatility_annual` y `benchmark_sharpe`.
- **Trades y concentración** (`metrics.distribution_and_trades`): `net_pnl_ex_top5_trades`, `net_pnl_ex_top_bottom5_trades`, `top_5pct_pnl_share`, `kelly_fraction`, `half_kelly`, `sqn`, `max_consecutive_wins/losses`, `avg_bars_held_wins/losses`, `largest_win/loss`, `expectancy_per_trade`, `profit_factor`, `win_loss_ratio` y `total_costs`.
- **Costes y estructura** (`metrics.costs_and_structure`): `turnover`, `avg_exposure_pct`, desglose `total_commission`/`total_slippage`/`total_spread`/`total_financing`/`total_costs`, `costs_pct_of_abs_gross`, `liquidity_capped_orders`.
- **Calendario** (`metrics.calendar`): `yearly` (retorno por año) y `monthly_summary`.
- **Calidad de datos en catálogo** (`laboratorio.ingesta.loader`): `compute_coverage`, `summarize_quality` (`quality_score`, `quality_grade`, `issues`, `coverage_pct`, `zero_volume_bars`, `expected_bars`, `span_days`), `peek_raw_file` y `suggest_column_map`.

### Gráficos y exportación

Se generan **12 PNG** en `resultados/exp_<id>/graficos/`: los once anteriores más `12_perfil_metricas.png` (perfil de métricas vs umbrales/baselines). El reporte HTML (`export_html_report` en `laboratorio.reportes.graficos`) es autocontenido y solo incluye gráficos: 12 `<figure>` con títulos en español, sin tablas ni claves/valores de métricas; las imágenes se embeben como `data:image/png;base64`.

## Ejecución live / paper trading (Fase 2)

La plataforma incluye `NautilusLiveEngine` para conectar a venues de ejecución reales o simulados. **Requiere el extra `nautilus`** (`pip install -e ".[dev,nautilus]"`) y un proceso persistente; sin `nautilus_trader` el resto del laboratorio funciona normal y `POST /api/live/connect` responde `503` con un mensaje explicativo (comportamiento esperado en Vercel). Se soportan dos venues:

- **Sandbox** (NautilusTrader venue simulado): ideal para validación sin riesgo.
- **IBKR** (Interactive Brokers Gateway / TWS): ejecución en modo paper o live con capital real.

### Configuración

Copia `.env.example` a `.env` y rellena las credenciales:

```bash
cp .env.example .env
# Editar .env con tus valores de IBKR y modo de operación
```

Variables clave:

| Variable | Descripción | Valor por defecto |
|---|---|---|
| `LAB_MODE` | `paper` o `live` | `paper` |
| `LAB_VENUE` | `SANDBOX` o `IBKR` | `SANDBOX` |
| `LAB_VENUE_TYPE` | `sandbox` o `ibkr` | `sandbox` |
| `LAB_INITIAL_CAPITAL` | Capital inicial | `100000.0` |
| `IBKR_HOST` / `IBKR_PORT` | Host y puerto de IBKR Gateway/TWS | `127.0.0.1` / `7497` |
| `IBKR_TRADING_MODE` | `paper` o `live` | `paper` |
| `IBKR_READ_ONLY_API` | `true` = solo lectura, `false` = permite órdenes | `true` |

### CLI

```bash
# Modo paper con venue Sandbox (por defecto)
lab-backtest --paper

# Modo paper con venue IBKR
lab-backtest --paper --venue IBKR

# Modo live con IBKR (requiere credenciales reales)
lab-backtest --live --venue IBKR
```

### Dashboard web

El dashboard incluye una sección **Live/Paper** con:

- `GET /api/live/status`: estado de conexión (conectado/desconectado, modo, venue).
- `POST /api/live/connect`: conectar al venue configurado.
- `POST /api/live/disconnect`: desconectar (cancela órdenes abiertas si está configurado).
- `GET /api/live/positions`: posiciones abiertas.
- `GET /api/live/account`: estado de la cuenta (cash, equity, buying power).
- `GET /api/live/orders`: órdenes abiertas.
- `POST /api/live/cancel/{order_id}`: cancelar una orden.
- `POST /api/live/cancel-all`: cancelar todas las órdenes.
- `WS /api/live/ws`: WebSocket para actualizaciones en tiempo real.

### Gestión de riesgos (kill switch)

El motor live incluye controles pre-trade:

- Máximo apalancamiento bruto (`max_gross_leverage`)
- Máximo número de posiciones simultáneas (`max_positions`)
- Drawdown diario máximo (`max_daily_drawdown_pct`)
- Notional máximo por orden (`max_order_notional`)
- Kill switch automático: detiene el trading si se supera cualquier límite

### Modelos de fill y slippage

Se incluyen modelos parametrizables para backtest y live:

- `best_price`: sin slippage (por defecto)
- `probabilistic`: fill probabilístico con slippage opcional
- `size_aware`: fill consciente del tamaño
- `volume_sensitive`: fill sensible al volumen
- `one_tick_slippage`: slippage de un tick

Configuración de slippage: `constante`, `por volumen` o `por volatilidad`.

### Catálogo Parquet nativo

`NautilusParquetCatalog` permite persistir y leer instrumentos, barras, ticks y datos de libro de órdenes en formato Parquet (Arrow) para replay determinista y auditoría.

## Despliegue en Vercel

- **URL de producción:** <https://laboratorio-backtest.vercel.app>
- **Proyecto:** `data-a4c8/laboratorio-backtest` (team `data-a4c8`).
- **Entry point:** `app.py` (raíz). Inserta `src` en `sys.path` y exporta `app` de `laboratorio.web.app`.
- **Runtime:** Python 3.14 (`.python-version`), framework `fastapi`, `maxDuration: 300` s y `excludeFiles` en `vercel.json` (tests, scripts, cuadernos, venvs, cachés, etc.).
- **Dependencias:** Vercel genera `uv.lock` e instala desde `pyproject.toml` con `uv` (~578 MB de bundle). No incluye `nautilus_trader`.
- **Large Functions (beta):** como el bundle supera el límite estándar de 500 MB de Python, el proyecto tiene `VERCEL_SUPPORT_LARGE_FUNCTIONS=1` en los entornos *Production* y *Preview* (permite hasta 5 GB). Requiere Fluid Compute (activo por defecto).

### Filesystem efímero y semilla de demo

El bundle de la función es de solo lectura. En cada cold start, `app.py` (cuando `VERCEL` está definido) prepara `/tmp/laboratorio_backtest` y exporta `LAB_PROJECT_ROOT` apuntando ahí:

1. Copia `configuracion/` y `pyproject.toml`.
2. Copia `deploy_seed/` (si existe y el archivo no existe aún): 3 datasets sintéticos (`ACTIVO_A/B/C`, preset `regime`, 600 barras, semilla 42) y un experimento demo pre-generado (*Demo inicial (sintetico regime)*, con 12 gráficos PNG, informe HTML y métricas).
3. Crea `datos/{crudo,procesado,metadata,holdout}` y `resultados/`.

La semilla se puede regenerar con:

```bash
python scripts/generar_deploy_seed.py
```

### Limitaciones en Vercel

- **Resultados y datos efímeros:** `/tmp` es local a cada instancia. Los datasets subidos, el `registry.sqlite` (N_trials, DSR/PBO) y los experimentos ejecutados se pierden en cold starts y **no se comparten entre instancias concurrentes** (una petición puede caer en otra instancia y ver el dashboard sin los cambios recientes). Para persistencia real haría falta almacenamiento externo (Vercel Blob/KV/Postgres) o un servidor/contendor con disco persistente.
- **Live/IBKR no disponible:** `POST /api/live/connect` responde `503` (requiere `nautilus_trader` y un proceso persistente); `/api/live/status` sigue respondiendo `connected: false`.
- **Sin autenticación:** el dashboard es público; cualquiera con la URL puede ejecutar experimentos o consumir cuota de la función.
- **Límites de ejecución:** `maxDuration` de 300 s por petición (en Hobby es también el máximo) y memoria de la función limitada; experimentos con muchas simulaciones o walk-forward grandes pueden agotar el tiempo.
- **Cold start:** la primera invocación tras inactividad tarda más (bundle grande + copia de la semilla).
- **Datos reales:** no se puede consultar el filesystem local ni descargar datos de IBKR; los CSV/XLSX/Parquet se suben por la propia web (se guardan en `/tmp` de esa instancia).

### Redesplegar

```bash
# Requiere Vercel CLI y sesión iniciada en la cuenta con acceso al team data-a4c8
vercel deploy --prod
```

El repo de GitHub no quedó conectado automáticamente al proyecto (el enlace por CLI falló); para auto-deploy en cada push, conectar `Jostinhvlc/laboratorio_backtest` desde *Project Settings → Git* en el dashboard de Vercel. Mientras tanto, el despliegue se hace con `vercel deploy --prod` desde la raíz del repo.

