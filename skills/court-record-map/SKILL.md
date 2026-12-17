---
name: court-record-map
description: "Gera o Court Record Map de um processo judicial em PDF: cronologia com as questões, rede do caso, quem é quem e apêndice de fontes com os trechos literais dos autos, em PDF e HTML interativo. Use quando o usuário pedir \"mapa do caso\", \"mapeie este processo\", \"court record map\", \"map this case\", \"analise este processo\", \"resuma os autos\", ao enviar o PDF de um processo do PJe, e-SAJ, eproc, Projudi ou autos compilados, ou quando perguntar como usar, instalar ou configurar esta ferramenta, inclusive de forma vaga, como \"quero usar isso aqui, como faço?\"."
---

# Court Record Map

Esta skill transforma o PDF de um processo judicial num mapa verificável. Cada afirmação do mapa remete ao trecho literal dos autos que a sustenta.

O trabalho tem três participantes:

- **O advogado** configura a própria chave da TypeSafe uma vez e indica o PDF do processo.
- **Os scripts desta skill** extraem os autos e usam a API da TypeSafe (o modelo Jev) para classificar peças e trechos, montar o dossiê e conferir a redação contra os autos.
- **Você, o agente**, conduz tudo, redige o mapa a partir do dossiê, revisa o resultado e entrega.

Depois de configurar a chave e indicar o PDF, o advogado não digita nenhum comando. Você executa todos.

## Convenções

- `SKILL_DIR` é a pasta onde está este `SKILL.md`. Os comandos usam `SKILL_DIR/scripts/cli.py`.
- Use `python3` no macOS e no Linux. No Windows, use `py` ou `python`, o que existir.
- Escreva caminhos entre aspas. Nomes de arquivos de processos costumam ter espaços e acentos.
- Converse em português simples. Não mostre JSON, comandos nem rastros de erro ao advogado, salvo se ele pedir. Traduza o resultado para o que ele precisa saber ou fazer.
- Qualidade e verificabilidade vêm antes de velocidade. Um mapa rápido com uma afirmação sem fonte vale menos que um mapa demorado e correto.

## Segurança da chave

A chave da TypeSafe é um segredo do advogado e gera cobrança na conta dele.

- Nunca peça a chave no chat. Se o advogado colar a chave na conversa, avise que ela ficou exposta, recomende gerar outra no painel da TypeSafe e apagar a antiga, e siga o fluxo do arquivo local com a chave nova.
- Nunca leia, exiba ou copie o conteúdo do arquivo da chave. Não use `cat`, `type`, `echo $TYPESAFE_API_KEY`, `env` ou equivalentes.
- Para saber se a chave está pronta, use só `cli.py diagnosticar`. Ele mostra no máximo os quatro últimos caracteres.
- Nunca grave a chave em pasta de projeto, repositório Git, `itens.json`, `correcoes.json` ou qualquer outro arquivo.

## 1. Primeiro contato

Use este fluxo quando o advogado chegar com um pedido vago, como "Ah, eu quero usar isso aqui. Como que eu faço?", ou quando for a primeira vez dele.

Antes de responder, rode:

```bash
python3 "SKILL_DIR/scripts/cli.py" diagnosticar
```

O comando devolve um JSON. Código de saída 1 só significa que algo ainda falta; não é erro do programa. Leia os campos:

| Campo | Significado |
|---|---|
| `extrator_pdf` | Programa que lê o texto do PDF (Poppler ou PyMuPDF) |
| `navegador_pdf` | Chrome, Edge, Chromium ou Brave, usado para gerar o PDF final |
| `chave_typesafe.configurada` | Se o arquivo da chave existe e está preenchido no formato esperado |
| `pronto` | `true` quando tudo está pronto |

`diagnosticar` não consulta a TypeSafe nem gasta créditos: confirma só que a chave foi salva no formato certo. A aceitação da chave pela TypeSafe é conferida automaticamente na primeira consulta da etapa `ler`. Se o advogado perguntar se a chave está certa, responda nesses termos: o formato está correto, e a TypeSafe a confirma no início da leitura; se ela recusar a chave, você avisa na hora.

