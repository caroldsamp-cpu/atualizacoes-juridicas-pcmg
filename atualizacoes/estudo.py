"""Extração literal para estudo. Só usa documentos públicos obtidos pela Rede da coleta."""

import re
from urllib.parse import urljoin, urlsplit

from extrair import data_br, limpar, texto
from fontes import PLANALTO

PARAGRAFO = re.compile(r"(?is)<p\b[^>]*>(.*?)</p>")
LINK = re.compile(r"""(?i)href=["']([^"']+)["']""")
ART = re.compile(r"^[“\"‘]?\s*Art\.\s*(\d+(?:\.\d{3})*(?:-[A-Z])?)(?:º|°|o)?\b", re.I)


def corpo(html, item):
    titulo = item["titulo"]
    inicio = re.search(
        r"(?i)\b" + re.escape(titulo).replace("º", "[º°o]") + r"\s*,", limpar(html[:12000])
    )
    if not inicio:
        raise ValueError("Número da norma divergente")
    saida = []
    encerrado = False
    publicacao = ""
    for bloco in PARAGRAFO.findall(html):
        linha = limpar(bloco)
        if not linha:
            continue
        if re.match("Este texto não substitui", linha, re.I):
            m = re.search(r"DOU\s+(?:de\s+)?(\d[\d .\/]+)", linha, re.I)
            publicacao = data_br(m[1]) if m else ""
            break
        if re.match(r"Brasília\s*,", linha, re.I):
            encerrado = True
        elif not encerrado and (saida or re.match(r"Art\.\s*1[º°o.]", linha, re.I)):
            if "�" in linha or re.search(r"(?i)<(?:del|strike|s)\b|line-through", bloco):
                raise ValueError("Dispositivo com supressão ou texto ilegível")
            saida.append(linha)
    if not saida or not encerrado or publicacao != item["data"]:
        raise ValueError("Texto ou publicação não conferem")
    if len("\n".join(saida)) > 180000:
        raise ValueError("Norma extensa exige conferência")
    return saida


def remissoes(html, url):
    for ref in LINK.findall(html):
        alvo = urljoin(url, ref)
        if not alvo.startswith(PLANALTO):
            continue
        path = urlsplit(alvo)
        if not path.query and re.fullmatch(r"[\w./-]+\.html?", path.path, re.I):
            yield alvo


def extrair_norma(item, rede, consulta, cache):
    url = item["fontes"][0]["url"]
    html = texto(rede.baixar(url))
    if rede.registros[-1]["url"].lower() != url.lower():
        raise ValueError("Outra norma no destino")
    linhas = corpo(html, item)
    dados = dict(linhas=linhas, consulta=consulta)
    destinos = list(remissoes(html, url))
    vetos = {v for v in destinos if "/msg/vep/" in v.lower() and "#" not in v}
    if len(vetos) == 1:
        dados["veto"] = vetos.pop()
    bases = dict.fromkeys(v.split("#")[0] for v in destinos if "#art" in v.lower())
    pares = []
    for base in list(bases)[:4]:
        if base not in cache:
            try:
                cache[base] = texto(rede.baixar(base))
            except (OSError, ValueError):
                cache[base] = ""
        if cache[base]:
            pares.extend(comparar(linhas, cache[base], base, url))
    if pares:
        dados["pares"] = pares
    return dados


def normalizar(s):
    return re.sub(r"\s+", "", s.replace("–", "-").replace("—", "-")).casefold()


def marcador(s):
    m = re.match(
        r"(?:Pena\b|Art\.\s*\d+(?:\.\d{3})*(?:-[A-Z])?|§\s*\d+[º°]?(?:-[A-Z])?|[IVXLCDM]+\s*[-–])",
        s,
    )
    return normalizar(m[0]) if m else ""


def comparar(linhas, consolidada, base, url):
    """Exige supressão contígua, mesmo dispositivo, atribuição e correspondência literal."""
    pares = []
    anterior = ""
    artigo = ""
    novos = set()
    secao = ""
    for linha in linhas:
        inicio = ART.match(linha)
        if inicio:
            secao = inicio[1]
        novos.add((secao, normalizar(re.sub(r'[”"]\s*(?:\(NR\))?$', "", linha.lstrip('“"')))))
    for bloco in PARAGRAFO.findall(consolidada):
        linha = limpar(bloco)
        if not linha:
            continue
        inicio = ART.match(linha)
        if inicio:
            artigo = inicio[1]
        velha, anterior = anterior, ""
        corte = re.search(r"(?is)<strike\b[^>]*>(.*?)</strike>", bloco)
        if corte and limpar(corte[1]) == linha:
            anterior = (artigo, re.split(r"\s*\((?:Redação dada|Incluído) pel", linha)[0])
            continue
        if not velha or not artigo or velha[0] != artigo or "(Redação dada pel" not in linha:
            continue
        referencias = {s.split("#")[0].lower() for s in remissoes(bloco, base)}
        if referencias != {url.lower()} or re.search(
            r"(?i)<(?:del|strike|s)\b|line-through", bloco
        ):
            continue
        nova = linha.split("(Redação dada pel")[0].strip()
        if not marcador(nova) or marcador(nova) != marcador(velha[1]):
            continue
        if (artigo, normalizar(nova)) in novos and nova != velha[1]:
            pares.append(["Art. " + artigo, velha[1], nova, base])
    return pares


def completar(fichas, rede, consulta):
    cache = {}
    pendentes = {}
    for i in fichas:
        if i["origem"] != "Planalto" or i["tipo"] != "oficial":
            continue
        try:
            i["norma"] = extrair_norma(i, rede, consulta, cache)
        except (ValueError, OSError) as erro:
            pendentes[i["id"]] = dict(url=i["fontes"][0]["url"], motivo=type(erro).__name__)
    print("Íntegras do Planalto", sum("norma" in i for i in fichas), "pendentes", len(pendentes))
    return pendentes
