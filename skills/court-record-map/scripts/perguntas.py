"""Todas as perguntas feitas ao Jev, os limiares e as tabelas de decisão do código.

O Jev dá os juízos; o código decide o que fazer com eles.
"""
from __future__ import annotations

import re

SIM, NAO = 0.7, 0.3          # acima de SIM vale sim; abaixo de NAO, não; no meio, conferir

# ---------------------------------------------------------------- tipo de peça

TIPOS = {
    "peticao_inicial": "Petição que abre o processo e formula os pedidos do autor.",
    "contestacao": "Resposta do réu aos pedidos do autor.",
    "replica": "Manifestação do autor sobre a contestação.",
    "recurso": "Apelação, agravo ou outro recurso contra uma decisão, ou as contrarrazões a ele.",
    "embargos_de_declaracao": "Embargos de declaração opostos contra uma decisão.",
    "manifestacao_de_parte": "Outra petição de uma das partes, como pedido de juntada ou manifestação sobre documento.",
    "parecer_ou_nota_tecnica": "Parecer, nota técnica, informação ou laudo em que um órgão ou especialista analisa o caso.",
    "sentenca": "Decisão do juiz que julga os pedidos do processo.",
    "acordao_deste_processo": "Julgamento colegiado de tribunal proferido neste mesmo processo.",
    "decisao_ou_despacho": "Decisão interlocutória ou despacho do juiz deste processo, como a que aprecia a tutela de urgência.",
    "documento_de_prova": "Documento juntado para provar fatos: ofício, consulta, resposta de órgão, licença, autorização, contrato ou e-mail.",
    "procuracao_ou_atos_constitutivos": "Procuração, substabelecimento, contrato social ou ata da empresa.",
    "comprovante_de_custas": "Guia ou comprovante de pagamento de custas.",
    "certidao_ou_ato_de_secretaria": "Certidão, intimação, ato ordinatório ou informação de prevenção expedidos pela secretaria.",
    "julgado_ou_norma_anexado": "Cópia de peça, decisão, acórdão ou norma de outro processo ou órgão, juntada como precedente ou referência.",
}
ROTULO_TIPO = {
    "peticao_inicial": "Petição inicial", "contestacao": "Contestação", "replica": "Réplica", "recurso": "Recurso",
    "embargos_de_declaracao": "Embargos de declaração", "manifestacao_de_parte": "Manifestação de parte",
    "parecer_ou_nota_tecnica": "Parecer ou nota técnica", "sentenca": "Sentença",
    "acordao_deste_processo": "Acórdão", "decisao_ou_despacho": "Decisão ou despacho",
    "documento_de_prova": "Documento de prova", "procuracao_ou_atos_constitutivos": "Procuração e atos constitutivos",
    "comprovante_de_custas": "Comprovante de custas", "certidao_ou_ato_de_secretaria": "Certidão ou ato de secretaria",
    "julgado_ou_norma_anexado": "Peça de outro processo, julgado ou norma",
}
# O que o código lê em cada tipo de peça.
ARGUMENTO = {"peticao_inicial", "contestacao", "replica", "recurso", "embargos_de_declaracao",
             "manifestacao_de_parte", "parecer_ou_nota_tecnica"}
DECISAO = {"sentenca", "acordao_deste_processo", "decisao_ou_despacho"}
PROVA = {"documento_de_prova"}
# Sem a capa do PJe, o polo vem do tipo da peça.
POLO_DO_TIPO = {"peticao_inicial": "Polo ativo", "replica": "Polo ativo", "contestacao": "Polo passivo",
                "sentenca": "Interno", "acordao_deste_processo": "Interno", "decisao_ou_despacho": "Interno",
                "certidao_ou_ato_de_secretaria": "Interno"}


def tratamento(tipo: str) -> str:
    return ("argumento" if tipo in ARGUMENTO else "decisão" if tipo in DECISAO
            else "prova" if tipo in PROVA else "fora")