Se faltar extrator ou navegador, resolva primeiro conforme a seção 4. Ofereça-se para instalar o que for preciso.

Depois responda de forma curta e calorosa, em no máximo três passos. Modelo:

> Vamos lá, são só três passos:
>
> 1. **Crie sua chave na TypeSafe.** Entre em https://typesafe.ai, crie uma conta, adicione créditos e gere uma chave de API (API key). A leitura de um processo costuma custar centavos de dólar.
> 2. **Guarde a chave no arquivo seguro que acabei de abrir no seu computador.** Cole a chave logo depois de `TYPESAFE_API_KEY=`, salve e me avise. Não cole a chave aqui no chat.
> 3. **Me mande o PDF do processo.** Pode arrastar o arquivo para cá ou me dizer onde ele está. Serve PDF do PJe, e-SAJ, eproc, Projudi ou autos compilados.
>
> Daí em diante eu cuido de tudo e te entrego o mapa em PDF.

Ajuste o modelo ao estado real:

- **Chave já configurada:** pule os passos 1 e 2 e peça só o PDF.
- **Chave ausente:** antes de responder, rode o comando abaixo. Ele cria o arquivo `~/.config/court-record-map/typesafe.env`, com acesso restrito ao usuário, e tenta abri-lo no editor de texto do computador:

  ```bash
  python3 "SKILL_DIR/scripts/cli.py" configurar-chave
  ```

  Se a resposta trouxer `"aberto_automaticamente": false`, o arquivo não foi aberto. Não diga "que acabei de abrir". Troque o passo 2 do modelo por esta versão, com o caminho completo do campo `arquivo`, já expandido (por exemplo, `/Users/ana/.config/court-record-map/typesafe.env` ou `C:\Users\Ana\.config\court-record-map\typesafe.env`, nunca `~/...`):

  > 2. **Guarde a chave no arquivo seguro que criei no seu computador:** `<caminho completo>`. Abra esse arquivo no editor de texto: no Windows, pelo Bloco de Notas (Arquivo › Abrir, cole o caminho); no Mac, pelo TextEdit (no Finder, Cmd+Shift+G, cole o caminho e abra o arquivo com o TextEdit). Cole a chave logo depois de `TYPESAFE_API_KEY=`, salve e me avise. Não cole a chave aqui no chat.

  Num computador sem tela, acessado só pelo terminal, indique `nano "<caminho completo>"`: cole a chave, salve com Ctrl+O e Enter e saia com Ctrl+X.
- **Advogado disse que salvou:** rode `diagnosticar` de novo. Se `configurada` continuar `false`, peça que confira se a chave ficou na mesma linha, logo depois do sinal de igual, sem espaços nem aspas, e se o arquivo foi salvo.

A ferramenta lê processos judiciais. Se o advogado mandar um contrato, parecer ou outro documento que não seja processo, explique isso com gentileza e peça os autos.

## 2. Gerar o mapa

Quando a chave estiver pronta e você tiver o PDF, avise que a análise leva alguns minutos e execute os passos abaixo sem pedir novas ações ao advogado.

### Passo 1. Ler os autos

A entrada é o processo inteiro num único arquivo. Se o advogado indicar uma pasta com o mesmo processo em vários formatos, índices ou peças repetidas, pergunte qual arquivo usar: tudo o que estiver na pasta seria lido como peças diferentes.

Grave o resultado numa pasta `court-record-map` ao lado do PDF:

```bash
python3 "SKILL_DIR/scripts/cli.py" ler "<PDF do processo>" --saida "<pasta do PDF>/court-record-map"
```

