"""Acórdãos do STF indexados pelo Senado. Consulta pública, sem acesso a /processos."""

import json
import re
from datetime import date, timedelta
from urllib.parse import parse_qs, urlsplit

from extrair import data_br
from fontes import juris, sha

PREFIXO = "Senado · STF "
API = juris.vl.API
CLASSES = {
    "ADI": ("ADI", "3.12.1.3.1", "Ação direta de inconstitucionalidade", 51),
    "ADO": ("ADO", "3.12.1.3.2", "Inconstitucionalidade por omissão", 51),
    "ADC": ("ADCon", "3.12.1.3.3", "Ação declaratória de constitucionalidade", 52),
    "ADPF": ("ADPF", "3.12.1.3.4", "Arguição por descumprimento de preceito fundamental", 52),
}


def lista(classe, ano):
    return f"{API}lista.json?tipo={CLASSES[classe][0]}&ano={ano}"


def candidatos(b, classe, ano):
    raiz = json.loads(b)["ListaDocumento"]
    if str(raiz["Metadados"]["VersaoServico"]) != "3":
        raise ValueError("Versão desconhecida da lista do Senado")
    docs = raiz["documentos"]
    if docs == "":
        return []
    itens = docs["documento"]
    itens = itens if isinstance(itens, list) else [itens]
    for item in itens:
        if not (
            item["tipo"] == CLASSES[classe][0]
            and re.fullmatch("[0-9]+", str(item["id"]))
            and re.fullmatch("[0-9]+", str(item["numero"]))
            and data_br(item["dataassinatura"]).startswith(str(ano) + "-")
        ):
            raise ValueError("Classe, ano ou identificação incompatível no Senado")
    return itens


def conferir(b, item, classe):
    """Confronta as duas representações do registro e exige publicação original identificada."""
    doc = juris.vl._documento(json.loads(b))
    ident = doc["identificacao"]
    sigla = CLASSES[classe][0].lower()
    numero = str(item["numero"])
    assinatura = data_br(item["dataassinatura"])
    urn = f"urn:lex:br:supremo.tribunal.federal:acordao;{sigla}:{assinatura};{numero}"
    if (
        str(doc["id"]) != str(item["id"])
        or any(ident[k] != item[k] for k in ("tipo", "numero", "norma", "dataassinatura"))
        or ident.get("urlDocumento") != "https://normas.leg.br/?urn=" + urn
    ):
        raise ValueError("Identificação do acórdão não confere")
    ementa = juris.ws(doc.get("ementa"))
    if not ementa or ementa != juris.ws(item.get("ementa")):
        raise ValueError("Ementa ausente ou divergente")
    pubs = doc["publicacoes"]["publicacao"]
    originais = [
        p
        for p in (pubs if isinstance(pubs, list) else [pubs])
        if p.get("tipo") == "PUB" and p.get("siglaFonte", "").startswith("DOU-")
    ]
    if len(originais) != 1:
        raise ValueError("Publicação original no DOU não identificada")
    pub = originais[0]
    dia = data_br(pub["data"])
    url = urlsplit(pub.get("urlPubOficial", ""))
    query = parse_qs(url.query)
    if not (
        dia
        and dia >= assinatura
        and pub["siglaFonte"] == "DOU-" + dia
        and url.scheme == "https"
        and url.netloc == "pesquisa.in.gov.br"
        and url.path == "/imprensa/jsp/visualiza/index.jsp"
        and query.get("data") == [pub["data"]]
        and query.get("pagina") == [str(pub["pagina"])]
    ):
        raise ValueError("Data ou página do DOU divergente")
    return dict(
        data=dia,
        texto=ementa,
        assinatura=assinatura,
        classe=classe,
        dou=pub["urlPubOficial"],
        pagina=str(pub["pagina"]),
        tipo="acordao",
    )


def consultar(rede, nome, url):
    classe = nome.removeprefix(PREFIXO)
    ano = int(url[-4:])
    hoje = date.today()
    inicio = hoje - timedelta(days=100)
    saida = {}
    grupos = {}
    for a in range(inicio.year, ano + 1):
        for item in candidatos(rede.baixar(lista(classe, a)), classe, a):
            if data_br(item["dataassinatura"]) < inicio.isoformat():
                continue
            codigo = str(item["id"])
            link = f"{API}{codigo}.json"
            titulo = classe + " " + format(int(item["numero"]), ",").replace(",", ".")
            b = rede.baixar(link)
            try:
                reg = conferir(b, item, classe)
            except (KeyError, ValueError, TypeError, AttributeError) as erro:
                saida["pendente-" + codigo] = dict(
                    tipo="pendente",
                    titulo=titulo,
                    texto=str(erro),
                    data="",
                    url=link,
                    documento=sha(b),
                )
                continue
            # Mesma ementa na mesma página do DOU, na mesma data e classe.
            chave = sha(json.dumps(reg, sort_keys=True).encode())
            grupos.setdefault(chave, []).append((codigo, titulo, link, reg, sha(b)))
    for grupo in grupos.values():
        grupo.sort()
        codigo, _, link, reg, digest = grupo[0]
        reg.update(
            titulo=" e ".join(g[1] for g in grupo),
            url=link,
            documento=digest,
            codigos=[g[0] for g in grupo],
        )
        saida["stf-" + codigo] = reg
    return saida


def ficha_stf(chave, reg, consulta):
    """O tipo de ação sozinho não basta para afirmar relevância material para a PCMG."""
    if not re.search(
        r"\b(código penal|código de processo penal|segurança pública|"
        r"polícia civil|lei maria da penha|sistema penitenciário|"
        r"lei de execução penal|investigação criminal)\b",
        reg["texto"],
        re.I,
    ):
        return None
    classe = reg["classe"]
    _, item, _, _ = CLASSES[classe]
    trecho = reg["texto"]
    return dict(
        id=chave,
        origem="STF",
        tipo="oficial",
        item=item,
        disciplina="Direito Constitucional",
        topico="Controle de constitucionalidade",
        data=reg["data"],
        publicacao="DOU",
        titulo=reg["titulo"],
        resumo=trecho,
        referencia="Acórdão do STF · Ementa via Senado",
        contexto=f"Publicação original no DOU, p. {reg['pagina']}. O Senado indexou a ementa.",
        fontes=[
            dict(nome="Registro do Senado", url=reg["url"], trecho=trecho, consulta=consulta),
            dict(
                nome="Publicação no DOU",
                url=reg["dou"],
                trecho="Página " + reg["pagina"],
                consulta=consulta,
            ),
        ],
    )