POLOS = {
    "Polo ativo": "Quem propôs a ação na `inicio_da_peticao_inicial`, ou seu advogado, mesmo quando recorre ou responde a recurso.",
    "Polo passivo": "Quem foi demandado na `inicio_da_peticao_inicial`, como réu, seu advogado, procurador ou órgão técnico, mesmo quando recorre.",
    "Interno": "O juiz, o tribunal ou a secretaria deste processo.",
    "Outro": "Ministério Público, perito, terceiro ou autor de documento sem ligação com as partes.",
}


def polo(inicial: str, inicio: str) -> dict:
    return {
        "type": "choice",
        "instructions": {"pergunta": "Quem apresenta o `documento` neste processo?",
                         "inicio_da_peticao_inicial": inicial, "documento": inicio},
        "criteria": POLOS,
    }


def tipo_da_peca(peca: dict, inicio: str) -> dict:
    return {
        "type": "choice",
        "instructions": {
            "pergunta": "Que tipo de documento de processo judicial é o `documento`?",
            "documento": {"nome": peca["nome"], "tipo_informado_na_capa": peca["tipo_na_capa"], "inicio_do_texto": inicio},
        },
        "criteria": TIPOS,
    }


# ---------------------------------------------------------------- parágrafos

def _sobre(pergunta: str, bloco: dict, tipo: str, sim: str, nao: str, **extra) -> dict:
    dados = {"pergunta": pergunta, "tipo_da_peca": ROTULO_TIPO.get(tipo, tipo)}
    if bloco.get("secao"):
        dados["secao_da_peca"] = bloco["secao"]
    dados.update(extra)
    dados["paragrafo"] = bloco["texto"]
    return {"type": "noul", "instructions": dados, "criteria": {"true": sim, "false": nao}}


def pedido(bloco: dict, tipo: str) -> dict:
    return _sobre(
        "No `paragrafo`, quem escreve a peça pede ao juiz ou tribunal que conceda, determine ou declare algo?",
        bloco, tipo,
        "O parágrafo formula um pedido ou requerimento dirigido ao juiz, como 'requer a concessão da tutela' ou 'seja julgado procedente o pedido'.",
        "O parágrafo narra fatos, argumenta, cita norma ou julgado, ou apenas relata um pedido feito em outro momento.",
    )


def decisao(bloco: dict, tipo: str) -> dict:
    return _sobre(
        "No `paragrafo`, o juiz ou tribunal deste processo decide algo: defere, indefere, julga procedente ou improcedente, condena, determina ou extingue?",
        bloco, tipo,
        "O parágrafo contém o comando da decisão, como 'julgo improcedentes os pedidos' ou 'defiro a tutela'.",
        "O parágrafo relata o caso, expõe fundamentos, transcreve norma ou cita decisão de outro processo, sem decidir.",
    )


def fato(bloco: dict, tipo: str) -> dict:
    return _sobre(
        "O `paragrafo` relata um acontecimento concreto deste caso: algo que uma pessoa, empresa ou órgão fez, pediu, respondeu ou decidiu?",
        bloco, tipo,
        "O parágrafo conta o que aconteceu no caso, como uma consulta feita, uma resposta recebida, uma autorização negada ou um ato praticado.",
        "O parágrafo discute normas, teses ou conceitos em abstrato, transcreve lei, doutrina ou julgado de outro caso, ou só formula pedido.",
    )


def controversia(bloco: dict, tipo: str) -> dict:
    return _sobre(
        "O `paragrafo` enuncia a questão que o juiz precisa resolver neste processo, o ponto em que as partes divergem?",
        bloco, tipo,
        "O parágrafo diz qual é a controvérsia ou o objeto da ação, como 'a controvérsia consiste em saber se' ou 'a presente demanda tem como objetivo'.",
        "O parágrafo desenvolve um argumento, narra um fato ou cita norma, sem dizer qual é a questão a decidir.",
    )


