"""Página do Court Record Map: HTML único e autônomo com estética de mapa topológico (estilo Harry Beck).

Combina a estrutura madura de 3 páginas (Cronologia e questões, A rede do caso, Quem é quem; o PDF
acrescenta o Apêndice Fontes com links internos) com a estética da v3 Light sem cabeçalho de métricas:
papel creme com textura granulada sutil, fontes Archivo e EB Garamond embutidas, ramificações em
cascata com dobras a 45° para os nós de questão e tiques contidos sobre o tronco preto.
"""
from __future__ import annotations

import base64
import json
from html import escape
from pathlib import Path

from cronologia import data_curta

ASSETS = Path(__file__).resolve().parent.parent / "assets" / "fontes"

CSS = """
@font-face{font-family:Archivo;src:url(data:font/woff2;base64,__ARCHIVO__) format("woff2");font-weight:400 800}
@font-face{font-family:"EB Garamond";src:url(data:font/woff2;base64,__GARAMOND__) format("woff2");font-weight:400 600}
:root{--papel:#FBF9F4;--tinta:#17181C;--suave:#5B5E66;--fio:rgba(23,24,28,.18);--autor:#EB4B33;--reu:#2B59E0;--juizo:#0E8A6A;
  --outro:#8A8C93;--faixa:#F8EDC6;--interina:#E6F4EF;--sobre:#FFFFFF;--mesa:#DFDCD4;
  --grao:url(data:image/png;base64,__GRAO_CLARO__)}
:root[data-theme="dark"]{--papel:#141518;--tinta:#F3F1EA;--suave:#B4B6BD;--fio:rgba(243,241,234,.22);--autor:#FF7A5C;
  --reu:#86AAFF;--juizo:#3FCF9F;--outro:#9A9CA3;--faixa:rgba(255,255,255,.08);--sobre:#141518;--mesa:#0B0C0E;
  --interina:rgba(63,207,159,.14);--grao:url(data:image/png;base64,__GRAO_ESCURO__)}
*{box-sizing:border-box}
html{background:var(--mesa)}
body{margin:0;font-family:Archivo,Helvetica,Arial,sans-serif;font-size:12.5px;line-height:1.25;color:var(--tinta);
  -webkit-print-color-adjust:exact;print-color-adjust:exact}
.folha{position:relative;max-width:794px;margin:24px auto;background:var(--papel);padding:34px 40px 30px;overflow:visible}
.folha::before{content:"";position:absolute;inset:0;background-image:var(--grao);background-size:240px 240px;pointer-events:none;z-index:0}
.folha>*{position:relative;z-index:1}
p{margin:0}
h1{font-weight:800;font-size:40px;line-height:1.02;letter-spacing:-.025em;margin:0}
.ident{margin-top:10px;padding:6px 0;border-top:1px solid var(--fio);border-bottom:1px solid var(--fio);color:var(--suave);font-size:12px;line-height:1.5}
.perg{font-family:"EB Garamond",Georgia,serif;font-weight:500;font-size:23px;line-height:1.15;margin-top:12px}
.resp{font-size:14px;margin-top:6px}
.resp b{font-weight:800}
.partes{display:flex;flex-wrap:wrap;gap:6px 22px;margin-top:12px;font-size:12px}
.m{display:inline-block;flex:none;width:11px;height:11px;margin-right:6px;vertical-align:-1px;background:var(--outro)}
.m.autor{background:var(--autor)}.m.reu{background:var(--reu)}.m.juizo{background:var(--juizo)}
.m.vazio{background:none;border:2px solid var(--tinta)}
.rolar{overflow-x:auto;margin-top:16px}
.crono{min-width:640px}
.r{display:grid;grid-template-columns:34px 78px minmax(0,1.25fr) 34px minmax(0,1.15fr) minmax(0,1fr) minmax(0,1fr) 116px;
  align-items:stretch;position:relative;break-inside:avoid}
.r>div,.r .ir{overflow-wrap:break-word;-webkit-hyphens:auto;hyphens:auto}
.r>div{min-width:0;display:flex;align-items:center;padding:5px 8px 5px 0;min-height:32px}
.r>.eixo{position:relative;padding:0}
.eixo::before{content:"";position:absolute;left:11px;top:-1px;bottom:0;width:6px;background:var(--tinta)}
.fase>.eixo::before,.marco>.eixo::before{top:-7px}
.r.primeira>.eixo::before{top:50%}.r.ultima>.eixo::before{bottom:var(--fim-eixo,50%)}
.aberto .eixo::before{width:0;left:12px;border-left:4px dotted var(--tinta);background:none;border-radius:0}
.cab{font-weight:700;align-items:end}
.cab>div{border-bottom:3px solid var(--tinta);margin-right:8px;padding:0 0 5px;min-height:0;white-space:normal}
.cab>.vazio{border:0}.cab>.autor{border-color:var(--autor)}.cab>.reu{border-color:var(--reu)}.cab>.juizo{border-color:var(--juizo);margin-right:0}
.cab>.cab-q{grid-column:5;padding-left:8px}
.fase{background:var(--faixa);margin-top:6px}
.fase>div{min-height:40px}
.fase .titulo{grid-column:2/-1;gap:12px}
.fase b{font-weight:800;font-size:19px;letter-spacing:-.015em}
.anel{position:absolute;left:4px;top:50%;width:20px;height:20px;margin-top:-10px;border-radius:50%;background:var(--papel);
  border:5px solid var(--tinta);z-index:2}
.aberto .anel{border-width:3px}
.data{position:relative;font-weight:700;white-space:nowrap;font-variant-numeric:tabular-nums}
/* Tique arredondado estilo Beck: emerge do eixo preto em direção à data, mantendo o verde contido sem vazar à esquerda do tronco */
.tique{position:absolute;left:-20px;top:50%;width:17px;height:6px;margin-top:-3px;border-radius:3px;background:var(--outro);z-index:2}
.tique.autor{background:var(--autor)}.tique.reu{background:var(--reu)}
.tique.juizo{background:var(--juizo);height:4px;margin-top:-2px}
.texto.so{grid-column:3/-1}
.r.grupo>div:not(.eixo){padding-block:4px;min-height:30px}
.r>.texto.liga{align-items:flex-start;gap:7px;padding-right:0;font-weight:700}
.texto.liga span{flex:0 1 auto;min-width:0;margin-top:var(--recuo,0px)}
.texto.liga u{flex:1 0 20px;margin-top:10px;height:2px;background:var(--tinta);text-decoration:none}
/* Fallback CSS dos conectores de questão; substituído pelo SVG chanfrado a 45° no carregamento */
.ramo{position:relative;padding:0!important}
.ramo::before{content:"";position:absolute;left:12px;top:0;bottom:0;width:2px;background:var(--tinta)}
.ramo.um::before{display:none}
.ramo.inicio::before{top:50%}.ramo.fim::before{bottom:50%}
.ramo::after{content:"";position:absolute;left:0;right:6px;top:50%;height:2px;background:var(--tinta)}
.ramo:not(.inicio):not(.um)::after{left:12px}
.ramo i{position:absolute;right:1px;top:50%;width:10px;height:10px;margin-top:-5px;border-radius:50%;background:var(--papel);
  border:2px solid var(--tinta);z-index:2}
.r.grupo.svg-ok .ramo::before,.r.grupo.svg-ok .ramo::after,.r.grupo.svg-ok .ramo i{display:none}
.r.grupo.svg-ok .texto.liga u{visibility:hidden}
.beck-svg{position:absolute;left:0;top:0;width:100%;height:100%;pointer-events:none;z-index:2;overflow:visible}
.beck-liga{stroke:var(--tinta);stroke-width:2;fill:none;stroke-linejoin:round;stroke-linecap:round}
.beck-est{fill:var(--papel);stroke:var(--tinta);stroke-width:2}
.cel{border-bottom:1px solid var(--fio)}
/* O texto e o link do PDF podem encolher até a largura da célula, mesmo sem dicionário de hifenização. */
.r>.cel:not(.juiz),.r>.cel:not(.juiz)>a.ir{display:grid;grid-template-columns:minmax(0,1fr)}
.rot{font-weight:700;padding-left:8px!important}
.juiz b{font-weight:700;min-width:0}
.conf{display:inline-flex;align-items:center;justify-content:center;width:14px;height:14px;margin-left:5px;border-radius:50%;
  border:1.5px solid var(--suave);color:var(--suave);font-size:9.5px;font-weight:800;flex:none}
.mais{color:var(--suave);font-style:italic}
.marco{background:linear-gradient(to right,transparent 14px,var(--barra) 14px);margin-top:6px}
.marco.definitiva{--barra:var(--juizo);color:#FFFFFF}
.marco.interlocutoria{--barra:var(--interina);color:var(--tinta)}
.marco>div{min-height:48px}
.marco .losango{position:absolute;left:4px;top:50%;width:20px;height:20px;margin-top:-10px;transform:rotate(45deg);
  background:var(--tinta);border:3px solid var(--sobre);z-index:2}
.marco.interlocutoria .losango{background:var(--papel);border-color:var(--juizo)}
.marco .corpo{grid-column:3/-1;display:block;padding:8px 8px 9px 0}
.marco b{font-weight:800;font-size:18px;letter-spacing:-.012em;line-height:1.15}
.marco ul{list-style:none;margin:5px 0 0;padding:0;font-size:12.5px}
.marco li{display:inline}
.marco li+li::before{content:" · "}
[data-f]{cursor:pointer}
[data-f]:hover{text-decoration:underline;text-decoration-thickness:1px;text-underline-offset:2px}
.rodape{margin-top:18px;display:flex;justify-content:space-between;color:var(--suave);font-size:11.5px}
.rodape a{color:var(--suave)}
dialog{max-width:640px;width:92%;border:1px solid var(--fio);border-radius:6px;background:var(--papel);color:var(--tinta);padding:0}
dialog::backdrop{background:rgba(0,0,0,.35)}
dialog .cab-d{display:flex;justify-content:space-between;align-items:center;padding:12px 16px;font-weight:700;border-bottom:1px solid var(--fio)}
dialog button{font:inherit;background:none;border:0;color:var(--tinta);font-size:18px;cursor:pointer}
dialog .corpo-d{max-height:480px;overflow:auto;padding:4px 16px 16px}
dialog h3{font-size:12px;color:var(--suave);margin:14px 0 4px}
dialog .trecho{font-family:"EB Garamond",Georgia,serif;font-size:15.5px;line-height:1.45;white-space:pre-wrap}
.p2,.p3{break-before:page}
h2{font-weight:800;font-size:32px;line-height:1.05;letter-spacing:-.022em;margin:0}
.sub2{font-family:"EB Garamond",Georgia,serif;font-size:17px;margin-top:6px}
.leg2{display:flex;flex-wrap:wrap;gap:6px 16px;margin-top:10px;font-size:11.5px;color:var(--suave)}
.leg2 svg{vertical-align:middle;margin-right:5px}
.rede2{position:relative;margin-top:14px}
.rede2>svg{position:absolute;left:0;top:0;overflow:visible}
.r2{fill:none;stroke-width:1.7;stroke:var(--suave)}
.r2.autor{stroke:var(--autor)}.r2.reu{stroke:var(--reu)}.r2.juizo{stroke:var(--juizo);stroke-width:2}
.v2{font-size:11px;font-style:italic;fill:var(--suave);text-anchor:middle;paint-order:stroke;stroke:var(--papel);stroke-width:5px;
  stroke-linejoin:round}
.v2.autor{fill:var(--autor)}.v2.reu{fill:var(--reu)}.v2.juizo{fill:var(--juizo);font-weight:700}
.n2{overflow-wrap:anywhere;position:absolute;box-sizing:border-box;display:flex;flex-direction:column;justify-content:center;padding:6px 9px;
  font-size:12.5px;line-height:1.3;background:var(--papel);border:1.5px solid var(--fio);border-radius:7px}
.n2 small{font-size:11.5px;color:var(--suave);margin-top:3px}
.n2.tese.autor{border-color:var(--autor);border-width:2px}.n2.tese.reu{border-color:var(--reu);border-width:2px}
.n2.fato{font-size:12px;border-style:dashed}.n2.fato.autor{border-color:var(--autor)}.n2.fato.reu{border-color:var(--reu)}
.n2.questao{background:var(--faixa);border:0;font-family:"EB Garamond",Georgia,serif;font-size:14px;text-align:center;border-radius:14px}
.n2.questao.aberta{background:none;border:2px dashed var(--suave)}
.n2.questao small{font-family:Archivo,sans-serif;font-style:italic;color:var(--juizo);font-weight:700}
.n2.norma{border:3px double var(--tinta);font-weight:700;text-align:center;font-size:12px;padding:4px 3px}
.n2.doc{font-size:12px;font-weight:700;padding:0 4px;text-align:center;border-radius:3px;
  background:linear-gradient(var(--fio),var(--fio)),var(--papel);border:0}
.n2.parte{border-radius:20px;border:0;color:var(--papel);text-align:center;font-weight:800;font-size:14px;padding:2px 8px}
.n2.parte small{color:inherit;opacity:.9;margin:0;font-weight:400;font-size:11.5px}
.n2.parte.autor{background:var(--autor)}.n2.parte.reu{background:var(--reu)}
.n2.juizo{border-radius:13px;border:0;background:var(--juizo);color:var(--papel);font-weight:800;font-size:12px;text-align:center;padding:0}
.grade3{display:grid;grid-template-columns:1fr 1fr;gap:18px 26px;margin-top:18px}
.estrela3{border:1.5px solid var(--fio);border-radius:12px;padding:14px;break-inside:avoid}
.estrela3.autor{border-color:var(--autor)}.estrela3.reu{border-color:var(--reu)}.estrela3.juizo{border-color:var(--juizo)}
.bola3{width:118px;min-height:56px;border-radius:28px;display:flex;flex-direction:column;align-items:center;justify-content:center;
  color:var(--papel);background:var(--tinta);text-align:center;font-size:14px;margin:0 auto 6px;padding:4px 8px}
.bola3.autor{background:var(--autor)}.bola3.reu{background:var(--reu)}.bola3.juizo{background:var(--juizo)}
.bola3 small{font-size:11px;opacity:.9}
.ramos3{border-top:2px solid var(--fio);padding-top:4px}
.ramo3{margin:8px 0 0 10px;padding-left:12px;border-left:2px solid var(--fio)}
.ramo3 em{font-size:12px;color:var(--suave)}
.ramo3 ul{margin:2px 0 0;padding-left:14px;font-size:12.5px;line-height:1.4}
.mais3{color:var(--suave);list-style:none;margin-left:-14px;font-style:italic}
.qual3{margin-top:12px;padding-top:8px;border-top:1px solid var(--fio);font-size:10.5px;line-height:1.4;color:var(--suave)}
@media print{html,body{background:var(--papel)!important}.folha{margin:0;max-width:none}.rodape a{display:none}@page{size:A4;margin:0}}
"""