A leitura costuma ser rápida: autos de cerca de 200 páginas levam, em geral, de 5 a 30 segundos na API da TypeSafe, e quase sempre menos de 1 minuto. Para autos muito grandes, com milhares de páginas, use um tempo limite folgado, de pelo menos 30 minutos, porque eles fazem muito mais consultas à TypeSafe.

Ao terminar, o comando informa:

- `Pasta do caso:` a pasta `<pasta do PDF>/court-record-map/<número do processo>/`, chamada abaixo de `PASTA_DO_CASO`;
- `Dossiê para redação:` o arquivo `PASTA_DO_CASO/dossie.md`;
- o consumo da TypeSafe nesta etapa e o número de pedidos que exigem destino.

Se o comando imprimir um aviso de classe criminal, siga em frente e repita o aviso ao advogado na entrega: o modelo foi validado sobretudo em processos cíveis e administrativos.

Se terminar com erro, consulte a seção 4. Chave recusada pela TypeSafe aparece logo no início da leitura.

### Passo 2. Ler o dossiê

Leia `PASTA_DO_CASO/dossie.md` inteiro, em partes se for longo. Ele traz a capa, a tabela de peças e os trechos que o Jev selecionou: pedidos, comandos de decisão, enunciados da controvérsia, fundamentos, teses, fatos, palavras de valor e autoridades citadas. Cada trecho começa com um identificador de bloco, seguido de peça, página e probabilidade. O identificador pode ser curto, como `B00123`, ou longo, como `B_<hash>` (por exemplo, `B_3f9a1c07e2`). Copie-o como aparece no dossiê; o `cli.py` aceita o identificador completo, um prefixo que identifique um só bloco e os apelidos curtos registrados.

Se o dossiê listar "Páginas em imagem para ler", abra cada imagem indicada e use o que ela mostra. Para citá-la, use o identificador que aparece ao lado da imagem.

### Passo 3. Redigir `itens.json`

Escreva `PASTA_DO_CASO/itens.json` seguindo integralmente o esquema e as regras da seção "Tarefa do agente", no fim do dossiê. Essa seção é a especificação; o que segue reforça os pontos em que a redação mais erra.

