# Unidades

Todas as funções públicas usam unidades SI. As grandezas adimensionais mantêm as suas
definições usuais: grau API do óleo, densidade relativa do gás em relação ao ar e
densidade relativa da água em relação à água pura.

| Grandeza | Unidade SI | Unidade de campo |
|---|---|---|
| pressão | Pa (absoluta) | psia |
| temperatura | K | °F |
| razão gás-óleo | m³/m³ | scf/STB |
| fator volume-formação | m³/m³ | bbl/STB, ft³/scf |
| viscosidade | Pa·s | cP |
| compressibilidade | 1/Pa | 1/psi |
| massa específica | kg/m³ | lbm/ft³ |
| tensão superficial | N/m | dyn/cm |
| comprimento, diâmetro | m | ft, in |
| força, carga | N | lbf |
| torque | N·m | in·lbf |
| vazão de líquido | m³/s | m³/d, bbl/d |
| vazão de gás em condições padrão | m³/s | m³/d, scf/d |

As condições padrão são 14,696 psia (101 325 Pa) e 60 °F (288,71 K).

Use os conversores de [`rodlift.units`](api/units.md), por exemplo
`units.psi_to_pa`, `units.degf_to_k`, `units.lbf_to_n` e
`units.bbl_per_day_to_m3_per_s`. Cada fator é também uma constante do módulo, o valor de
uma unidade em SI (`units.PSI`, `units.INCH`, `units.LBF`, `units.IN_LBF`,
`units.M3_PER_DAY`, `units.BBL_PER_DAY` e outras): multiplique por ela para ir ao SI e
divida por ela para voltar, como em `150 * units.BBL_PER_DAY` e
`rate / units.M3_PER_DAY`.

## Nomes dos argumentos e dos resultados

Os nomes dos argumentos são escritos por extenso, em inglês (`intake_pressure`,
`surface_temperature`, `tolerance`, `max_iterations`), com o qualificador na frente:
`wellhead_pressure`, `casing_pressure`, `bottom_pressure`. As exceções são os símbolos
consagrados da área, usados como nos livros-texto:

| Nome | Significado |
|---|---|
| `api` | grau API do óleo, °API |
| `gas_sg`, `water_sg` | densidade relativa do gás (ar = 1) e da água (água pura a 60 °F = 1; 1 ou mais) |
| `gor` | razão gás-óleo de produção (RGO), m³/m³ |
| `rs`, `rw` | gás em solução no óleo e na água, m³/m³ |
| `bo`, `bw`, `bg` | fatores volume-formação, m³/m³ |
| `z` | fator de compressibilidade do gás |
| `vsl`, `vsg` | velocidades superficiais do líquido e do gás, m/s |
| `rho_l`, `rho_g`, `mu_l`, `mu_g`, `sigma` | massa específica e viscosidade do líquido e do gás; tensão superficial |

Alguns nomes são parecidos, mas significam coisas diferentes:

- `water_cut` é a fração de água do líquido em condições de tanque (BSW);
  `water_fraction` é uma fração volumétrica do líquido nas condições do tubo.
- `damping_factor` é o amortecimento adimensional da equação da onda; um
  `damping_coefficient` é dado em 1/s.
- `damping_viscosity` é a viscosidade usada no amortecimento entre as hastes e o fluido,
  e `slippage_viscosity` é a usada no escorregamento pelo pistão; as propriedades dos
  fluidos vêm do modelo black-oil.
