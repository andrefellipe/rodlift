---
description: >-
  O que o rodlift 1.0 remove das formas que as versões 0.1.0 a 0.4.0 descontinuaram, e o
  que escrever no lugar delas.
---

# Atualizar para a 1.0

O rodlift 1.0 remove o que as versões 0.1.0 a 0.4.0 descontinuaram. Cada uma destas
formas emite um `DeprecationWarning` desde a versão que a descontinuou, e desde a 0.6.0
o aviso diz que a forma é removida na 1.0 e indica o que a substitui. O que a 0.6.0
descontinuou não é removido: continua funcionando, com o seu aviso, em todas as versões
1.x, e é removido na 2.0 (o [histórico de mudanças](changelog.md) o lista em *Deprecated*
da 0.6.0).

## Encontre as formas antigas no seu código

Antes de atualizar, execute o seu código com a versão que você tem, e deixe o Python
mostrar todos os avisos de descontinuação:

```bash
python -W always::DeprecationWarning your_script.py
python -m pytest -W error::DeprecationWarning
```

Por padrão, o Python só mostra um `DeprecationWarning` que vem do script que você
executa; `-W always::DeprecationWarning` mostra também os dos módulos que o seu script
importa. Cada aviso dá o arquivo e a linha do seu código que usa a forma antiga, e a
mensagem indica o substituto. O pytest lista os avisos de uma execução dos testes no fim,
e `-W error::DeprecationWarning` faz falhar o teste que emite um deles. Um aviso que diz
"will be removed in rodlift 1.0" pede uma mudança antes de atualizar; um que diz 2.0 pode
esperar.

## O que é removido

| Na 0.x | Na 1.0 | Descontinuado na |
|---|---|---|
| `simulate(..., fluid_viscosity=...)` | `damping_viscosity=...` | 0.3.0 |
| `rod_pump_operating_point(..., fluid_viscosity=...)` | `damping_viscosity=...` | 0.3.0 |
| `rod_pump_operating_point(..., liquid_viscosity=...)` | `slippage_viscosity=...` | 0.3.0 |
| `z_factor_dranchuk_abou_kassem(..., tol=..., max_iter=...)` | `tolerance=...`, `max_iterations=...` | 0.3.0 |
| `flow_state(..., props=...)` | `properties=...` | 0.3.0 |
| `AirCounterbalance(pressure_bottom=..., pressure_top=...)`, e os atributos com esses nomes | `bottom_pressure`, `top_pressure` | 0.3.0 |
| `shiu_beggs_relaxation_distance` com os argumentos depois de `mass_rate` por posição | os mesmos argumentos pelo nome: `shiu_beggs_relaxation_distance(mass_rate, diameter=..., api=..., ...)` | 0.3.0 |
| `minimum_points_per_cycle(rods, motion)` | Nada: `simulate` resolve uma seção de hastes de qualquer comprimento. `default_points_per_cycle(rods, motion)` dá o número de pontos que ele escolhe. | 0.4.0 |
| `liquid_compressibility(fluid, pressure, temperature)` | Nada: `simulate` não a usa mais. `rodlift.pvt.oil.oil_compressibility` dá a compressibilidade do óleo. | 0.4.0 |
| o nome de método `"vasquez_beggs"` | `"vazquez_beggs"`, a grafia dos autores | 0.1.0 |
| o nome de método `"guzov_litvinov"` | `"guzhov_litvinov"` | 0.1.0 |
| os status `"under_resolved"` e `"plunger_not_converged"` de `RodPumpResult`, e `"plunger_not_converged"` de `RodPumpOperatingPoint` | Nada: não são devolvidos desde a 0.4.0. | 0.4.0 |

## O que uma forma antiga faz na 1.0

Falha como falha um nome ou um argumento desconhecido, sem um aviso antes:

- um argumento pelo nome antigo, ou um argumento de `shiu_beggs_relaxation_distance`
  depois de `mass_rate` por posição, levanta `TypeError`;
- uma função ou um atributo removido levanta `AttributeError`, e `ImportError` em um
  `import`;
- um nome de método antigo levanta `InvalidInputError`, cuja mensagem lista os nomes
  válidos;
- um resultado construído com um status removido levanta `InvalidInputError`. Uma
  comparação como `result.status == "under_resolved"` nunca é verdadeira, e o
  `mypy --strict` a aponta.

## As outras mudanças da 1.0

Esta página lista o que a 1.0 remove. O [histórico de mudanças](changelog.md) lista todas
as outras mudanças da 1.0, entre elas as que mudam um número ou um valor padrão.

Uma delas muda os números de um código que não indica o método da coluna:
`tubing_outflow`, `discharge_pressure` e `SimulationOptions` usam o
`aziz_govier_fogarasi` onde a 0.x usava o `hagedorn_brown_modified`. Em um poço lento e
com gás a pressão na bomba fica maior, e com ela a carga de fluido nas hastes
([Escopo e limitações](scope.md), *O método padrão para poços*). Para manter os números
da 0.x, indique o método: `method="hagedorn_brown_modified"` nas duas primeiras, e
`options=SimulationOptions(tubing_correlation="hagedorn_brown_modified")` em `simulate`
e `rod_pump_operating_point`.
