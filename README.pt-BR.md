# Court Record Map

[English](README.md) · **Português**

O Court Record Map transforma o PDF de um processo judicial num mapa do litígio. Cada fato, pedido, questão e decisão leva ao trecho literal dos autos que o sustenta.

> **Feito para processos judiciais brasileiros.** Lê autos dos sistemas dos tribunais brasileiros (PJe, e-SAJ, eproc, Projudi) e escreve o mapa em português. Uma versão para os países da Commonwealth está planejada. Enquanto isso, o seu assistente de IA pode adaptá-lo: veja [Outros países e idiomas](#outros-países-e-idiomas).

[![Do PDF do processo ao mapa](docs/video/court-record-map-flow.gif)](https://arcurirafael.github.io/court-record-map/video/court-record-map-flow.html)

É uma *skill*: instruções e programas que o seu assistente de IA executa no seu computador. A análise segue a Metodologia de Análise de Decisões (MAD): quem pediu o quê, o que cada parte sustenta sobre cada ponto e o que as decisões fizeram com cada um.

## O que você recebe

Um PDF em quatro partes:

1. **Cronologia e questões.** Fases, atos de cada parte e decisões, com cada ponto em disputa e a posição da parte autora, da parte ré e do juízo.
2. **A rede do caso.** Como pedidos, questões, fatos, normas e precedentes se ligam.
3. **Quem é quem.** Partes, advogados, juízo e demais participantes.
4. **Fontes.** O trecho literal por trás de cada item, com a peça e a página. Cada item leva à fonte e volta.

E um HTML interativo: clique num item para ver o trecho.

### Exemplo

| Cronologia e questões | A rede do caso |
|---|---|
| [![Cronologia e questões](docs/images/01-chronology-and-issues.png)](docs/images/01-chronology-and-issues.png) | [![A rede do caso](docs/images/02-case-network.png)](docs/images/02-case-network.png) |
| **Quem é quem** | **Fontes** |
| [![Quem é quem](docs/images/03-who-is-who.png)](docs/images/03-who-is-who.png) | [![Fontes](docs/images/04-sources.png)](docs/images/04-sources.png) |

O [mapa em PDF](docs/example/court-record-map-example.pdf) e o [HTML interativo](https://arcurirafael.github.io/court-record-map/example/court-record-map-example.html) de um processo de 222 páginas contra a ANVISA e a União.

## Do que você precisa

| Requisito | Detalhes |
|---|---|
| **Um assistente de IA que execute skills no seu computador** | Claude Code (também na aba Code do app do Claude para desktop), Codex, Cursor, OpenCode, Pi ou Antigravity. |
| **Uma chave da API da TypeSafe** | Crie em [typesafe.ai](https://typesafe.ai). O consumo é cobrado na sua chave. |
| **Python 3.10 ou mais recente** | [python.org](https://www.python.org/downloads/). O macOS e o Linux costumam já ter. |
| **Chrome, Edge ou Chromium** | Gera o PDF final. |
| **Poppler ou PyMuPDF** | Lê os autos. O assistente instala, se faltar. |
| **Os autos** | O processo inteiro num único PDF. |

## Instalação

Peça ao seu assistente:

> Instale a skill Court Record Map a partir de https://github.com/arcurirafael/court-record-map e confira se ficou tudo pronto.

Ou rode `npx skills add arcurirafael/court-record-map`, ou baixe o repositório e rode `./instalar.sh` (macOS, Linux) ou `.\instalar.ps1` (Windows). Depois, abra de novo o assistente.

Passo a passo para advogados: [Guia para advogados](docs/GUIA_ADVOGADOS.md).

## Como usar

Escreva ao seu assistente:

> Faça o mapa deste processo: [anexe o PDF]

Na primeira vez, o assistente abre o arquivo da chave no seu editor de texto. Cole a chave depois de `TYPESAFE_API_KEY=` e salve. **Não cole a chave no chat.**

O mapa fica numa pasta `court-record-map` ao lado do PDF do processo.

## Outros países e idiomas

**Processo brasileiro com o mapa em inglês.** Peça ao seu assistente:

> Adapte o Court Record Map para escrever o mapa em inglês, inclusive os rótulos, e rode-o neste processo.

**Processo de outro país.** Peça ao seu assistente:

> Adapte o Court Record Map aos autos de [país]. Mantenha o método. Escreva o mapa em [idioma], use os termos processuais de [país] e ajuste como a skill separa os autos em peças.

O que costuma mudar:

- **Rótulos:** títulos das seções, fases e partes.
- **Procedimento:** fases e tipos de decisão.
- **Formato dos autos:** como a exportação marca o início de cada peça (no PJe, a linha de assinatura; num *court bundle*, o índice e as abas).

## Custos e tempos

**TypeSafe (Jev), na sua chave.** O Jev classifica cada trecho dos autos e confere o mapa redigido contra eles. Medido com o Jev 1.16.0, com leitura e conferência:

| Porte do processo | Leitura | Custo por execução |
|---|---|---|
| 36 páginas | cerca de 2 s | US$ 0,03 a 0,04 |
| 222 páginas | cerca de 6 s | US$ 0,08 a 0,10 |

Ler de novo o mesmo processo não é cobrado outra vez.

**O modelo do seu assistente.** Uma execução usa de 150 mil a 500 mil tokens, na maior parte em cache. Costuma caber numa assinatura do Claude ou do ChatGPT (Codex); numa API paga, conte com cerca de US$ 0,20 a 0,80 por processo. Use o modelo mais capaz disponível: a qualidade do mapa depende da redação.

**Tempo.** Um processo de 200 páginas leva de 3 a 8 minutos, da leitura à entrega.

## Segurança e sigilo

- A chave fica em `~/.config/court-record-map/typesafe.env`, legível só pelo seu usuário, ou na variável de ambiente `TYPESAFE_API_KEY`.
- Se a chave vazar, gere outra no painel da TypeSafe e apague a antiga.
- Trechos dos autos vão para a API da TypeSafe e para o modelo do seu assistente.

## Limitações

- **Só processos judiciais.** Contratos e pareceres não são analisados.
- **Um processo, um PDF.** Uma pasta com o mesmo processo em vários arquivos é lida como peças separadas.
- **PDF digitalizado sem texto.** Passe antes por OCR; sem isso, só algumas páginas em imagem por peça são lidas.
- **Processos criminais.** Validado sobretudo em processos cíveis e administrativos.
- **Claude Cowork.** Exige liberar o acesso à internet para `api.typesafe.ai` e, sem navegador nesse ambiente, gera só o HTML.

## Documentação

- [Guia para advogados](docs/GUIA_ADVOGADOS.md): da conta na TypeSafe ao primeiro mapa.
- [Compatibilidade e custos](docs/COMPATIBILIDADE_E_CUSTOS.md): assistentes compatíveis e consumo por porte de processo.
- [Instruções da skill](skills/court-record-map/SKILL.md): o que o assistente segue.

## Licença

[MIT](LICENSE). As fontes embutidas Archivo e EB Garamond estão sob a [SIL Open Font License 1.1](skills/court-record-map/assets/fontes/OFL.txt) ([avisos](skills/court-record-map/assets/fontes/NOTICE.txt)).