def tese(bloco: dict, tipo: str) -> dict:
    return _sobre(
        "No `paragrafo`, quem escreve a peça enuncia a conclusão de um argumento jurídico seu, a tese que defende?",
        bloco, tipo,
        "O parágrafo afirma uma conclusão jurídica própria, como 'a proibição é ilegal' ou 'a norma não se aplica ao produto'.",
        "O parágrafo narra fatos, transcreve norma ou julgado, relata a posição de outra parte ou formula pedido.",
    )


def fundamento(bloco: dict, tipo: str) -> dict:
    return _sobre(
        "O `paragrafo` apresenta uma razão pela qual o juiz decide como decide?",
        bloco, tipo,
        "O parágrafo expõe um fundamento próprio do julgador para a conclusão a que chega.",
        "O parágrafo relata o que as partes alegaram, descreve o andamento do processo ou só enuncia o resultado.",
    )


MODOS = {
    "dogmatico": "A razão se apoia em norma, conceito jurídico, doutrina ou precedente.",
    "axiologico": "A razão se apoia em um valor ou princípio, como justiça, dignidade, saúde ou segurança.",
    "consequencialista": "A razão se apoia nos efeitos práticos que a decisão produziria.",
}
ROTULO_MODO = {"dogmatico": "dogmático", "axiologico": "axiológico", "consequencialista": "consequencialista"}


def modo(bloco: dict, tipo: str) -> dict:
    return {
        "type": "choice",
        "instructions": {"pergunta": "Em que se apoia a razão de decidir exposta no `paragrafo`?",
                         "tipo_da_peca": ROTULO_TIPO.get(tipo, tipo), "paragrafo": bloco["texto"]},
        "criteria": MODOS,
    }


# ---------------------------------------------------------------- palavras de valor (MAD)

_VALOR = (
    r"irrazo[áa]ve(?:l|is)|razo[áa]ve(?:l|is)|razoabilidade|desproporciona(?:l|is)|proporciona(?:l|is)|proporcionalidade|"
    r"abusiv[oa]s?|abuso|ilega(?:l|is)|ilegalidade|ileg[íi]tim[oa]s?|leg[íi]tim[oa]s?|arbitr[áa]ri[oa]s?|arbitrariedade|"
    r"excessiv[oa]s?|indevid[oa]s?|injust[oa]s?|inadequad[oa]s?|adequad[oa]s?|grav[íi]ssim[oa]s?|graves?|"
    r"relevantes?|relev[âa]ncia|evidentes?|manifest[oa]s?|irregular(?:es)?|il[íi]cit[oa]s?|l[íi]cit[oa]s?|"
    r"inv[áa]lid[oa]s?|v[áa]lid[oa]s?|indign[oa]s?|dign[oa]s?|dignidade|boa-f[ée]|m[áa]-f[ée]|desnecess[áa]ri[oa]s?|"
    r"necess[áa]ri[oa]s?|insuficientes?|suficientes?|equivocad[oa]s?|absurd[oa]s?|temer[áa]ri[oa]s?|plaus[íi]ve(?:l|is)|"
    r"urgentes?|perigos[oa]s?|nociv[oa]s?|prejudicia(?:l|is)|imprescind[íi]ve(?:l|is)|essencia(?:l|is)|incompat[íi]ve(?:l|is)"
)
PALAVRA_DE_VALOR = re.compile(rf"(?<!\w)({_VALOR})(?!\w)", re.I)


def valor(bloco: dict, tipo: str, palavra: str) -> dict:
    return _sobre(
        f"No `paragrafo`, quem escreve usa a palavra \"{palavra}\" para qualificar ou avaliar algo deste caso?",
        bloco, tipo,
        f"Quem escreve afirma, por conta própria, que algo do caso é ou não é \"{palavra}\".",
        f"A palavra \"{palavra}\" aparece em transcrição de norma ou de outro texto, no relato do que uma parte alegou, ou sem avaliar nada do caso.",
    )


