"""Gera apenas o site de leitura. A única entrada persistente é a versão pública anterior."""

import json
import re
from pathlib import Path
from urllib.parse import urlsplit

import coletar
import gerar


def catalogo(html):
    if '<meta name="edicao-publica" content="pcmg">' not in html:
        raise ValueError("Edição anterior incompatível")
    return json.loads(html.split('id="catalog">', 1)[1].split("</script>", 1)[0])


def reunir(atual, anterior):
    """Preserva cartões já publicados que saíram da janela das fontes rotativas."""
    existentes = {i["id"]: i for i in atual["itens"]}
    for item in anterior["itens"]:
        if item["tipo"] != "oficial":
            continue
        if item["id"] in existentes:
            novo = existentes[item["id"]]
            if item["resumo"] != novo["resumo"] or item["referencia"] != novo["referencia"]:
                raise ValueError("Extrato alterado. Conferir antes de publicar.")
            if item["fontes"][0]["url"] == novo["fontes"][0]["url"]:
                if "norma" in item and "norma" not in novo and item["data"] == novo["data"]:
                    novo["norma"] = item["norma"]
                if "fundamento" in item and "fundamento" not in novo:
                    novo["fundamento"] = item["fundamento"]
            continue
        if not re.fullmatch(r"(?:oficial-[a-f0-9]{20}|inf-stf-[a-f0-9]{20}|stf-\d+)", item["id"]):
            raise ValueError("Identificação de cartão inválida")
        for f in item["fontes"]:
            u = urlsplit(f["url"])
            if u.scheme != "https" or u.netloc not in gerar.ORIGENS[item["origem"]]:
                raise ValueError("Origem anterior inesperada")
        chave = item["item"]
        atual["edital"]["itens"].setdefault(chave, anterior["edital"]["itens"][chave])
        atual["itens"].append(item)
    antes, novo = anterior["boletim"], atual["boletim"]
    if antes["dia"] > novo["dia"]:
        raise ValueError("Relógio anterior à última edição publicada")
    if antes.get("informativo", 0) > novo.get("informativo", 0):
        novo.update(
            informativo=antes["informativo"], consulta=antes["consulta"], lacunas=antes["lacunas"]
        )
        novo["parcial"] = sorted(set(novo["parcial"]) | {"STF"})
    return atual


def montar(anterior, edicao):
    fontes = edicao["monitor"]["fontes"]
    if not any(
        f["resultado"] != "falha"
        and f["nome"].split(" · ")[0] in {"STF", "STJ", "Senado", "Planalto"}
        for f in fontes
    ):
        raise ValueError("Sem fonte jurídica acessível nesta rodada")
    dados = gerar.combinar(gerar.carregar(), edicao)
    atual = catalogo(gerar.html_publico(dados))
    saida = gerar.marcar_publica(gerar.pagina_html(reunir(atual, anterior), publica=True))
    if re.search(
        r"(?i)file:|\b[a-z]:[/\\]|/users/|/home/|localhost|[\w.+-]+@[\w.-]+\.[a-z]{2,}|\b\d{3}\.\d{3}\.\d{3}-\d{2}\b|github_pat_|gh[pousr]_",
        saida,
    ):
        raise ValueError("Conteúdo inadequado para publicação")
    return saida


if __name__ == "__main__":
    anterior = catalogo(Path("main/index.html").read_text(encoding="utf-8"))
    edicao = coletar.executar()
    html = montar(anterior, edicao)
    gerar.escrever(html, Path("site"))
    print("Cartões na edição pública", len(catalogo(html)["itens"]))
