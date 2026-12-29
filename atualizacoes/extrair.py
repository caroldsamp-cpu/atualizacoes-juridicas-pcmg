"""Leitores sem rede. Só texto identificado na própria publicação pode gerar ficha."""

import json
import re
from datetime import date
from urllib.parse import urljoin

from fontes import DIPLOMAS, juris

limpar = juris._sem_tags
MESES = (
    "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro"
).split()


def texto(b):
    if b.startswith((b"\xff\xfe", b"\xfe\xff")):
        return b.decode("utf-16", errors="replace")
    try:
        return b.decode("utf-8-sig")
    except UnicodeDecodeError:
        return b.decode("cp1252", "replace")


def data_br(s):
    if not s:
        return ""
    if re.fullmatch(r"\d{4}-\d\d-\d\d", s):
        return date.fromisoformat(s).isoformat()
    m = re.match(r"(\d{1,2})\s*[./]\s*(\d{1,2})\s*[./]\s*(\d{4})", s)
    if m:
        d, mes, a = map(int, m.groups())
        return date(a, mes, d).isoformat()
    return ""


def quadros(html, url):
    """Quadros de legislação do Planalto. Data do DOU, não a assinatura."""
    out = {}
    for tr in re.findall(r"(?is)<tr\b[^>]*>(.*?)</tr>", html):
        cells = re.findall(r"(?is)<td\b[^>]*>(.*?)</td>", tr)
        if len(cells) < 2:
            continue
        link = re.search(r"""(?i)href=["']((lcp|emc|l)(\d+)\.htm)["']""", cells[0])
        if not link:
            continue
        href, tipo, numero = link.groups()
        tipo = tipo.lower()
        nome = {"l": "Lei", "emc": "Emenda Constitucional", "lcp": "Lei Complementar"}[tipo]
        cab = limpar(cells[0])
        pub = re.search(r"(?i)\bDOU\s+(?:de\s+)?(\d[\d. /]+)", cab)
        dia = data_br(pub[1]) if pub else ""
        ementa = limpar(cells[1])
        if not ementa:
            continue
        out[tipo + numero] = dict(
            titulo=f"{nome} nº {int(numero):,}".replace(",", "."),
            data=dia,
            texto=ementa,
            contexto=cab,
            url=urljoin(url, href),
            tipo="ementa",
        )
    return out


def informativo_stj(html):
    out = {}
    partes = re.split(r'<div id="urlNota\d+">[^<]*@CNOT=(\d+)</div>', html)
    for chave, bloco in zip(partes[1::2], partes[2::2], strict=True):
        nota = re.search(r'(?is)id="temaNota\d+">(.*?)</div>', bloco)
        if not nota:
            raise ValueError("Nota sem título")
        m = re.search(
            r"(?i)n[º°.]?\s*(\d+)\s*[-–]\s*(\d+) de (\w+) de (\d{4})\.\s*(.+)", limpar(nota[1])
        )
        if not m:
            raise ValueError("Data do informativo não reconhecida")
        dia = date(int(m[4]), MESES.index(m[3].lower()) + 1, int(m[2])).isoformat()
        partes_nota = [
            limpar(v)
            for v in re.findall(
                r'(?is)class="divCell clsInformativoTexto(?:Formatado)?">(.*?)</div>', bloco
            )
        ]
        if len(partes_nota) < 3:
            raise ValueError("Estrutura de nota incompleta")
        proc, ramo, assunto = partes_nota[:3]
        destaque = partes_nota[3] if len(partes_nota) >= 4 and ">Destaque</div>" in bloco else ""
        # Propostas de afetação e temas ainda sem tese não são decisões de mérito.
        if re.search(
            r"(?i)proposta de (?:submissão|afetação)|^Pro(?:RQF|AfR)", proc + " " + assunto
        ):
            destaque = ""
        base = re.search(
            r'(?is)>Informações do Inteiro Teor</div>.*?class="divCell '
            r'clsInformativoTexto(?:Formatado)?">(.*?)</div>',
            bloco,
        )
        paragrafos = re.findall(r"(?is)<p\b[^>]*>(.*?)</p>", base[1]) if base else []
        out["nota-" + chave] = dict(
            titulo=assunto,
            data=dia,
            texto=destaque,
            contexto=proc,
            ramo=ramo,
            edicao="Informativo " + m[1],
            tipo="destaque",
            fundamento="\n".join(limpar(p) for p in paragrafos) if destaque else "",
            url="https://scon.stj.jus.br/jurisprudencia/externo/informativo/?livre=%40CNOT%3D"
            + chave,
        )
    return out