# Script dedicado só aos conectores em cascata 45° (mantido ativo também na versão PDF!)
JS_BECK = """
function desenharBeck(){
  const ns='http://www.w3.org/2000/svg';
  document.querySelectorAll('.r.grupo').forEach(grupo=>{
    grupo.querySelectorAll(':scope > svg.beck-svg').forEach(s=>s.remove());
    const span=grupo.querySelector(':scope > .texto.liga > span');
    if(span)span.style.removeProperty('--recuo');
    const gr=grupo.getBoundingClientRect();
    const ramos=[...grupo.querySelectorAll(':scope > .ramo')];
    if(!ramos.length||!span||!gr.width||!gr.height)return;
    const sr=span.getBoundingClientRect();
    const r0=ramos[0].getBoundingClientRect();
    const ys=ramos.map(r=>{const b=r.getBoundingClientRect();return b.top-gr.top+b.height/2;});
    const y0=ys[0], yFim=ys[ys.length-1];
    // Alinha o centro óptico da PRIMEIRA linha do ato exatamente ao eixo horizontal y0 (tique, data, linha Beck e 1º círculo).
    const rng=document.createRange();
    rng.selectNodeContents(span);
    const caixasLinha=[...rng.getClientRects()].filter(c=>c.width>0&&c.height>0);
    const l1=caixasLinha[0]||sr;
    const recuo=Math.max(0, y0-(l1.top-gr.top+l1.height/2));
    span.style.setProperty('--recuo',recuo.toFixed(1)+'px');
    const sr2=span.getBoundingClientRect();
    const rng2=document.createRange();
    rng2.selectNodeContents(span);
    const l1b=[...rng2.getClientRects()].filter(c=>c.width>0&&c.height>0)[0]||sr2;
    const xInicio=Math.min(l1b.right-gr.left+8, r0.left-gr.left-4);
    const xAnel=r0.right-gr.left-8;
    const xBarra=Math.max(r0.left-gr.left+6, xAnel-16);
    if(grupo.classList.contains('ultima')){
      const eixo=grupo.querySelector(':scope > .eixo');
      if(eixo)eixo.style.setProperty('--fim-eixo',Math.max(0,gr.height-y0).toFixed(1)+'px');
    }
    const svg=document.createElementNS(ns,'svg');
    svg.setAttribute('class','beck-svg');
    svg.setAttribute('aria-hidden','true');
    const add=(tag,attrs)=>{const el=document.createElementNS(ns,tag);for(const[k,v] of Object.entries(attrs))el.setAttribute(k,v);svg.appendChild(el);};
    // Linha principal saindo do ato até o primeiro nó de questão (e alinhando o texto do ato à 1ª linha)
    add('path',{class:'beck-liga',d:`M${xInicio.toFixed(1)},${y0.toFixed(1)} H${(xAnel-5).toFixed(1)}`});
    if(ys.length>1){
      const chanfro=7;
      add('path',{class:'beck-liga',d:`M${xBarra.toFixed(1)},${y0.toFixed(1)} V${Math.max(y0,yFim-chanfro).toFixed(1)}`});
      for(let i=1;i<ys.length;i++){
        const yq=ys[i];
        const dy=Math.min(chanfro, Math.max(2, yq-y0));
        add('path',{class:'beck-liga',d:`M${xBarra.toFixed(1)},${(yq-dy).toFixed(1)} L${(xBarra+dy).toFixed(1)},${yq.toFixed(1)} H${(xAnel-5).toFixed(1)}`});
      }
    }
    ys.forEach(yq=>{
      add('circle',{class:'beck-est',cx:xAnel.toFixed(1),cy:yq.toFixed(1),r:'4.5'});
    });
    grupo.appendChild(svg);
    grupo.classList.add('svg-ok');
  });
}
if(document.fonts&&document.fonts.ready){document.fonts.ready.then(desenharBeck);}
window.addEventListener('load',desenharBeck);
window.addEventListener('resize',desenharBeck);
window.addEventListener('beforeprint',desenharBeck);
"""

