---
description: >-
  Toda função pública do rodlift recebe e devolve unidades SI: como um valor em outra
  unidade entra e sai, e os nomes dos argumentos e dos resultados.
---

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

## Um valor com o nome da sua unidade

Um valor que vem de um arquivo, de uma tabela ou de um assistente de IA traz consigo o
nome da sua unidade. `units.to_si` recebe o valor e o nome e devolve o valor na unidade
em que o rodlift trabalha, e `units.from_si` faz o caminho de volta:

```python
from rodlift import units

units.to_si(2.441, "in", kind="length")                 # m (cerca de 0.0620014)
units.to_si(150.0, "psig", kind="pressure") / 1e6       # MPa, absoluta (cerca de 1.13554)
units.from_si(288.15, "degC", kind="temperature")       # °C (cerca de 15.0)
units.parse_quantity("1500 bbl/d", kind="liquid_rate")  # m³/s (cerca de 0.002760196)
```

Os nomes formam uma lista fechada, `units.UNITS_BY_KIND`, em que cada unidade pertence a
um tipo de grandeza. A primeira unidade de cada tipo é a das funções públicas.

| Tipo | Unidade do rodlift | Outras unidades |
|---|---|---|
| `pressure` | `Pa` | `kPa`, `MPa`, `bar`, `psi`, `atm`, `kgf/cm2`; manométricas: `psig`, `barg`, `kPag`, `kgf/cm2g` |
| `pressure_difference` | `Pa` | `kPa`, `MPa`, `bar`, `psi`, `kgf/cm2` |
| `temperature` | `K` | `degC`, `degF`, `degR` |
| `temperature_difference` | `K` | `degC`, `degF`, `degR` |
| `length` | `m` | `mm`, `cm`, `ft`, `in` |
| `area` | `m2` | `cm2`, `in2` |
| `liquid_rate` | `m3/s` | `m3/d`, `bbl/d` |
| `gas_rate` | `m3/s` | `m3/d`, `scf/d`, `Mscf/d` |
| `gas_oil_ratio` | `m3/m3` | `scf/STB` |
| `viscosity` | `Pa.s` | `mPa.s`, `cP` |
| `kinematic_viscosity` | `m2/s` | `mm2/s`, `cSt` |
| `density` | `kg/m3` | `g/cm3`, `lbm/ft3` |
| `force` | `N` | `kN`, `lbf`, `kgf` |
| `torque` | `N.m` | `kN.m`, `in.lbf` |
| `stress` | `Pa` | `MPa`, `GPa`, `psi` |
| `pumping_speed` | `1/min` |  |
| `time` | `s` |  |
| `damping_coefficient` | `1/s` |  |
| `power` | `W` | `kW`, `hp`, `cv` |
| `angle` | `rad` | `deg` |
| `fraction` | `1` | `%` |
| `compressibility` | `1/Pa` | `1/psi` |
| `surface_tension` | `N/m` | `mN/m`, `dyn/cm` |
| `velocity` | `m/s` | `ft/s` |
| `pressure_gradient` | `Pa/m` | `kPa/m`, `psi/ft` |
| `productivity_index` | `m3/s/Pa` | `m3/d/kPa`, `bbl/d/psi` |

- **O tipo é uma verificação.** Com `kind="length"`, um diâmetro dado em `psi` é
  recusado antes de qualquer cálculo, e a mensagem lista as unidades de comprimento. Sem
  o tipo, só o nome decide.
- **Uma temperatura e uma diferença de temperaturas são dois tipos.** 20 °C são
  293,15 K como temperatura e 20 K como diferença; por isso `degC` e `degF` são
  recusados quando o tipo não é dado.
- **Uma pressão manométrica é uma unidade própria.** `psi` é absoluta, como em
  `units.psi_to_pa`. `psig`, `barg`, `kPag` e `kgf/cm2g` somam uma atmosfera padrão
  (101 325 Pa), e não a pressão do ar no local em que o manômetro foi lido.
- **Uma diferença de pressões não tem manômetro.** Uma pressão que sobe 100 psi sobe o
  mesmo nas duas escalas; por isso `pressure_difference` aceita as unidades de pressão,
  menos as manométricas e `atm`.
- **Um nome é escrito exatamente como na tabela**: `MPa` não é `mPa`. Algumas outras
  grafias também são lidas: `°C`, `°F` e `°R`; `³` e `²` nas potências e `·` no ponto
  (`m³/d`, `kgf/cm²`, `N·m`); `psia` para o `psi` de uma pressão, que é absoluta (uma
  tensão e uma diferença de pressões estão em `psi`); `bpd` e `STB/d` para `bbl/d`;
  `spm` para `1/min`. Qualquer outro nome é recusado: expressões não são lidas, de modo
  que `kg/cm2` e `lb/gal` não são unidades aqui.
- **As definições**, da Publicação Especial 811 do NIST: `atm` é a atmosfera padrão,
  101 325 Pa; `kgf` são 9,806 65 N; `hp` é o *horsepower* mecânico,
  550 ft·lbf/s (745,70 W), e `cv` o cavalo-vapor, 75 kgf·m/s (735,50 W); `cSt` é o
  centistokes, 1 mm²/s, e `in2` a polegada quadrada, 6,4516 cm². `Mscf/d` são mil pés
  cúbicos padrão por dia. Uma velocidade de bombeio fica em ciclos por minuto, a unidade
  que as funções do bombeio mecânico recebem.

`units.parse_quantity` lê um número e a sua unidade de um só texto, `"150 psi"` ou
`"35%"`: um número decimal com ponto e sem separadores de milhar, e depois o nome.

Um poço inteiro é lido da mesma maneira, de um arquivo em que cada valor tem a unidade
que o seu campo aceita: [Um poço como dados](case.md).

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
- `fillage` de `simulate` é, do volume que a bomba admite, a parte que é o fluido do
  poço; o `fillage` de uma carta de fundo (`read_pump_card`) é o curso útil sobre o
  curso total da carta.
- `net_stroke` de uma carta de fundo é o percurso do pistão da abertura da válvula de
  passeio até o fim do curso; `effective_pump_stroke` de uma simulação é o seu percurso
  com a válvula de pé aberta, que é o maior dos dois onde a bomba tem gás: na descida o
  pistão comprime todo o gás da bomba antes de a válvula de passeio abrir, e na subida
  só o gás entre as válvulas se expande antes de a válvula de pé abrir.
- `pump_stroke` de uma simulação é o curso do pistão na camisa, o `gross_stroke` da sua
  carta de fundo; `plunger_travel` de um diagnóstico, que não recebe a coluna de
  produção, é o percurso do pistão em relação ao solo, o `plunger_travel` da sua carta de
  fundo. Com a coluna que não é ancorada, o percurso é maior que o curso na camisa pelo
  alongamento da coluna. Até o rodlift 1.1 o percurso de um diagnóstico também tinha o
  nome `pump_stroke`: esse nome ainda o dá até a versão 2.0, com um `DeprecationWarning`.
- `dead_space` de uma bomba é a distância entre as válvulas com as hastes em repouso;
  `min_valve_spacing`, do resultado de uma simulação e de `read_pump_card`, é a menor
  distância entre elas no ciclo, que é menor pela descida do pistão além da posição de
  repouso.