- **Toda afirmação cita os blocos que a sustentam.** O dossiê é o ponto de partida. Quando ele não trouxer o trecho necessário, procure-o na lista `blocos` de `PASTA_DO_CASO/base.json` e cite o `id` do bloco cujo `texto` confirma a afirmação; o fechamento aceita qualquer bloco dessa lista. Não invente fato, data, nome, valor ou trecho. O que os autos não mostram não entra.
- **Cite o identificador, não copie o texto.** O mapa busca o trecho literal pelo identificador.
- **Todo trecho da seção "Pedidos" precisa de destino.** Ou entra em `blocos` de um item de `pedidos`, ou vai para `pedidos_descartados` com o motivo (`fecho`, `repetição`, `transcrição` ou `não é pedido`). O fechamento recusa o arquivo enquanto faltar destino. Pedido apenas operacional, como juntada de documento, intimação exclusiva em nome do advogado, intimação para contrarrazões ou remessa ao tribunal, vai para `pedidos_descartados` com o motivo `não é pedido`.
- **Pedido de andamento**, como citação, produção de provas, julgamento antecipado ou prosseguimento do feito, entra em `pedidos` só quando uma decisão ou despacho o aprecia expressamente, inclusive por ordem curta como "Cite-se." na seção "Comandos de decisão"; cite essa ordem em `blocos_decisao`. Sem apreciação expressa, ele vai para `pedidos_descartados` com o motivo `não é pedido`. O andamento posterior do processo e o ato ordinatório da secretaria não equivalem a decisão sobre o pedido.
- **Pedido subsidiário ou condicional cuja condição não ocorreu**, como reduzir uma indenização que não foi concedida, tem resultado "prejudicado".
- **Tutela ou pedido concedido com prazo, valor ou multa diferente do pedido** tem resultado "deferido em parte".
- **Pedido cujo fundamento a decisão afastou**, como "julgar aplicando o precedente X" quando a sentença julga o mérito e afasta X: o resultado segue o dispositivo. Se o resultado foi contrário a quem pediu, use "indeferido". Se lhe foi favorável por outro fundamento, use "deferido em parte". O debate sobre X fica na questão própria, com o `na_decisao` correspondente.
- **Trecho marcado "repetido em ..."** no dossiê: os identificadores listados depois dessa marca são cópias do trecho principal e não precisam de destino próprio em `pedidos` nem em `pedidos_descartados`.
- **Distinga o tratamento de cada ponto na decisão.** Use "a favor de quem pede" ou "a favor de quem responde" só quando a decisão resolve o ponto. Use "não decidida" quando a decisão menciona o ponto sem resolvê-lo. Use "não tratada" quando a decisão não examina o ponto. Não deduza o tratamento do resultado geral: um pedido julgado improcedente não significa que a decisão examinou cada argumento de quem perdeu. Ponto citado só no relatório da sentença, sem análise na fundamentação, fica "não tratada"; em `decisoes`, decisão intermediária sobre tutela ou liminar, mesmo que a adie ou indefira, usa `tipo: "liminar"`.
  - **Ponto que a decisão recusa examinar**, por exemplo com base no art. 488 do CPC ou por prejudicialidade sem exame de mérito: a questão fica "não decidida" e o pedido correspondente "não apreciado", com o trecho da recusa em `blocos_decisao`.
  - **Ponto que só a liminar examinou**, quando há sentença ou acórdão que não o examina: "não tratada", com `blocos_decisao: []`. O Jev confere `na_decisao` na peça do primeiro bloco de `blocos_decisao` e, sem ele, na sentença ou no acórdão final. O que a liminar decidiu aparece no pedido de tutela.
  - **Ponto ou pedido surgido depois da última decisão dos autos**, como embargos de declaração ou recurso ainda não julgados: a questão fica "não decidida" e o pedido "não apreciado", com `blocos_decisao: []`. Cite nele só blocos do recurso pendente e das peças posteriores: quando todos os blocos citados vêm depois da última decisão, o fechamento o marca como pendente e o PDF mostra "Pendente".
- **Quem pede é sempre a parte autora da ação**, mesmo quando recorre ou é recorrida. Quem responde é a parte ré.
- **`caso.pergunta` preserva o objeto e a finalidade do pedido**, o "como" ou o "para quê" que define o litígio. Exemplo: "O servidor tem direito à remoção para acompanhar o cônjuge?", e não só "O servidor tem direito à remoção?".
- **`caso.resposta` começa por "Até agora, sim.", "Até agora, não." ou "Ainda sem resposta."** e diz o que a última decisão fez. Se a resposta mencionar também recurso ou embargos pendentes, cite em `caso.blocos` os blocos dos dois: o comando da última decisão e o trecho do recurso pendente. Assim o Jev encontra apoio para cada parte da resposta. Na procedência parcial, a resposta diz o que foi concedido e o que foi negado.
- **Elenco: parte é só quem integra um polo do processo.** Nome que só aparece em página digitalizada não entra no elenco. Canal de atendimento, departamento ou área interna de uma parte, citado numa prova, não é parte autônoma; se entrar no elenco, o `papel` diz a que parte pertence, como "área técnica da ré". Em advogados e procuradores, `nome` traz só o nome da pessoa, sem cargo, e `papel` traz só a função e a parte representada, como "advogado da autora, Maria Souza", sem nomes de outras partes.
- **`nome_curto` serve só como referência.** É único, sem espaços, e vai apenas nos campos que apontam para o elenco, como `quem_pede` e `participante`. Nos textos que aparecem no PDF (`resumo.texto`, `caso.pergunta`, `caso.resposta`, o `texto` de questões, pedidos e fatos, `autor.texto`, `reu.texto` e `curto`), escreva o nome natural, como "Maria Souza" ou "a autarquia", nunca um identificador colado como "MariaSouza".
- **`rotulo` em todas as questões**, nas pretensões (primeiro nível, sem `pai`) e nos pontos a decidir: de 2 a 5 palavras, contando números, siglas e toda palavra separada por espaço, inclusive artigos e preposições como "e", "de" e "da".
- **Questões cobrem cada núcleo efetivamente debatido:** as normas centrais, os precedentes vinculantes invocados, os requisitos técnicos ou regulatórios, a alegação de tratamento desigual ou de contradição, o limite do controle judicial, a tutela de urgência, as preliminares e os embargos, quando cada um for de fato discutido nas peças.
- **Fatos anteriores à ação** são só os fatos probatórios que as partes efetivamente debatem.
- **Datas** só quando constarem de um bloco citado ou forem a data da peça de um bloco citado. Ao trocar os blocos de um fato, confira se a data continua em algum deles; se não continuar, o fechamento aponta "a data não consta dos trechos citados". Data que só aparece em página digitalizada exige citar também um bloco de texto com essa data.
- **Intimação, prazo em curso ou andamento recente** da seção de movimentações posteriores à última peça analisada entra em `fatos`, com a data do ato e os blocos que o mostram. Fato sem data não entra na cronologia.