JS_INTERATIVO = """
const F=JSON.parse(document.getElementById('fontes').textContent),d=document.getElementById('fonte');
document.addEventListener('click',e=>{const el=e.target.closest('[data-f]');if(!el)return;
  const c=d.querySelector('.corpo-d');c.innerHTML='';
  for(const id of el.dataset.f.split(' ')){const f=F[id];if(!f)continue;
    const h=document.createElement('h3');h.textContent=`Peça ${f.peca} · ${f.tipo} · p. ${f.pagina}`;
    const t=document.createElement('p');t.className='trecho';t.textContent=f.texto;c.append(h,t);}
  d.querySelector('.titulo-d').textContent=el.dataset.t||'Fonte';d.showModal();});
d.querySelector('button').onclick=()=>d.close();
d.addEventListener('click',e=>{if(e.target===d)d.close();});
const tema=document.getElementById('tema');tema.textContent=document.documentElement.dataset.theme==='dark'?'versão clara':'versão escura';
tema.onclick=e=>{e.preventDefault();const r=document.documentElement;r.dataset.theme=r.dataset.theme==='dark'?'light':'dark';
  tema.textContent=r.dataset.theme==='dark'?'versão clara':'versão escura';};
"""


def _b64(nome: str) -> str:
    return base64.b64encode((ASSETS / nome).read_bytes()).decode("ascii")