def apoio(vizinho: dict, tipo: str, palavra: str, afirmacao: str) -> dict:
    return _sobre(
        f"O `paragrafo` aponta um fato deste caso como razão para a qualificação \"{palavra}\" feita na `afirmacao`?",
        vizinho, tipo,
        "O parágrafo indica um fato, uma prova ou uma condição concreta do caso que explica a qualificação.",
        "O parágrafo repete a norma, cita doutrina ou precedente em abstrato, ou só afirma a conclusão.",
        afirmacao=afirmacao,
    )


# ---------------------------------------------------------------- imagem

def imagem_tipo() -> dict:
    return {"type": "choice", "instructions": "Que tipo de documento de processo judicial aparece na imagem `pagina`?",
            "criteria": TIPOS}


def imagem_util() -> dict:
    return {"type": "noul",
            "instructions": "A imagem `pagina` traz texto legível com conteúdo do caso?",
            "criteria": {"true": "A página tem texto corrido legível que expõe argumento, análise, conclusão, decisão, tabela ou dados.",
                         "false": "A página é capa ou folha de rosto, só tem assinatura, carimbo ou logotipo, é um encaminhamento de uma linha, como 'petição anexa', está em branco ou é ilegível."}}


# ---------------------------------------------------------------- conferência do que o agente redigiu
# Cada trecho vai com a identificação da peça (tipo, quem apresenta, data), e o `state` diz quem é quem.

def sustenta(frase: str, trechos: list[dict]) -> dict:
    return {
        "type": "noul",
        "instructions": {"pergunta": "Os `trechos` das peças confirmam o que a `frase` afirma?", "frase": frase, "trechos": trechos},
        "criteria": {"true": "Os trechos, lidos com a identificação de cada peça, dizem o que a frase afirma, ainda que com outras palavras.",
                     "false": "A frase afirma algo que os trechos não dizem, ou contradiz os trechos."},
    }


def trata(questao: str, trechos: list[dict]) -> dict:
    return {
        "type": "noul",
        "instructions": {"pergunta": "Os `trechos` das peças discutem a `questao`?", "questao": questao, "trechos": trechos},
        "criteria": {"true": "Os trechos enunciam a questão ou tomam posição sobre ela.",
                     "false": "Os trechos tratam de outro assunto."},
    }


def elemento(nome: str, trechos: list[dict]) -> dict:
    return {
        "type": "noul",
        "instructions": {"pergunta": f"Nos `trechos`, quem escreve usa \"{nome}\" para construir seu argumento?", "trechos": trechos},
        "criteria": {"true": f"O argumento exposto nos trechos se apoia em \"{nome}\", com essas palavras ou equivalentes.",
                     "false": f"Os trechos não tratam de \"{nome}\"."},
    }


# O Jev escolhe o desfecho por conta própria; o código compara com o resultado indicado pelo agente.
DESFECHOS = {
    "concedeu": "A decisão dá a quem pediu exatamente o que foi pedido.",
    "concedeu_em_parte": "A decisão dá a quem pediu só uma parte do que foi pedido.",
    "negou": "A decisão examina e rejeita o pedido. A recusa de examinar o pedido pertence a nao_decidiu.",
    "declarou_prejudicado": "A decisão diz que o pedido ficou prejudicado ou perdeu o objeto.",
    "nao_decidiu": "A decisão deixa de apreciar o pedido, inclusive por recusa expressa de exame, ou não trata dele.",
}
RESULTADO_DO_DESFECHO = {"concedeu": "deferido", "concedeu_em_parte": "deferido em parte", "negou": "indeferido",
                         "declarou_prejudicado": "prejudicado", "nao_decidiu": "não apreciado"}


def desfecho(quem_pede: str, pedido_texto: str, trechos: list[dict]) -> dict:
    return {
        "type": "choice",
        "instructions": {"pergunta": "O que a decisão transcrita em `trechos_da_decisao` faz com aquilo que `pedido.quem_pede` pediu?",
                         "pedido": {"quem_pede": quem_pede, "o_que_pede": pedido_texto}, "trechos_da_decisao": trechos},
        "criteria": DESFECHOS,
    }


