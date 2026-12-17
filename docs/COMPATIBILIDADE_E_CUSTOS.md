# Compatibilidade e custos

## Assistentes compatíveis

O Court Record Map precisa de um assistente que leia a skill e execute programas Python no seu computador, com acesso ao PDF do processo, à internet, para chamar a API da TypeSafe, e a um navegador, para gerar o PDF final.

| Assistente | Executa a skill no seu computador? | Observações |
|---|---|---|
| **Claude Code** (terminal, aplicativo para computador, extensões de editor) | Sim | Reconhece a skill instalada em `~/.claude/skills`. |
| **Codex** (aplicativo para computador, terminal, extensões de editor) | Sim | Reconhece a skill instalada em `~/.agents/skills`. Incluído nos planos pagos do ChatGPT. |
| **OpenCode** | Sim | Reconhece as pastas pessoais de skills. Funciona com vários provedores de modelo. |
| **Pi** | Sim | Reconhece a skill instalada em `~/.agents/skills`. |
| **Cursor** (modo Agent) | Sim | Se a skill não for reconhecida, peça ao agente que leia o `SKILL.md` da pasta instalada e siga as instruções. |
| **Antigravity** | Sim | Executa comandos no terminal do computador. Se a skill não for reconhecida, peça ao agente que leia o `SKILL.md` da pasta instalada. |
| **Claude Cowork** | Em parte | Trabalha numa pasta do seu computador, mas dentro de um ambiente isolado. Exige liberar o acesso à internet para `api.typesafe.ai`. Sem navegador nesse ambiente, gera só o HTML. |
| **Chat do Claude** (claude.ai e Claude Desktop) | Não | As skills rodam num ambiente remoto, sem acesso às pastas do seu computador, ao navegador e, em geral, à API da TypeSafe. |
| **ChatGPT** (web e aplicativo) | Não | Não executa programas no seu computador. O ambiente de código dele não acessa a API da TypeSafe. Quem assina o ChatGPT pode usar o Codex. |

**Qual modelo usar.** A redação do mapa exige leitura atenta de dezenas de trechos e muitas citações exatas. Use o modelo mais capaz disponível no seu plano, com raciocínio estendido quando houver. Modelos rápidos ou reduzidos erram mais citações e exigem mais rodadas de correção.

## Consumo por processo

Cada processo gera dois consumos independentes.

### 1. TypeSafe (Jev)

O Jev faz o trabalho de volume: classifica cada peça e cada trecho dos autos, seleciona o que entra no dossiê, lê algumas páginas digitalizadas e, no fechamento, confere a redação contra os autos.

O preço de referência é de **US$ 0,042 por milhão de tokens de entrada**. Confira o valor vigente em [typesafe.ai](https://typesafe.ai).

| Porte | Exemplo | Leitura dos autos | Custo por execução |
|---|---|---|---|
| Pequeno | 36 páginas, poucas peças | cerca de 2 segundos | US$ 0,03 a 0,04 |
| Médio | 222 páginas, 29 peças, sentença e recurso | cerca de 6 segundos | US$ 0,08 a 0,10 |
| Grande | 500 páginas ou mais, várias instâncias | mais de 6 segundos | acima de US$ 0,10 |

Os valores dos portes pequeno e médio foram medidos com o Jev 1.16.0 e somam a leitura dos autos e a conferência final. O custo de cada execução varia com o número de rodadas de fechamento, porque cada rodada confere de novo a redação contra os autos.

O volume depende mais da quantidade de texto argumentativo e decisório do que do número de páginas. Documentos anexados, procurações e comprovantes pesam pouco.

O campo `uso_jev` de `relatorio.json` mostra o consumo de tokens e o custo estimado a partir da tarifa oficial da TypeSafe. O assistente informa essa estimativa na entrega. As respostas ficam guardadas na pasta do caso: repetir a leitura do mesmo processo não cobra de novo pelo que já foi lido.

### 2. O modelo do seu assistente

O assistente faz o trabalho de julgamento: lê o dossiê, redige o mapa com as citações, corrige o que o fechamento apontar e revisa os itens a conferir.

| Etapa | Tokens (aprox.) |
|---|---|
| Instruções da skill | 5 mil |
| Leitura do dossiê, de até cerca de 80 mil caracteres | 20 mil a 30 mil |
| Páginas digitalizadas, até 15 imagens | até 25 mil |
| Redação do mapa (`itens.json`), tokens de saída | 8 mil a 20 mil |
| Correções e revisão final | 10 mil a 40 mil |

Como cada passo da conversa relê o contexto anterior, o total processado numa execução fica, em geral, entre **150 mil e 500 mil tokens**, na maior parte relidos do cache do assistente, que custa menos.

- **Planos por assinatura** (Claude Pro ou Max, ChatGPT Plus ou Pro com Codex, Cursor): o consumo entra no limite de uso do plano. Um mapa costuma caber com folga numa sessão.
- **API própria de modelo de linguagem:** com um modelo que cobre, por exemplo, US$ 3 por milhão de tokens de entrada e US$ 15 por milhão de saída, uma execução custa cerca de US$ 0,20 a 0,80, conforme o porte e o uso de cache. Modelos de ponta podem custar algumas vezes mais.

### Custo total estimado

| Porte | TypeSafe | Assistente, em cobrança por API | Tempo aproximado |
|---|---|---|---|
| Pequeno | US$ 0,03 a 0,04 | US$ 0,20 a 0,40 | 2 a 5 minutos |
| Médio | US$ 0,08 a 0,10 | US$ 0,30 a 0,60 | 3 a 8 minutos |
| Grande | acima de US$ 0,10 | US$ 0,50 a 0,80 | 8 a 20 minutos |

O tempo vai da leitura à entrega, com o mapa redigido, conferido contra os autos e revisado. A leitura pelo Jev leva segundos; quase todo o tempo é da redação e da revisão, que garantem que cada item remeta à fonte.

## Formas de distribuição

O Court Record Map é distribuído como repositório público no GitHub, sob licença MIT, com a skill e instaladores de um comando. A tabela compara essa escolha com as alternativas.

| Formato | Vantagens | Limitações |
|---|---|---|
| **Repositório com skill e instalador** (formato adotado) | Gratuito e auditável. Os autos e os resultados ficam no computador do advogado. Cada um usa a própria chave e o assistente que já tem. O próprio assistente instala e conduz o uso. | Exige um assistente que execute skills. A primeira instalação pode pedir Python ou Chrome. |
| **Aplicativo empacotado para computador** | Instalação com dois cliques, sem assistente de IA. | Exige uma segunda chave de modelo de linguagem para a redação, ou um serviço central que a faça. Requer manutenção e assinatura de código para macOS e Windows. |
| **Aplicativo web** | Nenhuma instalação. | Os autos passam por um servidor de terceiros, o que pesa no sigilo profissional e na LGPD. Tem custo de hospedagem e exige gestão de contas e cobrança. |
| **Plugin para o chat do Claude ou do ChatGPT** | Interface familiar. | Esses ambientes não acessam os arquivos do computador, o navegador nem, em geral, APIs externas. |

O formato adotado cumpre o essencial para o advogado: os autos não passam por um servidor intermediário, o custo é só o da própria chave e o resultado pode ser conferido item por item. O instalador e a skill reduzem a parte técnica a pedir em linguagem comum ao assistente.