def _grao(nome: str) -> str:
    return (ASSETS / nome).read_text(encoding="ascii").strip()


def _f(ids: list[str], titulo: str) -> str:
    return f' data-f="{escape(" ".join(ids))}" data-t="{escape(titulo)}"' if ids else ""


def _resposta(texto: str) -> str:
    for inicio in ("Até agora, sim.", "Até agora, não.", "Ainda sem resposta."):
        if texto.startswith(inicio):
            return f"<b>{escape(inicio)}</b>{escape(texto[len(inicio):])}"
    return escape(texto)


def _linhas(p: dict) -> list[str]:
    linhas: list[tuple[str, str]] = []
    for fase in p["fases"]:
        aberto = " aberto" if fase.get("aberto") else ""
        linhas.append((aberto, f'<div class="r fase{{cls}}"><div class="eixo"><i class="anel"></i></div>'
                               f'<div class="titulo"><b>{escape(fase["nome"])}</b><span>{escape(fase.get("periodo", ""))}</span></div></div>'))
        eventos = [x for x in p["atos"] + p["marcos"] if x["fase"] == fase["id"]]
        for a in sorted(eventos, key=lambda x: (x["data"], x.get("ordem", 0))):
            if "titulo" in a:
                mc = a
                pedidos = "".join(f"<li>{escape(x['pretensao'])}: {escape(x['resultado'])}</li>" for x in mc["pedidos"])
                classe = "definitiva" if mc.get("tipo") in ("sentença", "acórdão", "terminativa") else "interlocutoria"
                linhas.append((aberto, f'<div class="r marco {classe}{{cls}}"><div class="eixo"><i class="losango"></i></div>'
                                       f'<div class="data">{escape(data_curta(mc["data"]))}</div>'
                                       f'<div class="corpo"><b{_f(mc["fonte"], mc["titulo"])}>{escape(mc["titulo"].rstrip("."))}</b>'
                                       f'{"<ul>" + pedidos + "</ul>" if pedidos else ""}</div></div>'))
                continue
            data = data_curta(a["data"])
            quem = {"autor": p["colunas"]["autor"], "reu": p["colunas"]["reu"]}
            itens = a["questoes"] + ([{"mais": a["mais_questoes"]}] if a.get("mais_questoes") else [])
            if not itens:
                linhas.append((aberto, f'<div class="r ato{{cls}}"><div class="eixo"></div>'
                                       f'<div class="data"><i class="tique {a["lado"]}"></i>{escape(data)}</div>'
                                       f'<div class="texto so"{_f(a["fonte"], data)}>{escape(a["texto"])}</div></div>'))
                continue
            n_ = len(itens)
            celulas = [
                f'<div class="eixo" style="grid-row:1/span {n_}"></div>',
                f'<div class="data" style="grid-row:1;grid-column:2"><i class="tique {a["lado"]}"></i>{escape(data)}</div>',
                f'<div class="texto liga" style="grid-row:1/span {n_};grid-column:3"><span{_f(a["fonte"], data)}>'
                f'{escape(a["texto"])}</span><u></u></div>',
            ]
            for k, q in enumerate(itens, 1):
                pos = "um" if n_ == 1 else "inicio" if k == 1 else "fim" if k == n_ else ""
                celulas.append(f'<div class="ramo {pos}" style="grid-row:{k};grid-column:4"><i></i></div>')
                if "mais" in q:
                    celulas.append(f'<div class="rot mais" style="grid-row:{k};grid-column:5/-1">+{q["mais"]} questões</div>')
                    continue
                conf = '<span class="conf" title="A leitura da decisão diverge; conferir">?</span>' if q.get("conferir") else ""
                celulas += [
                    f'<div class="cel rot" style="grid-row:{k};grid-column:5"{_f(q["fonte"], q["rotulo"])}>{escape(q["rotulo"])}</div>',
                    f'<div class="cel" style="grid-row:{k};grid-column:6"{_f(q["fonte_autor"], quem["autor"])}>{escape(q["autor"])}</div>',
                    f'<div class="cel" style="grid-row:{k};grid-column:7"{_f(q["fonte_reu"], quem["reu"])}>{escape(q["reu"])}</div>',
                    f'<div class="cel juiz" style="grid-row:{k};grid-column:8"{_f(q["fonte_juizo"], "Juízo")}>'
                    f'<i class="m {q["marca"]}"></i><b>{escape(q["juizo"])}</b>{conf}</div>',
                ]
            linhas.append((aberto, f'<div class="r grupo{{cls}}">{"".join(celulas)}</div>'))
    saida = []
    for n, (aberto, h) in enumerate(linhas):
        cls = aberto + (" primeira" if n == 0 else "") + (" ultima" if n == len(linhas) - 1 else "")
        saida.append(h.replace("{cls}", cls))
    return saida


