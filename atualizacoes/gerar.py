"""Valida a curadoria local e monta uma página sem serviços ou bibliotecas externas."""

import hashlib
import json
import re
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

BASE = Path(__file__).resolve().parent
SAIDA = BASE.parent / "output" / "atualizacoes"
PUBLICA = SAIDA.parent / "atualizacoes-publico"
ORIGENS = {
    "STJ": {"scon.stj.jus.br", "www.stj.jus.br", "dadosabertos.web.stj.jus.br"},
    "STF": {
        "jurisprudencia.stf.jus.br",
        "portal.stf.jus.br",
        "www.stf.jus.br",
        "legis.senado.leg.br",
        "pesquisa.in.gov.br",
    },
    "Planalto": {"www.planalto.gov.br"},
    "FGV": {"conhecimento.fgv.br"},
}
CAMPOS = "id data disciplina topico origem titulo resumo referencia contexto"


def exigir(condicao, erro):
    if not condicao:
        raise ValueError(erro)


def campos(obj, nomes):
    for nome in nomes.split():
        exigir(isinstance(obj.get(nome), str) and obj[nome].strip(), f"Falta {nome}")


def verificar_fonte(fonte, origem):
    campos(fonte, "url nome consulta trecho")
    url = urlsplit(fonte["url"])
    exigir(url.scheme == "https" and url.netloc in ORIGENS[origem] and url.path, "URL inválida")
    exigir(date.fromisoformat(fonte["consulta"]) <= date.today(), "Consulta futura")
    return hashlib.sha256(fonte["trecho"].encode("utf-8")).hexdigest()


def validar(dados):
    edital = dados["edital"]
    hashes = {"edital": verificar_fonte(edital, "FGV")}
    ids, eventos = set(), set()
    exigir(dados["itens"], "Seleção vazia")
    for item in dados["itens"]:
        campos(item, CAMPOS)
        chave, origem = item["id"], item["origem"]
        exigir(re.fullmatch("[a-z0-9-]+", chave), "Identificador inválido")
        evento = origem, item["referencia"].casefold().strip()
        if item["tipo"] == "oficial":
            evento = (
                origem,
                item["fontes"][0]["url"],
                (item["edicao_stf"], item["referencia"])
                if item.get("edicao_stf")
                else item["titulo"],
            )
        else:
            campos(item, "decisao pratica")
        exigir(chave not in ids and evento not in eventos, "Atualização duplicada")
        ids.add(chave)
        eventos.add(evento)
        exigir(origem in ORIGENS and origem != "FGV", "Origem não reconhecida")
        vinculo = item["item"]
        exigir(vinculo is None or vinculo in edital["itens"], "Item do edital inexistente")
        fontes = item.get("fontes")
        exigir(isinstance(fontes, list) and fontes, "Fonte obrigatória")
        hashes[chave] = [verificar_fonte(f, origem) for f in fontes]
        exigir(
            date.fromisoformat(item["data"]) <= date.fromisoformat(fontes[0]["consulta"]),
            "Publicação posterior à conferência",
        )
        tipo = item["tipo"]
        exigir(tipo in {"situacoes", "mudanca", "entendimento", "oficial"}, "Comparação inválida")
        if tipo == "oficial":
            exigir(item["resumo"] == fontes[0]["trecho"] and vinculo, "Extrato não confirmado")
        if tipo == "mudanca":
            campos(item, "antes agora")
            exigir(
                len(fontes) > 1 and fontes[0]["url"] != fontes[1]["url"],
                "Falta a fonte anterior",
            )
            exigir(
                date.fromisoformat(item["dataAnterior"]) < date.fromisoformat(item["data"]),
                "Ordem temporal inválida",
            )
        elif tipo == "situacoes":
            campos(item, "casoA casoB textoA textoB")
        if tipo != "mudanca":
            exigir(not ({"antes", "agora"} & item.keys()), "Cronologia sem comprovação")
    return hashes


def carregar():
    return json.loads((BASE / "selecao.json").read_text(encoding="utf-8"))


def edicao():
    arquivo = SAIDA.parent / "monitor-juridico" / "edicao.json"
    if not arquivo.exists():
        return carregar()
    return combinar(carregar(), json.loads(arquivo.read_text(encoding="utf-8")))


def combinar(dados, coleta):
    dados["edital"]["itens"].update(coleta["vinculos"])
    dados["itens"].extend(coleta["fichas"])
    dados["monitor"] = coleta["monitor"]
    return dados


