"""Tabela pública do TJSP. Detecta diferenças para revisão, sem anunciar julgamentos."""

import re
import subprocess
from datetime import date

from extrair import data_br, limpar, texto
from fontes import sha

NOME = "TJSP · Temas do STF com incidência em SP"
URL = "https://www.tjsp.jus.br/NugepNac/RepercussaoGeral"
SITE = "https://www.tjsp.jus.br"
ANUNCIO = r"/NugepNac/RepercussaoGeral/Comunicado\?codigoComunicado=\d+&pagina=1"
ARQUIVO = r"https://api\.tjsp\.jus\.br/Handlers/Handler/FileFetch\.ashx\?codigo=\d+"


def endereco(b, formato):
    links = re.findall(r"""(?is)<a\b[^>]*?\bhref=["']([^"']+)["'][^>]*>(.*?)</a>""", texto(b))
    itens = {
        link.replace("&amp;", "&")
        for link, rotulo in links
        if re.fullmatch(formato, link.replace("&amp;", "&"))
        and "tabela completa" in limpar(rotulo).lower()
    }
    if len(itens) != 1:
        raise ValueError("Tabela de repercussão geral do TJSP não identificada")
    return itens.pop()


def extrair_pdf(pdf):
    if not pdf.startswith(b"%PDF-"):
        raise ValueError("O arquivo do TJSP não é um PDF")
    try:
        resultado = subprocess.run(
            ["pdftotext", "-raw", "-enc", "UTF-8", "-", "-"],
            input=pdf,
            capture_output=True,
            timeout=45,
            check=True,
        )
    except (OSError, subprocess.SubprocessError) as err:
        raise ValueError("Falha na leitura com pdftotext (Poppler)") from err
    return resultado.stdout.decode("utf-8").replace("\r", "")


def ler_tabela(conteudo, dia):
    cabecalho = " ".join(conteudo[:6000].split())
    if not all(
        m in cabecalho
        for m in (
            "TRIBUNAL DE JUSTIÇA DO ESTADO DE SÃO PAULO",
            "TEMAS COM INCIDÊNCIA NO TJSP",
            "REPERCUSSÃO GERAL",
            "TABELA COMPLETA",
            "Tese firmada",
        )
    ):
        raise ValueError("Cabeçalho de repercussão geral incompatível")
    if not dia or "Atualização: " + dia not in cabecalho or data_br(dia) > date.today().isoformat():
        raise ValueError("Data da tabela divergente do comunicado")
    conteudo = re.sub(
        r"TRIBUNAL DE JUSTIÇA DO ESTADO DE SÃO PAULO.*?REPERCUSSÃO GERAL",
        "",
        conteudo,
        count=1,
        flags=re.S,
    )
    conteudo = re.sub(
        r"Tema\s+Código\s+SAJ\s+Palavras-\s*Chave\s+Título\s+Tese firmada\s+Observação",
        " ",
        conteudo,
    )
    partes = re.split(r"(?m)^(\d{1,4})\s+\d{4,6}\b", conteudo)
    registros = {}
    for num, bloco in zip(partes[1::2], partes[2::2], strict=True):
        if num in registros:
            raise ValueError("Número de tema duplicado na tabela")
        linha = " ".join(bloco.split())
        confirma = re.match(r"(?i)Temas? n[.º°\s]+(\d+)\b", linha)
        pendente = not confirma or confirma[1] != num
        registros[num] = dict(
            tipo="pendente" if pendente else "tabela",
            titulo=f"Tema {num} · TJSP" + (" · Conferir identificação" if pendente else ""),
            texto=linha,
            data="",
        )
    if len(registros) < 900:
        raise ValueError("Tabela do TJSP incompleta ou em formato novo")
    return registros


def consultar(rede):
    anuncio = SITE + endereco(rede.baixar(URL), ANUNCIO)
    pagina = rede.baixar(anuncio)
    datas = re.findall(r"(?i)<time>\s*(\d\d/\d\d/\d{4})\s*</time>", texto(pagina))
    if len(datas) != 1 or "incidência no Tribunal de Justiça do Estado de São Paulo" not in limpar(
        texto(pagina)
    ):
        raise ValueError("Comunicado de repercussão geral do TJSP não reconhecido")
    url = endereco(pagina, ARQUIVO)
    pdf = rede.baixar(url)
    itens = ler_tabela(extrair_pdf(pdf), datas[0])
    rede.registros[-1].update(tabela=data_br(datas[0]), sha256=sha(pdf))
    return itens