CORES_SETA = {"autor": "var(--autor)", "reu": "var(--reu)", "juizo": "var(--juizo)", "neutro": "var(--suave)"}
LEGENDA_REDE = (("autor", "parte autora"), ("reu", "parte ré"), ("juizo", "o juízo"), ("neutro", "ligação entre itens"))


def _rede(p: dict) -> str:
    g = p.get("rede")
    if not g or not g.get("nos"):
        return ""
    setas = "".join(
        f'<marker id="s-{k}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
        f'orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{v}"/></marker>'
        for k, v in CORES_SETA.items()
    )
    caminhos = "".join(
        f'<path class="r2 {c["classe"]}" d="{c["d"]}" marker-end="url(#s-{c["classe"]})"/>'
        for c in g["caminhos"]
    )
    rotulos = []
    for r in g["rotulos"]:
        x, y = r["x"], r["y"]
        extra = f' transform="rotate(-90 {x} {y})"' if r.get("girar") else ""
        rotulos.append(f'<text class="v2 {r["classe"]}" x="{x}" y="{y}"{extra}>{escape(r["texto"])}</text>')
    caixas = []
    for n in g["nos"]:
        estilo = f'left:{n["x"]:.0f}px;top:{n["y"]:.0f}px;width:{n["w"]:.0f}px;min-height:{n["h"]:.0f}px'
        sub = f'<small>{escape(n["sub"])}</small>' if n.get("sub") else ""
        caixas.append(
            f'<div class="n2 {n["tipo"]} {n["lado"]}" style="{estilo}"{_f(n.get("fonte", []), n["texto"])}>'
            f'<span>{escape(n["texto"])}</span>{sub}</div>'
        )
    leg = "".join(
        f'<span><svg width="30" height="10"><path class="r2 {c}" d="M1,5 H24" marker-end="url(#s-{c})"/></svg>{t}</span>'
        for c, t in LEGENDA_REDE
    )
    return f"""
<div class="folha p2">
<h2>A rede do caso</h2>
<p class="sub2">Cada seta é uma frase: quem sustenta o quê, o que fundamenta cada tese, que normas a questão discute e o que
o juízo fez. Questões com borda tracejada ainda não foram decididas. Clique num item para ver o trecho.</p>
<div class="leg2">{leg}</div>
<div class="rolar"><div class="rede2" style="width:{g['largura']}px;height:{g['altura']}px">
<svg width="{g['largura']}" height="{g['altura']}"><defs>{setas}</defs>{caminhos}{"".join(rotulos)}</svg>
{"".join(caixas)}
</div></div>
</div>"""


