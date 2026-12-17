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

O extra `mcp` acrescenta o SDK do protocolo, de que o servidor precisa. A biblioteca
sozinha continua a precisar do NumPy e de nada mais. Um assistente que tem um shell
também pode executar o [programa de linha de comando](cli.md), que dá as mesmas
respostas; o servidor é para os assistentes que não têm um.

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

Outros o recebem em uma linha de comando, como o Claude Code:

```bash
claude mcp add rodlift -- rodlift-mcp
```

- **Onde o assistente não encontra o comando**, dê o seu caminho inteiro, que
  `which rodlift-mcp` escreve (`where rodlift-mcp` no Windows). Um aplicativo que não é
  iniciado de um terminal muitas vezes não procura nas pastas em que o terminal procura.
- **Sem instalar nada antes**, o [uv](https://docs.astral.sh/uv/) executa o servidor de
  um ambiente temporário: o comando é `uvx`, com os argumentos `--from`, `rodlift[mcp]`
  e `rodlift-mcp`.
- **`python -m rodlift.mcp`** executa o mesmo servidor com o Python em que o rodlift
  está instalado.

Iniciado em um terminal, o comando espera as mensagens de um assistente e diz isso.
Ctrl-C o interrompe.

## As ferramentas

| Ferramenta | O que ela dá |
|---|---|
| `fluid_properties` | As propriedades de um fluido black-oil em uma pressão e uma temperatura: o ponto de bolha, e o gás em solução, o fator volume de formação, a massa específica e a viscosidade de cada fase |
| `methods` | Os métodos publicados que o rodlift escolhe por um nome, como a correlação para uma viscosidade, com as suas fontes |

A [referência das ferramentas](api/mcp.md) (em inglês) lista cada uma com a descrição que
um modelo lê e com os seus argumentos.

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
  "rodlift": "1.0.0",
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
| `command` | O comando do [programa de linha de comando](cli.md) que dá a mesma resposta |
| `status` | `"ok"`, ou o motivo pelo qual o cálculo não dá um resultado. Com um status que não é `"ok"`, uma chave `message` vem depois dele e diz o motivo em palavras |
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
  lugar em que se vê que o estado é o que se queria.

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
  "rodlift": "1.0.0",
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
  uma pressão fora dos dados de uma correlação, está na lista `warnings`.
- **Pequeno.** Uma resposta tem o que um engenheiro citaria de um resultado. Um teste
  mantém o texto das respostas abaixo de 25.000 bytes, onde um cliente corta o resultado
  de uma ferramenta em 25.000 tokens.
- **Limitado.** Uma chamada é um cálculo em um estado, e os seus argumentos guardam
  10.000 valores no máximo.
- **Estável.** Os nomes das ferramentas, os seus argumentos, as chaves de uma resposta e
  os status fazem parte da API pública, e mudam como ela muda
  ([Estabilidade da API](scope.md#estabilidade-da-api)). As palavras de uma descrição
  são para um modelo, e podem mudar em qualquer versão.

## O que o servidor não faz

- **Nem todo cálculo.** Esta versão tem o fluido em um estado e a lista dos métodos. Um
  perfil de pressão, um ponto de operação e a simulação de um bombeio mecânico não têm
  ferramenta: são chamados do Python.
- **Ele não escolhe os números.** O modelo lê o grau API do óleo e a pressão da
  conversa, e pode lê-los errado. A ferramenta faz o cálculo certo, e a resposta mostra
  as entradas que ela usou.
- **Ele não escreve a réplica.** O modelo escreve a frase que o usuário lê. Um número
  nela vale o que vale quando é o número da resposta.
- **Nenhum poço é guardado.** Não há arquivo nem memória de uma chamada anterior: toda
  chamada leva o seu fluido.
- **Só a entrada e a saída padrão.** O assistente inicia o servidor na sua própria
  máquina. Esta versão não tem um servidor que escute em uma rede.
- **Só ferramentas.** O servidor não oferece prompts nem recursos do protocolo.
- **Inglês.** As descrições, as mensagens e os avisos estão em inglês, como os da
  biblioteca.

## O log do servidor

A saída padrão do servidor pertence ao protocolo. O que é para uma pessoa vai para a
saída de erro padrão, que um assistente costuma guardar em um log próprio: uma linha
que diz por que o servidor não pode iniciar, o traceback de um defeito, e um aviso do
Python que não é do rodlift. Em uso normal o servidor não escreve nada ali.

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

[`rodlift.mcp`](api/mcp.md#the-python-module) (em inglês) descreve as duas funções do
módulo.