Antes de seguir, confira se o arquivo é JSON válido:

```bash
python3 -m json.tool "PASTA_DO_CASO/itens.json" > /dev/null
```

No Windows, troque `> /dev/null` por `> NUL`.

### Passo 4. Fechar e conferir

```bash
python3 "SKILL_DIR/scripts/cli.py" fechar "PASTA_DO_CASO"
```

O fechamento valida `itens.json` e confere cada item contra os autos com o Jev. Se ele responder `itens.json precisa de correção`, corrija cada erro listado e rode de novo, até zerar. Erros comuns:

| Erro | Correção |
|---|---|
| `bloco inexistente B…` | Troque pelo identificador certo do dossiê ou da lista `blocos` de `base.json`, ou retire a citação |
| `falta \`blocos\`` | Cite os trechos que sustentam o item |
| Trecho de pedido sem destino | Inclua o bloco num pedido ou em `pedidos_descartados` |
| `falta ao menos uma pretensão` | Crie as questões de primeiro nível, sem `pai` |

Se o mesmo erro persistir depois de três tentativas, pare e explique ao advogado o que falta, em linguagem simples.

Ao terminar, o comando informa os totais do mapa, quantos itens ficaram para conferir e o consumo da TypeSafe acumulado desde a leitura, somadas todas as rodadas de fechamento.

### Passo 5. Gerar o PDF e o HTML

```bash
python3 "SKILL_DIR/scripts/cli.py" gerar "PASTA_DO_CASO"
```

O comando grava em `PASTA_DO_CASO`:

- o **PDF** em quatro partes: Cronologia e questões, A rede do caso, Quem é quem e o apêndice Fontes, com os trechos literais e links de ida e volta entre o mapa e cada fonte;
- o **HTML interativo**, em que cada item clicado mostra o trecho do processo;
- `pagina.json`, com a descrição da página, e `relatorio.json`, com o resumo da execução.

Os dois arquivos principais têm o mesmo nome, formado pelo número do processo e pelas partes, com extensões `.pdf` e `.html`. Sem navegador instalado, rode com `--sem-pdf` para gerar só o HTML e avise o advogado.

### Passo 6. Revisar a qualidade

Revise antes de entregar. Duas listas indicam o que olhar:

- **Avisos da página:** impressos ao fim de `gerar` e gravados em `avisos_pagina`, no `relatorio.json`.
- **Itens para conferir:** a lista `mapa.conferir`, em `PASTA_DO_CASO/base.json`. Cada entrada traz o `item`, o que conferir (`o_que`), a probabilidade dada pelo Jev (`prob`) e o motivo.