def _quem(p: dict) -> str:
    cartoes = p.get("quem") or []
    if not cartoes:
        return ""
    html_ = []
    for c in cartoes:
        ramos = []
        for r in c["ramos"]:
            itens = "".join(f'<li{_f(x["fonte"], x["texto"])}>{escape(x["texto"])}</li>' for x in r["itens"])
            if r.get("mais"):
                itens += f'<li class="mais3">e mais {r["mais"]}</li>'
            ramos.append(f'<div class="ramo3"><em>{escape(r["verbo"])}</em><ul>{itens}</ul></div>')
        q = c.get("qualificacao")
        rodape = f'<p class="qual3"{_f(q["fonte"], c["nome"])}>{escape(q["texto"])} ({escape(q["onde"])})</p>' if q else ""
        html_.append(
            f'<div class="estrela3 {c["lado"]}"><div class="bola3 {c["lado"]}"><b>{escape(c["nome"])}</b>'
            f'<small>{escape(c["papel"])}</small></div><div class="ramos3">{"".join(ramos)}</div>{rodape}</div>'
        )
    return f"""
<div class="folha p3">
<h2>Quem é quem</h2>
<p class="sub2">Quem fala por cada parte, onde aparece no processo e o que cada uma pediu. Clique num item para ver o trecho.</p>
<div class="grade3">{"".join(html_)}</div>
</div>"""


