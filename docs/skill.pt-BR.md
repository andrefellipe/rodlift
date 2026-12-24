# O rodlift por um agente de programação

Um agente de programação escreve código e executa comandos em um shell, e assim pode usar o
rodlift como uma pessoa usa: a [biblioteca em Python](getting-started.md) ou o
[comando `rodlift`](cli.md). O que falta a ele é o que falta a um usuário novo. Ele pode
escrever uma função que o rodlift não tem, dar uma pressão em psi onde se espera pascal, ou
deixar um aviso fora da resposta. A *skill* do rodlift diz a ele como o pacote deve ser
usado.

Uma skill é uma pasta de instruções em um
[formato aberto](https://agentskills.io/specification) que
[vários agentes leem](https://agentskills.io/clients). O agente vê só a descrição dela até
que uma tarefa a peça, e então abre o resto.

## Instalação

A skill é a pasta `skills/rodlift` do repositório. A partir da versão 1.1, cada
[release](https://github.com/andrefellipe/rodlift/releases) a tem como
`rodlift-skill-X.Y.Z.zip`. Pegue o arquivo da versão do rodlift que você tem e
descompacte-o na pasta em que o seu agente procura skills. No
[Claude Code](https://code.claude.com/docs/en/skills), ela é `~/.claude/skills` para todos
os seus projetos, ou `.claude/skills` em um deles:

```bash
unzip rodlift-skill-X.Y.Z.zip -d ~/.claude/skills
```

Em 23 de dezembro de 2026, o Claude Code 2.1.357 encontrou a skill na pasta
`.claude/skills` de um projeto. Para outro agente, a documentação dele diz qual é a pasta.

A skill tem texto e nenhum programa. O agente executa o rodlift com o seu próprio shell, com
as permissões que você dá a ele, e instala o pacote se ele faltar.

## O que ela diz ao agente

- **Calcular, e não lembrar**: todo número vem de um cálculo, e todo nome é procurado na
  versão instalada.
- **Qual função ou comando responde a qual pergunta**, com exemplos dos dois.
- **Unidades**: SI e pressão absoluta em Python, a unidade do usuário em um comando, e o que
  fazer com uma pressão manométrica.
- **Ler o `status` antes dos números**, e passar todo aviso a você.
- **Dizer o método e a sua fonte**, sem chamar um padrão de o melhor.
- **O que o rodlift não faz**, para que ele o diga e não invente nada.

Os exemplos dela são executados nos testes do rodlift, e cada função, comando e opção que
ela cita é conferido com a versão com que ela é publicada.

## Skill ou servidor?

| O seu assistente | Do que ele precisa |
|---|---|
| Tem um shell e executa código | Da skill, com `pip install rodlift` |
| Não tem shell, como um aplicativo de conversa | Do [servidor](mcp.md), cujas ferramentas ele chama |

Os dois dão os mesmos números. Um agente que tem um shell também pode usar o servidor, mas a
lista de ferramentas dele é longa e é lida no início de cada conversa.

A skill é um conselho a um modelo, que ainda pode errar: o que o agente supôs e o número que
ele cita devem ser conferidos por você
([Uso dos resultados](scope.md#uso-dos-resultados)).