# Questões válidas do caderno tipo 1 de Delegado PCMG, aplicado em 26/01/2025.
# Recorrência da lei, não do dispositivo nem do julgamento do cartão.
PROVA = "https://conhecimento.fgv.br/sites/default/files/concursos/delegado-de-policia-substitutocns101-tipo-1.pdf"
EXEMPLOS_PCMG = {
    "Lei Maria da Penha": [(43, 13), (58, 16)],
    "Lei de Drogas": [(42, 12), (60, 17)],
    "Crimes ambientais": [(45, 13), (59, 17)],
    "Inquérito policial": [(46, 13)],
}
HISTORICO = json.loads((BASE / "incidencia.json").read_text(encoding="utf-8"))
DESTAQUES = json.loads((BASE / "destaques.json").read_text(encoding="utf-8"))
POR_ITEM = {
    "6.23.7": "Lei Maria da Penha",
    "6.23.8": "Lei de Drogas",
    "6.23.3": "Lei 8.137/1990",
    "6.22.6": "Reconhecimento de pessoas e coisas",
    "4.6": "Prescrição e decadência",
    "3.12.1.3.4": "ADPF",
}


def minimos(provas):
    return {k: (provas[k] + d - 1) // d for k, d in (("geral", 3), ("pcmg", 2), ("fgv", 2))}


def recorrente(casos, provas):
    """Cortes editoriais de presença, sem somar grupos que se sobrepõem."""
    exigir(
        all(0 <= casos[k] <= provas[k] and provas[k] > 0 for k in ("geral", "fgv", "pcmg")),
        "Contagem de provas inválida",
    )
    corte = minimos(provas)
    return casos["geral"] >= corte["geral"] and any(casos[k] >= corte[k] for k in ("pcmg", "fgv"))


def prioridade(i):
    numero = i["item"]
    if not numero:
        return None
    # O item 5.25 abrange várias leis e não determina uma série por si só.
    tema = POR_ITEM.get(numero, i.get("topico"))
    resumo = i.get("resumo", "")
    if i.get("id") == "adi-2039" and "inquérito policial" in resumo:
        tema = "Inquérito policial"
    if i.get("id") == "adpf-779":
        tema = "Legítima defesa"
    if i.get("id") == "stf-44460132" and "181" in resumo and "182" in resumo:
        tema = "Crimes patrimoniais · arts. 181 a 183"
    if numero == "6.23.17" and i["origem"] == "Planalto":
        if "Obstrução de Vias Aéreas por Corpo Estranho" in i["resumo"]:
            return dict(nivel=3, motivo="ECA · Campanha de primeiros socorros")
        if "obrigatoriedade à educação básica" in i["resumo"]:
            return dict(nivel=3, motivo="ECA · Educação básica")
    if i.get("id") == "adi-4188" and "lei fluminense" in resumo:
        return dict(nivel=3, motivo="A decisão examina uma lei do Rio de Janeiro.")
    casos = HISTORICO["temas"].get(tema)
    if not casos:
        return dict(nivel=2, motivo="Sem contagem específica para este tópico")
    provas = HISTORICO["provas"]
    return dict(
        nivel=1 if recorrente(casos, provas) else 2,
        motivo=tema,
        incidencia={k: f"{casos[k]}/{provas[k]}" for k in ("pcmg", "fgv", "geral")},
        prova=[dict(numero=q, url=f"{PROVA}#page={p}") for q, p in EXEMPLOS_PCMG.get(tema, [])],
    )


def fonte_planalto(url):
    exigir(
        isinstance(url, str) and url.startswith("https://www.planalto.gov.br/ccivil_03/"),
        "Fonte complementar inválida",
    )
    exigir(not urlsplit(url).query and not urlsplit(url).fragment, "Endereço inesperado")


def validar_norma(i):
    norma = i["norma"]
    exigir(i["origem"] == "Planalto" and i["tipo"] == "oficial", "Origem incompatível")
    exigir(
        {"consulta", "linhas"} <= norma.keys() <= {"linhas", "consulta", "veto", "pares"},
        "Campos da norma inválidos",
    )
    exigir(
        date.fromisoformat(i["data"]) <= date.fromisoformat(norma["consulta"]) <= date.today(),
        "Data da íntegra inválida",
    )
    linhas = norma["linhas"]
    exigir(
        isinstance(linhas, list) and linhas and all(isinstance(x, str) and x for x in linhas),
        "Texto da norma ausente",
    )
    if "veto" in norma:
        fonte_planalto(norma["veto"])
        exigir("/msg/vep/" in norma["veto"].lower(), "Mensagem de veto inválida")
    for rotulo, anterior, nova, base in norma.get("pares", []):
        fonte_planalto(base)
        exigir(
            all(isinstance(t, str) and t for t in (rotulo, anterior, nova)) and anterior != nova,
            "Comparação inválida",
        )
    return hashlib.sha256("\n".join(linhas).encode()).hexdigest()


def guia_norma(norma):
    """As referências são extraídas na ordem do texto e sem completar lacunas."""
    blocos = []
    for linha in norma["linhas"]:
        m = re.match(r'^[“"]?Art\.\s*(\d+(?:\.\d{3})*(?:-[A-Z])?)', linha)
        if m:
            blocos.append(["Art. " + m[1], []])
        if blocos:
            blocos[-1][1].append(linha)
    if not blocos:
        return []
    notas = []
    for artigo, linhas in blocos:
        corpo = " ".join(linhas)
        if re.search(r"\bentra(?:rá)? em vigor\b", corpo, re.I):
            nome = "Vigência"
        elif re.match(r"Art\.\s*\d+[º.°]?\s+Revoga", corpo):
            nome = "Revogação"
        elif re.search(r"^Art\..*(passa[m]? a vigorar|seguinte redação).*:\s*$", corpo, re.I):
            continue
        else:
            nome = artigo
        if len(corpo) > 590 or re.search(r"\.{4}", corpo):
            # Não exibir excertos que dependem de um inciso ausente como regra completa.
            for pos, linha in enumerate(linhas):
                if re.match(r"^Pena\s*[-–]", linha, re.I):
                    anterior = next((x for x in reversed(linhas[:pos]) if x.startswith("§")), "")
                    paragrafo = re.match(r"§\s*\d+[º°]?(?:-[A-Z])?", anterior)
                    alcance = artigo + (", " + paragrafo[0] if paragrafo else "")
                    notas.append([alcance, linha])
                elif (
                    len(linha) <= 500
                    and re.match(r"^(?:§|Parágrafo único)", linha)
                    and not re.search(r"\.{3}|[:;]$", linha)
                ):
                    notas.append([artigo, linha])
            alvos = []
            for rotulo, padrao in (
                ("pena", r"\bpenas?\b"),
                ("prazo", r"\bprazo|dias\b"),
                ("ressalva", r"\bsalvo|exceto|não se aplica|ressalvad"),
                ("revogação", r"\brevogad"),
                ("veto", r"\bvetado"),
            ):
                if re.search(padrao, corpo, re.I):
                    alvos.append(rotulo)
            if alvos and not any(t.startswith(artigo + ",") or t == artigo for t, _ in notas):
                notas.append([artigo, "Conferir no texto abaixo — " + ", ".join(alvos) + "."])
        else:
            notas.append([nome, corpo])
    return notas


def guia_julgado(i):
    # Conservar todas as partes de uma tese, inclusive qualificações ao final da frase.
    texto = i["resumo"]
    partes = re.split(
        r"(?<=[.;])\s+(?=\d{1,2}[.)] [A-ZÀ-Ú])|(?<=[a-zà-ú)]\.)\s+"
        r"(?=(?:O |A |Os |As |Não |É |Também |Somente |Ressalv|Quanto |Salvo |Caso |"
        r"Ainda |Fica|Para |Nas? |Nos? |Em |Se |Admite|Considera|Assim |Exige))",
        texto,
    )
    if len(partes) == 1:
        return [["Entendimento", texto]]
    notas = []
    for parte in partes:
        if re.search(r"\b(efeitos|modula[çr]|trânsito em julgado|ex nunc)", parte, re.I):
            nome = "Efeitos"
        elif re.search(r"\b(ressalv|exceto|salvo|desde que|somente|não se aplica)", parte, re.I):
            nome = "Limites"
        else:
            nome = "Entendimento" if not notas else "Decisão"
        notas.append([nome, parte])
    return notas


def guia_automatico(i):
    if i.get("origem") == "Planalto":
        if not i.get("norma"):
            return None
        notas = guia_norma(i["norma"])
        texto = re.sub(r"\s+Mensagem de veto\s*$", "", i["resumo"])
    else:
        notas = guia_julgado(i)
        texto = i["resumo"]
        if i.get("fundamento"):
            # Abrir com fundamentos identificados pelo próprio STJ, sem cortar ressalvas.
            for paragrafo in i["fundamento"].splitlines():
                if (
                    60 <= len(paragrafo) <= 680
                    and paragrafo not in texto
                    and re.search(
                        r"^A controvérsia|^No caso|^Na hipótese|^Assim,|^Portanto,|^Dessa forma,",
                        paragrafo,
                    )
                ):
                    notas.append(["Fundamento", paragrafo])
                    if sum(t == "Fundamento" for t, _ in notas) == 2:
                        break
        if len(notas) == 1 and not (i.get("nota") or i["referencia"].startswith("Tese oficial")):
            notas.append(
                [
                    "Em conferência",
                    "A aplicação ao caso ainda precisa de conferência.",
                ]
            )
    return dict(texto=texto, detalhes=notas, automatico=True)


def para_leitura(i):
    # Descartar a síntese da edição herdada. A versão atual precisa coincidir com a fonte.
    item = dict(i, leitura=prioridade(i))
    item.pop("destaque", None)
    digest = validar_norma(i) if "norma" in i else None
    nota = DESTAQUES.get(i["id"])
    if (
        nota
        and i["tipo"] == "oficial"
        and digest == nota.get("corpo")
        and hashlib.sha256(i["resumo"].encode()).hexdigest() == nota["sha256"]
    ):
        if "comparar" in nota:
            fonte_planalto(nota["anterior"])
            exigir(nota["anterior"] != i["fontes"][0]["url"], "Falta a redação anterior")
        if "veto" in nota:
            fonte_planalto(nota["veto"])
        if "fonte" in nota:
            url = urlsplit(nota["fonte"])
            exigir(url.scheme == "https" and url.netloc in ORIGENS[i["origem"]], "Fonte inválida")
        item["destaque"] = {k: v for k, v in nota.items() if k not in {"sha256", "corpo"}}
    elif i["tipo"] == "oficial" and i.get("origem"):
        guia = guia_automatico(i)
        if guia:
            item["destaque"] = guia
    return item


def pagina_html(dados, publica=False):
    dados = {**dados, "itens": [para_leitura(i) for i in dados["itens"]]}
    modelo = (BASE / "pagina.html").read_text(encoding="utf-8")
    for campo in ("questoes", "sem_assunto", "inicio", "fim"):
        valor = HISTORICO[campo]
        texto = f"{valor:,}".replace(",", ".") if campo == "questoes" else str(int(valor))
        modelo = modelo.replace("{{" + campo + "}}", texto)
    for k, total in HISTORICO["provas"].items():
        modelo = modelo.replace("{{" + k + "}}", str(int(total)))
    for k, minimo in minimos(HISTORICO["provas"]).items():
        modelo = modelo.replace("{{min_" + k + "}}", str(minimo))
    for arquivo in ("estilo.css", "pagina.js"):
        texto = (BASE / arquivo).read_text(encoding="utf-8")
        if publica and arquivo == "pagina.js":
            inicio, resto = texto.split("// inicio-local")
            texto = inicio + resto.split("// fim-local")[1]
        modelo = modelo.replace("{{" + arquivo + "}}", texto)
    conteudo = json.dumps(dados, ensure_ascii=False).replace("<", r"\u003c")
    return modelo.replace("{{dados}}", conteudo)


def html_publico(dados):
    validar(dados)
    monitor = dados["monitor"]
    stf = monitor.get("stf", {})
    tabela = stf.get("planilha", {})
    falhas = {f["nome"].split(" · ")[0] for f in monitor["fontes"] if f["resultado"] == "falha"}
    if tabela.get("acesso", "").startswith("Download automático recusado") or tabela.get(
        "acesso", ""
    ).endswith("indisponível"):
        falhas.add("STF")
    boletim = {
        "dia": date.fromisoformat(monitor["hora"][:10]).isoformat(),
        "parcial": sorted(falhas & {"STF", "STJ", "Senado", "Planalto", "TJSP", "ALMG"}),
        "lacunas": [int(n) for n in stf.get("lacunas_xlsx", [])],
    }
    if tabela.get("ultima"):
        boletim.update(
            informativo=int(tabela["ultima"]),
            consulta=date.fromisoformat(tabela["consulta"][:10]).isoformat(),
        )
    edital = dados["edital"]
    rotulos = {}
    itens = []
    permitidos = (
        CAMPOS + " tipo item publicacao decisao pratica datas nota antes agora "
        "casoA casoB textoA textoB edicao_stf fundamento"
    ).split()
    for i in dados["itens"]:
        item = {k: i[k] for k in permitidos if k in i}
        exigir(
            all(isinstance(v, str | int) or v is None for v in item.values()), "Campo inesperado"
        )
        if "norma" in i:
            validar_norma(i)
            item["norma"] = i["norma"]
        item["fontes"] = [{k: f[k] for k in ("nome", "url", "consulta")} for f in i["fontes"]]
        if i["item"]:
            rotulo, pagina = edital["itens"][i["item"]]
            exigir(isinstance(rotulo, str) and isinstance(pagina, int), "Item inválido")
            rotulos[i["item"]] = [rotulo, pagina]
        itens.append(item)
    html = pagina_html(
        dict(edital=dict(url=edital["url"], itens=rotulos), itens=itens, boletim=boletim),
        publica=True,
    )
    return marcar_publica(html)


def marcar_publica(html):
    versao = hashlib.sha256(html.encode()).hexdigest()
    return html.replace(
        "<title>",
        '<meta name="edicao-publica" content="pcmg">\n'
        f'<meta name="edicao-versao" content="{versao}">\n<title>',
        1,
    )


def escrever(pagina, destino):
    destino.mkdir(parents=True, exist_ok=True)
    temporario = destino / "index.html.tmp"
    temporario.write_text(pagina, encoding="utf-8")
    temporario.replace(destino / "index.html")