# Pedido que existe para que outro seja negado: o resultado esperado é o inverso do resultado do outro.
CONTRARIO = 0.9
RESULTADO_CONTRARIO = {"deferido": "indeferido", "indeferido": "deferido", "deferido em parte": "deferido em parte",
                       "prejudicado": "prejudicado", "não apreciado": "não apreciado"}


def pedido_contrario(a: dict, b: dict) -> dict:
    return {
        "type": "noul",
        "instructions": {"pergunta": "O pedido `a` pede ao juízo que negue, rejeite ou não conheça aquilo que o pedido `b` requer?",
                         "a": {"quem_pede": a.get("quem_pede") or "A parte", "o_que_pede": a["texto"]},
                         "b": {"quem_pede": b.get("quem_pede") or "A parte", "o_que_pede": b["texto"]}},
        "criteria": {"true": "`a` existe para que `b` seja negado: improcedência do que `b` pede, indeferimento da tutela que `b` pede, "
                             "desprovimento, rejeição ou não conhecimento do recurso ou dos embargos que `b` apresenta.",
                     "false": "`a` pede outra coisa, pede o mesmo que `b`, ou trata só do andamento do processo."},
    }


# Tela inicial: em que peça cada questão é discutida e como a decisão a tratou.
PARAGRAFO_DE_QUESTAO = ("tese", "fundamento", "controversia")   # campos do Jev que fazem o parágrafo ser examinado
QUESTAO_TRATA, QUESTAO_ESCOLHA = 0.7, 0.6                        # vale quando as duas probabilidades passam


def questao_do_paragrafo(bloco: dict, tipo: str, questoes: dict[str, str]) -> dict:
    return {
        "type": "choice",
        "instructions": {"pergunta": "De qual destas questões jurídicas o `paragrafo` trata?",
                         "tipo_da_peca": ROTULO_TIPO.get(tipo, tipo), "paragrafo": bloco["texto"]},
        "criteria": questoes,
    }


def trata_alguma(bloco: dict, tipo: str, questoes: dict[str, str]) -> dict:
    return _sobre(
        "O `paragrafo` discute alguma das `questoes`, tomando posição ou dando razões sobre ela?",
        bloco, tipo,
        "O parágrafo argumenta, fundamenta ou decide sobre ao menos uma das questões.",
        "O parágrafo trata de outro assunto, só narra fatos ou só menciona a questão de passagem.",
        questoes=list(questoes.values()),
    )


NA_DECISAO = {
    "a_favor_de_quem_pede": "Somente se a decisão analisa e resolve este ponto específico no sentido sustentado pela parte autora da ação.",
    "a_favor_de_quem_responde": "Somente se a decisão analisa e resolve este ponto específico no sentido sustentado pela parte ré.",
    "nao_tratada": "A decisão não examina este argumento ou questão específica. Inclui a mera menção no relatório sem análise na fundamentação, mesmo que o pedido seja julgado procedente ou improcedente.",
    "nao_decidida": "Na fundamentação ou no dispositivo, a decisão deixa expressamente de resolver o ponto. Inclui a recusa expressa de exame (art. 488 do CPC), o adiamento e a tutela declarada prejudicada sem examinar seus requisitos.",
}
ROTULO_NA_DECISAO = {"a_favor_de_quem_pede": "a favor de quem pede", "a_favor_de_quem_responde": "a favor de quem responde",
                     "nao_tratada": "não tratada", "nao_decidida": "não decidida"}


def na_decisao(questao: str, autores: list[str], reus: list[str], trechos: list[dict]) -> dict:
    return {
        "type": "choice",
        "instructions": {"pergunta": "Como a decisão em `trechos_da_decisao` trata a `questao` específica? "
                                     "Não deduza a resposta do resultado geral de procedência ou improcedência.",
                         "questao": questao,
                         "parte_autora": autores, "parte_re": reus, "trechos_da_decisao": trechos},
        "criteria": NA_DECISAO,
    }