A lista `mapa.lacunas`, no mesmo `base.json`, aponta o que ficou sem ligação, como pedido sem decisão, ponto sem posição de uma parte ou fato sem ponto, e não aparece no PDF: quando a lacuna vier de omissão da redação, corrija `itens.json` e rode `fechar` e `gerar` de novo; quando ela refletir os autos, não há o que fazer.

Os avisos de `gerar` e as entradas de `mapa.conferir` identificam o item pelo apelido curto (`Q1a`, `PED2`, `F10`), junto do identificador completo e do rótulo ou resumo do item. Use o apelido para achar o item em `itens.json` e em `correcoes.json`, sem cruzar identificadores longos à mão.

Para cada aviso e para os principais itens da lista, leia o texto dos blocos citados em `base.json` (lista `blocos`, campo `texto`) e decida se o mapa está certo. O verificador às vezes deixa em `conferir` um item correto, como o pedido de uma ré para indeferir a tutela, transcrito literalmente. Se o trecho confirma o item, não há ação nem correção a registrar. O aviso "ato X: N questões; aparecem M" é só de exibição: o PDF mostra M questões no ato e indica as demais como "+… questões". Não pede ação.

Quando encontrar erro real, grave a correção em `PASTA_DO_CASO/correcoes.json`, uma lista de objetos, e rode `gerar` de novo. Os identificadores de atos (`A15`), questões (`Q1a`), pedidos (`PED2`) e marcos (`M25`) estão em `pagina.json`. Internamente, os itens podem ter identificadores longos, como `Q_<hash>`; o `cli.py` aceita em `correcoes.json` tanto o identificador completo quanto um prefixo único ou o apelido curto (`Q1a`, `PED2`, `A15`).

| Problema | Correção |
|---|---|
| Questão sem ato ou no ato errado | `{"questao": "Q1d", "ato": "A21"}` |
| Ato que não deveria aparecer | `{"ato": "A13", "ocultar": true}` |
| Texto de ato ruim | `{"ato": "A13", "texto": "…"}` |
| Ato na fase errada | `{"ato": "A5", "fase": "Antes da ação"}` |
| Decisão que não muda o rumo do processo | `{"marco": "M14", "ocultar": true}` |
| Texto de decisão longo | `{"marco": "M53", "texto": "até 12 palavras"}` |
| Pergunta, resposta ou título do caso | `{"campo": "resposta", "valor": "…"}` |
| Nome curto de parte ambíguo | `{"parte": "Fazenda", "curto": "Fazenda Nacional"}` |
| Posição na coluna do juízo | `{"id": "Q1a", "campo": "na_decisao", "valor": "não tratada"}` |
| Resultado de pedido | `{"id": "PED3", "campo": "resultado", "valor": "indeferido"}` |
| Pedido ligado à pretensão errada | `{"id": "PED2", "campo": "pretensao", "valor": "Q2"}` |
| Item que deve sair do mapa | `{"id": "F7", "excluir": true}` |

A pretensão de cada pedido fica em `pretensao`, em `mapa.pedidos` no `base.json`. Vale a que o pedido traz em `itens.json`: o `id` da questão principal (sem `pai`) ou `"andamento"`, para pedido de andamento ou acessório. Sem esse campo, o fechamento escolhe a pretensão; com um valor diferente desses, ele avisa e também escolhe. Para corrigir o vínculo depois do fechamento, use `correcoes.json`, com um desses valores em `valor`.

Se o verificador divergir em `na_decisao` por inferir do resultado geral e os autos confirmarem a sua leitura, grave a mesma posição em `correcoes.json`, como `{"id": "Q1a", "campo": "na_decisao", "valor": "não tratada"}`, e rode `gerar` de novo. Isso registra a revisão e retira o sinal `?` do PDF.

Se o erro for de redação e atingir vários itens, corrija `itens.json` e rode `fechar` e `gerar` de novo.

Se o dossiê trouxer a seção de movimentações posteriores à última peça analisada, confira-a. Intimação, prazo em curso ou andamento recente relevante entra na entrega como ponto de atenção imediato. Se a intimação não trouxer a data de ciência ou de publicação, não deduza se o prazo venceu: peça ao advogado que o confira no sistema do tribunal.

