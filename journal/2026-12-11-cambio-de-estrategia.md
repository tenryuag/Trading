# Cambio de estrategia - 2026-12-11

## Qué pasó (17-nov a 11-dic)
- Regla usada: orden límite contra el rebote en la sesión de Londres, stop de ~1 x ATR horario.
- Resultado real del usuario: ningún TP; las órdenes no se ejecutaban o tocaban el stop.
- Los informes diarios no se guardaron en el repositorio (la tarea programada no tenía permiso de subida), así que no hay registro operación por operación.

## Prueba contra el histórico (`python3 scripts/backtest.py`)
Futuros del oro, barras de 1 hora, 22-jul-2024 a 11-dic-2026, coste de 0.50 USD/oz por operación, resultados en R.

| Regla | jul-2024 a mar-2026 | abr-2026 a dic-2026 | Últimos 60 días (barras de 5 min) |
|---|---|---|---|
| A, la usada | 122 ops, 48 %, +0.04R | 42 ops, 33 %, -0.26R | 13 ops, 23 %, -0.39R |
| Ruptura del rango de Asia en Londres | 252 ops, -0.04R | 100 ops, -0.08R | 25 ops, +0.07R |
| Ruptura de la primera hora de Tokio | 391 ops, -0.02R | 168 ops, +0.08R | 47 ops, -0.06R |
| Ruptura del rango de Londres en Nueva York | 374 ops, -0.16R | 157 ops, -0.18R | 43 ops, +0.05R |
| Seguir el día a las 17:00 JST (elegida, TP 1R) | 330 ops, 54 %, +0.08R | 149 ops, 54 %, +0.08R | 44 ops, 52 %, +0.09R |

## Regla elegida
A las 17:00 JST, si el oro se ha movido al menos 0.5 x ATR horario desde las 09:00 JST, entrar a mercado en esa dirección. Stop a 2 x ATR horario, objetivo a la misma distancia, todo cerrado a las 13:00 de Londres. Una operación al día.

- 479 operaciones: 54 % ganadoras, +0.08R de media, 23 de 30 meses positivos, peor mes -5R, peor racha 7 pérdidas, caída máxima 8.2R.
- Salidas: 61 % por hora de cierre, 25 % en objetivo, 14 % en stop.
- Compras +0.12R, ventas +0.04R: el oro subió casi todo el periodo, así que parte de la ventaja viene de ahí.
- Sigue siendo positiva al variar la hora de entrada (14:00 a 17:00), el stop (1 a 3 ATR) y el objetivo.
- Simulación de 60 operaciones con la regla de pérdida máxima del 5 %: probabilidad de perder la cuenta 0.4 % con riesgo de 0.4 %, 4.6 % con 0.6 % y 14.6 % con 0.8 %.

## Límites de la prueba
- Se probaron 12 reglas y se eligió la mejor; eso infla el resultado. La ventaja real puede ser menor o nula.
- Datos de futuros, no del spot del bróker; no incluye deslizamientos en noticias ni días con eventos restringidos.
- El pasado no garantiza nada.
