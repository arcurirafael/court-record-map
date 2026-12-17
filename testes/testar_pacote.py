"""Testes sintéticos locais. Requer PyMuPDF e Chrome. Com Poppler, compara os dois extratores."""
from __future__ import annotations

import ast
import base64
import contextlib
import copy
import importlib
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import call, patch

try:
    import pymupdf
except ImportError:
    import fitz as pymupdf

RAIZ = Path(__file__).resolve().parents[1]
SKILL = RAIZ / "skills/court-record-map"
SEGREDO = "chave-ficticia-para-testes-9876"
sys.dont_write_bytecode = True


def setUpModule():
    contexto = contextlib.ExitStack()
    unittest.addModuleCleanup(contexto.close)
    raiz = Path(contexto.enter_context(tempfile.TemporaryDirectory(prefix="mapa isolado ")))
    copia = shutil.copytree(SKILL, raiz / "skill", ignore=shutil.ignore_patterns("__pycache__", "*.env"))
    global SCRIPTS, chave, cli, jevx, leitura, pagina, pdf
    SCRIPTS = copia / "scripts"
    sys.path.insert(0, str(SCRIPTS))
    contexto.callback(sys.path.remove, str(SCRIPTS))
    contexto.enter_context(patch.dict(os.environ, TYPESAFE_API_KEY="", MAPA_CHAVE_ARQUIVO=str(raiz / "teste.env"),
                                     MAPA_NORMAS_DIR="", PYTHONPATH="", HOME=str(raiz), USERPROFILE=str(raiz)))
    contexto.enter_context(patch("socket.socket.connect", side_effect=AssertionError("Rede bloqueada")))
    os.environ.pop("MAPA_JEV_MODELO", None)
    import chave, cli, jevx, leitura, pagina, pdf


def caso_sintetico():
    import perguntas as P

    elenco = [dict(nome="Empresa Alfa Ltda.", nome_curto="Alfa", polo="ativo", papel="Autora", tipo="organização"),
              dict(nome="Autarquia Beta", nome_curto="Beta", polo="passivo", papel="Ré", tipo="organização")]
    pecas = [dict(ordem=n, tipo=t, tratamento=P.tratamento(t), polo=P.POLO_DO_TIPO[t],
                  nome=P.ROTULO_TIPO[t], data=f"0{n}/01/2026")
             for n, t in enumerate(("peticao_inicial", "contestacao", "decisao_ou_despacho", "sentenca"), 1)]
    blocos, questoes = [], []
    for n, (rotulo, autor, reu) in enumerate([
        ("Cobrança", "A cobrança é proibida", "Não há proibição de cobrança"),
        ("Entrega", "O produto não chegou", "A entrega ocorreu"),
        ("Prazo", "O prazo expirou", "O prazo foi prorrogado"),
    ], 1):
        a, r = f"A{n}", f"R{n}"
        blocos += [dict(id=a, peca=1, pagina=1, titulo=False, texto=autor),
                   dict(id=r, peca=2, pagina=3, titulo=False, texto=reu)]
        questoes.append(dict(id=f"Q{n}", numero=str(n), rotulo=rotulo, texto=autor + "?", blocos=[a, r],
                             autor=dict(texto=autor, blocos=[a]), reu=dict(texto=reu, blocos=[r]),
                             chave=True, na_decisao="a favor de quem pede", blocos_decisao=["IMG:4:7"],
                             decisao_peca=4))
    blocos += [dict(id="D1", peca=3, pagina=5, titulo=False, texto="Determino a juntada do contrato."),
               dict(id="S1", peca=4, pagina=6, titulo=False, texto="Julgo procedente o pedido.")]
    caso = dict(pergunta="Alfa deve pagar?", resposta="Não. A sentença afastou a cobrança.", blocos=["IMG:4:7"])
    mapa = dict(elenco=elenco, questoes=questoes, caso=caso, pedidos=[], fatos=[], autoridades=[], bloco_questao={})
    return dict(mapa=mapa, pecas=pecas, blocos=blocos, autoridades=[], imagens=[dict(peca=4, pagina=7)])