POSICOES = {
    "nega": "O trecho afirma que o fato não ocorreu ou ocorreu de outro modo.",
    "admite": "O trecho confirma o fato ou parte dele como verdadeiro.",
    "nao_trata": "O trecho fala de outro assunto ou discute só o direito, sem dizer se o fato ocorreu.",
}


def posicao(fato_texto: str, trecho: dict) -> dict:
    return {
        "type": "choice",
        "instructions": {"pergunta": "Que posição o `trecho_da_outra_parte` toma sobre o `fato`?", "fato": fato_texto,
                         "trecho_da_outra_parte": trecho},
        "criteria": POSICOES,
    }


CATEGORIAS = {
    "principio": "Norma geral que orienta a interpretação, como legalidade, livre iniciativa ou proporcionalidade.",
    "valor": "Bem ou fim que se quer proteger, como saúde pública, segurança ou dignidade.",
    "conceito_juridico": "Noção com definição técnica usada para enquadrar fatos, como droga, consumidor ou ato administrativo.",
    "instituto": "Conjunto de regras sobre uma figura do direito, como poder de polícia, registro sanitário ou tutela de urgência.",
}
ROTULO_CATEGORIA = {"principio": "princípio", "valor": "valor", "conceito_juridico": "conceito jurídico", "instituto": "instituto"}


def categoria(nome: str, trechos: list[dict]) -> dict:
    return {
        "type": "choice",
        "instructions": {"pergunta": f"Nos `trechos`, \"{nome}\" funciona como que tipo de elemento do argumento jurídico?",
                         "trechos": trechos},
        "criteria": CATEGORIAS,
    }


# ---------------------------------------------------------------- pedido próprio, autoridades e trechos de norma

def pedido_proprio(bloco: dict, tipo: str) -> dict:
    return _sobre(
        "O pedido que aparece no `paragrafo` é feito agora, nesta peça, por quem a escreve?",
        bloco, tipo,
        "Quem escreve a peça pede por conta própria, neste momento do processo.",
        "O parágrafo transcreve ou relata pedido feito em outra peça, por outra parte ou em outro processo, ou não traz pedido.",
    )


def cita(bloco: dict, tipo: str, autoridade: str) -> dict:
    return _sobre(
        "O `paragrafo` cita a norma ou o julgado indicado em `autoridade`?",
        bloco, tipo,
        "O parágrafo se refere a essa norma ou a esse julgado, pelo nome, pelo número ou por sigla.",
        "O número ou a sigla aparece com outro sentido, como código de produto, número de documento, certificado ou carimbo de assinatura.",
        autoridade=autoridade,
    )


def transcreve(bloco: dict, tipo: str, autoridade: str) -> dict:
    return _sobre(
        "O `paragrafo` copia um dispositivo ou uma passagem que faz parte do texto da própria `autoridade`?",
        bloco, tipo,
        "O texto copiado no parágrafo é um artigo, inciso, item, ementa ou passagem que pertence à norma ou ao julgado indicado.",
        "O parágrafo só menciona a norma ou o julgado, resume ou comenta o que ele diz, traz referência bibliográfica ou nota de rodapé, "
        "ou copia o texto de outra norma que apenas cita a indicada.",
        autoridade=autoridade,
    )


TRATAMENTO_DA_AUTORIDADE = {
    "aplica": "A decisão usa a norma ou o julgado como razão para decidir.",
    "afasta": "A decisão examina a norma ou o julgado e diz que não se aplica ao caso ou que não leva ao resultado pedido.",
    "menciona": "A decisão só cita a norma ou o julgado ao relatar o caso ou o que as partes alegaram.",
}
ROTULO_TRATAMENTO = {"aplica": "aplicada", "afasta": "afastada", "menciona": "só mencionada"}


def tratamento_da_autoridade(autoridade: str, trechos: list[dict]) -> dict:
    return {
        "type": "choice",
        "instructions": {"pergunta": "O que a decisão transcrita em `trechos_da_decisao` faz com a `autoridade`?",
                         "autoridade": autoridade, "trechos_da_decisao": trechos},
        "criteria": TRATAMENTO_DA_AUTORIDADE,
    }