def senado(b, nome):
    doc = juris.vl._documento(json.loads(b))
    if not doc:
        raise ValueError("Documento do Senado ausente")
    ident = doc["identificacao"]
    codigo = DIPLOMAS[nome.split(" · ")[1]]
    if "/" in codigo:
        tipo, num, ano = codigo.split("/")
        classe = {"LEI-n": "LEI"}.get(ident["tipo"], ident["tipo"])
        if (classe, str(int(ident["numero"])), ident["dataassinatura"][-4:]) != (tipo, num, ano):
            raise ValueError("Diploma divergente")
    elif ident.get("tipo") not in {"CON", "CON-v"}:
        raise ValueError("Constituição não identificada")
    vides = (doc.get("vides") or {}).get("vide", [])
    out = {}
    for v in vides if isinstance(vides, list) else [vides]:
        if v.get("comentario") in juris.vl.TIPOS_IGNORADOS:
            continue
        chave = str(v["codnormaposterior"])
        it = v.get("itens") or {}
        itens = it.get("item", []) if isinstance(it, dict) else []
        trechos = [
            juris.ws(str(i.get("dispositivo", "")) + " " + str(i.get("comentario", "")))
            for i in (itens if isinstance(itens, list) else [itens])
        ]
        info = juris.ws(" ".join([v.get("comentario") or "", v.get("nota") or ""] + trechos))
        reg = out.setdefault(
            chave,
            dict(
                titulo=v["nomeNormaPosterior"],
                data=data_br(v.get("datapub")),
                texto="",
                contexto=ident["normaNome"],
                tipo="referência",
            ),
        )
        reg["texto"] = juris.ws(reg["texto"] + " " + info)
    return out


def artigos(html):
    """Comparação por artigo, inclusive notas oficiais. Ignora navegação e rodapé."""
    out = {}
    atual = None
    for p in re.findall(r"(?is)<p\b[^>]*>(.*?)</p>", html):
        linha = limpar(p)
        m = re.match(r"(?i)^art\.\s*(\d+(?:\.\d{3})*)(?:[.º°o\s]*-([A-Z])\b)?", linha)
        if m:
            atual = m[1] + ("-" + m[2] if m[2] else "")
            out.setdefault(atual, [])
        if atual and linha:
            out[atual].append(linha)
    return {
        k: dict(titulo="Art. " + k, texto=" ".join(v), tipo="dispositivo", data="")
        for k, v in out.items()
    }


def temas(itens):
    return {
        str(n): dict(
            titulo=f"Tema {n}",
            texto=t.tese,
            contexto=t.questao or t.titulo,
            situacao=t.situacao,
            data=data_br(t.data_tese),
            tipo="tese",
            observacao=t.observacao,
            orgao=t.orgao,
        )
        for n, t in itens.items()
    }


def ler(nome, url, b):
    if nome.startswith("Senado"):
        return senado(b, nome)
    html = texto(b)
    if nome == "STJ · Informativos":
        return informativo_stj(html)
    if nome == "STJ · Repetitivos":
        return temas(juris.parse_temas_stj(html))
    if nome == "STF · Repercussão geral":
        return temas(juris.parse_rg_stf(html))
    if nome.startswith("STF · Súmulas"):
        return {
            str(n): dict(titulo=s.rotulo, texto=s.status, url=s.url, tipo="súmula", data="")
            for n, s in juris.parse_lista_sumulas_stf(html, "vinculantes" in nome).items()
        }
    if nome == "STF · Informativos":
        n = juris.parse_inf_stf_numero(html)
        if not n:
            raise ValueError("Edição do STF não identificada")
        return {str(n): dict(titulo=f"Informativo {n}", texto=limpar(html), tipo="edição", data="")}
    if nome.startswith(("Planalto · Leis", "Planalto · Emendas")):
        return quadros(html, url)
    return artigos(html)
