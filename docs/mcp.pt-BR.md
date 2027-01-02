# O rodlift por um assistente de IA

Um assistente de IA pode chamar os cálculos do rodlift como *ferramentas*. `rodlift-mcp` é
um servidor do [Model Context Protocol](https://modelcontextprotocol.io) (MCP), um
protocolo pelo qual um aplicativo de conversa ou um agente de programação recebe
ferramentas: o assistente inicia o servidor, lê a lista das suas ferramentas, e o seu
modelo chama uma delas quando uma pergunta precisa. O modelo preenche os argumentos a
partir da conversa, o rodlift calcula, e a resposta volta com o método que foi usado, o
seu status e os seus avisos.

O modelo, então, não faz aritmética. Ele não escreve uma correlação de memória e não
converte uma unidade: uma grandeza entra com a unidade que o usuário deu.

```bash
pip install "rodlift[mcp]"
rodlift-mcp --version
```

O extra `mcp` instala o `rodlift-mcp`, uma distribuição da mesma versão que tem o
comando e o SDK do protocolo, de que o servidor precisa, e nenhum código próprio:
`pip install rodlift-mcp` instala o mesmo. A biblioteca sozinha continua a precisar do
NumPy e de nada mais. O pacote do conda-forge é a biblioteca sem o servidor, que vem do
PyPI. Um assistente que tem um shell também pode executar o
[programa de linha de comando](cli.md), que dá as mesmas respostas, e
[uma skill](skill.md) ensina como; o servidor é para os assistentes que não têm um.

## Iniciar o servidor

O servidor fala pela sua entrada e pela sua saída padrão, e por isso é o assistente que o
inicia, como um processo na máquina em que o assistente roda. Você dá o comando ao
assistente. Muitos o recebem como JSON, na forma que o Claude Desktop lê do seu
`claude_desktop_config.json`:

```json title="claude_desktop_config.json"
{
  "mcpServers": {
    "rodlift": {
      "command": "rodlift-mcp"
    }
  }
}
```

Este arquivo foi testado em 24 de dezembro de 2026 com o Claude Desktop 19.56994.1, no
macOS, com o `rodlift-mcp` instalado pelo `uv tool install`, que põe o comando em
`~/.local/bin`: o aplicativo o encontrou ali, e uma pergunta em um chat foi respondida
pela ferramenta `fluid_properties`.

Outros o recebem em uma linha de comando, como o Claude Code:

```bash
claude mcp add rodlift -- rodlift-mcp
```

Este comando foi testado em 24 de dezembro de 2026 com o Claude Code 2.1.357: o
`claude mcp list` encontrou então o servidor conectado.

- **Onde o assistente não encontra o comando**, dê o seu caminho inteiro, que
  `which rodlift-mcp` escreve (`where rodlift-mcp` no Windows). Um aplicativo que não é
  iniciado de um terminal muitas vezes não procura nas pastas em que o terminal procura.
- **Sem instalar nada antes**, o [uv](https://docs.astral.sh/uv/) executa o servidor de
  um ambiente temporário: o comando é `uvx`, com o argumento `rodlift-mcp`.
- **Diga qual versão**, onde o assistente guarda o comando: `uvx rodlift-mcp@X.Y.Z`, ou
  `pip install rodlift-mcp==X.Y.Z`. Uma versão nova vem então quando você a pede, e um
  cálculo que se repete é feito pelo mesmo código.
- **`rodlift mcp`**, do [programa de linha de comando](cli.md), e
  **`python -m rodlift.mcp`** iniciam o mesmo servidor com o Python em que o rodlift
  está instalado. Onde o SDK não está instalado, eles dizem como instalá-lo.

Iniciado em um terminal, o comando espera as mensagens de um assistente e diz isso.
Ctrl-C o interrompe.

### Um bundle para o Claude Desktop

A partir da versão 1.1, cada [versão publicada](https://github.com/andrefellipe/rodlift/releases)
do rodlift no GitHub tem, entre os seus arquivos, `rodlift-X.Y.Z.mcpb`: o servidor como
um bundle do formato [MCPB](https://github.com/modelcontextprotocol/mcpb), que o Claude
Desktop instala a partir do arquivo, no macOS e no Windows: abra o arquivo, arraste-o
para a janela do aplicativo ou escolha-o em *Settings > Extensions > Advanced settings >
Install Extension…*. O bundle não tem código do rodlift. Ele nomeia o `rodlift-mcp` da
sua própria versão, e o seu manifesto tem o servidor do tipo `uv`, que o formato
acrescentou na sua versão 0.4 e chama de experimental: o aplicativo instala o que o
bundle nomeia com o [uv](https://docs.astral.sh/uv/), e não precisa de um Python seu. O
GitHub mostra o SHA-256 de cada arquivo de uma versão publicada ao lado dele.

O bundle foi testado em 24 de dezembro de 2026 com o Claude Desktop 19.56994.1, no
macOS: o aplicativo encontrou o uv instalado na máquina, fez um ambiente com um Python
próprio e listou as ferramentas do servidor, uma das quais respondeu a uma pergunta em
um chat. Instale o bundle ou escreva o arquivo de configuração, não os dois: com o
bundle instalado, mesmo desligado, a versão 19.28495.1 do aplicativo tomou o servidor
`rodlift` do arquivo de configuração pelo bundle, e não conseguiu iniciá-lo.

## Por HTTP

Um servidor na entrada e na saída padrão pertence ao único assistente que o iniciou, na
mesma máquina. Com `--http`, o comando serve as mesmas ferramentas em um endereço, pelo
transporte *Streamable HTTP* do protocolo, para clientes que chamam um servidor em vez de
iniciá-lo:

```bash
rodlift-mcp --http
```

```text
rodlift-mcp: the server answers at http://127.0.0.1:8000/mcp. Ctrl-C stops it, twice at once.
rodlift-mcp: a client sends the header Authorization: Bearer <the token>
rodlift-mcp: with the token of this run. RODLIFT_MCP_TOKEN sets one that stays.
```

- **Na sua própria máquina, prefira a entrada e a saída padrão.** Nada mais na máquina
  alcança um servidor que não tem endereço. O HTTP é para um assistente que não pode
  iniciar um processo, e para vários que dividem um servidor.
- **Ele pede um token.** O comando faz um a cada execução e o mostra, ou usa o da variável
  de ambiente `RODLIFT_MCP_TOKEN`, que ele não mostra: ao menos 16 letras, algarismos e
  `- . _ ~ + /`. Um pedido sem ele tem o status 401.
- **Ele escuta só em `127.0.0.1`**, que nenhuma outra máquina alcança. `--host` e
  `--port` dizem outro endereço.
- **Ele atende pelos nomes que conhece.** Um pedido que chama o servidor por um nome que
  `--allow-host` não deu tem o status 421, exceto os nomes da máquina para si mesma.
- **Nenhuma página da web pode chamá-lo**, exceto as que você nomeia. Um navegador diz
  no cabeçalho `Origin` de que página vem um pedido, e um pedido assim tem o status 403,
  a menos que `--allow-origin` dê essa página, como em `--allow-origin
  https://wells.example.com`. De outro modo, uma página que você visita poderia usar um
  servidor da sua máquina. Ao navegador de uma página que você nomeia, o servidor também
  diz que ela pode chamá-lo e ler as suas respostas (CORS). Essa página também envia o
  token, e quem a abre pode lê-lo.

O Claude Code recebe o endereço e o token em uma linha de comando:

```bash
claude mcp add --transport http rodlift http://127.0.0.1:8000/mcp \
  --header "Authorization: Bearer $RODLIFT_MCP_TOKEN"
```

Este comando foi testado em 24 de dezembro de 2026 com o Claude Code 2.1.357: o
`claude mcp list` encontrou então o servidor conectado, e com outro token disse que o
servidor tinha rejeitado o cabeçalho. As
[duas conversas com um assistente](conversations.md) foram por HTTP.

### Para uma equipe

Um servidor pode atender uma equipe, atrás de um gateway que a equipe já tem: um proxy
reverso, um gateway de API, ou a plataforma que executa os seus serviços. O trabalho se
divide entre os dois.

- **O gateway pergunta quem chama**, cifra a conexão e limita com que frequência uma
  pessoa pode chamar. O servidor não faz nenhuma das três coisas. Ele conhece um token no
  máximo, que é o mesmo para todos.
- **O servidor limita o que uma chamada pode custar**: os
  [limites de uma chamada](#as-regras-que-toda-ferramenta-segue), um pedido de 1 MiB no
  máximo, e quatro chamadas por vez, enquanto as outras esperam a sua. Mais ao mesmo tempo
  não seria mais rápido: o Python executa uma de cada vez.

Atrás de um gateway assim, em uma máquina ou em um contêiner próprio:

```bash
rodlift-mcp --http --host 0.0.0.0 --allow-host wells.example.com --no-token
```

- `--allow-host` é o nome pelo qual os clientes chamam o servidor, se o gateway o passa
  adiante, ou o que o gateway usa. O servidor não inicia em todos os endereços de uma
  máquina sem ele. Onde esse nome não é conhecido de antemão, `--allow-host '*'` aceita
  qualquer um: isso é certo só onde ninguém alcança o servidor senão pelo gateway.
- `--no-token` é certo onde ninguém alcança o servidor senão pelo gateway. Nos outros
  casos, dê aos dois o mesmo `RODLIFT_MCP_TOKEN`.
- **Deixe uma chamada levar alguns minutos** antes que o gateway desista dela, e deixe-o
  passar um fluxo de dados adiante assim que ele chega: o servidor manda um sinal de vida a
  cada 15 s enquanto um cliente do protocolo espera. Um cálculo cujo cliente foi embora
  ainda roda até o fim.
- **Execute quantos precisar.** O servidor não guarda nada entre dois pedidos, e por isso
  qualquer número dos seus processos pode responder atrás de um endereço, em qualquer
  ordem.
- **Para pará-lo**, mande o sinal `SIGTERM`, como se para um contêiner. O servidor não
  aceita mais pedidos, responde as chamadas que rodam, e termina. Um segundo sinal o
  encerra na hora.
- **O que uma chamada tem não é guardado nem vai para o log.** O log tem os nomes de
  servidores e de páginas que foram recusados, e o traceback de um defeito, que pode
  mostrar um argumento.

### Em um serviço seu

`rodlift.mcp.application()` é o mesmo servidor como uma aplicação
[ASGI](https://asgi.readthedocs.io). Um servidor ASGI a executa sozinha, como em
`uvicorn --factory rodlift.mcp:application`, e um serviço pode tê-la ao lado das suas
próprias páginas. O serviço executa então também o *lifespan* da aplicação, o que uma
aplicação montada não faz sozinha:

```python
from contextlib import asynccontextmanager

from starlette.applications import Starlette
from starlette.routing import Mount

from rodlift.mcp import application

tools = application(allowed_hosts=["wells.example.com"])


@asynccontextmanager
async def lifespan(service):
    async with tools.router.lifespan_context(tools):
        yield


# as ferramentas ficam em /rodlift/mcp
service = Starlette(routes=[Mount("/rodlift", app=tools)], lifespan=lifespan)
```

Ela pede um token só se você der um, como `application(token=...)`: é o serviço que
pergunta quem chama.

## As ferramentas

| Ferramenta | O que ela dá |
|---|---|
| `fluid_properties` | As propriedades de um fluido black-oil em uma pressão e uma temperatura: o ponto de bolha, e o gás em solução, o fator volume de formação, a massa específica e a viscosidade de cada fase |
| `pressure_traverse` | A pressão na outra ponta de um poço ou de uma linha de produção, a partir da pressão em uma ponta e da vazão de líquido, com a estimativa do seu erro; o perfil ao longo do tubo quando pedido |
| `temperature_profile` | A temperatura do fluido ao longo de um poço ou de uma linha de produção, e a do meio em volta |
| `inflow` | A vazão que um reservatório entrega a uma pressão de fluxo no fundo do poço, a pressão para uma vazão e a vazão máxima, para cada curva de desempenho do influxo; a curva quando pedida |
| `operating_point` | A vazão e a pressão de fluxo no fundo de um poço surgente, onde o influxo do reservatório encontra a pressão requerida pela coluna de produção; as duas curvas quando pedidas |
| `rod_pump_operating_point` | A vazão que um bombeio mecânico produz de um poço e a sua pressão de sucção, onde a vazão entregue pela bomba encontra o influxo do reservatório, com as cargas e os cursos do ciclo nesse ponto; a carta de superfície e a carta de fundo quando pedidas |
| `rod_pump_simulate` | Um ciclo de um bombeio mecânico com uma pressão de sucção conhecida: as cargas na haste polida, o curso do pistão e a vazão que a bomba entrega; as duas cartas quando pedidas |
| `rod_pump_design_checks` | Se as hastes, o redutor e a estrutura da unidade de bombeio suportam um ciclo simulado: as tensões das hastes no diagrama de Goodman modificado, o torque no redutor, e a unidade diante das capacidades nominais da sua designação API; o torque ao longo do ciclo quando pedido |
| `rod_pump_diagnose` | A carta de fundo que uma carta de superfície medida dá, com o percurso do pistão e as cargas na base da coluna de hastes |
| `pumping_unit_kinematics` | O curso que as dimensões de uma unidade de bombeio dão; a posição, a velocidade e o fator de torque ao longo de uma volta da manivela quando pedidos |
| `methods` | Os métodos publicados que o rodlift escolhe por um nome, como a correlação para uma viscosidade ou a relação de influxo de um poço, com as suas fontes |

A [referência das ferramentas](api/mcp.md) (em inglês) lista cada uma com a descrição que
um modelo lê e com os seus argumentos. As
[duas conversas com um assistente](conversations.md) as mostram em ação, com as chamadas
que o assistente fez.

### O tamanho da lista

Um assistente diz ao seu modelo quais ferramentas existem, com a descrição de cada uma e
dos seus argumentos. Essa lista é longa: uma ferramenta que recebe um poço descreve o
fluido e a tubulação dele, com as unidades de cada grandeza, e o protocolo não tem lugar
para o que várias ferramentas têm em comum. O que isso custa depende do assistente. O
Claude Code 2.1.357, em 2026-12-23, tinha isto na primeira requisição de uma conversa:

| Como o assistente dá as ferramentas ao seu modelo | Tokens |
|:--|--:|
| Pelos nomes, e uma ferramenta inteira quando o modelo a procura, que é a configuração normal dele | 700 |
| Todas inteiras, desde o início | 84.000 |

No segundo caso, desligue as ferramentas que você não usa, se o seu assistente permitir:
as cinco do bombeio mecânico e da sua unidade são 48.000 desses tokens, e
`rod_pump_operating_point`, a mais longa, 17.000. Os esquemas das respostas não estão
entre eles: esse assistente não os dá ao seu modelo.

## Uma chamada e a sua resposta

Quando lhe pedem as propriedades do óleo de [Primeiros passos](getting-started.md) a
15 MPa e 70 °C, um modelo chama `fluid_properties` com o fluido e o estado:

```json title="call.json"
{
  "name": "fluid_properties",
  "arguments": {
    "fluid": {
      "api": 30,
      "gas_sg": 0.7,
      "gor": {
        "value": 60,
        "unit": "m3/m3"
      },
      "water_cut": {
        "value": 40,
        "unit": "%"
      }
    },
    "pressure": {
      "value": 15,
      "unit": "MPa"
    },
    "temperature": {
      "value": 70,
      "unit": "degC"
    },
    "units": {
      "pressure": "MPa",
      "temperature": "degC",
      "viscosity": "mPa.s"
    }
  }
}
```

`fluid` tem a forma do fluido de um [caso](case.md): os mesmos nomes, e a mesma escolha
das correlações. A resposta é um objeto JSON:

```json title="answer.json"
{
  "rodlift": "1.1.0",
  "format_version": 1,
  "command": "fluid",
  "status": "ok",
  "inputs": {
    "pressure": {
      "value": 15.0,
      "unit": "MPa"
    },
    "temperature": {
      "value": 70.0,
      "unit": "degC"
    }
  },
  "methods": {
    "solution_gor": "standing",
    "oil_fvf": "standing",
    "oil_compressibility": "vazquez_beggs",
    "dead_oil_viscosity": "beggs_robinson",
    "live_oil_viscosity": "beggs_robinson",
    "undersaturated_oil_viscosity": "vazquez_beggs"
  },
  "result": {
    "bubble_point": {
      "value": 12.233358803417365,
      "unit": "MPa"
    },
    "rs": {
      "value": 60.0,
      "unit": "m3/m3"
    },
    "bo": 1.1832654751160834,
    "oil_compressibility": {
      "value": 1.6808499999999992e-09,
      "unit": "1/Pa"
    },
    "dead_oil_viscosity": {
      "value": 4.47884859790194,
      "unit": "mPa.s"
    },
    "oil_viscosity": {
      "value": 1.3335563377918471,
      "unit": "mPa.s"
    },
    "oil_density": {
      "value": 783.136899118601,
      "unit": "kg/m3"
    },
    "rw": {
      "value": 0.0,
      "unit": "m3/m3"
    },
    "bw": 1.014119365000376,
    "water_viscosity": {
      "value": 0.5213642455343526,
      "unit": "mPa.s"
    },
    "water_density": {
      "value": 1054.0644000024631,
      "unit": "kg/m3"
    },
    "free_gas_sg": 0.7,
    "dissolved_gas_sg": 0.7,
    "z": 0.8170686273143134,
    "bg": 0.006560134609212541,
    "gas_viscosity": {
      "value": 0.017551733776260167,
      "unit": "mPa.s"
    },
    "gas_density": {
      "value": 130.48514443379509,
      "unit": "kg/m3"
    }
  },
  "warnings": []
}
```

São os números do primeiro passo de *Primeiros passos*: um ponto de bolha de 12,2 MPa, um
fator volume de formação do óleo de 1,18 e uma viscosidade do óleo de 1,33 mPa·s.

| Chave | O que ela guarda |
|---|---|
| `rodlift` | A versão do rodlift que calculou a resposta |
| `format_version` | A versão do formato dos dados, que é a de um [caso](case.md#a-versao-do-formato) |
| `command` | O cálculo, pelo seu nome. O comando com esse nome do [programa de linha de comando](cli.md) dá a mesma resposta: `fluid`, `traverse`, `temperature`, `inflow`, `nodal`, `pump`, `simulate`, `checks`, `diagnose`, `unit` e `methods` |
| `status` | `"ok"`, ou o motivo pelo qual o cálculo não deu o que foi pedido. Com um status que não é `"ok"`, uma chave `message` vem depois dele e diz o motivo em palavras |
| `inputs` | O que foi pedido à ferramenta, nas unidades da resposta |
| `methods` | Os métodos que o cálculo usou, pelos seus nomes |
| `result` | O resultado. Uma grandeza é o seu `value` e a sua `unit`; um número sem unidade, como um fator volume de formação, é o número sozinho; um número sem valor é `null` |
| `warnings` | O que a biblioteca disse sobre o resultado: a `category` e a `message` de cada aviso |

- **As chaves são as do JSON da linha de comando**
  ([JSON para outro programa](cli.md#json-para-outro-programa)), e os números são os que
  a biblioteca calculou, com todos os dígitos.
- **A resposta vem duas vezes**, como o protocolo pede: como conteúdo estruturado, que
  um cliente pode conferir com o esquema da ferramenta, e como texto, que é o mesmo JSON
  em uma linha. Nenhuma frase é escrita ao lado dele.
- **`inputs` está ali para ser conferido.** É o que o rodlift entendeu da chamada: o
  lugar em que se vê que o estado é o que se queria. Uma grandeza escrita na unidade em
  que foi dada tem o número que foi dado. Em outra unidade ela é uma conversão, com
  todos os dígitos.

## Uma grandeza leva a sua unidade

Toda grandeza de uma chamada é um valor com o nome da sua unidade, como
`{"value": 15, "unit": "MPa"}`. As unidades são as que o
[rodlift lê pelo nome](units.md#um-valor-com-o-nome-da-sua-unidade), uma lista fechada
para cada tipo de grandeza, e o esquema de uma ferramenta dá a lista ao modelo.

- **Um número sozinho é recusado**, e também um texto como `"15 MPa"`. Um arquivo de um
  caso toma um número sozinho como SI, o que convém a uma pessoa que escreve um arquivo.
  Um modelo que deixasse uma unidade de fora seria lido como SI sem uma palavra, e por
  isso uma ferramenta não dá nenhuma unidade por certa.
- **Uma unidade de outro tipo é recusada**: uma pressão em `m` é um erro que diz isso.
- **Uma fração é um número**, como uma fração de água de `0.4`, ou um valor com a sua
  unidade, como `{"value": 40, "unit": "%"}`.
- **Uma pressão é absoluta**, como em todo o rodlift. Uma pressão manométrica tem uma
  unidade manométrica: `psig`, `barg`, `kPag` ou `kgf/cm2g`.
- **As unidades da resposta** são as do SI. O argumento `units` as muda:
  `{"system": "field"}` escreve a resposta em unidades de campo, e um tipo de grandeza
  indica a unidade desse tipo, como `"pressure": "MPa"` na chamada acima.

## Um poço em uma chamada

As ferramentas de escoamento recebem um poço como um [caso](case.md) o descreve, em três
partes: `fluid`, `well` e `inflow`, cada uma com o nome e a forma dessa parte de um caso.
`well` tem o tubo, do fundo do poço até a sua cabeça, as temperaturas do meio nas duas
pontas, e a pressão na cabeça do poço. Quando lhe perguntam com que vazão o poço de
*Primeiros passos* surge, um modelo chama `operating_point` com as três:

```json title="well-call.json"
{
  "name": "operating_point",
  "arguments": {
    "fluid": {
      "api": 30,
      "gas_sg": 0.7,
      "gor": {
        "value": 60,
        "unit": "m3/m3"
      },
      "water_cut": {
        "value": 10,
        "unit": "%"
      }
    },
    "well": {
      "pipe": {
        "type": "Pipe.vertical_well",
        "depth": {
          "value": 1500,
          "unit": "m"
        },
        "diameter": {
          "value": 2.441,
          "unit": "in"
        }
      },
      "bottomhole_temperature": {
        "value": 70,
        "unit": "degC"
      },
      "surface_temperature": {
        "value": 25,
        "unit": "degC"
      },
      "wellhead_pressure": {
        "value": 0.5,
        "unit": "MPa"
      }
    },
    "inflow": {
      "type": "CompositeIPR.from_test",
      "reservoir_pressure": {
        "value": 15,
        "unit": "MPa"
      },
      "rate": {
        "value": 58,
        "unit": "m3/d"
      },
      "pressure": {
        "value": 9,
        "unit": "MPa"
      },
      "bubble_point": {
        "value": 12.23,
        "unit": "MPa"
      },
      "water_cut": {
        "value": 10,
        "unit": "%"
      }
    },
    "units": {
      "pressure": "MPa",
      "liquid_rate": "m3/d"
    }
  }
}
```

O ponto de bolha do influxo é o que `fluid_properties` deu para este óleo. A resposta tem
as chaves de toda resposta:

```json title="well-answer.json"
{
  "rodlift": "1.1.0",
  "format_version": 1,
  "command": "nodal",
  "status": "ok",
  "inputs": {},
  "methods": {
    "inflow_relationship": "CompositeIPR",
    "pressure_gradient": "aziz_govier_fogarasi",
    "temperature_profile": "linear",
    "liquid_viscosity": "volumetric",
    "liquid_density": "no_slip",
    "solution_gor": "standing",
    "oil_fvf": "standing",
    "oil_compressibility": "vazquez_beggs",
    "dead_oil_viscosity": "beggs_robinson",
    "live_oil_viscosity": "beggs_robinson",
    "undersaturated_oil_viscosity": "vazquez_beggs"
  },
  "result": {
    "relationship": "CompositeIPR",
    "rate": {
      "value": 53.99848144047943,
      "unit": "m3/d"
    },
    "pressure": {
      "value": 9.488471286972125,
      "unit": "MPa"
    },
    "last_rate": {
      "value": 53.99848144047943,
      "unit": "m3/d"
    },
    "outflow_pressure": {
      "value": 9.488470091491674,
      "unit": "MPa"
    },
    "outflow_evaluations": 56
  },
  "warnings": []
}
```

O poço surge com 54,0 m³/d e 9,5 MPa no fundo, como em *Primeiros passos*.
`outflow_pressure` é a pressão que a coluna de produção requer nessa vazão, por mais um
perfil de pressão: ela concorda com `pressure`, a da curva de influxo, e portanto as duas
curvas se encontram ali. A busca calculou a curva de pressão requerida 56 vezes, cada vez
por um perfil de pressão.

- **As partes são as mesmas em toda ferramenta.** `pressure_traverse` recebe `fluid` e
  `well`, `temperature_profile` recebe `well`, e `inflow` recebe `inflow`. Uma chamada
  não guarda nada para a seguinte, e por isso cada chamada leva as suas partes.
- **O tubo é escrito do fundo para cima**: os seus trechos no sentido do escoamento,
  cada um com o seu comprimento, a sua inclinação a partir da horizontal e o seu
  diâmetro. Uma linha de produção também é um `well`, com a sua entrada no lugar do
  fundo.
- **Um perfil e uma curva vêm quando pedidos.** Uma resposta tem os números que um
  engenheiro citaria. `profile_points`, `curve_points` e `curves` pedem a pressão ao
  longo do tubo, as temperaturas, a curva de influxo e as duas curvas do ponto de
  operação.
- **A correlação está na resposta.** `operating_point` usa `aziz_govier_fogarasi` onde
  nenhuma é indicada e `pressure_traverse` usa `beggs_brill`, como fazem as funções da
  biblioteca, e as correlações não dão a mesma pressão: os quatro perfis de pressão de
  *Primeiros passos* terminam entre 6,1 e 9,5 MPa. `methods` as lista com o escoamento
  para o qual cada uma foi desenvolvida.
- **Um cálculo que parou tem um resultado mesmo assim.** Um perfil de pressão ao qual
  falta pressão tem o status `below_atmospheric`: o seu `end_pressure` é `null`, e
  `last_pressure` e `last_distance` dizem onde ele parou. Para o poço de *Primeiros
  passos* anos depois, `operating_point` tem o status `no_flow` e uma vazão de 0.

## Um poço com bombeio mecânico em uma chamada

Anos depois, o poço de *Primeiros passos* não produz mais por surgência, e recebe um
bombeio mecânico. A bomba é mais uma parte do caso, `rod_pump`: a coluna de hastes da
superfície para baixo, a coluna de produção, a bomba, e o movimento da haste polida, que
aqui é uma unidade de bombeio pelas suas dimensões. Quando lhe perguntam o que a bomba
produz, um modelo chama `rod_pump_operating_point` com as quatro partes, a viscosidade
que amortece as hastes, e a folga e o comprimento do pistão:

```json title="pump-call.json"
{
  "name": "rod_pump_operating_point",
  "arguments": {
    "fluid": {
      "api": 30,
      "gas_sg": 0.7,
      "gor": {
        "value": 60,
        "unit": "m3/m3"
      },
      "water_cut": {
        "value": 40,
        "unit": "%"
      }
    },
    "well": {
      "pipe": {
        "type": "Pipe.vertical_well",
        "depth": {
          "value": 1500,
          "unit": "m"
        },
        "diameter": {
          "value": 2.441,
          "unit": "in"
        }
      },
      "bottomhole_temperature": {
        "value": 70,
        "unit": "degC"
      },
      "surface_temperature": {
        "value": 25,
        "unit": "degC"
      },
      "wellhead_pressure": {
        "value": 0.5,
        "unit": "MPa"
      }
    },
    "inflow": {
      "type": "CompositeIPR.from_test",
      "reservoir_pressure": {
        "value": 9,
        "unit": "MPa"
      },
      "rate": {
        "value": 20,
        "unit": "m3/d"
      },
      "pressure": {
        "value": 5,
        "unit": "MPa"
      },
      "bubble_point": {
        "value": 12.23,
        "unit": "MPa"
      },
      "water_cut": {
        "value": 40,
        "unit": "%"
      }
    },
    "rod_pump": {
      "rods": {
        "sections": [
          {
            "length": {
              "value": 600,
              "unit": "m"
            },
            "diameter": {
              "value": 0.875,
              "unit": "in"
            }
          },
          {
            "length": {
              "value": 900,
              "unit": "m"
            },
            "diameter": {
              "value": 0.75,
              "unit": "in"
            }
          }
        ],
        "polished_rod_diameter": {
          "value": 1.25,
          "unit": "in"
        }
      },
      "tubing": {
        "inner_diameter": {
          "value": 2.441,
          "unit": "in"
        },
        "outer_diameter": {
          "value": 2.875,
          "unit": "in"
        },
        "anchored": true
      },
      "pump": {
        "plunger_diameter": {
          "value": 1.75,
          "unit": "in"
        },
        "dead_space": {
          "value": 0.5,
          "unit": "m"
        }
      },
      "motion": {
        "type": "PumpingUnit",
        "geometry": "class_i",
        "a": {
          "value": 111,
          "unit": "in"
        },
        "c": {
          "value": 96.05,
          "unit": "in"
        },
        "p": {
          "value": 114,
          "unit": "in"
        },
        "r": {
          "value": 37,
          "unit": "in"
        },
        "k": {
          "value": 151.34,
          "unit": "in"
        },
        "i": {
          "value": 96,
          "unit": "in"
        },
        "strokes_per_minute": {
          "value": 8,
          "unit": "1/min"
        }
      }
    },
    "damping_viscosity": {
      "value": 5,
      "unit": "mPa.s"
    },
    "plunger_clearance": {
      "value": 0.004,
      "unit": "in"
    },
    "plunger_length": {
      "value": 48,
      "unit": "in"
    },
    "units": {
      "pressure": "MPa",
      "liquid_rate": "m3/d",
      "force": "kN"
    }
  }
}
```

```json title="pump-answer.json"
{
  "rodlift": "1.1.0",
  "format_version": 1,
  "command": "pump",
  "status": "ok",
  "inputs": {
    "damping_viscosity": {
      "value": 0.005,
      "unit": "Pa.s"
    },
    "plunger_clearance": {
      "value": 0.0001016,
      "unit": "m"
    },
    "plunger_length": {
      "value": 1.2191999999999998,
      "unit": "m"
    }
  },
  "methods": {
    "inflow_relationship": "CompositeIPR",
    "pressure_gradient": "aziz_govier_fogarasi",
    "plunger_slippage": "patterson_2007",
    "solution_gor": "standing",
    "oil_fvf": "standing",
    "oil_compressibility": "vazquez_beggs",
    "dead_oil_viscosity": "beggs_robinson",
    "live_oil_viscosity": "beggs_robinson",
    "undersaturated_oil_viscosity": "vazquez_beggs"
  },
  "result": {
    "relationship": "CompositeIPR",
    "rate": {
      "value": 21.408494551309374,
      "unit": "m3/d"
    },
    "intake_pressure": {
      "value": 4.637563623046875,
      "unit": "MPa"
    },
    "bottomhole_pressure": {
      "value": 4.637563623046875,
      "unit": "MPa"
    },
    "slippage": {
      "value": 0.26103915567003616,
      "unit": "m3/d"
    },
    "last_intake_pressure": {
      "value": 4.637563623046875,
      "unit": "MPa"
    },
    "fillage": 1.0,
    "liquid_fraction": 0.6428097177033889,
    "pump": {
      "status": "ok",
      "peak_polished_rod_load": {
        "value": 53.836069833927965,
        "unit": "kN"
      },
      "minimum_polished_rod_load": {
        "value": 28.681690874286925,
        "unit": "kN"
      },
      "stroke_length": {
        "value": 2.243993677346874,
        "unit": "m"
      },
      "strokes_per_minute": {
        "value": 8.0,
        "unit": "1/min"
      },
      "pump_stroke": {
        "value": 2.1175098160345827,
        "unit": "m"
      },
      "effective_pump_stroke": {
        "value": 1.9921496006475377,
        "unit": "m"
      },
      "pump_displacement": {
        "value": 37.853960386685316,
        "unit": "m3/d"
      },
      "liquid_rate": {
        "value": 21.578726740773753,
        "unit": "m3/d"
      },
      "discharge_pressure": {
        "value": 11.773815365771227,
        "unit": "MPa"
      },
      "min_valve_spacing": {
        "value": 0.4131642467179832,
        "unit": "m"
      },
      "respaced_pump_stroke": {
        "value": 2.1175098160345827,
        "unit": "m"
      },
      "respaced_effective_pump_stroke": {
        "value": 1.9921496006475377,
        "unit": "m"
      },
      "respaced_liquid_rate": {
        "value": 21.578726740773753,
        "unit": "m3/d"
      },
      "fillage": 1.0,
      "liquid_fraction": 0.6428097177033889,
      "points_per_cycle": 1500
    }
  },
  "warnings": []
}
```

O poço volta a 21,4 m³/d com 4,6 MPa na sucção da bomba, entre uma carga máxima de 54 kN
na haste polida e uma mínima de 29 kN, como em *Primeiros passos*. `pump` é a simulação
nessa pressão de sucção, com um `status` próprio.

- **Três ferramentas simulam a bomba.** `rod_pump_operating_point` busca a pressão de
  sucção em que a bomba entrega o que o reservatório fornece. `rod_pump_simulate` roda um
  ciclo com uma pressão de sucção conhecida, como a de um nível de fluido, e não recebe
  `inflow`. `rod_pump_design_checks` simula do mesmo modo, e diz se as hastes, o redutor
  e a estrutura da unidade suportam esse ciclo: para as verificações no ponto de
  operação, ela recebe a `intake_pressure` da resposta acima.
- **De `well`, a pressão na cabeça do poço e as duas temperaturas.** A bomba fica na
  profundidade da coluna de hastes, em uma coluna de produção vertical, e
  `bottomhole_temperature` é tomada na bomba. O tubo do poço não é lido. `options` tem as
  escolhas numéricas da simulação, como em um caso.
- **Um status é um resultado.** Com `pumped_off`, `flowing`, `pump_tagging` e
  `not_pumping`, a resposta tem o ponto que a biblioteca devolve com cada um, que a
  descrição da ferramenta explica. Com `not_converged`, a vazão e as pressões do ponto
  são `null`.
- **Uma bomba que enche parcialmente.** Com `pumped_off`, a resposta tem o `fillage`
  com que a bomba entrega o que o reservatório fornece: a parte do que ela admite que é
  o fluido do poço, sendo o resto gás na pressão de sucção. `pump` é a simulação da
  bomba com esse enchimento. `rod_pump_simulate` e `rod_pump_design_checks` também
  recebem um `fillage`: para o ciclo e as verificações desse ponto, recebem a sua
  `intake_pressure` e o seu `fillage`.
- **As cartas e o torque vêm quando pedidos.** `card_points` pede a carta de superfície
  e a carta de fundo, e `torque_points` o torque ao longo do ciclo: 100 pontos no
  máximo, distribuídos por igual entre os do ciclo, e todos os pontos de um ciclo que tem
  menos. As cargas e os cursos de uma resposta são do ciclo inteiro, que aqui tem 1.500
  pontos.
- **A unidade pela sua designação.** `rod_pump_design_checks` recebe `unit_rating` como
  a designação API da unidade, como `"C-228D-213-86"`, ou como as suas três capacidades
  nominais, cada uma com a sua unidade de medida. `service_factor` e `derating` são
  números sem unidade.
- **Uma carta medida é o único argumento grande.** `rod_pump_diagnose` recebe uma coluna
  de hastes e uma carta de superfície de 8 a 2.000 pontos, e dá a carta de fundo. O
  melhor é dar a posição e a carga da carta cada uma como um objeto com os seus valores e
  a unidade deles, como `{"value": [0.0, 0.31, …], "unit": "m"}`: com uma unidade em
  cada ponto, uma carta de 1.700 pontos guarda mais do que os 10.000 valores de uma
  chamada. As cartas de uma simulação voltam com 100 pontos no máximo, e por isso esta
  ferramenta é para uma carta que foi medida.
- **Uma unidade de bombeio sozinha.** `pumping_unit_kinematics` recebe a geometria, as
  seis dimensões e a velocidade de uma unidade. Ela dá o curso e, quando pedidos, a
  posição da haste polida, a sua velocidade e o fator de torque ao longo de uma volta da
  manivela.

## Uma resposta sem resultado, e um erro

Um cálculo que rodou e não tem resultado diz isso em `status`. A 250 K a correlação
padrão para a viscosidade do óleo morto não tem valor, e por isso o fluido não tem
propriedades:

```json title="cold-call.json"
{
  "name": "fluid_properties",
  "arguments": {
    "fluid": {
      "api": 30,
      "gas_sg": 0.7,
      "gor": {
        "value": 60,
        "unit": "m3/m3"
      },
      "water_cut": {
        "value": 40,
        "unit": "%"
      }
    },
    "pressure": {
      "value": 15,
      "unit": "MPa"
    },
    "temperature": {
      "value": 250,
      "unit": "K"
    }
  }
}
```

```json title="cold-answer.json"
{
  "rodlift": "1.1.0",
  "format_version": 1,
  "command": "fluid",
  "status": "out_of_correlation_domain",
  "message": "Beggs-Robinson dead-oil viscosity has no finite value at 250 K: it is written in the temperature in °F, which must be above 0 °F (255.37 K), and is meant for the temperatures of its data, far above that",
  "inputs": {
    "pressure": {
      "value": 15000000.0,
      "unit": "Pa"
    },
    "temperature": {
      "value": 250.0,
      "unit": "K"
    }
  },
  "methods": {
    "solution_gor": "standing",
    "oil_fvf": "standing",
    "oil_compressibility": "vazquez_beggs",
    "dead_oil_viscosity": "beggs_robinson",
    "live_oil_viscosity": "beggs_robinson",
    "undersaturated_oil_viscosity": "vazquez_beggs"
  },
  "result": null,
  "warnings": []
}
```

Isso é uma resposta, e não um erro: o modelo lê o motivo em `message`, e pode dizê-lo ou
pedir outra correlação.

Os argumentos que o rodlift recusa voltam como um erro da ferramenta, com a mensagem da
biblioteca, que começa pelo lugar do que está errado. Aqui a pressão não tem unidade:

```json title="wrong-call.json"
{
  "name": "fluid_properties",
  "arguments": {
    "fluid": {
      "api": 30,
      "gas_sg": 0.7,
      "gor": {
        "value": 60,
        "unit": "m3/m3"
      },
      "water_cut": {
        "value": 40,
        "unit": "%"
      }
    },
    "pressure": 2175,
    "temperature": {
      "value": 158,
      "unit": "degF"
    }
  }
}
```

```json title="wrong-error.json"
{
  "isError": true,
  "content": [
    {
      "type": "text",
      "text": "pressure: must be a value with its unit, as {'value': 2.5, 'unit': 'kPa'}, got 2175"
    }
  ]
}
```

Um assistente passa um erro assim ao seu modelo, para que ele corrija a chamada e a
repita. A mensagem não tem traceback. Um defeito do rodlift também é um erro, com uma
mensagem que pede um relato; o seu traceback vai para o log do servidor.

## As regras que toda ferramenta segue

- **Um cálculo e nada mais.** Uma ferramenta lê os seus argumentos e devolve a sua
  resposta. Ela não lê nenhum arquivo, não escreve nenhum, não busca nada em uma rede e
  não guarda nada entre duas chamadas: os mesmos argumentos dão a mesma resposta. Toda
  ferramenta diz isso ao assistente, nas anotações do protocolo (somente leitura, mundo
  fechado).
- **Nenhuma aritmética de unidades para o modelo.** Uma grandeza vem com a sua unidade,
  e a resposta tem a unidade de todo valor.
- **O método e a versão em toda resposta.** `methods` dá o nome do método publicado por
  trás de cada escolha, a ferramenta `methods` dá a sua fonte, e `rodlift` é a versão
  que calculou.
- **Os avisos fazem parte da resposta.** O que a biblioteca diz sobre um resultado, como
  uma pressão fora dos dados de uma correlação, está na lista `warnings`. Também estão
  nela um estouro numérico, uma divisão por zero ou um valor inválido na aritmética do
  cálculo, com a categoria `RuntimeWarning`: um número do resultado pode então não ter
  sentido, e a primeira coisa a conferir são os valores dados e as suas unidades.
- **Pequeno.** Uma resposta tem o que um engenheiro citaria de um resultado, e um
  perfil, uma curva, uma carta ou o torque de um ciclo só quando pedidos, com 100 pontos
  no máximo. Um aviso que um perfil de pressão repete em cada um dos seus passos, ou uma
  busca em cada uma das suas vazões, vem uma vez. Um teste mantém o texto das respostas
  abaixo de 25.000 bytes, onde um cliente corta o resultado de uma ferramenta em
  25.000 tokens.
- **Limitado.** Uma chamada é um cálculo de um poço. Os seus argumentos guardam 10.000
  valores no máximo, o tubo do seu poço 50 trechos, e a coluna de hastes da sua bomba 50
  seções. Uma carta medida tem 2.000 pontos no máximo. Uma simulação roda 100 ciclos no
  máximo: as suas opções não pedem mais, e uma velocidade de bombeio a partir de 400
  ciclos/min, em que uma simulação roda mais por si mesma, é recusada, a menos que as
  opções deem os ciclos. A coluna de hastes de uma simulação ou de um diagnóstico é uma
  que uma onda de tensão percorre dentro de um ciclo da bomba, o que a 8 ciclos/min é uma
  coluna de 38 km no máximo: a malha do cálculo não tem então mais células do que o ciclo
  tem pontos.
- **Estável.** Os nomes das ferramentas, os seus argumentos, as chaves de uma resposta e
  os status fazem parte da API pública, e mudam como ela muda
  ([Estabilidade da API](scope.md#estabilidade-da-api)). As palavras de uma descrição
  são para um modelo, e podem mudar em qualquer versão.

## O que o servidor não faz

- **Nem todo cálculo.** Esta versão tem o fluido em um estado, o perfil de pressão, as
  temperaturas, o influxo, o ponto de operação de um poço surgente, o bombeio mecânico e
  a lista dos métodos. Do bombeio mecânico ela tem o ponto de operação, a simulação com
  uma pressão de sucção, as verificações de um projeto, a carta de fundo de uma carta
  medida e o movimento de uma unidade de bombeio. A pressão de sucção a partir de um
  nível de fluido no anular, o gás livre na sucção, o escorregamento no pistão sozinho,
  o amortecimento que uma carta dá e as cargas que um redutor permite são funções da
  biblioteca sem ferramenta: são chamadas do Python.
- **Nem toda opção.** Uma ferramenta recebe o que uma pergunta costuma dar. As vazões das
  três fases no lugar de uma vazão de líquido, um perfil de temperatura medido, o
  número de segmentos de uma marcha e as suas tolerâncias são argumentos das funções da
  biblioteca, e de nenhuma ferramenta. Também o são, para o bombeio mecânico, a inércia
  da viga no torque no redutor, o outro critério do contrabalanceio ótimo, um grau de
  hastes para cada seção da coluna, os harmônicos que um diagnóstico guarda de uma
  carta, e a tolerância da busca de um ponto de operação.
- **Nenhum limite para o tempo de uma chamada.** Um perfil de pressão de um poço como o
  desta página leva alguns centésimos de segundo, e um ponto de operação cerca de um
  segundo. Com números longe de qualquer poço, como uma vazão um milhão de vezes grande
  demais em uma correlação para dutos, uma marcha pode levar o que permite o limite que a
  biblioteca põe ao seu próprio trabalho, e um ponto de operação são umas sessenta
  marchas: em um laptop, o perfil mais lento que se encontrou levou uns 20 s, e o ponto
  de operação mais lento 73 s. O ponto de operação do bombeio mecânico desta
  página são dez simulações do seu ciclo, em menos de um segundo. As opções de uma
  simulação podem pedir uma malha de 25.000 pontos em um ciclo e 100 ciclos: uma
  simulação assim levou 13 s, e o ponto de operação desta página dois minutos com elas,
  ou seis e meio com uma coluna de hastes de 50 seções. Uma busca que termina sem um
  equilíbrio roda 31 simulações, que é o máximo. A simulação mais pesada que os limites
  de uma chamada deixam, nessa malha com uma coluna de hastes de 50 seções que uma onda
  de tensão percorre em um ciclo, levou dois minutos. O servidor não interrompe um
  cálculo que começou. Quando o assistente, ou um script, fecha a entrada do servidor, o
  servidor responde às chamadas que já leu, inclusive as que esperam a sua vez, e
  termina. Ele termina antes disso quando ninguém mais lê: na primeira resposta que não
  consegue escrever. Um sinal o encerra na hora. Por HTTP, o cálculo continua quando o
  seu cliente vai embora, e também os que esperam atrás dele.
- **Ele não escolhe os números.** O modelo lê o grau API do óleo e a pressão da
  conversa, e pode lê-los errado. A ferramenta faz o cálculo certo, e a resposta mostra
  as entradas que ela usou.
- **Ele não escreve a réplica.** O modelo escreve a frase que o usuário lê. Um número
  nela vale o que vale quando é o número da resposta.
- **Nenhum poço é guardado.** Não há arquivo nem memória de uma chamada anterior: toda
  chamada leva o seu fluido e o seu poço.
- **Ele não sabe quem chama.** Por HTTP ele pede um token, o mesmo para todos, e a conexão
  não é cifrada. Os usuários, os seus direitos e a cifra são trabalho
  [do que está na frente dele](#para-uma-equipe).
- **Só ferramentas.** O servidor não oferece prompts nem recursos do protocolo.
- **Inglês.** As descrições, as mensagens e os avisos estão em inglês, como os da
  biblioteca.

## O log do servidor

A saída padrão do servidor pertence ao protocolo. O que é para uma pessoa vai para a
saída de erro padrão, que um assistente costuma guardar em um log próprio: uma linha
que diz por que o servidor não pode iniciar, o traceback de um defeito, e um aviso do
Python que não é do rodlift. Um erro da aritmética, como um estouro numérico, está ali
com a linha que o calculou, e também na resposta. Em uso normal o servidor não escreve
nada ali.

`rodlift-mcp --version` escreve a versão do rodlift e a do SDK, que o relato de um
problema deve ter.

## Do Python

`rodlift.mcp.server()` devolve o servidor para um programa que o executa de outro modo
que não o do comando. Com o cliente do SDK, um teste ou um script chama as ferramentas no
seu próprio processo, e lê o que um modelo lê. Esta é a chamada desta página:

```python
import asyncio
import json
from pathlib import Path

from mcp import Client

from rodlift.mcp import server

call = json.loads(Path("call.json").read_text(encoding="utf-8"))


async def ask() -> dict:
    async with Client(server()) as client:
        result = await client.call_tool(call["name"], call["arguments"])
    return result.structured_content


answer = asyncio.run(ask())
answer["status"]                             # "ok"
answer["result"]["bubble_point"]["value"]    # MPa (cerca de 12.2)
answer["result"]["bo"]                       # fator volume de formação do óleo, m³/m³ (cerca de 1.18)
answer["result"]["oil_viscosity"]["value"]   # mPa·s (cerca de 1.33)
```

[`rodlift.mcp`](api/mcp.md#the-python-module) (em inglês) descreve as três funções do
módulo.