# ---------------------------------------------------------------- esboço de questões e ligações

def ponto_da_pretensao(pretensao: str, ponto: str) -> dict:
    return {
        "type": "noul",
        "instructions": {"pergunta": "Para decidir a `pretensao`, o juiz precisa responder ao `ponto`?",
                         "pretensao": pretensao, "ponto": ponto},
        "criteria": {"true": "A resposta ao ponto é um passo para acolher ou rejeitar a pretensão.",
                     "false": "O ponto trata de outro assunto ou de outra pretensão."},
    }


ANDAMENTO = "andamento"   # pedido que não pertence a nenhuma pretensão


def pretensao_do_pedido(quem_pede: str, pedido_texto: str, pretensoes: dict[str, str]) -> dict:
    """A parte contrária também pertence à pretensão que combate; pedido de andamento ou acessório fica à parte."""
    criterios = {i: f"O pedido busca, sustenta ou combate esta pretensão: {t}" for i, t in pretensoes.items()}
    criterios[ANDAMENTO] = ("O pedido trata só do andamento do processo ou é acessório: citação, intimação, publicação, "
                            "produção de prova, juntada de documento, custas e honorários.")
    return {
        "type": "choice",
        "instructions": {"pergunta": "A qual destas pretensões o `pedido` pertence?",
                         "pedido": {"quem_pede": quem_pede, "o_que_pede": pedido_texto}},
        "criteria": criterios,
    }


def fato_no_ponto(fato_texto: str, ponto: str) -> dict:
    return {
        "type": "noul",
        "instructions": {"pergunta": "O `fato` é relevante para o `ponto`?", "fato": fato_texto, "ponto": ponto},
        "criteria": {"true": "O fato faz parte do que o ponto discute, ou uma parte ou o juiz precisa dele ao tratar do ponto.",
                     "false": "O fato é só andamento do processo, como ajuizamento, citação, resposta ou prazo, ou diz respeito a outro ponto."},
    }


def mesma_autoridade(a: str, b: str, trechos: list[dict]) -> dict:
    return {
        "type": "noul",
        "instructions": {"pergunta": "Nos `trechos`, `a` e `b` designam a mesma norma ou o mesmo julgado?", "a": a, "b": b, "trechos": trechos},
        "criteria": {"true": "São dois nomes do mesmo julgado ou da mesma norma, como o número do recurso e o número do tema ou do incidente.",
                     "false": "São normas ou julgados diferentes."},
    }


POLO_DO_PARTICIPANTE = {
    "ativo": "É a parte autora, seu advogado, sócio, empregado ou alguém que atua por ela.",
    "passivo": "É a parte ré, seu procurador, órgão, área técnica ou servidor que atua por ela.",
    "juizo": "É o juiz, o tribunal, a vara ou a secretaria deste processo.",
    "outro": "É terceiro: outro órgão, empresa, tribunal, autor citado ou pessoa sem vínculo com as partes.",
}
ROTULO_POLO = {"ativo": "ativo", "passivo": "passivo", "juizo": "juízo", "outro": "outro"}


def polo_do_participante(nome: str, papel: str, partes: str, trechos: list[dict]) -> dict:
    dados = {"pergunta": "De que lado deste processo está o `participante`?",
             "participante": {"nome": nome, "papel": papel}, "partes_na_capa": partes}
    if trechos:
        dados["trechos_em_que_aparece"] = trechos
    return {"type": "choice", "instructions": dados, "criteria": POLO_DO_PARTICIPANTE}


def mesmo_participante(a: dict, b: dict) -> dict:
    return {
        "type": "noul",
        "instructions": {"pergunta": "Os registros `a` e `b` são a mesma pessoa ou a mesma organização?", "a": a, "b": b},
        "criteria": {"true": "Os dois nomes designam o mesmo participante, com grafias ou siglas diferentes.",
                     "false": "São participantes distintos, ainda que ligados, como um órgão e a entidade a que pertence."},
    }