def html(p: dict) -> str:
    f = p.get("ficha") or {}
    linha1 = " · ".join(
        x for x in (" ".join(y for y in (f.get("classe"), p.get("processo")) if y), f.get("orgao") or p.get("juizo"), f.get("relator"))
        if x
    )
    linha2 = " · ".join(
        x for x in (
            f"Valor da causa {f['valor']}" if f.get("valor") else "",
            f"Distribuída em {f['distribuicao']}" if f.get("distribuicao") else "",
            f"Situação em {data_curta(p['situacao_em'])}" if p.get("situacao_em") else "",
        )
        if x
    )
    ident = escape(linha1) + (f"<br>{escape(linha2)}" if linha2 else "")
    partes = "".join(
        f'<span><i class="m {l["id"]}"></i>{escape(l["nome"])}{", " + escape(l["papel"]) if l["papel"] else ""}</span>'
        for l in p["lados"]
    )
    cab = (
        f'<div class="r cab"><div class="vazio"></div><div>Data</div><div>O que aconteceu</div>'
        f'<div class="vazio"></div><div class="cab-q">Questão</div><div class="autor">{escape(p["colunas"]["autor"])}</div>'
        f'<div class="reu">{escape(p["colunas"]["reu"])}</div><div class="juizo">Juízo</div></div>'
    )
    css = (
        CSS.replace("__ARCHIVO__", _b64("Archivo_normal.woff2"))
        .replace("__GARAMOND__", _b64("EBGaramond_normal.woff2"))
        .replace("__GRAO_CLARO__", _grao("grao_claro.b64"))
        .replace("__GRAO_ESCURO__", _grao("grao_escuro.b64"))
    )
    fontes = json.dumps(p["fontes"], ensure_ascii=False).replace("</", "<\\/")
    return f"""<!doctype html>
<html lang="pt-BR" data-theme="light">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(p["titulo"])}</title>
<script>if(/[?&]theme=dark/.test(location.search))document.documentElement.dataset.theme="dark"</script>
<style>{css}</style>
</head>
<body>
<div class="folha">
<h1>{escape(p["titulo"])}</h1>
<p class="ident">{ident}</p>
<p class="perg">{escape(p.get("pergunta", ""))}</p>
<p class="resp"{_f(p.get("resposta_fonte", []), "Resposta até agora")}>{_resposta(p.get("resposta", ""))}</p>
<div class="partes">{partes}</div>
<div class="rolar"><div class="crono">
{cab}
{chr(10).join(_linhas(p))}
</div></div>
<div class="rodape"><span>Clique num texto para ver o trecho do processo.</span><a id="tema" href="?theme=dark">versão escura</a></div>
</div>{_rede(p)}{_quem(p)}
<dialog id="fonte"><div class="cab-d"><span class="titulo-d"></span><button aria-label="Fechar">×</button></div><div class="corpo-d"></div></dialog>
<script type="application/json" id="fontes">{fontes}</script>
<script id="script-beck">{JS_BECK}</script>
<script id="script-interativo">{JS_INTERATIVO}</script>
</body>
</html>
"""