class Pacote(unittest.TestCase):
    def test_modelo_padrao_jev(self):
        self.assertEqual(jevx.MODELO_PADRAO, "jev-1.16.0")

    def test_grafia_do_elenco_e_criterios_da_decisao(self):
        import fechamento
        base = caso_sintetico()
        base.update(capa="", imagens=[])
        base["blocos"][0]["texto"] = "A empresa EXEMPLO DE SA E ARAUJO pede a entrega."
        for p in base["pecas"]:
            p.update(pagina_inicial=1, pagina_final=1, tipo_prob=None)
        for b in base["blocos"]:
            b.update(jev={}, literal=True, datas=[])
        base["pecas"][1]["signatarios"] = ["LIA GONCALVES"]
        itens = base.pop("mapa")
        itens.update(resumo=dict(texto="A empresa pede a entrega.", blocos=["A1"]), elementos=[], pedidos_descartados={})
        itens["caso"]["blocos"] = ["S1"]
        itens["elenco"] = [
            dict(nome="Exemplo de Sá e Araújo", nome_curto="Exemplo", tipo="organização", papel="Autora"),
            dict(nome="Lia Gonçalves", nome_curto="Lia", tipo="pessoa", papel="Advogada da ré"),
            dict(nome="Parte Ausente", nome_curto="Ausente", tipo="pessoa", papel="Testemunha")]
        enviadas = {}

        def lote(perguntas, **kw):
            enviadas.update(perguntas)
            respostas = {}
            for k, q in perguntas.items():
                if q["type"] == "choice":
                    escolha = next(iter(q["criteria"]))
                    respostas[k] = dict(choice=escolha, probabilities={escolha: 1.})
                else:
                    respostas[k] = dict(noul=.99)
            return respostas

        with patch.object(jevx, "lote", side_effect=lote):
            mapa = fechamento.fechar(base, itens)
        self.assertEqual([e["consta"] for e in mapa["elenco"]], [True, True, False])
        self.assertEqual(mapa["elenco"][0]["mencoes"], 1)
        self.assertEqual(mapa["elenco"][0]["nome"], "Exemplo de Sá e Araújo")
        self.assertEqual([a["item"] for a in mapa["conferir"] if a["o_que"] == "nome do elenco"], ["Ausente"])
        pergunta = enviadas["Q1|na_decisao"]
        self.assertIn("resultado geral", pergunta["instructions"]["pergunta"])
        criterios = pergunta["criteria"]
        self.assertIn("relatório sem análise", criterios["nao_tratada"])
        for trecho in ("488", "adiamento", "tutela declarada prejudicada", "sem examinar seus requisitos"):
            self.assertIn(trecho, criterios["nao_decidida"])
        for lado in ("pede", "responde"):
            self.assertIn("analisa e resolve este ponto específico", criterios["a_favor_de_quem_" + lado])

    def test_signatarios_na_peca_certa(self):
        import dossie
        rodape = "Assinado eletronicamente por: LIA EXEMPLO - 01/01/2026 10:00"
        pecas, blocos = self.texto("Documento id 123456789 - Contestação\nA parte contesta a entrega.\n" + rodape)
        self.assertEqual(pecas[0]["signatarios"], ["LIA EXEMPLO"])
        self.assertNotIn("Assinado eletronicamente", str(blocos))
        base = caso_sintetico()
        base.update(capa="", imagens=[])
        for p in base["pecas"]:
            p.update(pagina_inicial=1, pagina_final=1)
        base["pecas"][1].update(signatarios=pecas[0]["signatarios"], assinaturas=[{"nome": "Lia Exemplo"}, "Ivo Teste"])
        base["blocos"].extend([dict(id="R4", peca=2, texto="BIA EXEMPLO", titulo=True),
                               dict(id="R5", peca=2, texto="ADVOGADA DA UNIÃO", titulo=False)])
        for b in base["blocos"]:
            b.update(jev={}, literal=True)
        linhas = [l for l in dossie.montar(base)[0].splitlines() if re.match(r"^\| \d+ \|", l)]
        self.assertTrue(linhas[1].endswith("| LIA EXEMPLO, Ivo Teste, BIA EXEMPLO |"), linhas[1])
        self.assertTrue(all(l.endswith("|  |") for l in linhas if not l.startswith("| 2 |")))

    def test_advogado_da_re_nomeada_apos_virgula(self):
        import autoria, cronologia, quem
        base = caso_sintetico()
        elenco = base["mapa"]["elenco"]
        autora, primeira = elenco
        segunda = dict(nome="União", nome_curto="União", tipo="organização", papel="Ré", polo="passivo")
        elenco.append(segunda)
        for nome, papel in [("Lia", "Advogada da ré, Uniao"), ("Ivo", "Advogado da ré"),
                            ("Bia", "Advogada da Beta, em ação contra a União")]:
            elenco.append(dict(nome=nome, nome_curto=nome, tipo="pessoa", papel=papel, polo="passivo"))
        autoria.normalizar_elenco(elenco)
        ctx = dict(plano=autoria.plano, nomes=cronologia.Nomes(elenco), rotulo_tipo={}, marcos=[],
                   partes=dict(autor=[autora], reu=[primeira, segunda]), lado_de={})
        _, r1, r2 = quem.montar(base, ctx)
        self.assertEqual([x["nome"] for x in r1["representantes"]], ["Ivo", "Bia"])
        self.assertEqual([x["nome"] for x in r2["representantes"]], ["Lia"])

    def test_confirmacao_da_mesma_leitura_sem_aviso_ou_interrogacao(self):
        import ids_estaveis
        base = caso_sintetico()
        base.update(execucao=dict(arquivos=[]), capa="")
        for p in base["pecas"]:
            p.update(id_pje=str(p["ordem"]), pagina_inicial=1)
        base["mapa"]["questoes"][0].update(id="Q1e", na_decisao="não tratada",
                                           na_decisao_jev="a favor de quem responde", na_decisao_jev_prob=.99)
        base["mapa"].update(conferir=[dict(item="1", o_que="na decisão")], lacunas=[])
        ids_estaveis.estabilizar_base(base)
        cli.gravar_json(self.pasta / "base.json", base)
        for confirmar in (False, True):
            if confirmar:
                cli.gravar_json(self.pasta / "correcoes.json", [dict(id="Q1e", campo="na_decisao", valor="não tratada")])
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(cli.main(["gerar", str(self.pasta), "--sem-pdf"]), 0)
            rel = cli.ler_json(self.pasta / "relatorio.json")
            dados = cli.ler_json(self.pasta / "pagina.json")
            item = next(q for a in dados["atos"] for q in a["questoes"] if q["rotulo"] == "Cobrança")
            self.assertEqual((item["juizo"], item["conferir"]), ("Não tratou", not confirmar))
            self.assertEqual(rel["totais"]["conferir"], int(not confirmar))
            self.assertEqual(any("e o Jev" in a for a in dados["avisos"]), not confirmar)
            self.assertEqual('class="conf"' in Path(rel["html"]).read_text(encoding="utf-8"), not confirmar)

    def test_normalizacao_de_tutela_intermediaria(self):
        import cronologia
        for texto, bloco, esperado in [
                ("Adia o exame.", "A tutela de urgência será apreciada após a defesa.", "liminar"),
                ("Postergou a tutela de evidência.", "Cite-se.", "liminar"),
                ("Indefere a tutela provisória.", "Intime-se.", "liminar"),
                ("Defere a liminar até o julgamento do mérito.", "Cite-se.", "liminar"),
                ("Adia a liminar.", "Cite-se.", "liminar"),
                ("Rejeita a preliminar.", "Determino a juntada do contrato.", "outra"),
                ("Julga improcedente o pedido.", "Revogo a liminar.", "outra")]:
            with self.subTest(texto=texto):
                base = caso_sintetico()
                base["blocos"][-2]["texto"] = bloco
                base["mapa"]["decisoes"] = [dict(bloco="D1", tipo="outra", texto=texto),
                                            dict(bloco="S1", tipo="outra", texto="Confirma a liminar.")]
                dados = cronologia.montar(base)
                self.assertEqual([m["tipo"] for m in dados["marcos"]], [esperado, "sentença"])
                if esperado == "liminar":
                    self.assertTrue(dados["marcos"][0]["titulo"].startswith("Liminar:"))
                    self.assertIn("Até a liminar", [f["nome"] for f in dados["fases"]])

    def test_polos_exigem_participacao_processual(self):
        import cronologia, nomes_partes
        base = caso_sintetico()
        base["capa"] = "Partes\nEmpresa Alfa Ltda. (AUTORA)\nAutarquia Beta (RÉ)\nDocumentos\n"
        elenco = base["mapa"]["elenco"]
        elenco[1].update(nome_curto="ATB", papel="Contestou a demanda")
        elenco.extend([
            dict(nome="Canal ATB", nome_curto="CanalATB", papel="Respondeu às consultas", polo="passivo",
                 tipo="organização", chave=True, mencoes=51, fatos=["F1", "F2", "F3"]),
            dict(nome="Lia Exemplo, advogada da União", nome_curto="ExemploL", papel="Advogada da ATB",
                 polo="outro", tipo="pessoa"),
            dict(nome="Lia Exemplo", nome_curto="Lia", papel="Advogada da ATB", polo="outro", tipo="pessoa")])
        base["blocos"][1]["texto"] = "Canal ATB respondeu às consultas antes da ação."
        dados = cronologia.montar(base, nomes_partes.ajustes(elenco))
        self.assertEqual(dados["titulo"], "Alfa x ATB")
        self.assertEqual([l["nome"] for l in dados["lados"] if l["id"] == "reu"], ["ATB"])
        self.assertEqual([n["texto"] for n in dados["rede"]["nos"] if n["tipo"] == "parte" and n["lado"] == "reu"], ["ATB"])
        reus = [c for c in dados["quem"] if c["lado"] == "reu"]
        self.assertEqual([c["nome"] for c in reus], ["ATB"])
        self.assertEqual([i["texto"] for i in reus[0]["ramos"][0]["itens"]], ["Lia Exemplo"])
        base["capa"] = ""
        self.assertFalse(any(c["lado"] == "reu" for c in cronologia.montar(base)["quem"]))
        base["blocos"][1]["texto"] = "Autarquia Beta vem contestar."
        self.assertEqual([c["participante"] for c in cronologia.montar(base)["quem"] if c["lado"] == "reu"], ["ATB"])

    def test_legenda_feminina_de_pessoa_pelo_elenco(self):
        import cronologia
        for papel_autor, papel_reu, esperado in [
                ("autora; pediu a cobertura", "ré; negou a cobertura", ["autora", "ré"]),
                ("autor; pediu a cobertura", "réu; negou a cobertura", ["autor", "réu"]),
                ("Parte que pediu a cobertura", "Parte que negou", ["autor", "réu"])]:
            with self.subTest(papel_autor=papel_autor):
                base = caso_sintetico()
                base["capa"] = "Partes\nMARIA EXEMPLO DIAS (AUTOR)\nJOSE EXEMPLO PRADO (RÉU)\nDocumentos\n"
                base["mapa"]["elenco"] = [
                    dict(nome="Maria Exemplo Dias", nome_curto="Maria", polo="ativo", papel=papel_autor, tipo="pessoa"),
                    dict(nome="José Exemplo Prado", nome_curto="José", polo="passivo", papel=papel_reu, tipo="pessoa")]
                lados = cronologia.montar(base)["lados"]
                self.assertEqual([l["papel"] for l in lados if l["id"] in ("autor", "reu")], esperado)

    def test_nomes_legiveis_em_fatos_e_teses(self):
        import cronologia, nomes_partes
        base = caso_sintetico()
        m = base["mapa"]
        m["elenco"].append(dict(nome="Lia Exemplo", nome_curto="ExemploL", papel="Assinou o documento",
                                polo="outro", tipo="pessoa"))
        m["fatos"] = [dict(id="F1", texto="ExemploL assinou o contrato.", data="2025-01-01", blocos=["A1"],
                           chave=True, questoes=[dict(id="Q1", prob=.99)], polos=["Polo ativo"])]
        m["questoes"][0]["autor"]["texto"] = "ExemploL cita CPC e STJ"
        m["questoes"][0]["texto"] = "ExemploL assinou?"
        dados = cronologia.montar(base, nomes_partes.ajustes(m["elenco"]))
        self.assertIn("Lia Exemplo assinou", dados["atos"][0]["texto"])
        textos = [n["texto"] for n in dados["rede"]["nos"]]
        self.assertIn("Lia Exemplo assinou o contrato.", textos)
        self.assertIn("Lia Exemplo cita CPC e STJ", textos)
        self.assertIn("Lia Exemplo assinou?", textos)
        self.assertNotIn("ExemploL", str(textos))
        self.assertEqual(m["elenco"][-1]["nome_curto"], "ExemploL")

    def test_pendencia_posterior_e_recusa_de_exame(self):
        import cronologia, fechamento, perguntas as P
        base = caso_sintetico()
        base.update(capa="", imagens=[])
        base["pecas"].append(dict(ordem=5, tipo="embargos_de_declaracao", tratamento="argumento",
                                  polo="Polo ativo", nome="Embargos", data="04/01/2026"))
        base["blocos"][-1]["texto"] = "Deixo de apreciar a preliminar. Julgo procedente o pedido."
        base["blocos"].append(dict(id="B5", peca=5, pagina=8, titulo=False, texto="Alfa opôs embargos por omissão."))
        for b in base["blocos"]:
            b.update(literal=True, jev={}, datas=[])
        for p in base["pecas"]:
            p.update(pagina_inicial=p["ordem"], pagina_final=p["ordem"], tipo_prob=None)
        itens = base.pop("mapa")
        itens.update(elenco=[], resumo=dict(texto="Alfa pede a entrega.", blocos=["A1"]), elementos=[], pedidos_descartados={})
        itens["caso"]["blocos"] = ["S1"]
        itens["questoes"] = [
            dict(id="Q1", texto="Cabe a preliminar?", rotulo="Exame da preliminar", blocos=["R1", "B5"],
                 na_decisao="não decidida", blocos_decisao=["S1"]),
            dict(id="Q2", texto="Há omissão?", rotulo="Omissão da sentença", blocos=["B5"], autor=dict(texto="Há omissão", blocos=["B5"]),
                 na_decisao="não tratada", blocos_decisao=["S1"])]
        itens["pedidos"] = [dict(id="PED1", texto="Sanar a omissão", quem_pede="Alfa", blocos=["B5"],
                                 resultado="indeferido", blocos_decisao=["S1"])]
        enviadas = {}

        def lote(perguntas, **kw):
            enviadas.update(perguntas)
            respostas = {}
            for k, pergunta in perguntas.items():
                if pergunta["type"] == "choice":
                    escolha = "nao_tratada" if k.endswith("|na_decisao") else next(iter(pergunta["criteria"]))
                    respostas[k] = dict(choice=escolha, probabilities={escolha: 1.0})
                else:
                    respostas[k] = dict(noul=.99)
            return respostas

        with patch.object(jevx, "lote", side_effect=lote):
            m = base["mapa"] = fechamento.fechar(base, itens)
        self.assertNotIn("Q2|na_decisao", enviadas)
        self.assertNotIn("PED1|desfecho", enviadas)
        self.assertIn("recusa expressa", enviadas["Q1|na_decisao"]["criteria"]["nao_decidida"])
        self.assertIn("recusa expressa", P.DESFECHOS["nao_decidiu"])
        self.assertEqual(m["questoes"][0]["blocos_decisao"], ["S1"])
        self.assertEqual(m["questoes"][0]["na_decisao_jev"], "não tratada")
        sem_recusa = {"S1": dict(peca=4, texto="Julgo procedente o pedido.")}
        self.assertTrue(cronologia.decisao_da_questao(m["questoes"][0], sem_recusa, {4: base["pecas"][3]})[2])
        self.assertEqual(m["questoes"][1]["na_decisao"], "não decidida")
        self.assertEqual(m["pedidos"][0]["resultado"], "não apreciado")
        self.assertFalse(m["pedidos"][0]["blocos_decisao"])
        self.assertFalse(m["conferir"])
        dados = cronologia.montar(base)
        item = next(q for a in dados["atos"] for q in a["questoes"] if q["id"] == "Q2")
        self.assertEqual((item["juizo"], item["conferir"], item["fonte_juizo"]), ("Pendente", False, []))

    def test_movimentacoes_e_instrucoes_no_dossie(self):
        import dossie
        base = caso_sintetico()
        base.update(capa="", imagens=[])
        for p in base["pecas"]:
            p.update(pagina_inicial=1, pagina_final=1)
        for b in base["blocos"]:
            b.update(jev={}, literal=True)
        self.assertNotIn("Movimentações posteriores", dossie.montar(base)[0])
        for ordem, data, texto in [(5, "01/01/2026", "Registro antigo"), (6, "05/01/2026", "Texto " * 80 + "Prazo de 5 dias.")]:
            base["pecas"].append(dict(ordem=ordem, tipo="certidao_ou_ato_de_secretaria", nome="Intimação",
                                      tratamento="fora", data=data, pagina_inicial=ordem))
            base["blocos"].append(dict(id=f"B{ordem}", texto=texto, peca=ordem, pagina=ordem, jev={}, literal=True))
        texto = dossie.montar(base)[0]
        secao = texto.split("## Movimentações posteriores à última peça analisada")[1].split("##")[0]
        self.assertNotIn("Registro antigo", secao)
        self.assertIn("05/01/2026 · peça 6 · Certidão ou ato de secretaria · p. 6", secao)
        self.assertIn("Prazo de 5 dias.", secao)
        self.assertLess(len(secao), 490)
        for trecho in ("caso.pergunta", "qualificador central", "tratamento desigual", "requisito regulatório",
                       "2 a 5 palavras", "contando números e siglas", "repetido em", "Antes da ação", "referências estruturadas"):
            self.assertIn(trecho, texto)

    def test_avisos_apelidos_e_balanco_das_correcoes(self):
        import ids_estaveis
        base = caso_sintetico()
        base.update(execucao=dict(arquivos=[]), capa="")
        for p in base["pecas"]:
            p.update(id_pje=str(p["ordem"]), pagina_inicial=1)
        m = base["mapa"]
        m["questoes"][0].update(id="Q1a", na_decisao_jev="não tratada")
        m["pedidos"] = [dict(id="PED17", texto="Entregar o produto", blocos=["A1"], resultado="não apreciado")]
        m["fatos"] = [dict(id="F10", texto="Faltou o produto", blocos=["A1"])]
        m.update(conferir=[dict(item=i, o_que="Conferir") for i in ("1", "PED17", "F10")], lacunas=[])
        ids_estaveis.estabilizar_base(base)
        cli.gravar_json(self.pasta / "base.json", base)
        cli.gravar_json(self.pasta / "correcoes.json", [dict(id="F10", campo="texto", valor="O produto faltou"),
                        dict(ato="A1", texto="Alfa pede entrega"), dict(id="PED99", campo="texto", valor="Inválido"),
                        dict(questao="Q99", ocultar=True)])
        with contextlib.redirect_stdout(io.StringIO()) as saida:
            self.assertEqual(cli.main(["gerar", str(self.pasta), "--sem-pdf"]), 0)
        self.assertIn("2 de 4 correções aplicadas", saida.getvalue())
        self.assertIn("entrada 3 sem correspondência (PED99)", saida.getvalue())
        self.assertIn("entrada 4 sem correspondência (Q99)", saida.getvalue())
        self.assertRegex(saida.getvalue(), r"Q1a \(Q_[a-f0-9]{8}\) — Cobrança")
        avisos = cli.ler_json(self.pasta / "base.json")["mapa"]["conferir"]
        self.assertEqual([(a["apelido"], a["resumo"]) for a in avisos],
                         [("Q1a", "Cobrança"), ("PED17", "Entregar o produto"), ("F10", "Faltou o produto")])
        self.assertTrue(all(len(a["item"]) >= 66 for a in avisos))

    def test_correcao_vincula_questao_sem_ato(self):
        import cronologia
        base = caso_sintetico()
        q = base["mapa"]["questoes"][0]
        q.update(blocos=["S1"], autor=dict(texto="Há cobrança", blocos=["S1"]), reu=None)
        self.assertTrue(any("Q1 sem ato" in s for s in cronologia.montar(base)["avisos"]))
        dados = cronologia.montar(base, [dict(questao="Q1", ato="A1")])
        self.assertFalse(any("Q1 sem ato" in s for s in dados["avisos"]))
        self.assertIn("Q1", [x["id"] for x in dados["atos"][0]["questoes"]])

    def test_rotulo_decisao_principal_e_normas_locais(self):
        import cronologia, fechamento
        base = caso_sintetico()
        m = base["mapa"]
        q = m["questoes"][0]
        q.update(rotulo="Aplicação do Tema 765 ao contrato", nome_curto="Tema765")
        self.assertTrue(any("rótulo acima de 5" in erro for erro in fechamento.validar(base, m)))
        q.update(rotulo="Aplicação do Tema 765")
        base["blocos"][-1]["texto"] = "Julgo procedente o pedido para " + "entrega do produto " * 6
        base["blocos"].append(dict(id="S2", peca=4, pagina=6, titulo=False, texto="Arbitro os honorários."))
        m["decisoes"] = [dict(bloco="S2", texto="Fixa honorários", tipo="outra"),
                         dict(bloco="S1", texto="Afasta a cobrança", tipo="sentença")]
        m["bloco_questao"] = {"A2": "Q1"}
        m["autoridades"] = [dict(id="N1", nome="CPC", chave=True, na_decisao="aplicada", blocos=["A1", "A2"]),
                            dict(id="N2", nome="Portaria 33", chave=True, blocos=["A2"]),
                            dict(id="N3", nome="Tema 765", blocos=["A3", "A1"])]
        dados = cronologia.montar(base)
        self.assertIn("afasta a cobrança", dados["marcos"][-1]["titulo"])
        self.assertEqual(dados["marcos"][-1]["fonte"][0], "S1")
        self.assertFalse(any("acima de 14" in aviso for aviso in dados["avisos"]))
        normas = {n["texto"]: n["fonte"] for n in dados["rede"]["nos"] if n["id"].startswith("N:Q1:")}
        self.assertEqual(normas["Tema 765"], ["A1"])
        self.assertNotIn("Portaria 33", normas)

    def test_pergunta_e_ato_agrupado(self):
        import cronologia
        base = caso_sintetico()
        pergunta = "A Empresa Alfa pode cobrar?"
        base["mapa"]["caso"]["pergunta"] = pergunta
        dados = cronologia.montar(base)
        self.assertEqual(dados["pergunta"], pergunta)
        self.assertEqual(dados["atos"][0]["texto"], "Alfa ajuíza a ação")
        ajustes = [{"ato": "A1", "texto": "Alfa pede a entrega do produto conforme o contrato"}]
        ajustado = cronologia.montar(base, ajustes)["atos"][0]
        self.assertEqual(ajustado["texto"], ajustes[0]["texto"])
        self.assertEqual(ajustado["fonte"], dados["atos"][0]["fonte"])
        ocultar = [{"questao": q["id"], "ocultar": True} for q in base["mapa"]["questoes"]]
        self.assertEqual(cronologia.montar(base, ocultar)["atos"][0]["texto"], "Alfa apresenta a petição inicial")

    def _caso_com_recurso(self):
        base = caso_sintetico()
        base["pecas"].extend([
            dict(ordem=5, tipo="recurso", tratamento="argumento", polo="Polo passivo",
                 nome="Apelação", data="05/01/2026"),
            dict(ordem=6, tipo="certidao_ou_ato_de_secretaria", tratamento="outro", polo="Interno",
                 nome="Certidão", data="07/01/2026")])
        base["blocos"].extend([
            dict(id="R5", peca=5, pagina=8, titulo=False, texto="Autarquia Beta interpôs apelação."),
            dict(id="C6", peca=6, pagina=9, titulo=False, texto="Alfa recebeu a intimação.")])
        base["mapa"]["fatos"] = [dict(id="F9", texto="Alfa recebeu a intimação.", data="2026-01-07",
                                     chave=True, blocos=["C6"], questoes=[], polos=[])]
        return base

    def test_fato_posterior_nao_chave_na_fase_aberta(self):
        import cronologia
        base = self._caso_com_recurso()
        base["mapa"]["fatos"][0]["chave"] = False
        dados = cronologia.montar(base)
        fase = next(f for f in dados["fases"] if f["aberto"])
        ato = dados["atos"][-1]
        self.assertEqual((ato["id"], ato["data"], ato["fase"], ato["lado"]), ("F9", "2026-01-07", fase["id"], "autor"))
        self.assertEqual(ato["texto"], "Alfa recebeu a intimação.")
        self.assertEqual(ato["fonte"], ["C6"])
        self.assertEqual(dados["fontes"]["C6"]["pagina"], 9)

    def test_fato_sem_data_ou_fonte_e_fato_contemporaneo(self):
        import cronologia
        for ajuste in (dict(data=""), dict(blocos=["ausente"]), dict(data="2026-01-05"), dict(data="2026-01-02")):
            with self.subTest(ajuste=ajuste):
                base = self._caso_com_recurso()
                base["mapa"]["fatos"][0].update(ajuste)
                self.assertNotIn("F9", [a["id"] for a in cronologia.montar(base)["atos"]])

    def test_fato_posterior_ja_usado_na_narracao(self):
        import cronologia
        base = self._caso_com_recurso()
        base["mapa"]["fatos"][0].update(texto="Beta interpôs apelação.", blocos=["R5"])
        atos = cronologia.montar(base)["atos"]
        self.assertIn("interpôs apelação", next(a["texto"] for a in atos if a["id"] == "A5"))
        self.assertNotIn("F9", [a["id"] for a in atos])

    def test_fatos_posteriores_sem_fase_aberta_e_sem_duplicacao(self):
        import cronologia
        base = caso_sintetico()
        fases = cronologia.montar(base)["fases"]
        self.assertFalse(fases[-1]["aberto"])
        fato = dict(id="F7", texto="Alfa recebeu a guia.", data="2026-01-09", chave=True,
                    blocos=["S1"], questoes=[], polos=[])
        base["mapa"]["fatos"] = [fato, dict(fato, id="F8"), dict(fato, id="F9", data="2026-01-08")]
        dados = cronologia.montar(base)
        self.assertEqual(dados["fases"], fases)
        # Sem fase em aberto, o fato posterior não estica a fase encerrada.
        self.assertEqual([a for a in dados["atos"] if a["texto"] == fato["texto"]], [])
        # Com fase em aberto, entra nela uma vez por data.
        base = self._caso_com_recurso()
        base["mapa"]["fatos"] = [fato, dict(fato, id="F8"), dict(fato, id="F9", data="2026-01-08")]
        dados = cronologia.montar(base)
        aberta = next(f["id"] for f in dados["fases"] if f["aberto"])
        self.assertEqual([(a["data"], a["fase"]) for a in dados["atos"] if a["texto"] == fato["texto"]],
                         [("2026-01-08", aberta), ("2026-01-09", aberta)])

    def test_fato_chave_anterior_continua_antes_da_acao(self):
        import cronologia
        base = self._caso_com_recurso()
        base["mapa"]["fatos"][0].update(data="2025-12-30", texto="Alfa assinou o contrato.", blocos=["A1"])
        ato = cronologia.montar(base)["atos"][0]
        self.assertEqual((ato["id"], ato["fase"], ato["lado"], ato["fonte"]), ("F9", "F0", "autor", ["A1"]))
        self.assertEqual(ato["texto"], "Alfa assinou o contrato.")
        base["mapa"]["fatos"][0]["chave"] = False
        self.assertNotIn("F9", [a["id"] for a in cronologia.montar(base)["atos"]])

    def test_fato_posterior_so_depois_da_ultima_decisao_e_na_fase_aberta(self):
        import cronologia
        # A sentença é o último evento: o fato que a narra não vira ato repetido.
        base = caso_sintetico()
        base["mapa"]["fatos"] = [dict(id="F7", texto="O juízo julgou procedente o pedido.", data="2026-01-04",
                                     chave=False, blocos=["S1"], questoes=[], polos=[])]
        dados = cronologia.montar(base)
        self.assertNotIn("F7", [a["id"] for a in dados["atos"]])
        self.assertEqual([m["data"] for m in dados["marcos"]], ["2026-01-04"])
        # Processo sem fase em aberto: o fato posterior à sentença não entra.
        base["mapa"]["fatos"][0].update(texto="Alfa recebeu a guia.", data="2026-01-20")
        dados = cronologia.montar(base)
        self.assertNotIn("F7", [a["id"] for a in dados["atos"]])
        self.assertFalse(any(f["aberto"] for f in dados["fases"]))
        # Com recurso depois da sentença, a fase em aberto recebe o fato.
        base = self._caso_com_recurso()
        base["mapa"]["fatos"][0].update(chave=False, data="2026-01-20")
        dados = cronologia.montar(base)
        aberta = next(f["id"] for f in dados["fases"] if f["aberto"])
        self.assertEqual([a["fase"] for a in dados["atos"] if a["id"] == "F9"], [aberta])

    def test_correcao_alcanca_ato_de_fato_posterior(self):
        import cronologia
        base = self._caso_com_recurso()
        base["mapa"]["fatos"][0]["chave"] = False
        for ajuste, esperado in [({"ocultar": True}, []), ({"texto": "Alfa foi intimada."}, ["Alfa foi intimada."])]:
            with self.subTest(ajuste=ajuste):
                aplicadas = set()
                dados = cronologia.montar(base, [dict(ajuste, ato="F9", _entrada=1)], aplicadas)
                self.assertEqual([a["texto"] for a in dados["atos"] if a["id"] == "F9"], esperado)
                self.assertEqual(aplicadas, {1})
                self.assertFalse([a for a in dados["avisos"] if "F9" in a])
        dados = cronologia.montar(base, [{"ato": "F9", "fase": "Até a sentença"}])
        self.assertEqual(next(a["fase"] for a in dados["atos"] if a["id"] == "F9"), "F1")

    def test_designacao_da_parte_define_o_lado_do_fato(self):
        import cronologia
        for texto, capa, lado in [
            ("A autora recebe a intimação da apelação da Autarquia Beta.", "", "autor"),
            ("Segundo a ré, ela pagou a Alfa o valor cobrado.", "", "reu"),
            ("A apelante recolhe o preparo da apelação contra Alfa.",
             "Partes\nAUTARQUIA BETA (APELANTE)\nEMPRESA ALFA LTDA. (APELADO)\n\nDocumentos\n", "reu"),
            ("As autoras recebem a intimação da Autarquia Beta.", "", "reu"),
        ]:
            with self.subTest(texto=texto):
                base = self._caso_com_recurso()
                base["capa"] = capa
                base["mapa"]["fatos"][0].update(texto=texto, chave=False)
                ato = next(a for a in cronologia.montar(base)["atos"] if a["id"] == "F9")
                self.assertEqual(ato["lado"], lado)

    def test_nome_completo_no_texto_nao_recebe_a_forma_de_exibicao(self):
        import cronologia
        elenco = [dict(nome="Odelina Varsk de Tremontin", nome_curto="Tremontin", tipo="pessoa", polo="ativo", papel="Autora"),
                  dict(nome="Querino Albast Morvel", nome_curto="Morvel", tipo="pessoa", polo="ativo", papel="Autor"),
                  dict(nome="Zunta Planos S.A.", nome_curto="Zunta", tipo="organização", polo="passivo", papel="Ré")]
        nomes = cronologia.Nomes(elenco, [{"parte": "Tremontin", "curto": "Odelina Tremontin"},
                                          {"parte": "Morvel", "curto": "Querino Morvel"}])
        for texto, esperado in [
            ("Odelina Varsk de Tremontin passa a ser beneficiária da Zunta.",
             "Odelina Varsk de Tremontin passa a ser beneficiária da Zunta."),
            ("Querino Albast Morvel prescreve; Morvel assina.", "Querino Albast Morvel prescreve; Querino Morvel assina."),
            ("Tremontin pede e Querino Morvel responde.", "Odelina Tremontin pede e Querino Morvel responde."),
        ]:
            with self.subTest(texto=texto):
                self.assertEqual(nomes.texto(texto), esperado)

    def test_ato_agrupado_respeita_autoria_da_peca(self):
        import cronologia
        base = caso_sintetico()
        base["mapa"]["elenco"].append(dict(nome="Empresa Gama", nome_curto="Gama", polo="passivo",
                                           papel="Ré", tipo="organização", chave=True))
        base["mapa"]["elenco"][1]["chave"] = True
        base["blocos"][1]["texto"] = "Empresa Gama e Autarquia Beta. A Autarquia Beta vem apresentar contestação."
        base["mapa"]["questoes"][0]["blocos"] = ["R1"]
        base["mapa"]["questoes"][0]["autor"] = None
        dados = cronologia.montar(base, [{"parte": "Beta", "curto": "Beta"}])
        self.assertEqual(next(a["texto"] for a in dados["atos"] if a["ordem"] == 2), "Beta contesta")

    def test_marcos_interlocutorio_e_definitivo(self):
        import cronologia
        base = caso_sintetico()
        base["mapa"]["decisoes"] = [dict(bloco="D1", tipo="liminar", texto="Postergo a análise da tutela.")]
        dados = cronologia.montar(base)
        self.assertEqual([m["tipo"] for m in dados["marcos"]], ["liminar", "sentença"])
        linhas = [h for h in pagina._linhas(dados) if 'class="r marco ' in h]
        self.assertIn("marco interlocutoria", linhas[0])
        self.assertIn("marco definitiva", linhas[1])

    def test_rede_sem_nos_soltos_ou_rotulos_sobrepostos(self):
        import cronologia, rede
        base = caso_sintetico()
        base["mapa"]["questoes"][0]["autor"] = None
        base["mapa"]["autoridades"] = [dict(id=f"N{i}", nome=f"Lei {i}", blocos=["A1", "A2"]) for i in (1, 2)]
        with patch.object(rede, "_traco", wraps=rede._traco) as traco:
            g = cronologia.montar(base)["rede"]
        arestas = [c.args[0] for c in traco.call_args_list]
        self.assertEqual({n["id"] for n in g["nos"]}, {a[k] for a in arestas for k in ("de", "para")})
        ligacoes = {(a["de"], a["verbo"], a["para"]) for a in arestas}
        self.assertIn(("J:Q1", "decidiu", "Q:Q1"), ligacoes)
        for i in (1, 2):
            self.assertIn(("Q:Q1", "discute", f"N:Q1:N{i}"), ligacoes)
            self.assertIn(("T:Q2:autor", "cita", f"N:Q2:N{i}"), ligacoes)
        for k, r in enumerate(g["rotulos"]):
            for outro in g["rotulos"][:k]:
                self.assertFalse(abs(r["x"] - outro["x"]) < 42 and abs(r["y"] - outro["y"]) < 15, (r, outro))

    def test_orgao_acordao_sem_recursao(self):
        from revisao_documental import orgao_decisao
        pecas = [dict(ordem=n, tipo="acordao_deste_processo", data="01/01/2026") for n in (1, 2)]
        for primeiro, segundo, esperado in [
            ("1a Regiao", "1a Regiao", "TRF1"),
            ("1ª Região", "1a Regiao", "TRF1"),
            ("1a Regiao", "1ª Região", "TRF1"),
            ("primeira Região", "1a Regiao", "TRF1"),
            ("1ª Regi", "primeira Regiao", "TRF1, 11ª Turma"),
            ("1a Regi", "1ª Regi", None),
        ]:
            with self.subTest(primeiro=primeiro, segundo=segundo):
                blocos = [dict(peca=1, texto="Tribunal Regional Federal da " + primeiro),
                          dict(peca=2, texto="Tribunal Regional Federal da " + segundo + " 11a Turma")]
                base = dict(pecas=pecas, blocos=blocos)
                self.assertEqual(orgao_decisao(base, pecas[0]), esperado)
                self.assertEqual(orgao_decisao(base, pecas[1]), "TRF1, 11ª Turma" if esperado else None)

    def test_orgao_restrito_ao_mesmo_julgamento(self):
        from revisao_documental import orgao_decisao
        p = dict(ordem=1, tipo="acordao_deste_processo", data="01/01/2026")
        base = dict(pecas=[p, dict(p, ordem=2, data="02/01/2026"), dict(p, ordem=3, tipo="sentenca")],
                    blocos=[dict(peca=n, texto="Tribunal Regional Federal da 1a Regiao") for n in (2, 3)])
        self.assertIsNone(orgao_decisao(base, p))

    def test_juizo_termina_antes_do_cabecalho(self):
        import cronologia
        for marcador in ("SENTENÇA: TIPO A PROCESSO: 0000000", "DECISÃO", "DESPACHO", "PROCESSO", "CLASSE", "POLO ATIVO"):
            with self.subTest(marcador=marcador):
                base = caso_sintetico()
                base["blocos"][-1]["texto"] = "7ª Vara Federal de Brasília " + marcador
                self.assertEqual(cronologia.montar(base)["juizo"], "7ª Vara Federal de Brasília")

    def test_espaco_para_constituicao_na_norma(self):
        self.assertRegex(pagina.CSS, r"\.n2\.norma\{[^}]*padding:4px 3px")

    def test_representante_e_assinaturas_unem_fontes(self):
        nome = "Luma Zefira Talvi de Miral"
        beta = self._cartao_beta([nome], [nome.upper()], ["Luma Zefira Talvi"] * 2)
        self.assertEqual([p["nome"] for p in beta["representantes"]], [nome])
        self.assertEqual([r["verbo"] for r in beta["ramos"]], ["é representada por"])
        self.assertEqual(beta["ramos"][0]["itens"], [dict(texto=nome + " · aparece em: contestação", fonte=["P0"])])

    def test_signataria_com_nome_mais_longo(self):
        self._conferir_ramos_separados("Luma Zefira Talvi", "Luma Zefira Talvi de Miral")

    def test_representantes_por_parte_e_sufixo(self):
        import autoria, cronologia, quem
        for sufixo in ("Filho", "Júnior", "Junior", "Neto", "Sobrinho", "Júnior."):
            with self.subTest(sufixo=sufixo):
                base = caso_sintetico()
                elenco = base["mapa"]["elenco"]
                autora, re = elenco
                segunda = dict(re, nome="Gama", nome_curto="Gama")
                elenco.append(segunda)
                for nome, parte in [("Lumo Zefiro Talvi", "Beta"), ("Lumo Zefiro Talvi " + sufixo, "Beta"),
                                    ("Lumo Zefiro Talvino", "Beta"), ("Lumo Zefiro Talvi", "Gama")]:
                    elenco.append(dict(nome=nome, nome_curto=nome, tipo="pessoa", polo="passivo", papel="Advogado da " + parte))
                ctx = dict(plano=autoria.plano, nomes=cronologia.Nomes(elenco), rotulo_tipo={}, marcos=[],
                           partes=dict(autor=[autora], reu=[re, segunda]), lado_de={})
                _, beta, gama = quem.montar(base, ctx)
                self.assertEqual([p["nome"] for p in beta["representantes"]],
                                 ["Lumo Zefiro Talvi", "Lumo Zefiro Talvi " + sufixo, "Lumo Zefiro Talvino"])
                self.assertEqual([p["nome"] for p in gama["representantes"]], ["Lumo Zefiro Talvi"])

    def _cartao_beta(self, advogadas, signatarias=(), assinaturas=()):
        import cronologia
        base = caso_sintetico()
        for papel, grupo in (("Advogada", advogadas), ("Signatária", signatarias)):
            for nome in grupo:
                base["mapa"]["elenco"].append(dict(nome=nome, nome_curto=nome, tipo="pessoa",
                                                   papel=papel + " da Beta", polo="passivo"))
        for n, nome in enumerate(assinaturas):
            base["blocos"].append(dict(id=f"P{n}", peca=2, pagina=3, titulo=False,
                                       texto=nome.upper() + " PROCURADORA FEDERAL"))
        return cronologia.montar(base)["quem"][1]

    def _conferir_ramos_separados(self, curta, longa):
        beta = self._cartao_beta([curta], [longa])
        self.assertEqual([(p["nome"], p["papel"]) for p in beta["representantes"]], [(curta, "Advogada da Beta")])
        self.assertEqual([(r["verbo"], [i["texto"] for i in r["itens"]]) for r in beta["ramos"]],
                         [("é representada por", [curta]), ("teve documentos assinados por", [longa])])

    def test_signataria_igual_a_representante_retirada_pelo_prefixo(self):
        curta, longa = "Luma Zefira Talvi", "Luma Zefira Talvi de Miral"
        beta = self._cartao_beta([curta, longa], [curta])
        self.assertEqual([p["nome"] for p in beta["representantes"]], [longa])
        self.assertEqual([(r["verbo"], [i["texto"] for i in r["itens"]]) for r in beta["ramos"]],
                         [("é representada por", [longa])])

    def test_ana_silva_e_ana_silva_lopes(self):
        self._conferir_ramos_separados("Ana Silva", "Ana Silva Lopes")

    def test_fabiana_e_fabiana_lopes(self):
        self._conferir_ramos_separados("Fabiana", "Fabiana Lopes")
        nomes = ["Fabiana", "Fabiana Lopes"]
        self.assertEqual([p["nome"] for p in self._cartao_beta(nomes)["representantes"]], nomes)

    def test_sufixo_geracional_com_pontuacao(self):
        self._conferir_ramos_separados("Ana Silva", "Ana Silva Júnior.")
        nomes = ["Ana Silva", "Ana Silva Júnior."]
        self.assertEqual([p["nome"] for p in self._cartao_beta(nomes)["representantes"]], nomes)
        for sufixo in ("Filho", "Júnior", "Junior", "Neto", "Sobrinho"):
            with self.subTest(sufixo=sufixo):
                nomes = ["Luma Zefira Talvi", "Luma Zefira Talvi " + sufixo + "."]
                self._conferir_ramos_separados(*nomes)
                self.assertEqual([p["nome"] for p in self._cartao_beta(nomes)["representantes"]], nomes)

    def test_particulas_nao_contam_para_fusao(self):
        for particula in ("de", "da", "do", "dos", "das", "e"):
            with self.subTest(particula=particula):
                curta = "Luma " + particula + " Talvi"
                nomes = [curta, curta + " Miral"]
                self._conferir_ramos_separados(*nomes)
                self.assertEqual([p["nome"] for p in self._cartao_beta(nomes)["representantes"]], nomes)

    def test_assinatura_ambigua_independe_da_ordem(self):
        for curta in ("Luma Talvi", "Luma Zefira Talvi"):
            longas = [curta + " Miral", curta + " Nuvor"]
            for grupo in (longas, [curta] + longas):
                for ordem in (grupo, grupo[::-1]):
                    with self.subTest(ordem=ordem):
                        beta = self._cartao_beta(ordem, assinaturas=[curta])
                        esperados = ordem if curta in ordem else ordem + [curta]
                        self.assertEqual([p["nome"] for p in beta["representantes"]], esperados)
                        self.assertEqual([i["texto"].split(" · ")[0] for i in beta["ramos"][0]["itens"]], esperados)

    def test_cinquenta_assinaturas_da_mesma_procuradora(self):
        beta = self._cartao_beta(["Ana Silva"], assinaturas=["Ana Silva"] * 50)
        self.assertEqual([p["nome"] for p in beta["representantes"]], ["Ana Silva"])
        self.assertEqual(beta["ramos"][0]["itens"], [dict(texto="Ana Silva · aparece em: contestação", fonte=["P0"])])

    def test_prefixo_preserva_fontes_e_acrescenta_so_a_assinatura(self):
        import cronologia
        nome = "Luma Zefira Talvi de Miral"
        for inicial, fontes in [(False, ["R1", "K"]), (True, ["A1", "R1"])]:
            with self.subTest(inicial=inicial):
                base = caso_sintetico()
                base["mapa"]["elenco"].append(dict(nome=nome, nome_curto="Luma", tipo="pessoa",
                                                   papel="Advogada da Beta", polo="passivo"))
                if inicial:
                    base["blocos"][0]["texto"] = "Talvi de Miral"
                base["blocos"][1]["texto"] = nome
                base["blocos"].append(dict(id="K", peca=2, pagina=3, titulo=False,
                                           texto="LUMA ZEFIRA TALVI PROCURADORA FEDERAL"))
                beta = cronologia.montar(base)["quem"][1]
                self.assertEqual([p["nome"] for p in beta["representantes"]], [nome])
                onde = "petição inicial, contestação" if inicial else "contestação"
                self.assertEqual(beta["ramos"][0]["itens"], [dict(texto=nome + " · aparece em: " + onde, fonte=fontes)])

    def test_prefixo_ambiguo_com_sufixo_e_limite_do_cartao(self):
        curta = "Luma Zefira Talvi"
        nomes = [curta, curta + " Miral", curta + " Neto", "Tila Orvim"]
        for ordem in (nomes, nomes[::-1]):
            beta = self._cartao_beta(ordem)
            self.assertEqual([p["nome"] for p in beta["representantes"]], ordem)
            self.assertEqual([i["texto"] for i in beta["ramos"][0]["itens"]], ordem[:3])
            self.assertEqual(beta["ramos"][0]["mais"], 1)

    def test_diferencial_cartoes_contra_montagem_original(self):
        import autoria, cronologia, perguntas, quem
        curta = "Luma Zefira Talvi"
        longa = curta + " Miral"
        nomes = [curta, longa, curta + " Nuvor", "Tila Orvim", "Zina Firal"]
        for pessoas, assinatura, remover in [
            ([(curta, "Advogada da Beta"), (longa, "Signatária da Gama")], None, ()),
            ([(curta, "Advogada da Gama")], longa, ()),
            ([(longa, "Advogada da Gama")], curta, ()),
            ([(n, "Advogada da Beta") for n in nomes], curta, ()),
            ([(longa, "Advogada da Beta"), (longa, "Signatária da Beta")], curta, (curta, longa)),
            ([(curta, "Advogada da Beta"), (longa, "Advogada da Beta")], None, (curta,)),
        ]:
            for ordem in (pessoas, pessoas[::-1]):
                with self.subTest(ordem=ordem, assinatura=assinatura):
                    base = caso_sintetico()
                    elenco = base["mapa"]["elenco"]
                    autora, beta = elenco
                    gama = dict(beta, nome="Companhia Gama", nome_curto="Gama")
                    elenco.append(gama)
                    for k, (nome, papel) in enumerate(ordem):
                        elenco.append(dict(nome=nome, nome_curto=f"P{k}", tipo="pessoa", polo="passivo", papel=papel))
                    if assinatura:
                        base["blocos"].append(dict(id="K", peca=2, pagina=3, titulo=False,
                                                   texto=assinatura.upper() + " PROCURADORA FEDERAL"))
                    ctx = dict(plano=autoria.plano, nomes=cronologia.Nomes(elenco), rotulo_tipo=perguntas.ROTULO_TIPO,
                               marcos=[], autores={}, partes=dict(autor=[autora], reu=[beta, gama]), lado_de={})
                    # Sem o pós-processamento, montar produz exatamente os cartões originais.
                    with patch.object(quem, "_limpar_cartao", return_value=None):
                        esperado = quem.montar(base, ctx)
                    cartao = esperado[1]
                    if curta in remover:
                        i = [p["nome"] for p in cartao["representantes"]].index(curta)
                        cartao["representantes"].pop(i)
                        cartao["ramos"][0]["itens"].pop(i)
                    if longa in remover:
                        self.assertEqual(cartao["ramos"].pop()["verbo"], "teve documentos assinados por")
                    if assinatura and len(pessoas) == 1:
                        self.assertEqual([p["nome"] for p in cartao["representantes"]], [assinatura])
                    self.assertEqual(quem.montar(base, ctx), esperado)

    def test_orgao_numero_da_turma_colado_a_regiao(self):
        from revisao_documental import orgao_decisao
        p = dict(ordem=1, tipo="acordao_deste_processo", data="d")
        for trecho, n in [("11ª Turma", 11), ("ACÓRDÃO 7ª Turma", 7), ("EMENTA 7a Turma", 7), ("PROCESSO 7ª Turma", 7)]:
            with self.subTest(trecho=trecho):
                texto = "Tribunal Regional Federal da 1ª Região" + trecho
                self.assertEqual(orgao_decisao(dict(pecas=[p], blocos=[dict(peca=1, texto=texto)]), p), f"TRF1, {n}ª Turma")

    def test_turma_composta_e_precedente_no_corpo(self):
        from revisao_documental import orgao_decisao
        p = dict(ordem=1, tipo="acordao_deste_processo", data="d")
        for cabeca, corpo, esperado in [
            ("Décima-Primeira Turma", "", "TRF1, 11ª Turma"),
            ("Décima Terceira Turma", "", "TRF1, 13ª Turma"),
            ("Vigésima Primeira Turma", "", "TRF1, 21ª Turma"),
            ("Centésima Primeira Turma", "", "TRF1"),
            ("Centésima-Primeira Turma", "7ª Turma", "TRF1, 7ª Turma"),
            ("", "Cito o precedente da Quinta Turma do STJ. Decide a 7ª Turma deste Tribunal.", "TRF1, 7ª Turma"),
            ("", "Decide a Décima Primeira Turma.", "TRF1, 11ª Turma"),
            ("", "Cito a Quinta Turma do STJ.", "TRF1"),
            ("7a Turma", "Decide a 5ª Turma.", "TRF1, 7ª Turma"),
        ]:
            with self.subTest(cabeca=cabeca, corpo=corpo):
                textos = ["Tribunal Regional Federal da 1ª Região", "Relatório", "Voto", cabeca, corpo]
                base = dict(pecas=[p], blocos=[dict(peca=1, texto=t) for t in textos])
                self.assertEqual(orgao_decisao(base, p), esperado)

    def test_turma_do_precedente_na_ementa(self):
        from revisao_documental import orgao_decisao
        p = dict(ordem=1, tipo="acordao_deste_processo", data="01/01/2026")
        for meio, fim in [
            ("EMENTA. ADMINISTRATIVO. Precedente: REsp 1/DF, Rel. Min. Fulvo, Segunda Turma, DJe 1/1/2020.",
             "Decide a Décima Primeira Turma, por unanimidade, negar provimento à apelação."),
            ("EMENTA. Precedente da 2ª Turma do STJ.", "Decide a 11ª Turma, por unanimidade."),
            ("RELATÓRIO. A apelante cita julgado da Segunda Turma.", "Decide a 11ª Turma."),
        ]:
            with self.subTest(meio=meio):
                textos = ["PODER JUDICIÁRIO TRIBUNAL REGIONAL FEDERAL DA 1ª REGIÃO", "PROCESSO: 100", meio, "ACÓRDÃO", fim]
                base = dict(pecas=[p], blocos=[dict(peca=1, texto=t) for t in textos])
                self.assertEqual(orgao_decisao(base, p), "TRF1, 11ª Turma")

    def test_orgao_sem_data_nao_herda(self):
        from revisao_documental import orgao_decisao
        for data in (None, "", "  "):
            p = dict(ordem=1, tipo="acordao_deste_processo", data=data)
            irma = dict(p, ordem=2, orgao_decisor="TRF1, 7ª Turma")
            base = dict(pecas=[p, irma], blocos=[dict(peca=2, texto="Tribunal Regional Federal da 1ª Região")])
            self.assertIsNone(orgao_decisao(base, p))
            del irma["orgao_decisor"]
            self.assertIsNone(orgao_decisao(base, p))

    def test_orgao_decisor_da_irma_com_cabecalho_truncado(self):
        from revisao_documental import orgao_decisao
        p = dict(ordem=1, tipo="acordao_deste_processo", data="d")
        base = dict(pecas=[p, dict(p, ordem=2, orgao_decisor="TRF1, 7ª Turma")],
                    blocos=[dict(peca=1, texto="Voto"), dict(peca=2, texto="Tribunal Regional Federal da 1ª Regi")])
        self.assertEqual(orgao_decisao(base, p), "TRF1, 7ª Turma")

    def test_turma_por_extenso_antes_de_precedente(self):
        from revisao_documental import orgao_decisao
        p = dict(ordem=1, tipo="acordao_deste_processo", data="d")
        ordinais = ("Primeira", "Segunda", "Terceira", "Quarta", "Quinta", "Sexta", "Sétima", "Oitava",
                    "Nona", "Décima", "Décima Primeira", "Décima Segunda")
        for n, ordinal in enumerate(ordinais, 1):
            with self.subTest(ordinal=ordinal):
                texto = f"Tribunal Regional Federal da 1ª Região - {ordinal} Turma - precedente da 3ª Turma"
                base = dict(pecas=[p], blocos=[dict(peca=1, texto=texto)])
                self.assertEqual(orgao_decisao(base, p), f"TRF1, {n}ª Turma")

    def test_juizo_antes_do_numero_do_processo(self):
        import cronologia
        for marcador in ("Nº", "N°", "No."):
            with self.subTest(marcador=marcador):
                base = caso_sintetico()
                base["blocos"][-1]["texto"] = f"1ª Vara Federal de Brasília {marcador} DO PROCESSO: 10"
                self.assertEqual(cronologia.montar(base)["juizo"], "1ª Vara Federal de Brasília")

    def test_juizo_antes_de_delimitador(self):
        import cronologia
        for trecho in (" (PROCESSO Nº 10)", ", [PROCESSO Nº 10]", ". - {PROCESSO Nº 10}"):
            with self.subTest(trecho=trecho):
                base = caso_sintetico()
                base["blocos"][-1]["texto"] = "1ª Vara Federal de Brasília" + trecho
                self.assertEqual(cronologia.montar(base)["juizo"], "1ª Vara Federal de Brasília")

    def test_juizo_do_elenco_e_da_sentenca(self):
        import cronologia
        for marcador in ("PROCESSO Nº 1", "AUTOS Nº 10", "IMPETRANTE: Luma", "IMPETRADO", "EXEQUENTE", "EXECUTADO",
                         "APELANTE", "APELADO", "AGRAVANTE", "AGRAVADO", "RECORRENTE", "RECORRIDO"):
            for elenco in (True, False):
                with self.subTest(elenco=elenco, marcador=marcador):
                    base = caso_sintetico()
                    nome = ("7ª" if elenco else "11ª") + " Vara Federal de Brasília"
                    texto = nome + " " + marcador
                    if elenco:
                        base["mapa"]["elenco"].append(dict(nome=texto, nome_curto="Vara", tipo="organização",
                                                           polo="juízo", papel="Juízo"))
                    else:
                        base["blocos"][-1]["texto"] = texto
                    self.assertEqual(cronologia.montar(base)["juizo"], nome)

    def test_juizo_da_sjdf_antes_da_sentenca(self):
        import cronologia
        base = caso_sintetico()
        base["blocos"][-1]["texto"] = "17ª Vara Federal Cível da SJDF SENTENÇA: TIPO A PROCESSO: 0000000-00.2099.0.00.0000"
        self.assertEqual(cronologia.montar(base)["juizo"], "17ª Vara Federal Cível da SJDF")

    def test_acordao_nao_inverte_decisao(self):
        import revisao_documental, cronologia
        base = caso_sintetico()
        base["pecas"][-1].update(tipo="acordao_deste_processo", nome="Acórdão")
        base["blocos"][-1]["texto"] = "5. A restrição imposta é indevida. Dou provimento ao recurso da autora."
        q = base["mapa"]["questoes"][0]
        q.update(rotulo="Riscos da manipulação", na_decisao_jev="a favor de quem responde",
                 na_decisao_jev_prob=.99)
        revisao_documental.normalizar_posicoes(base, base["mapa"])
        revisao_documental.preparar(base)
        self.assertEqual(q["na_decisao"], "a favor de quem pede")
        self.assertEqual(q["blocos_decisao"], ["IMG:4:7"])
        item = cronologia.montar(base)["atos"][0]["questoes"][0]
        self.assertEqual((item["marca"], item["conferir"]), ("autor", True))

    def test_anexo_sinalizado_sem_reescrever_decisao(self):
        import cronologia
        base = caso_sintetico()
        base["pecas"][-1].update(tipo="acordao_deste_processo", nome="Anexo - Acórdão")
        dados = cronologia.montar(base)
        item = dados["atos"][0]["questoes"][0]
        self.assertEqual((item["marca"], item["conferir"]), ("autor", True))
        self.assertTrue(any("peça 4 citada como decisão" in a for a in dados["avisos"]))

    def test_defesa_oposta_preservada(self):
        import revisao_documental
        base = caso_sintetico()
        q = revisao_documental.normalizar_posicoes(base, base["mapa"])["questoes"][0]
        self.assertEqual(q["autor"]["texto"], "A cobrança é proibida")
        self.assertEqual(q["reu"]["texto"], "Não há proibição de cobrança")

    def test_prescricao_por_pretensao_e_fundamento(self):
        import revisao_documental
        base = caso_sintetico()
        q = dict(id="Q1a", rotulo="Prescrição", texto="O prazo expirou?", pai="Q1", blocos=["A1"])
        for diferenca in [dict(pai="Q2", blocos=["A2"]), dict(pai="Q2"), dict(blocos=["A2"]),
                          dict(texto="Houve interrupção?"), {}]:
            with self.subTest(diferenca=diferenca):
                base["mapa"]["questoes"] = [q, q | {"id": "Q2a"} | diferenca]
                base["mapa"]["bloco_questao"] = {"A1": "Q2a"}
                revisao_documental.reconciliar_decisoes(base)
                self.assertEqual(len(base["mapa"]["questoes"]), 2 if diferenca else 1)
                self.assertEqual(base["mapa"]["bloco_questao"]["A1"], "Q2a" if diferenca else "Q1a")

    def test_prescricao_ids_separados_por_pai(self):
        import ids_estaveis
        pais = [dict(id="Q1", texto="Reembolso", blocos=["B1"]), dict(id="Q2", texto="Entrega", blocos=["B2"])]
        pontos = [dict(id=p["id"] + "a", pai=p["id"], texto="O prazo expirou?", rotulo="Prescrição",
                       blocos=["B3"]) for p in pais]
        base = dict(execucao=dict(arquivos=[]), pecas=[], blocos=[], mapa=dict(questoes=pais + pontos))
        ids_estaveis.estabilizar_base(base)
        qs = base["mapa"]["questoes"]
        self.assertNotEqual(qs[2]["id"], qs[3]["id"])
        self.assertEqual([q["pai"] for q in qs[2:]], [q["id"] for q in qs[:2]])
        ids_estaveis.estabilizar_base(base)
        self.assertEqual([q["id"] for q in base["mapa"]["questoes"]], [q["id"] for q in qs])

    def test_fonte_digitalizada_com_id_estavel(self):
        import cronologia, fechamento
        base = caso_sintetico()
        ident = "IMG_" + "f" * 64
        base["imagens"][0]["id"] = ident
        caso = base["mapa"]["caso"]
        caso["blocos"] = [ident]
        for q in base["mapa"]["questoes"]:
            q["blocos_decisao"] = [ident]
        self.assertEqual(fechamento.validar(base, dict(caso=caso, resumo=dict(texto="Cobrança", blocos=[ident]))), [])
        dados = cronologia.montar(base)
        self.assertEqual(dados["atos"][0]["questoes"][0]["fonte_juizo"], [ident])
        self.assertEqual(dados["fontes"][ident]["tipo"], "Página digitalizada")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=SCRIPTS.parent.parent)
        self.addCleanup(tmp.cleanup)
        self.pasta = Path(tmp.name)
        self.arquivo = self.pasta / "config privada" / "teste.env"
        ambiente = patch.dict(os.environ, MAPA_CHAVE_ARQUIVO=str(self.arquivo))
        ambiente.start()
        self.addCleanup(ambiente.stop)

    def test_modulos_isolados(self):
        for arquivo in SCRIPTS.glob("*.py"):
            with self.subTest(modulo=arquivo.stem):
                texto = arquivo.read_text(encoding="utf-8")
                ast.parse(texto, feature_version=(3, 10))
                self.assertEqual(Path(importlib.import_module(arquivo.stem).__file__), arquivo)
                self.assertNotRegex(texto, r"(?:/root/|/Users/|/home/|[A-Z]:\\Users\\)")

    def test_chave(self):
        self.arquivo.parent.mkdir()
        modo = self.arquivo.parent.stat().st_mode
        self.assertEqual(chave.garantir_arquivo(), (self.arquivo, True))
        self.assertEqual(self.arquivo.parent.stat().st_mode, modo)
        self.assertIsNone(chave.obter_chave()[0])
        if os.name != "nt":
            self.assertEqual(stat.S_IMODE(self.arquivo.stat().st_mode), 0o600)
        for valor in ("ts_sua_chave_aqui", "YOUR_API_KEY_HERE", "changeme", "xxx"):
            self.arquivo.write_text("TYPESAFE_API_KEY=" + valor, encoding="utf-8")
            self.assertIsNone(chave.obter_chave()[0])
        self.arquivo.write_text(f'export TYPESAFE_API_KEY="{SEGREDO}"', encoding="utf-8-sig")
        info = chave.configurar(abrir=False)
        self.assertEqual(chave.obter_chave(), (SEGREDO, str(self.arquivo)))
        self.assertFalse(info["criado"])
        self.assertEqual(info["mascara"], "***9876")
        self.assertNotIn(SEGREDO, str(info))

    def test_cli_fora_do_projeto(self):
        def rodar(*args):
            p = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(SCRIPTS / "cli.py"), *args],
                               cwd=self.pasta, capture_output=True, encoding="utf-8", timeout=20)
            self.assertNotIn(SEGREDO, p.stdout + p.stderr)
            return p.returncode, json.loads(p.stdout)
        self.assertFalse(SCRIPTS.is_relative_to(RAIZ))
        self.assertFalse(self.pasta.is_relative_to(RAIZ))
        status, diagnostico = rodar("diagnosticar")
        self.assertEqual(status, 1)
        self.assertEqual(diagnostico["chave_typesafe"]["origem"], "não configurada")
        status, info = rodar("configurar-chave", "--sem-abrir")
        self.assertEqual(status, 0)
        self.assertEqual(info["origem"], "não configurada")
        self.assertIn("TYPESAFE_API_KEY=", info["orientacao"])
        self.assertNotIn("cli.py", info["orientacao"])
        self.assertFalse(info["aberto_automaticamente"])
        self.assertEqual(info["arquivo"], str(self.arquivo))
        self.arquivo.write_text("TYPESAFE_API_KEY=" + SEGREDO, encoding="utf-8")
        status, info = rodar("diagnosticar")
        self.assertEqual(status, 0, info)
        self.assertTrue(info["pronto"])
        self.assertEqual(info["chave_typesafe"]["mascara"], "***9876")
        self.assertEqual(rodar("configurar-chave", "--sem-abrir")[1]["mascara"], "***9876")

    def test_jev_cache_e_recuperacao(self):
        os.environ["TYPESAFE_API_KEY"] = SEGREDO
        def erro(codigo, cab=None):
            return urllib.error.HTTPError("https://teste.invalid", codigo, "erro", cab, io.BytesIO(SEGREDO.encode()))
        def sucesso():
            return io.BytesIO(b'{"answers":{"a":{"noul":0.7}},"usage":{"input_tokens":50}}')
        perguntas = {"a": {"type": "noul"}}
        with patch("urllib.request.urlopen", side_effect=[erro(429, {"Retry-After": "3"}), erro(503),
                                                        sucesso(), sucesso(), erro(400)]) as abrir, patch("time.sleep") as espera:
            jevx.configurar(self.pasta, "A")
            self.assertEqual(jevx.lote(perguntas), jevx.lote(perguntas))
            self.assertEqual(espera.call_args_list, [call(3.0), call(4.0)])
            self.assertEqual(abrir.call_count, 3)
            self.assertEqual(jevx.resumo()["chamadas_cache"], 1)
            cache, = (self.pasta / "cache-decisao").glob("cache-*.json")
            self.assertRegex(cache.name, r"^cache-[0-9a-f]{64}\.json$")
            cache.rename(cache.with_name(cache.name.replace("cache-", "ts-")))
            jevx.lote(perguntas)
            self.assertEqual(abrir.call_count, 3)
            self.assertEqual(jevx.resumo()["chamadas_cache"], 2)
            jevx.configurar(self.pasta, "B")
            self.assertEqual(jevx.caracteres_enviados, 0)
            jevx.lote(perguntas)
            self.assertEqual(abrir.call_count, 4)
            self.assertEqual(jevx.resumo()["input_tokens"], 50)
            with self.assertRaises(jevx.ErroJev) as erro_api:
                jevx.lote(perguntas, state="outro")
            self.assertNotIn(SEGREDO, str(erro_api.exception))
            self.assertEqual(abrir.call_count, 5)
        for arq in self.pasta.rglob("*"):
            if arq.is_file():
                self.assertNotIn(SEGREDO, arq.read_text(encoding="utf-8"))

    def test_imagem_erros_operacionais(self):
        imagem = self.pasta / "pagina.png"
        imagem.write_bytes(b"teste")
        pag = dict(arquivo="autos.pdf", pagina=1, em_imagem=True, imagem=str(imagem))
        pecas = [dict(ordem=1, paginas=[pag])]
        jevx.configurar(self.pasta, "Alfa")
        with self.assertRaises(jevx.ErroChaveAusente):
            cli._ler_imagens(pecas, self.pasta)
        os.environ["TYPESAFE_API_KEY"] = SEGREDO

        def http(status, msg=b"erro"):
            return urllib.error.HTTPError("https://teste.invalid", status, "erro", {}, io.BytesIO(msg))

        erros = [http(n) for n in (400, 401, 402, 403, 429, 500, 503)]
        erros += [http(400, b"invalid image request"), http(500, b"invalid image format"), urllib.error.URLError("rede")]
        for erro in erros:
            with self.subTest(erro=erro), patch("time.sleep"), patch("urllib.request.urlopen", side_effect=erro):
                with self.assertRaises(jevx.ErroJev):
                    cli._ler_imagens(pecas, self.pasta)
                self.assertFalse(pag.get("lida"))
        with patch("urllib.request.urlopen", side_effect=http(422, b"invalid image format")):
            self.assertTrue(cli._ler_imagens(pecas, self.pasta)[0]["ilegivel"])

    def test_autoria_pela_capa(self):
        import autoria
        capa = ("Partes\nEmpresa Alfa (AUTORA)\nAutarquia Beta - ATB (RÉ)\nDocumentos\n"
                "123456 Nota técnica ATB\n123457 Empresa Alfa e Autarquia Beta - ATB")
        pecas = [dict(ordem=n, tratamento="argumento", id_pje=str(123455+n)) for n in (1, 2)]
        autoria.recuperar_polos(pecas, [], capa, "")
        self.assertEqual(pecas[0]["polo"], "Polo passivo")
        self.assertFalse(pecas[1].get("polo"))

    def test_prenome_de_pessoa_no_fato(self):
        import autoria

        def participante(nome, curto, polo, tipo):
            return dict(nome=nome, nome_curto=curto, papel="Parte", polo=polo, tipo=tipo)

        autora = participante("Odete Brancalion Furtado", "Furtado", "ativo", "pessoa")
        re = participante("Operadora Vitralis Saúde S.A.", "Vitralis", "passivo", "organização")
        elenco = [autora, re, participante("Teodoro Quaresma Lins", "Quaresma", "juízo", "pessoa")]
        fato = "Odete passa a ser beneficiária do plano Vitralis."
        self.assertIs(autoria.primeiro_citado(fato, elenco, prenome=True), autora)
        self.assertIs(autoria.primeiro_citado(fato, elenco, inicio=4, prenome=True), autora)
        self.assertIs(autoria.primeiro_citado(fato, elenco), re)   # sem a opção, a regra anterior continua
        self.assertIsNone(autoria.primeiro_citado("Odetes e Odeteana assinam.", elenco, prenome=True))
        # Prenome repetido entre pessoas do elenco não identifica ninguém sozinho.
        homonima = participante("Odete Marcondes Vilar", "Vilar", "passivo", "pessoa")
        self.assertIs(autoria.primeiro_citado(fato, elenco + [homonima], prenome=True), re)
        self.assertIs(autoria.primeiro_citado("Odete Brancalion Furtado contrata a Vitralis.", elenco + [homonima],
                                              prenome=True), autora)
        # Organização não é reconhecida pela primeira palavra do nome.
        self.assertIs(autoria.primeiro_citado("Operadora nega cobertura a Furtado.", elenco, prenome=True), autora)

    def test_prenome_minusculo_ou_em_toponimo_nao_cita_a_pessoa(self):
        import autoria
        clara = dict(nome="Clara Nunes Bastos", nome_curto="Bastos", papel="Autora", polo="ativo", tipo="pessoa")
        paulo = dict(nome="Paulo Mendes Rocha", nome_curto="Rocha", papel="Juiz", polo="juízo", tipo="pessoa")
        beta = dict(nome="Autarquia Beta", nome_curto="Beta", papel="Ré", polo="passivo", tipo="organização")
        elenco = [clara, paulo, beta]
        for texto, esperado in [
            ("O juízo determina, de forma clara, que a Autarquia Beta cumpra a ordem.", beta),
            ("A Seção Judiciária de São Paulo intima a Autarquia Beta.", beta),
            ("A Vara de SÃO PAULO e a Santa Clara intimam a Autarquia Beta.", beta),
            ("De forma clara, Clara pede à Autarquia Beta.", clara),
            ("Após a audiência, Paulo intima a Autarquia Beta.", paulo),
            ("Em 1º/2/2026, ação de Clara contra a Autarquia Beta.", clara),
        ]:
            with self.subTest(texto=texto):
                self.assertIs(autoria.primeiro_citado(texto, elenco, prenome=True), esperado)
        # A posição do prenome é comparável à dos demais nomes, mesmo com caracteres que somem no texto plano.
        self.assertIs(autoria.primeiro_citado("Nº 1ºªº Clara", elenco, inicio=4, prenome=True), clara)
        self.assertIsNone(autoria.primeiro_citado("Nº 1ºªº Clara", elenco, inicio=3, prenome=True))

    def test_turma_do_julgamento_depois_do_rotulo_da_ementa(self):
        from revisao_documental import orgao_decisao
        p = dict(ordem=1, tipo="acordao_deste_processo", data="01/01/2026")
        for textos, esperado in [
            (["TRIBUNAL REGIONAL FEDERAL DA 1ª REGIÃO", "EMENTA. ADMINISTRATIVO. Apelação desprovida.", "ACÓRDÃO",
              "Decide a Sexta Turma, por unanimidade, negar provimento."], "TRF1, 6ª Turma"),
            (["TRIBUNAL REGIONAL FEDERAL DA 1ª REGIÃO", "EMENTA. TRIBUTÁRIO. Recurso provido.",
              "ACÓRDÃO Decide a 8ª Turma, por unanimidade, dar provimento."], "TRF1, 8ª Turma"),
            (["TRIBUNAL REGIONAL FEDERAL DA 1ª REGIÃO", "EMENTA. Precedente: REsp 1, Segunda Turma.", "ACÓRDÃO",
              "Decidem a Quarta Turma, por unanimidade."], "TRF1, 4ª Turma"),
            (["TRIBUNAL REGIONAL FEDERAL DA 1ª REGIÃO", "EMENTA. Precedente: REsp 1, Segunda Turma.", "ACÓRDÃO",
              "Decide a Turma, por unanimidade."], "TRF1"),
        ]:
            with self.subTest(textos=textos):
                base = dict(pecas=[p], blocos=[dict(peca=1, texto=t) for t in textos])
                self.assertEqual(orgao_decisao(base, p), esperado)

    def test_requerente_com_papel_recursal_nao_e_sempre_o_autor(self):
        import cronologia
        recursal = "Partes\nAUTARQUIA BETA (APELANTE)\nEMPRESA ALFA LTDA. (APELADO)\n\nDocumentos\n"
        for capa, papeis, lado in [
            ("", None, "autor"),
            (recursal, None, "outro"),
            ("", ("Autora e apelada", "Ré e apelante"), "outro"),
            ("Partes\nAUTARQUIA BETA (REQUERENTE)\nEMPRESA ALFA LTDA. (APELADO)\n\nDocumentos\n", None, "reu"),
        ]:
            with self.subTest(capa=capa, papeis=papeis):
                base = self._caso_com_recurso()
                base["capa"] = capa
                if papeis:
                    base["mapa"]["elenco"][0]["papel"], base["mapa"]["elenco"][1]["papel"] = papeis
                base["mapa"]["fatos"][0].update(texto="A requerente pede efeito suspensivo à apelação.", chave=False)
                ato = next(a for a in cronologia.montar(base)["atos"] if a["id"] == "F9")
                self.assertEqual(ato["lado"], lado)

    def test_quem_vinculo_e_areas(self):
        import autoria, cronologia, quem

        def participante(nome, papel, polo="outro", tipo="organização"):
            return dict(nome=nome, nome_curto=nome, papel=papel, polo=polo, tipo=tipo)

        autora = participante("Empresa Alfa", "Autora", "ativo")
        re = participante("Autarquia Beta", "Ré", "passivo")
        elenco = [autora, re,
                  participante("Ana", "Advogada da Empresa Alfa; formulou consultas à Autarquia Beta", "outro", "pessoa"),
                  participante("Lia", "Procuradora da Autarquia Beta em ação da Empresa Alfa", "passivo", "pessoa"),
                  participante("Leo", "Advogado da Autarquia Beta", "ativo", "pessoa"),
                  participante("Setor Beta", "Área da Autarquia Beta", "passivo"),
                  participante("Setor", "Área da Empresa Alfa", "passivo")]
        elenco += [participante(nome, "Julgou recurso da Empresa Alfa")
                   for nome in ("STJ", "STF", "TRF1", "TJSP", "17ª Vara", "Juízo")]
        autoria.normalizar_elenco(elenco)
        base = dict(mapa=dict(elenco=elenco, pedidos=[]), pecas=[], blocos=[])
        ctx = dict(plano=autoria.plano, nomes=cronologia.Nomes(elenco), rotulo_tipo={}, marcos=[],
                   partes=dict(autor=[autora], reu=[re]), lado_de={e["nome"]: "outro" for e in elenco})
        a, r = quem.montar(base, ctx)
        self.assertEqual([p["nome"] for p in a["representantes"]], ["Ana"])
        self.assertEqual([p["nome"] for p in r["representantes"]], ["Lia"])
        self.assertFalse(any(x["verbo"] == "tem como áreas" for x in a["ramos"]))
        self.assertEqual([i["texto"] for x in r["ramos"] if x["verbo"] == "tem como áreas" for i in x["itens"]], ["Setor Beta"])

    def test_decisao_corrigida(self):
        import cronologia, revisao_documental
        q = dict(id="Q1a", texto="Prazo de decadência", na_decisao="não decidida",
                 na_decisao_jev="a favor de quem pede", na_decisao_jev_prob=.99,
                 blocos_decisao=["B1"], decisao_peca=1)
        b = dict(id="B1", peca=1, texto="Afasto a decadência.")
        p = dict(ordem=1, tratamento="decisão", tipo="sentenca", polo="Interno")
        base = dict(mapa=dict(questoes=[q], elenco=[], conferir=[], lacunas=[]), blocos=[b], pecas=[p])
        def decisao(x):
            return cronologia.decisao_da_questao(x, {"B1": b}, {1: p})
        self.assertEqual(decisao(q), ("não decidida", ["B1"], True))
        cli.gravar_json(self.pasta / "correcoes.json", [dict(id="Q1a", campo="na_decisao", valor="não tratada")])
        corrigida = revisao_documental.preparar(cli._com_correcoes(self.pasta, base))["mapa"]["questoes"][0]
        self.assertEqual(decisao(corrigida), ("não tratada", ["B1"], False))
        self.assertEqual(corrigida["na_decisao_jev_prob"], .99)

    def test_sem_segundo(self):
        from cronologia import _sem_segundo
        self.assertEqual(_sem_segundo("A autora pediu; segundo a ré,  faltou prova."), "A autora pediu; faltou prova.")
        self.assertEqual(_sem_segundo("Segundo Alfa, ela  possui licença."), "Alfa possui licença.")

    def test_prefixos_e_apelidos(self):
        import ids_estaveis
        b, q, p, a = ("B_" + "7" * 64, "Q_" + "1" * 64, "PED_" + "2" * 64, "A_" + "3" * 64)
        base = {"blocos": [{"id": b}], "identidades": {"aliases": {
            "questoes": {"Q1": q}, "pedidos": {"PED2": p}, "atos": {"A15": a}}}}
        entrada = [{"id": "PED2", "campo": "pretensao", "valor": "Q1"},
                   {"id": p[:12], "campo": "pretensao", "valor": q[:10]},
                   {"questao": q[:10], "ato": "A15"}, {"id": "Q1", "campo": "blocos", "valor": [b[:10]]}]
        saida = ids_estaveis.converter_correcoes(entrada, base)
        self.assertEqual(saida[:2], [{"id": p, "campo": "pretensao", "valor": q}] * 2)
        self.assertEqual(saida[2], {"questao": q, "ato": a})
        self.assertEqual(saida[3]["valor"], [b])
        itens = {"questoes": [{"id": "Q1"}, {"id": "Q1a", "pai": q[:10]}],
                 "pedidos_descartados": {b[:10]: "motivo"}, "texto": b[:10], "pedido": p[:12]}
        convertido = ids_estaveis.converter_itens(itens, base)
        self.assertEqual(convertido["questoes"][1]["pai"], "Q1")
        self.assertEqual(convertido["pedidos_descartados"], {b: "motivo"})
        self.assertEqual(convertido["texto"], b[:10])
        self.assertEqual(convertido["pedido"], p)
        base["blocos"].append({"id": b[:-1] + "8"})
        with self.assertRaisesRegex(ValueError, "ambíguo"):
            ids_estaveis.converter_itens(itens, base)

    def separar(self, entrada):
        paginas, _ = leitura.paginas_de(entrada, self.pasta / "img")
        _, pecas = leitura.separar_pecas(paginas)
        blocos = leitura.blocos_das_pecas(pecas)
        self.assertTrue(blocos)
        self.assertFalse(leitura.conferir_literal(blocos, pecas))
        self.assertEqual(len({b["id"] for b in blocos}), len(blocos))
        self.assertEqual(len({b["peca_id"] for b in blocos}), len(pecas))
        return pecas, blocos

    def texto(self, *paginas):
        entrada = self.pasta / "autos.txt"
        entrada.write_text("\f".join(paginas), encoding="utf-8")
        return self.separar(entrada)

    def test_pje_pdf_dois_extratores(self):
        arq = self.pasta / "autos.pdf"
        with pymupdf.open() as doc:
            for texto in ("Documento id 123456789 - Inicial\nA empresa requer a entrega do produto originalmente contratado.",
                          "Num. 123456789 - Pág. 2", "Documento id 987654321 - Sentença\nJulgo procedente o pedido de entrega na forma do contrato."):
                doc.new_page().insert_text((40, 40), texto)
            doc.save(arq)
        extratores = [True, False] if leitura.extrator_pdf_disponivel() == "poppler" else [False]
        for poppler in extratores:
            with self.subTest(poppler=poppler), contextlib.ExitStack() as contexto:
                if poppler:
                    contexto.enter_context(patch.object(leitura, "_pymupdf", side_effect=AssertionError("Falha no Poppler")))
                else:
                    contexto.enter_context(patch.object(leitura, "_usar_poppler", return_value=False))
                self.assertEqual(leitura.validar_entrada(arq), [])
                pecas, blocos = self.separar(arq)
                self.assertEqual([p["id_pje"] for p in pecas], ["123456789", "987654321"])
                self.assertEqual(len(pecas[0]["paginas"]), 2)
                self.assertTrue(Path(pecas[0]["paginas"][1]["imagem"]).is_file())
                self.assertNotIn("Documento id", str(blocos))

    def test_poppler_com_erro(self):
        arq = self.pasta / "falha.pdf"
        with pymupdf.open() as doc:
            doc.new_page().insert_text((40, 40), "Texto recuperado pelo extrator alternativo.")
            doc.save(arq)
        erro = subprocess.CalledProcessError(1, "pdftotext")
        with patch.object(leitura, "_usar_poppler", return_value=True), \
                patch.object(leitura, "_total_paginas", return_value=1), \
                patch("subprocess.run", side_effect=erro):
            textos = leitura._texto_das_paginas(arq)
        self.assertIn("Texto recuperado", textos[0])

    def test_pje_capa(self):
        pecas, _ = self.texto("Documentos\n123456789 02/01/2026 13:00 Inicial    Polo ativo",
                             "Requer a entrega.\nNum. 123456789 - Pág. 1")
        self.assertEqual((pecas[0]["data"], pecas[0]["polo"]), ("02/01/2026", "Polo ativo"))

    def test_esaj(self):
        pecas, blocos = self.texto("fls. 1\nPETIÇÃO INICIAL\nA empresa requer a entrega.\nEste documento é cópia do original, assinado digitalmente, protocolado em 01/02/2026",
                                  "fls. 2\nA entrega consta do contrato.",
                                  "fls. 3\nSENTENÇA\nJulgo procedente o pedido.\nEste documento é cópia do original, assinado digitalmente, liberado nos autos em 03/04/2026")
        self.assertEqual([p["data"] for p in pecas], ["01/02/2026", "03/04/2026"])
        self.assertNotRegex(str(blocos), "fls[.]|cópia do original")

    def test_eproc(self):
        pecas, blocos = self.texto("Processo 123, Evento 1, INIC1, Página 1\nPedido de entrega.",
                                  "Evento 1, INIC1, Página 2\nA autora juntou o contrato.",
                                  "Evento 1, CONTR2, Página 1\nInstrumento particular.",
                                  "Evento 2, SENT1, Página 1\nJulgo procedente o pedido.")
        self.assertEqual([len(p["paginas"]) for p in pecas], [2, 1, 1])
        self.assertNotIn("Evento", str(blocos))

    def test_compilado_e_literal(self):
        pecas, blocos = self.texto("PETIÇÃO INICIAL\nA autora pede", "a entrega. Outro trecho.",
                                  "CONTESTAÇÃO\nA parte ré se opõe.", "SENTENÇA\nJulgo o pedido.")
        self.assertEqual(len(pecas), 3)
        self.assertIn("pede a entrega.", blocos[0]["texto"])
        for texto in ("Outro trecho.", "autora entrega.", "A autora inventou o pedido."):
            adulterado = blocos[0] | {"texto": texto}
            self.assertEqual(leitura.conferir_literal([adulterado], pecas), [blocos[0]["id"]])

    def test_timbre_acima_da_certificacao_pje(self):
        timbre = "ALFA ADVOGADOS · Rua Exemplo, nº 1 · Cidade/UF"
        corpo = ["A autora contratou o plano.\nEstá em dia com as mensalidades.\nE cumpriu todas as",
                 "carências do contrato.\nRequer a cobertura.\nJuntou o laudo.",
                 "O médico prescreveu o tratamento.\nA ré negou a cobertura.\nNão houve resposta.",
                 "Pede a procedência.\nPede a tutela de urgência.\nNestes termos."]
        paginas = ["Documentos\n123456789 02/01/2026 13:00 Inicial    Polo ativo"]
        for n, texto in enumerate(corpo, 1):
            paginas.append(f"{texto}\n{timbre}\nAssinado eletronicamente por: Ana Exemplo - 02/01/2026 13:00:00\n"
                           f"https://pje.exemplo.jus.br/consulta\nNúmero do documento: 26010213000000000123456789\n"
                           f"Num. 123456789 - Pág. {n}")
        pecas, blocos = self.texto(*paginas)
        self.assertEqual(len(pecas[0]["paginas"]), 4)
        self.assertNotIn("ADVOGADOS", str(blocos))
        self.assertIn("E cumpriu todas as carências do contrato.", blocos[0]["texto"])

    def test_frase_repetida_nas_bordas_nao_e_timbre(self):
        corpo = ["LAUDO PERICIAL\nQuesito 1: O autor está incapaz?\nResposta: Não.\nQuesito 2: Há nexo causal?\nResposta: Sim.",
                 "Quesito 3: A doença é anterior?\nResposta: Não.\nQuesito 4: Há sequela?\nResposta: Sim.",
                 "Quesito 5: Precisa de cirurgia?\nResposta: Não.\nQuesito 6: Pode trabalhar?\nResposta: Sim.",
                 "Quesito 7: Há redução da capacidade?\nResposta: Sim.\nBrasília, 2 de janeiro de 2026.\nPerito"]
        aviso = "Este texto não substitui o publicado no Diário Oficial."
        paginas = ["Documentos\n123456789 02/01/2026 13:00 Laudo    Outros participantes"]
        for n, texto in enumerate(corpo, 1):
            paginas.append(f"Documento id 123456789 - Laudo\n{texto}\n{aviso}\nAssinado eletronicamente por: Ana Exemplo - 02/01/2026 13:00:00\n"
                           f"https://pje.exemplo.jus.br/consulta\nNúmero do documento: 26010213000000000123456789\n"
                           f"Num. 123456789 - Pág. {n}")
        pecas, blocos = self.texto(*paginas)
        self.assertEqual(len(pecas[0]["paginas"]), 4)
        self.assertEqual(sum(b["texto"].count("Resposta: Sim.") for b in blocos), 4)
        self.assertNotIn("Diário Oficial", str(blocos))

    def test_pasta_com_homonimos(self):
        for nome in ("contrato", "aditivo"):
            sub = self.pasta / nome
            sub.mkdir()
            (sub / "parte.md").write_text(f"Texto do {nome}.", encoding="utf-8")
        pecas, _ = self.separar(self.pasta)
        self.assertEqual([p["arquivo"] for p in pecas], ["aditivo/parte.md", "contrato/parte.md"])

    def test_fluxo_com_respostas_simuladas(self):
        def responder(req, **kwargs):
            respostas = {}
            for k, q in json.loads(req.data)["questions"].items():
                if q["type"] == "choice":
                    opcao = next(iter(q["criteria"]))
                    respostas[k] = {"choice": opcao, "probabilities": {x: float(x == opcao) for x in q["criteria"]}}
                else:
                    respostas[k] = {"noul": 0.1}
            return io.BytesIO(json.dumps({"answers": respostas, "usage": {"input_tokens": 1000}}).encode())
        os.environ["TYPESAFE_API_KEY"] = SEGREDO
        entrada = self.pasta / "0000000-00.2026.0.00.0000.txt"
        entrada.write_text("PETIÇÃO INICIAL\nA empresa Alfa requer a entrega do produto na forma do contrato.", encoding="utf-8")
        caso = self.pasta / "saida"
        with patch("urllib.request.urlopen", side_effect=responder), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["ler", str(entrada), "--saida", str(caso), "--direto"]), 0)
            self.assertEqual(cli.main(["dossie", str(caso)]), 0)
            self.assertIn("cli.py fechar", (caso / "dossie.md").read_text(encoding="utf-8"))
            base = cli.ler_json(caso / "base.json")
            ids = [base["blocos"][0]["id"][:10]]
            self.assertEqual(base["execucao"]["caso_id"], entrada.stem)
            leitura_uso = base["execucao"]["uso_decisao"]
            self.assertGreater(leitura_uso["input_tokens"], 0)
            cli.gravar_json(caso / "itens.json", {
                "resumo": {"texto": "Alfa pede a entrega.", "blocos": ids},
                "caso": {"pergunta": "O produto será entregue?", "resposta": "Ainda sem resposta.", "blocos": ids},
                "elenco": [{"nome": "Alfa", "nome_curto": "Alfa", "tipo": "organização", "papel": "autora"}],
            })
            self.assertEqual(cli.main(["fechar", str(caso)]), 0)
            self.assertEqual(cli.main(["gerar", str(caso), "--sem-pdf"]), 0)
            self.assertTrue((caso / "pagina.json").is_file())
            relatorio = cli.ler_json(caso / "relatorio.json")
            self.assertEqual(relatorio["caso"], entrada.stem)
            uso = relatorio["uso_jev"]
            self.assertEqual(uso["caso"], entrada.stem)
            self.assertGreater(uso["input_tokens"], leitura_uso["input_tokens"])
            self.assertEqual(uso["input_tokens"], 1000 * uso["chamadas_api"])
            self.assertAlmostEqual(uso["custo_usd"], uso["input_tokens"] * jevx.PRECO_POR_TOKEN)


    def test_instalar(self):
        env = dict(os.environ, HOME=str(self.pasta), USERPROFILE=str(self.pasta), PYTHONUTF8="1")
        if os.name == "nt":
            comando = ["powershell.exe", "-NoProfile", "-File", str(RAIZ / "instalar.ps1"), "-SemAbrir"]
        else:
            comando = [str(RAIZ / "instalar.sh"), "--sem-abrir"]
        for _ in range(2):
            r = subprocess.run(comando, env=env, cwd=self.pasta, capture_output=True, encoding="utf-8", timeout=30)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn('"extrator_pdf"', r.stdout)
            self.assertIn('"navegador_pdf"', r.stdout)
            self.assertNotIn(SEGREDO, r.stdout + r.stderr)
            for nome in (".claude", ".agents"):
                destino = self.pasta / nome / "skills/court-record-map"
                for arq in ("SKILL.md", "scripts/cli.py", "assets/fontes/Archivo_normal.woff2",
                            "assets/fontes/NOTICE.txt", "assets/fontes/OFL.txt"):
                    self.assertEqual((SKILL / arq).read_bytes(), (destino / arq).read_bytes())
            self.arquivo.write_text("TYPESAFE_API_KEY=" + SEGREDO, encoding="utf-8")
        self.assertIn("***9876", r.stdout)

    def test_fonte_ausente_nao_cria_link_quebrado(self):
        html = '<p data-f="inexistente" data-t="Título">Item sem referência</p>'
        imp, n = pdf.montar_html_pdf(html, {"fontes": {}})
        self.assertEqual(n, 0)
        self.assertNotIn('href="#s-', imp)
        self.assertIn("Item sem referência", imp)

    def verificar_beck(self, html):
        teste = self.pasta / "geometria.html"
        teste.write_text(html.replace("</body>", """
<script>
window.addEventListener('load', async () => {
  await document.fonts.ready;
  desenharBeck();
  const grupos = [...document.querySelectorAll('.grupo')];
  document.querySelector('[data-f="IMG:4:7"]').click();
  const modal = document.querySelector('dialog[open]');
  const digitalizada = modal && modal.textContent.includes('Página digitalizada · p. 7');
  modal.close();
  const dados = {digitalizada,
    verde: [...document.querySelectorAll('.tique.juizo')].some(t => {
      const eixo = t.closest('.r').querySelector('.eixo');
      const estilo = getComputedStyle(eixo, '::before');
      const inicio = eixo.getBoundingClientRect().left + parseFloat(estilo.left);
      const fim = inicio + parseFloat(estilo.width);
      const rect = t.getBoundingClientRect();
      return rect.left > inicio && rect.left < fim && rect.height < fim - inicio;
    }),
    fontes: [...document.fonts].filter(f => f.status === 'loaded').length,
    grao: getComputedStyle(document.querySelector('.folha'), '::before').backgroundImage.includes('data:image/png'),
    svg: grupos.length && grupos.every(g => g.querySelector('svg.beck-svg')),
    tres: grupos.some(g => g.querySelectorAll('circle.beck-est').length >= 3),
    tracos: grupos.map(g => {
      const [linha, barra] = g.querySelectorAll('.beck-liga');
      return (barra ? barra.getPointAtLength(0).x : linha.getPointAtLength(linha.getTotalLength()).x)
        - linha.getPointAtLength(0).x;
    }),
    alturas: [...grupos[0].querySelectorAll('.ramo')].map(r => r.getBoundingClientRect().height),
    chanfros: [...document.querySelectorAll('.beck-liga')].map(p => p.getAttribute('d')).filter(d => d.includes(' L')),
    invasao: grupos.some(g => [...g.querySelectorAll('.beck-est')].some((c,i) =>
      c.getBoundingClientRect().right >= g.querySelectorAll('.rot')[i].getBoundingClientRect().left)),
    excesso: [...document.querySelectorAll('.cel,.texto')].some(e => e.scrollWidth > e.clientWidth + 1)
  };
  const prova = document.createElement('pre');
  prova.id = 'geometria';
  prova.textContent = JSON.stringify(dados);
  document.body.appendChild(prova);
});
</script></body>"""), encoding="utf-8")
        proc = subprocess.run([*pdf._comando_chrome(pdf.encontrar_navegador()), "--dump-dom",
                               "--virtual-time-budget=5000", "--window-size=960,1200",
                               f"--user-data-dir={self.pasta / 'perfil'}", teste.as_uri()],
                              check=True, capture_output=True, encoding="utf-8", timeout=120)
        dados = json.loads(re.search(r'<pre id="geometria">(.+?)</pre>', proc.stdout)[1])
        self.assertTrue(dados["digitalizada"])
        self.assertEqual(dados["fontes"], 2)
        self.assertTrue(dados["verde"] and dados["grao"] and dados["svg"] and dados["tres"])
        self.assertFalse(dados["invasao"] or dados["excesso"])
        self.assertGreaterEqual(min(dados["tracos"]), 24)
        self.assertLessEqual(dados["alturas"][0], max(dados["alturas"][1:]) + 16)
        self.assertTrue(dados["chanfros"])
        for d in dados["chanfros"]:
            x, y, x2, y2, _ = map(float, re.findall(r"\d+\.\d+", d))
            self.assertAlmostEqual(x2 - x, y2 - y, places=1)
            self.assertGreater(x2, x)

    def test_render_sintetico(self):
        import cronologia
        base = caso_sintetico()
        base["mapa"]["questoes"][0]["rotulo"] = "Licença do estabelecimento"
        base["mapa"]["questoes"][1]["autor"]["texto"] = "Inconstitucionalidade da cobrança"
        dados = cronologia.montar(base)
        self.assertEqual(len(dados["atos"][0]["questoes"]), 3)
        self.assertEqual(dados["fontes"]["IMG:4:7"]["pagina"], 7)
        html = pagina.html(dados)
        self.assertIn('<html lang="pt-BR"', html)
        self.assertRegex(html, r"\.r>div,\.r \.ir\{[^}]*overflow-wrap:break-word;[^}]*-webkit-hyphens:auto;hyphens:auto")
        for trecho in ('class="crono"', "A rede do caso", "Quem é quem", "beck-svg"):
            self.assertIn(trecho, html)
        self.assertNotRegex(html, r'(?:src=|url\()"?https?://')
        for tipo, assinatura in [("font/woff2", b"wOF2"), ("image/png", b"\x89PNG")]:
            recursos = re.findall(r"data:" + tipo + r";base64,([A-Za-z0-9+/=]+)", html)
            self.assertEqual(len(recursos), 2)
            self.assertTrue(all(base64.b64decode(r, validate=True).startswith(assinatura) for r in recursos))
        self.verificar_beck(html)
        longo = "Alfa ajuíza a ação e pede que a outra parte entregue o produto na data estipulada no contrato de fornecimento"
        self.verificar_beck(pagina.html(cronologia.montar(caso_sintetico(), [{"ato": "A1", "texto": longo}])))
        imp, qtd = pdf.montar_html_pdf(html, dados)
        self.assertEqual(qtd, html.count(' data-f="'))
        self.assertGreater(qtd, 0)
        self.assertIn("↩ Voltar ao mapa", imp)
        for n in range(1, qtd + 1):
            self.assertIn(f'href="#i-{n}"', imp)
            self.assertIn(f'href="#s-{n}"', imp)
        self.assertIn('id="script-beck"', imp)
        self.assertNotIn('id="script-interativo"', imp)
        resultado = pdf.gerar_pdf(html, dados, self.pasta / "mapa.pdf")
        with pymupdf.open(resultado["pdf"]) as doc:
            self.assertGreaterEqual(len(doc), 4)
            self.assertIn("estabelecimento", doc[0].get_text().replace("-\n", ""))
            self.assertIn("Página digitalizada", " ".join(f.get_text() for f in doc))
            for i, texto in enumerate(["O que aconteceu", "A rede do caso", "Quem é quem", "Fontes"]):
                self.assertIn(texto, doc[i].get_text())
                imagem = doc[i].get_pixmap()
                for x in (4, imagem.width - 5):
                    for y in (4, imagem.height - 5):
                        r, g, b = imagem.pixel(x, y)
                        self.assertTrue(r > b and b < 254, (i, x, y, r, g, b))
            esperados = {f"{prefixo}-{n}" for prefixo in ("i", "s") for n in range(1, qtd + 1)}
            nomes = doc.resolve_names() if hasattr(doc, "resolve_names") else None
            if nomes is not None:
                self.assertTrue(esperados.issubset(nomes))
            destinos = set()
            total = 0
            for i, folha in enumerate(doc):
                for link in folha.get_links():
                    total += 1
                    nome = (link.get("nameddest") or link.get("name") or "").removeprefix("nameddest=")
                    if nome:
                        destinos.add(nome)
                        self.assertIn(nome, esperados)
                        self.assertTrue(nome.startswith("s-" if i < 3 else "i-"))
                    if nomes is not None and nome:
                        self.assertEqual(link["page"], nomes[nome]["page"])
                    if "page" in link and link["page"] >= 0:
                        self.assertTrue(0 <= link["page"] < len(doc))
                        self.assertEqual(link["page"] >= 3, i < 3)
                    self.assertTrue(folha.rect.contains(link["from"]))
                    if nomes is not None and nome and i < 3:
                        self.assertEqual(nomes["i-" + nome[2:]]["page"], i)
            self.assertGreaterEqual(total, qtd * 2)
            if destinos:
                self.assertEqual(destinos, esperados)
            print(f"\nPDF sintético · {len(doc)} páginas · {qtd} pares · {total} anotações internas")

    def test_questoes_mesma_pergunta_fundamentos_distintos(self):
        import fechamento
        import ids_estaveis
        base = {
            "execucao": {"arquivos": [{"arquivo": "autos.pdf", "sha256": "a" * 64}]},
            "pecas": [{"ordem": 1, "arquivo": "autos.pdf", "pagina_inicial": 1, "tipo": "contestacao", "polo": "Polo passivo"}],
            "blocos": [
                {"id": "B1", "peca": 1, "arquivo": "autos.pdf", "pagina": 1,
                 "texto": "A cobrança está fulminada pela prescrição e pela decadência."},
            ],
            "imagens": [],
            "autoridades": [],
            "mapa": {
                "elenco": [],
                "questoes": [
                    {"id": "Q1", "nome_curto": "Cobranca", "rotulo": "Cobrança", "texto": "A cobrança é válida?", "blocos": ["B1"]},
                    {"id": "Q1a", "pai": "Q1", "nome_curto": "Prescricao", "rotulo": "Prescrição", "texto": "O prazo expirou?",
                     "blocos": ["B1"], "reu": {"texto": "Ocorreu prescrição trienal", "blocos": ["B1"]},
                     "na_decisao": "a favor de quem responde", "blocos_decisao": []},
                    {"id": "Q1b", "pai": "Q1", "nome_curto": "Decadencia", "rotulo": "Decadência", "texto": "O prazo expirou?",
                     "blocos": ["B1"], "reu": {"texto": "Ocorreu decadência do direito", "blocos": ["B1"]},
                     "na_decisao": "a favor de quem responde", "blocos_decisao": []},
                ],
                "pedidos": [], "fatos": [], "autoridades": [], "documentos": [], "pecas": [], "elementos": [],
                "conferir": [], "lacunas": [],
            },
        }
        ids_estaveis.estabilizar_base(base)
        qs = {q["rotulo"]: q for q in base["mapa"]["questoes"] if q.get("pai")}
        self.assertNotEqual(qs["Prescrição"]["id"], qs["Decadência"]["id"])
        correcoes = ids_estaveis.converter_correcoes([{"id": "Q1a", "campo": "na_decisao", "valor": "não tratada"}], base)
        aplicadas = fechamento.aplicar_correcoes(base["mapa"], correcoes)
        self.assertEqual(aplicadas, 1)
        self.assertEqual(qs["Prescrição"]["na_decisao"], "não tratada")
        self.assertEqual(qs["Decadência"]["na_decisao"], "a favor de quem responde")

    def test_rede_autoria_tres_res_e_fonte_do_doc(self):
        import rede
        from types import SimpleNamespace

        base = {
            "pecas": [
                {"ordem": 1, "tipo": "peticao_inicial", "polo": "Polo ativo", "tratamento": "argumento", "data": "01/02/2025"},
                {"ordem": 2, "tipo": "contestacao", "polo": "Polo passivo", "tratamento": "argumento", "data": "10/02/2025"},
                {"ordem": 3, "tipo": "contestacao", "polo": "Polo passivo", "tratamento": "argumento", "data": "11/02/2025"},
                {"ordem": 4, "tipo": "contestacao", "polo": "Polo passivo", "tratamento": "argumento", "data": "12/02/2025"},
                {"ordem": 5, "tipo": "documento_de_prova", "polo": "Polo ativo", "tratamento": "prova", "data": "01/02/2025"},
                {"ordem": 6, "tipo": "documento_de_prova", "polo": "Polo ativo", "tratamento": "prova", "data": "01/02/2025"},
                {"ordem": 7, "tipo": "sentenca", "polo": "Interno", "tratamento": "decisão", "data": "20/03/2025"},
            ],
            "blocos": [
                {"id": "B1", "peca": 1, "texto": "Autora afirma direito ao registro."},
                {"id": "B2", "peca": 2, "texto": "Autarquia Um contesta integralmente o pedido."},
                {"id": "B3", "peca": 3, "texto": "Autarquia Dois contesta integralmente o pedido."},
                {"id": "B4", "peca": 4, "texto": "Empresa Gama contesta a questão específica."},
                {"id": "B5", "peca": 5, "texto": "Documento 01 comprova o protocolo."},
                {"id": "B6", "peca": 6, "texto": "Documento 02 comprova a resposta."},
                {"id": "B7", "peca": 7, "texto": "Julgo improcedente."},
            ],
            "mapa": {
                "elenco": [
                    {"nome": "Empresa Alfa", "nome_curto": "Alfa", "tipo": "organização", "polo": "ativo", "papel": "Autora"},
                    {"nome": "Autarquia Um", "nome_curto": "Re1", "tipo": "organização", "polo": "passivo", "papel": "Ré"},
                    {"nome": "Autarquia Dois", "nome_curto": "Re2", "tipo": "organização", "polo": "passivo", "papel": "Ré"},
                    {"nome": "Empresa Gama", "nome_curto": "Gama", "tipo": "organização", "polo": "passivo", "papel": "Ré"},
                ],
                "questoes": [
                    {"id": "Q1", "nome_curto": "Registro", "rotulo": "Registro", "texto": "Cabe registro?", "blocos": ["B1"]},
                    {
                        "id": "Q1a", "pai": "Q1", "nome_curto": "Requisitos1", "rotulo": "Requisitos 1", "chave": True,
                        "texto": "A autora cumpriu requisito 1?", "blocos": ["B1"],
                        "autor": {"texto": "Cumpriu requisito 1", "curto": "Cumpriu 1", "blocos": ["B1"]},
                        "reu": {"texto": "Falta requisito 1", "curto": "Falta 1", "blocos": ["B2", "B3"]},
                        "na_decisao": "a favor de quem responde", "blocos_decisao": ["B7"],
                    },
                    {
                        "id": "Q1b", "pai": "Q1", "nome_curto": "Requisitos2", "rotulo": "Requisitos 2", "chave": True,
                        "texto": "A autora cumpriu requisito 2?", "blocos": ["B1"],
                        "autor": {"texto": "Cumpriu requisito 2", "curto": "Cumpriu 2", "blocos": ["B1"]},
                        "reu": {"texto": "Falta requisito 2", "curto": "Falta 2", "blocos": ["B2", "B3"]},
                        "na_decisao": "a favor de quem responde", "blocos_decisao": ["B7"],
                    },
                    {
                        "id": "Q1c", "pai": "Q1", "nome_curto": "TemaGama", "rotulo": "Tema Gama", "chave": True,
                        "texto": "A tese exclusiva da terceira ré procede?", "blocos": ["B1"],
                        "autor": {"texto": "Tese não procede", "curto": "Não procede", "blocos": ["B1"]},
                        "reu": {"texto": "Tese exclusiva da Gama", "curto": "Tese Gama", "blocos": ["B4"]},
                        "na_decisao": "a favor de quem responde", "blocos_decisao": ["B7"],
                    },
                ],
                "fatos": [
                    {"id": "F1", "data": "2025-01-10", "texto": "Alfa protocolou pedido.", "blocos": ["B1"], "provas": ["B6", "B5"],
                     "questoes": [{"id": "Q1a", "prob": 0.9}], "polos": ["Polo ativo"], "chave": True},
                ],
                "documentos": [
                    {"ordem": 5, "nome": "Doc. 01"},
                    {"ordem": 6, "nome": "Doc. 02"},
                ],
                "autoridades": [],
                "bloco_questao": {},
            },
        }
        nomes = SimpleNamespace(exibir={"Alfa": "Alfa", "Re1": "Re1", "Re2": "Re2", "Gama": "Gama"}, texto=lambda s: s)
        ctx = {
            "nomes": nomes,
            "partes": {"autor": [base["mapa"]["elenco"][0]], "reu": base["mapa"]["elenco"][1:]},
            "questoes": {
                "Q1a": {"autor": "Cumpriu 1", "reu": "Falta 1", "juizo": "A favor das rés", "marca": "reu"},
                "Q1b": {"autor": "Cumpriu 2", "reu": "Falta 2", "juizo": "A favor das rés", "marca": "reu"},
                "Q1c": {"autor": "Não procede", "reu": "Tese Gama", "juizo": "A favor das rés", "marca": "reu"},
            },
            "lado_bloco": {"B1": "autor", "B2": "reu", "B3": "reu", "B4": "reu", "B5": "autor", "B6": "autor", "B7": "juizo"},
            "limpar": lambda s: s,
            "verbo_de_ato": re.compile(r"$^"),
            "data_curta": lambda d: d,
        }
        g = rede.montar(base, ctx)
        nos_por_id = {n["id"]: n for n in g["nos"]}
        # 1) Terceira ré (Gama) fica fora dos 2 nós de rés; sua tese (T:Q1c:reu) NÃO pode receber seta de Re1!
        self.assertNotIn("P:Gama", nos_por_id)
        tese_gama = nos_por_id["T:Q1c:reu"]
        ty_gama = f"L{tese_gama['x'] + tese_gama['w']},{tese_gama['y'] + 16}"
        self.assertFalse(any(c["classe"] == "reu" and ty_gama in c["d"] for c in g["caminhos"]))
        # 2) Doc exibido ("Doc. 01", peça 5) deve abrir exatamente o bloco da peça 5 ("B5"), não "B6"!
        doc_no = nos_por_id["D:Q1a:F1"]
        self.assertEqual(doc_no["texto"], "Doc. 01")
        self.assertEqual(doc_no["fonte"], ["B5"])


    def _resposta_simulada(self, perguntas, **kw):
        respostas = {}
        for k, pergunta in perguntas.items():
            if pergunta["type"] == "choice":
                escolha = next(iter(pergunta["criteria"]))
                respostas[k] = dict(choice=escolha, probabilities={escolha: 1.0})
            else:
                respostas[k] = dict(noul=.99)
        return respostas

    def _caso_para_fechar(self):
        base = caso_sintetico()
        itens = base.pop("mapa")
        base.update(capa="", imagens=[], autoridades=[],
                    execucao=dict(arquivos=[], inicio="2026-01-01T00:00:00-03:00", segundos={}))
        for p in base["pecas"]:
            p.update(id_pje=str(p["ordem"]), pagina_inicial=1, pagina_final=1, tipo_prob=None)
        for b in base["blocos"]:
            b.update(jev={}, literal=True, datas=[])
        for q in itens["questoes"]:
            q.update(nome_curto=q["rotulo"], blocos_decisao=["S1"])
            del q["numero"]
        itens.update(resumo=dict(texto="A empresa pede a entrega.", blocos=["A1"]), elementos=[], pedidos_descartados={},
                     caso=dict(itens["caso"], blocos=["S1"]))
        itens["pedidos"] = [dict(id="PED1", texto="Afastar a cobrança", quem_pede="Alfa", blocos=["A1"],
                                 resultado="deferido", blocos_decisao=["S1"]),
                            dict(id="PED2", texto="Entregar o produto", quem_pede="Alfa", blocos=["A2"],
                                 resultado="deferido", blocos_decisao=["S1"])]
        return base, itens

    def test_apelido_local_segue_o_item_atual_entre_fechamentos(self):
        import fechamento
        import ids_estaveis
        from types import SimpleNamespace
        base, itens = self._caso_para_fechar()
        ids_estaveis.estabilizar_base(base)
        cli.gravar_json(self.pasta / "base.json", base)
        ids = []
        for texto in ("Entregar o produto", "Entregar o produto em dez dias"):
            itens["pedidos"][1]["texto"] = texto
            cli.gravar_json(self.pasta / "itens.json", itens)
            with patch.object(jevx, "lote", side_effect=self._resposta_simulada), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(cli.cmd_fechar(SimpleNamespace(pasta=str(self.pasta))), 0)
            fechada = cli.ler_json(self.pasta / "base.json")
            ids.append(fechada["mapa"]["pedidos"][1]["id"])
        self.assertNotEqual(ids[0], ids[1])
        atual = fechada["mapa"]["pedidos"][1]
        self.assertEqual(atual["aliases"][0], "PED2")
        self.assertEqual(fechada["identidades"]["aliases"]["pedidos"]["PED2"], ids[1])
        self.assertEqual(fechamento.identificar_avisos(fechada["mapa"], fechada["pecas"])[ids[1]]["apelido"], "PED2")
        correcoes = [{"id": "PED2", "campo": "resultado", "valor": "prejudicado"}]
        self.assertEqual(ids_estaveis.converter_correcoes(correcoes, fechada)[0]["id"], ids[1])
        aplicadas = set()
        mapa = cli._com_correcoes(self.pasta, fechada, correcoes, aplicadas)["mapa"]
        self.assertEqual(aplicadas, {1})
        self.assertEqual([p["resultado"] for p in mapa["pedidos"]], ["deferido", "prejudicado"])

    def _fechar_itens(self, itens):
        from types import SimpleNamespace
        cli.gravar_json(self.pasta / "itens.json", itens)
        saida = io.StringIO()
        with patch.object(jevx, "lote", side_effect=self._resposta_simulada), contextlib.redirect_stdout(saida):
            self.assertEqual(cli.cmd_fechar(SimpleNamespace(pasta=str(self.pasta))), 0)
        return cli.ler_json(self.pasta / "base.json"), saida.getvalue()

    def test_renumerar_e_acrescentar_pedido_nao_funde_itens(self):
        import ids_estaveis
        base, itens = self._caso_para_fechar()
        itens["pedidos"].append(dict(id="PED3", texto="Prorrogar o prazo", quem_pede="Alfa", blocos=["A3"],
                                     resultado="deferido", blocos_decisao=["S1"]))
        ids_estaveis.estabilizar_base(base)
        cli.gravar_json(self.pasta / "base.json", base)
        self._fechar_itens(itens)
        # Apaga o primeiro pedido e renumera os outros dois.
        itens["pedidos"] = [dict(itens["pedidos"][1], id="PED1"), dict(itens["pedidos"][2], id="PED2")]
        fechada, _ = self._fechar_itens(itens)
        itens["pedidos"].append(dict(id="PED3", texto="Pagar a multa", quem_pede="Alfa", blocos=["A3"],
                                     resultado="indeferido", blocos_decisao=["S1"]))
        convertidos = ids_estaveis.converter_itens(copy.deepcopy(itens), fechada)
        self.assertEqual([p["id"] for p in convertidos["pedidos"]], ["PED1", "PED2", "PED3"])
        fechada, _ = self._fechar_itens(itens)
        pedidos = fechada["mapa"]["pedidos"]
        self.assertEqual(len({p["id"] for p in pedidos}), 3)
        self.assertEqual([(p["texto"], p["resultado"], p["aliases"][0]) for p in pedidos],
                         [("Entregar o produto", "deferido", "PED1"), ("Prorrogar o prazo", "deferido", "PED2"),
                          ("Pagar a multa", "indeferido", "PED3")])

    def test_renumerar_e_acrescentar_questao_preserva_a_arvore(self):
        import ids_estaveis
        base, itens = self._caso_para_fechar()

        def questao(ident, texto, rotulo, blocos, pai=None):
            q = dict(id=ident, texto=texto, rotulo=rotulo, nome_curto=rotulo, blocos=blocos)
            if pai:
                q.update(pai=pai, autor=dict(texto="Autor: " + texto, blocos=[blocos[0]]),
                         reu=dict(texto="Réu: " + texto, blocos=[blocos[-1]]),
                         na_decisao="a favor de quem pede", blocos_decisao=["S1"])
            return q

        itens["questoes"] = [questao("Q1", "Afastar a cobrança", "Cobrança", ["A1"]),
                             questao("Q1a", "A cobrança é proibida?", "Proibição", ["A1", "R1"], "Q1"),
                             questao("Q2", "Receber o produto", "Entrega", ["A2"]),
                             questao("Q2a", "O produto chegou?", "Chegada", ["A2", "R2"], "Q2")]
        ids_estaveis.estabilizar_base(base)
        cli.gravar_json(self.pasta / "base.json", base)
        self._fechar_itens(itens)
        q = itens["questoes"]
        itens["questoes"] = [dict(q[2], id="Q1"), dict(q[3], id="Q1a", pai="Q1")]
        fechada, _ = self._fechar_itens(itens)
        itens["questoes"] += [questao("Q2", "Anular a multa", "Multa", ["A3"]),
                              questao("Q2a", "A multa é ilegal?", "Ilegal", ["A3", "R3"], "Q2")]
        convertidas = ids_estaveis.converter_itens(copy.deepcopy(itens), fechada)
        self.assertEqual([(x["id"], x.get("pai")) for x in convertidas["questoes"]],
                         [("Q1", None), ("Q1a", "Q1"), ("Q2", None), ("Q2a", "Q2")])
        fechada, _ = self._fechar_itens(itens)
        questoes = fechada["mapa"]["questoes"]
        texto = {x["id"]: x["texto"] for x in questoes}
        self.assertEqual(len(texto), 4)
        self.assertEqual(sorted((x["texto"], texto.get(x.get("pai"))) for x in questoes),
                         [("A multa é ilegal?", "Anular a multa"), ("Anular a multa", None),
                          ("O produto chegou?", "Receber o produto"), ("Receber o produto", None)])

    def test_fechar_avisa_correcao_cujo_apelido_mudou_de_item(self):
        import ids_estaveis
        base, itens = self._caso_para_fechar()
        itens["pedidos"].append(dict(id="PED3", texto="Prorrogar o prazo", quem_pede="Alfa", blocos=["A3"],
                                     resultado="deferido", blocos_decisao=["S1"]))
        ids_estaveis.estabilizar_base(base)
        cli.gravar_json(self.pasta / "base.json", base)
        self._fechar_itens(itens)
        cli.gravar_json(self.pasta / "correcoes.json", [{"id": "PED1", "campo": "resultado", "valor": "indeferido"},
                                                       {"id": "PED2", "campo": "resultado", "valor": "prejudicado"}])
        # Apaga o pedido 2 e reaproveita o número para o antigo pedido 3.
        itens["pedidos"] = [itens["pedidos"][0], dict(itens["pedidos"][2], id="PED2")]
        _, saida = self._fechar_itens(itens)
        avisos = [l for l in saida.splitlines() if l.startswith("Aviso: correção")]
        self.assertEqual(avisos, ["Aviso: correção 2: PED2 agora aponta para outro item; confira"])

    def _fechar_com_tres_pedidos(self):
        import ids_estaveis
        base, itens = self._caso_para_fechar()
        itens["pedidos"].append(dict(id="PED3", texto="Prorrogar o prazo", quem_pede="Alfa", blocos=["A3"],
                                     resultado="deferido", blocos_decisao=["S1"]))
        ids_estaveis.estabilizar_base(base)
        cli.gravar_json(self.pasta / "base.json", base)
        fechada, _ = self._fechar_itens(itens)
        return fechada, itens

    def _avisos_de_correcao(self, itens):
        _, saida = self._fechar_itens(itens)
        return [l for l in saida.splitlines() if l.startswith("Aviso: correção")]

    def test_fechar_avisa_correcao_cujo_item_foi_apagado(self):
        fechada, itens = self._fechar_com_tres_pedidos()
        ident = {p["aliases"][0]: p["id"] for p in fechada["mapa"]["pedidos"]}["PED2"]
        cli.gravar_json(self.pasta / "correcoes.json", [dict(id=ref, campo="resultado", valor="prejudicado")
                                                       for ref in ("PED2", ident[:12], ident)])
        itens["pedidos"] = [itens["pedidos"][0], itens["pedidos"][2]]   # apaga o pedido 2 sem reaproveitar o número
        self.assertEqual(self._avisos_de_correcao(itens), [
            f"Aviso: correção {n}: {ref} não corresponde mais a nenhum item; confira"
            for n, ref in enumerate(("PED2", ident[:12], ident), 1)])

    def test_fechar_avisa_prefixo_ambiguo_sem_perder_as_outras_correcoes(self):
        import ids_estaveis
        fechada, itens = self._fechar_com_tres_pedidos()
        terceiro = next(p for p in fechada["mapa"]["pedidos"] if p["aliases"][0] == "PED3")
        prefixo, fontes = terceiro["id"][:6], ids_estaveis._fontes(terceiro)
        # Texto novo cujo ID começa pelo mesmo prefixo curto usado na correção.
        texto = next(t for t in (f"Prorrogar o prazo {i}" for i in range(100000))
                     if ids_estaveis.id_semantico("pedidos", t, fontes).startswith(prefixo))
        cli.gravar_json(self.pasta / "correcoes.json", [dict(id=prefixo, campo="resultado", valor="indeferido"),
                                                       dict(id="PED2", campo="resultado", valor="prejudicado")])
        p = itens["pedidos"]
        itens["pedidos"] = [p[0], dict(p[2], id="PED2"), dict(p[2], id="PED3", texto=texto)]
        self.assertEqual(self._avisos_de_correcao(itens), [
            f"Aviso: correção 1: {prefixo} ficou ambígua; use mais caracteres do identificador",
            "Aviso: correção 2: PED2 agora aponta para outro item; confira"])

    def test_fechar_avisa_referencia_em_valor_e_pedidos(self):
        _, itens = self._fechar_com_tres_pedidos()
        cli.gravar_json(self.pasta / "correcoes.json", [dict(id="PED1", campo="pretensao", valor="Q2"),
                                                       dict(questao="Q1", pedidos=["PED2"]),
                                                       dict(id="PED3", campo="texto", valor="PED2")])
        itens["questoes"][1]["texto"] = "O frete foi cobrado em dobro?"
        itens["pedidos"][1]["texto"] = "Pagar a indenização pelo atraso"
        self.assertEqual(self._avisos_de_correcao(itens), [
            "Aviso: correção 1: Q2 mudou de item ou de texto desde o fechamento anterior; confira",
            "Aviso: correção 2: PED2 mudou de item ou de texto desde o fechamento anterior; confira"])

    def test_fechar_avisa_mudanca_so_de_texto_do_item_corrigido(self):
        _, itens = self._fechar_com_tres_pedidos()
        cli.gravar_json(self.pasta / "correcoes.json", [dict(id="PED2", campo="resultado", valor="prejudicado")])
        itens["pedidos"][1]["texto"] = "Entregar o produto em dez dias"
        self.assertEqual(self._avisos_de_correcao(itens), [
            "Aviso: correção 1: PED2 mudou de item ou de texto desde o fechamento anterior; confira"])

    def test_pretensao_escrita_no_pedido(self):
        import fechamento
        base, itens = self._caso_para_fechar()
        itens["pedidos"][0]["pretensao"] = "Q2"
        itens["pedidos"][1]["pretensao"] = "Q9"
        itens["pedidos"].append(dict(id="PED3", texto="Citar a ré", quem_pede="Alfa", blocos=["A3"], pretensao="andamento",
                                     resultado="deferido", blocos_decisao=["D1"]))
        self.assertEqual(fechamento.validar(base, itens), [])
        enviadas, avisos = {}, []

        def lote(perguntas, **kw):
            enviadas.update(perguntas)
            return self._resposta_simulada(perguntas)

        with patch.object(jevx, "lote", side_effect=lote):
            mapa = fechamento.fechar(base, itens, avisos)
        self.assertEqual([p["pretensao"] for p in mapa["pedidos"]], ["Q2", "Q1", "andamento"])
        self.assertEqual([p["pretensao_prob"] for p in mapa["pedidos"]], [None, 1.0, None])
        self.assertEqual([k for k in enviadas if k.endswith("|pretensao")], ["PED2|pretensao"])
        self.assertEqual(len(avisos), 1)
        self.assertIn("PED2", avisos[0])
        self.assertIn("'Q9'", avisos[0])
        self.assertIn("escolheu a pretensão", avisos[0])

if __name__ == "__main__":
    unittest.main(verbosity=2)
