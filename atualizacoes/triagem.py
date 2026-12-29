"""Correspondências literais com o edital de Delegado PCMG 01/2024, pp. 51–54."""

import re
from datetime import date
from unicodedata import normalize

from controle_stf import ficha_stf
from fontes import sha

# Item, página, tópico, expressão aplicada ao tema ou à ementa (sem acentos).
REGRAS = [
    (
        "3.11.3",
        51,
        "Segurança pública",
        r"\bseguranca publica\b|\barts?\.\s*[^;]{0,90}\b144(?:-[ab])?"
        r"\b[^;]{0,40}\bconstituicao federal\b",
    ),
    ("4.6", 52, "Prescrição civil", r"\bcodigo civil\b.{0,160}\bprescri(?:cao|cional)"),
    ("5.25", 53, "Crimes ambientais", r"\b9\.605\b|lei (?:dos |de )?crimes ambientais"),
    ("5.25", 53, "Lavagem de dinheiro", r"\b9\.613\b|lavagem de dinheiro"),
    ("6.13.2.4", 54, "Acordo de não persecução penal", r"nao persecu[cç]ao penal|\banpp\b"),
    ("6.15", 54, "Prova", r"prova testemunhal|testemunho de .?ouvir dizer"),
    ("6.16", 54, "Nulidades", r"\bnulidade (?:processual penal|da prova penal)"),
    (
        "6.22.6",
        54,
        "Reconhecimento de pessoas",
        r"reconhecimento (?:de pessoas|fotografico|pessoal)",
    ),
    ("6.22.9", 54, "Busca e apreensão", r"\bbusca e apreensao\b"),
    ("6.22.11", 54, "Prisão em flagrante", r"\bprisao em flagrante\b"),
    ("6.22.12", 54, "Prisão preventiva", r"\bprisao preventiva\b"),
    ("6.22.13", 54, "Liberdade provisória", r"\bliberdade provisoria\b"),
    ("6.23.1", 54, "Execução penal", r"\b7\.210\b|lei de execucao penal"),
    ("6.23.2", 54, "Crimes hediondos", r"\b8\.072\b|crimes? hediondos?"),
    (
        "6.23.3",
        54,
        "Crimes contra a ordem tributária",
        r"\b8\.137\b|crime[s]? contra a ordem tributaria",
    ),
    ("6.23.5", 54, "Código de Trânsito Brasileiro", r"\b9\.503\b|codigo de transito brasileiro"),
    ("6.23.6", 54, "Estatuto do Desarmamento", r"\b10\.826\b|estatuto do desarmamento"),
    ("6.23.7", 54, "Lei Maria da Penha", r"\b11\.340\b|lei maria da penha"),
    ("6.23.8", 54, "Lei de Drogas", r"\b11\.343\b|lei de drogas"),
    ("6.23.9", 54, "Organizações criminosas", r"\b12\.850\b|organizac(?:ao|oes) criminosa"),
    ("6.23.10", 54, "Abuso de autoridade", r"\b13\.869\b|abuso de autoridade"),
    (
        "6.23.17",
        54,
        "Estatuto da Criança e do Adolescente",
        r"\b8\.069\b|estatuto da crianca e do adolescente",
    ),
    ("6.23.28", 54, "Prisão temporária", r"\b7\.960\b|prisao temporaria"),
    ("6.23.29", 54, "Licitações", r"\b14\.133\b"),
]


def simples(texto):
    return normalize("NFKD", texto).encode("ascii", "ignore").decode().lower()


def vinculo(reg):
    tipo = reg["tipo"]
    if tipo == "ementa":
        alvo = reg["texto"]
    elif tipo == "tese":
        alvo = reg["contexto"]
    else:
        alvo = reg["titulo"]
    achados = [(i, t) for i, _, t, padrao in REGRAS if re.search(padrao, simples(alvo))]
    if len(achados) != 1:
        return None
    i, t = achados[0]
    if i.startswith("6.") and int(i.split(".")[1]) < 23:
        if (
            "PENAL" not in reg.get("ramo", "")
            and reg.get("orgao") != "S3"
            and not re.search(r"processo penal|processual penal|persecução penal", alvo, re.I)
        ):
            return None
        disciplina = "Direito Processual Penal"
    elif i.startswith("3."):
        if not reg["titulo"].startswith("Emenda Constitucional"):
            return None
        disciplina = "Direito Constitucional"
    elif i.startswith("4."):
        disciplina = "Direito Civil"
    elif i == "6.23.29":
        disciplina = "Direito Administrativo"
    else:
        disciplina = "Legislação Penal Especial"
    return i, t, disciplina


def ficha(nome, chave, reg, url, consulta):
    tipo = reg["tipo"]
    if tipo == "acordao" and reg["data"] <= consulta:
        return ficha_stf(chave, reg, consulta)
    if tipo not in {"ementa", "tese", "destaque"} or not reg["texto"] or not reg["data"]:
        return None
    if date.fromisoformat(reg["data"]) > date.fromisoformat(consulta):
        return None
    if tipo == "tese" and simples(reg["situacao"]) not in {
        "acordao publicado",
        "transito em julgado",
        "acordao de merito publicado",
    }:
        return None
    match = vinculo(reg)
    if not match:
        return None
    item, topico, disciplina = match
    origem = nome.split(" · ")[0]
    rotulo = {"ementa": "Ementa oficial", "tese": "Tese oficial", "destaque": "Destaque oficial"}[
        tipo
    ]
    ref = reg.get("edicao") or ("Publicação no DOU" if tipo == "ementa" else reg["titulo"])
    trecho = reg["texto"]
    return dict(
        id="oficial-" + sha((nome + ":" + chave).encode())[:20],
        origem=origem,
        tipo="oficial",
        item=item,
        topico=topico,
        disciplina=disciplina,
        data=reg["data"],
        titulo=reg["titulo"] if tipo != "destaque" else reg["titulo"].split(". ")[0],
        resumo=trecho,
        contexto=reg["contexto"],
        referencia=rotulo + " · " + ref,
        publicacao=reg.get("edicao") or ("DOU" if tipo == "ementa" else "Acórdão"),
        fontes=[dict(nome=ref, url=reg.get("url", url), trecho=trecho, consulta=consulta)],
    )
