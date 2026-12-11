# trading

Análisis diario de XAUUSD para una cuenta FundingPips Zero de $10,000 en MT5.

- `config/account.json`: reglas de la fondeadora y límites personales de riesgo.
- `scripts/market_data.py`: niveles de precio, calendario económico de EE. UU. (hora de Japón) y titulares.
- `scripts/signal.py`: la señal del día (dirección, lotes y distancias de stop y objetivo).
- `scripts/backtest.py`: prueba de las reglas contra el histórico de precios.
- `scripts/risk.py`: tamaño de posición y comprobación de reglas para una orden.
- `.claude/skills/xauusd-daily/`: la rutina diaria que sigue Claude.
- `journal/`: un informe por día y `results.csv` con los resultados reales.

```bash
python3 scripts/market_data.py
python3 scripts/risk.py --side buy --entry 3890 --stop 3882 --target 3906 --risk-pct 0.8
```

Solo Python estándar, sin claves. Ningún script coloca órdenes. No es asesoría financiera.
