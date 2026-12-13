# rodlift

**Bombeio mecânico, escoamento multifásico em poços e propriedades de fluidos black-oil em Python.**

O rodlift é uma biblioteca de código aberto para engenharia de produção de petróleo. Ela
oferece as correlações consagradas da indústria como funções Python simples e tipadas,
cada uma citando a sua publicação original, e as combina em modelos de nível mais alto.
[Por que o rodlift](why.md) diz para que ele serve e como se compara com outras
ferramentas abertas.

!!! note "Situação: API estável"
    Todas as partes listadas abaixo estão disponíveis. A partir da versão 1.0, um nome
    público só é renomeado ou removido em uma nova versão principal, depois de uma
    descontinuação
    ([Estabilidade da API](scope.md#estabilidade-da-api)); veja em
    [Escopo e limitações](scope.md) o que os modelos cobrem.

!!! info "Sobre esta tradução"
    As páginas de guia e de teoria estão traduzidas. A [referência da API](api/black_oil.md), a
    página de [verificação](verification.md) e o [histórico de mudanças](changelog.md)
    estão em inglês, assim como os nomes das funções e dos argumentos.

## Princípios de projeto

- **Unidades SI em toda a API pública**, com conversores explícitos para as unidades de
  campo em [`rodlift.units`](units.md).
- **Física publicada.** Cada método implementa as equações da sua publicação; onde o
  rodlift se afasta delas ou as combina de forma própria, a documentação informa
  ([situação da verificação](verification.md)).
- **Propriedades de fluidos vetorizadas.** As funções de PVT aceitam escalares ou
  arrays NumPy; as correlações de escoamento, os perfis de pressão e o simulador de
  bombeio mecânico trabalham com um estado ou um poço por vez.
- **Validado.** Conferido com exemplos resolvidos publicados, com uma implementação de
  referência mantida à parte, com outros pacotes de código aberto (veja
  [Validação](validation.md)) e com invariantes físicos, por meio de testes baseados em
  propriedades.
- **Tipado.** O pacote inclui `py.typed` e passa no `mypy --strict`.

## Roteiro

1. Propriedades de fluidos (PVT) — disponível
2. Correlações de escoamento multifásico — disponível
3. Perfis de pressão e temperatura — disponível
4. Simulador de bombeio mecânico — disponível
5. Cinemática da unidade de bombeio, torque no redutor e contrabalanceio, análise
   diagnóstica (cartas de fundo a partir de cartas de superfície medidas) — disponível
   desde a versão 0.2.0
6. Escorregamento no pistão, desempenho do influxo (IPR) e análise nodal, verificações de
   projeto das hastes e da unidade de bombeio — disponível desde a versão 0.3.0

O que vem a seguir está nos
[marcos](https://github.com/andrefellipe/rodlift/milestones) do repositório, um por
versão, e na [issue do roteiro](https://github.com/andrefellipe/rodlift/issues/119),
que diz para que serve cada versão (em inglês).
