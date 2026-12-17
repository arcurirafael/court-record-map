# Guia para advogados

Este guia leva você do zero ao primeiro mapa de um processo. Não é preciso saber programar nem usar o terminal: o assistente de IA faz a parte técnica.

Reserve cerca de 20 minutos na primeira vez. Depois, cada novo processo exige só o passo 5.

## Passo 1. Escolha o assistente de IA

O Court Record Map funciona dentro de um assistente de IA que consegue executar programas no seu computador. Se você já usa um destes, fique com ele:

| Assistente | Para quem |
|---|---|
| **Claude Code**, no aplicativo Claude para computador | Quem assina o Claude Pro ou Max |
| **Codex**, no aplicativo para computador | Quem assina o ChatGPT Plus, Pro, Business ou Enterprise |
| **Cursor** | Quem já usa esse editor |

O ChatGPT comum, na web ou no aplicativo, e o chat do Claude não servem: eles não rodam programas no seu computador. A [tabela de compatibilidade](COMPATIBILIDADE_E_CUSTOS.md) mostra todas as opções.

Instale o assistente escolhido pelo site oficial dele e entre com a sua conta.

## Passo 2. Crie sua chave na TypeSafe

A TypeSafe fornece o Jev, o modelo que lê e confere os autos. Cada usuário tem a própria conta e paga o próprio consumo, em geral centavos de dólar por processo.

1. Acesse [typesafe.ai](https://typesafe.ai) e crie uma conta.
2. No painel, adicione créditos. Alguns dólares bastam para muitos processos.
3. Na área de chaves de API (*API keys*), gere uma chave nova.
4. Copie a chave e deixe a janela aberta. Você vai colá-la no passo 4.

> **Atenção:** a chave funciona como uma senha que gera cobrança na sua conta. Não a envie por e-mail, mensagem ou chat, nem mesmo para o assistente de IA.

## Passo 3. Instale o Court Record Map

Abra o assistente e escreva:

> Instale a skill Court Record Map a partir de https://github.com/arcurirafael/court-record-map e confira se ficou tudo pronto.

O assistente baixa e instala a skill. Ele pode pedir sua permissão para executar comandos: autorize.

Se faltar algum programa, como o Python ou o leitor de PDF, o assistente avisa e se oferece para instalar. Se faltar o navegador, instale o Google Chrome pelo site oficial.

Ao final, feche e abra de novo o assistente para que ele reconheça a skill.

## Passo 4. Guarde a chave no arquivo seguro

A chave fica num arquivo protegido, só no seu computador. Ela nunca passa pelo chat.

1. Escreva ao assistente: **"Quero configurar minha chave da TypeSafe."**
2. O assistente abre um arquivo no seu editor de texto (TextEdit no Mac, Bloco de Notas no Windows). Se o arquivo já tiver sido aberto durante a instalação, use essa mesma janela.
3. Encontre a última linha, `TYPESAFE_API_KEY=`.
4. Cole a chave logo depois do sinal de igual, na mesma linha, sem espaços nem aspas. Fica assim, com a sua chave no lugar do marcador:

   ```
   TYPESAFE_API_KEY=cole-aqui-a-sua-chave
   ```

5. Salve (Cmd+S no Mac, Ctrl+S no Windows) e feche o arquivo.
6. Escreva ao assistente: **"Salvei."** O diagnóstico confirma que o arquivo da chave está pronto e legível no computador e mostra só os quatro últimos caracteres da chave. A primeira análise confirma se a TypeSafe aceita a chave.

Se o editor não abrir sozinho, o assistente informa onde está o arquivo. Ele fica em `.config/court-record-map/typesafe.env`, dentro da sua pasta de usuário.

## Passo 5. Peça o mapa do processo

1. Baixe o processo inteiro num único PDF, do sistema do tribunal: PJe, e-SAJ, eproc, Projudi ou outro.
2. Escreva ao assistente: **"Faça o mapa deste processo"** e arraste o PDF para a conversa.

   Se não for possível arrastar, informe o caminho do arquivo. Para copiá-lo:
   - **no Mac:** clique no arquivo com o botão direito, segure a tecla Option e escolha "Copiar … como Nome de Caminho";
   - **no Windows:** clique no arquivo com o botão direito e escolha "Copiar como caminho".

3. Aguarde. Num processo de cerca de 200 páginas, o trabalho todo leva de 3 a 8 minutos; processos muito grandes demoram mais. O assistente lê os autos, redige o mapa, confere cada item contra o processo e revisa o resultado.

## Passo 6. Receba e confira o mapa

O assistente informa:

- onde estão o PDF e o HTML: numa pasta `court-record-map`, ao lado do PDF do processo, dentro de uma subpasta com o número do processo;
- a pergunta central do caso e a resposta até agora;
- as principais decisões;
- os pontos que merecem sua revisão;
- quanto a análise consumiu na TypeSafe.

**Para conferir um item no PDF,** clique nele. O PDF leva ao trecho literal do processo, no apêndice Fontes, com o número da peça e da página. Clique em "Voltar ao mapa" para retornar.

**No HTML,** que abre no navegador, um clique em qualquer item mostra o trecho na própria tela.

Encontrou algo errado? Diga ao assistente o que corrigir, por exemplo: "A questão sobre prescrição não foi decidida na sentença". Ele confere nos autos, corrige e gera o mapa de novo.

## Dúvidas comuns

**Quanto custa?** A TypeSafe cobra pelo volume lido: de 3 a 4 centavos de dólar num processo de 36 páginas, de 8 a 10 centavos num processo de 222 páginas e mais de 10 centavos num processo de 500 páginas ou mais. O valor de cada execução varia com o número de rodadas de fechamento. O uso do assistente de IA costuma caber no seu plano dele; quem usa uma API própria de modelo de linguagem gasta cerca de US$ 0,20 a 0,80 por processo. Detalhes em [Compatibilidade e custos](COMPATIBILIDADE_E_CUSTOS.md).

**Os autos ficam sigilosos?** Os arquivos gerados ficam no seu computador. Para a análise, trechos dos autos são enviados à TypeSafe e lidos pelo modelo do seu assistente. Em processos sob segredo de justiça ou com dados sensíveis, confira antes as políticas de dados desses serviços e seus deveres de sigilo.

**O processo é digitalizado, sem texto selecionável.** O mapa fica incompleto. Passe o PDF por reconhecimento de texto (OCR), por exemplo no Adobe Acrobat, e peça o mapa de novo.

**A chave foi recusada.** Gere outra chave no painel da TypeSafe e peça ao assistente: "Minha chave foi recusada, quero trocar." Ele abre o arquivo para você substituir.

**Acabou o saldo no meio da análise.** Recarregue os créditos na TypeSafe e peça ao assistente para continuar. O que já foi lido não é cobrado de novo.

**Colei a chave no chat sem querer.** Gere uma chave nova no painel da TypeSafe, apague a antiga e guarde a nova no arquivo seguro, conforme o passo 4.