### Passo 7. Entregar ao advogado

Responda em linguagem de advogado, sem jargão técnico:

1. **Onde estão os arquivos:** o caminho do PDF e o do HTML. Com interface gráfica, abra o PDF para ele. Sem tela, como num servidor acessado pelo terminal, informe só os caminhos e não tente abrir.
2. **O caso em 3 a 5 linhas:** a pergunta central, a resposta até agora e as principais decisões.
3. **Atenção imediata:** intimação, prazo ou andamento recente encontrado nas movimentações posteriores à última peça analisada, quando houver.
4. **O que merece revisão humana:** só os itens que continuaram duvidosos depois da sua conferência, com o motivo de cada um, e as correções que você fez. Não liste o que foi conferido e está certo.
5. **Quanto custou:** o consumo real da TypeSafe, em `uso_jev` no `relatorio.json`. Esse valor já acumula a leitura e todas as rodadas de fechamento; informe-o como o total da execução, sem somar os valores impressos em cada rodada: tokens de entrada (`input_tokens`), custo em dólares (`custo_usd`) e chamadas feitas (`chamadas_api`), além das respondidas pelo cache (`chamadas_cache`).

Lembre que o mapa é um ponto de partida verificável: cada item do PDF leva ao trecho do processo que o sustenta, para conferência.

## 3. Rodar de novo

- Repetir `ler` no mesmo processo reaproveita as respostas já obtidas da TypeSafe, guardadas no cache da pasta do caso, e não paga de novo por elas.
- Se a execução parar por falta de saldo, depois da recarga repita o mesmo comando: ele retoma do ponto em que parou.
- Para outro processo, comece pelo passo 1 da seção 2. A chave já está configurada.

## 4. Solução de problemas

| Mensagem ou situação | O que fazer |
|---|---|
| `Chave da API da TypeSafe não encontrada` | Rode `configurar-chave` e siga a seção 1 |
| `Chave da API da TypeSafe recusada (HTTP 401/403)` | A chave está errada ou foi revogada. Peça ao advogado que gere outra no painel da TypeSafe. Abra para ele, no editor de texto, o arquivo informado por `diagnosticar` (macOS: `open -t "<arquivo>"`; Windows: `notepad "<arquivo>"`; Linux: `xdg-open "<arquivo>"`), sem ler o conteúdo. Ele substitui a chave, salva e avisa |
| `Saldo insuficiente na conta TypeSafe (HTTP 402)` | Peça que recarregue os créditos em https://typesafe.ai. Depois, repita o mesmo comando |
| `API da TypeSafe indisponível` ou erro HTTP 5xx | Aguarde alguns minutos e repita o comando. O que já foi lido fica no cache |
| `Nenhum extrator de PDF encontrado` | Instale o Poppler (macOS: `brew install poppler`; Linux: `sudo apt install poppler-utils`) ou rode `python3 -m pip install pymupdf`, que funciona também no Windows |
| `Nenhum navegador Chromium encontrado` | Peça que instale o Google Chrome ou o Microsoft Edge. Se ele estiver num local incomum, informe o caminho na variável `MAPA_CHROME`. Enquanto isso, rode `gerar` com `--sem-pdf` |
| PDF digitalizado, sem texto selecionável | O programa lê só algumas páginas em imagem por peça e o mapa fica incompleto. Recomende passar o PDF por reconhecimento de texto (OCR), por exemplo no Adobe Acrobat, em "Digitalizar e OCR", e rodar de novo |
| `Nenhum arquivo legível na entrada` | Confira o caminho. A entrada aceita PDF, Markdown, texto ou imagens PNG e JPG |
| `Python` ausente ou anterior à versão 3.10 | Peça que instale o Python 3.10 ou mais recente em https://www.python.org/downloads/ |
