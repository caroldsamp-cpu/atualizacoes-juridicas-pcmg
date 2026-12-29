"""Informativos do STF. Lê a aba dados sem executar fórmulas nem acessar links do XLSX."""

import io
import re
import zipfile
from datetime import date, datetime, timedelta
from xml.etree import ElementTree as ET

from entrada_stf import LIMITE, origem
from fontes import juris, sha
from triagem import REGRAS, simples

URL = "https://www.stf.jus.br/arquivo/cms/informativoSTF/anexo/Informativo_Dados/Dados_InformativosSTF.xlsx"
PASTA_DOWNLOAD = None
INICIO = 1237
# Datas de divulgação conferidas no texto oficial. A coluna G só informa o julgamento.
DIVULGACAO = {
    1237: "2026-11-16",
    1238: "2026-11-24",
    1239: "2026-12-01",
    1240: "2026-12-10",
    1241: "2026-12-17",
}
COLUNAS = dict(
    A="Informativo",
    B="Classe Processo",
    C="Número Processo",
    D="Incidente Julgamento",
    E="UF",
    G="Data Julgamento",
    J="Órgão Julgador",
    L="Situação Julgamento",
    M="Título",
    O="Resumo",
    Q="Ramo Direito",
    R="Matéria",
    T="Tema RG",
    U="Legislação",
)
ITENS = {
    "5.24.8": ["Crimes contra a Administração Pública", 52],
    "1.13": ["Lei nº 8.429/92", 50],
}

# Títulos curtos e notas editoriais só se o resumo correspondente continuar idêntico.
NOTAS = {
    "0250546394129527d7ceb256d5a02dbbd42039a60ac04b90664f0b353c18ef58": (
        "Prevaricação por magistrados e membros do MP",
        "A divergência de interpretação, por si só, não basta. É preciso demonstrar o dolo "
        "e a finalidade de satisfazer interesse ou sentimento pessoal.",
    ),
    "482aea8168e3581516970745466e21c1e658a895cac3cb6623f0d80b78c3a5f8": (
        "Porte de arma por guardas municipais",
        "A decisão trata dos requisitos de formação, controle e fiscalização. O porte "
        "permanece condicionado ao cumprimento dessas exigências.",
    ),
    "c929107c18c1dc591f6cc329bd6868ce601069c1074153533b26092657cdb845": (
        "Improbidade culposa e ressarcimento ao erário",
        "Separe a obrigação de reparar o dano das sanções por improbidade. O marco de "
        "25/10/2021 diz respeito à preservação das condenações definitivas.",
    ),
}


def modificado_em(b):
    """Data declarada pelo produtor do XLSX. Não indica a primeira publicação online."""
    try:
        with zipfile.ZipFile(io.BytesIO(b)) as z:
            if z.getinfo("docProps/core.xml").file_size > 64_000:
                return None
            raiz = ET.fromstring(z.read("docProps/core.xml"))
        valor = raiz.findtext("{http://purl.org/dc/terms/}modified", "")
        data = datetime.fromisoformat(valor)
        return data.isoformat(timespec="seconds") if data.tzinfo is not None else None
    except (ET.ParseError, ValueError, KeyError, zipfile.BadZipFile):
        return None


def linhas(b):
    if len(b) > LIMITE:
        raise ValueError("Planilha acima do limite")
    with zipfile.ZipFile(io.BytesIO(b)) as z:
        if sum(f.file_size for f in z.infolist()) > 140_000_000 or len(set(z.namelist())) != len(
            z.namelist()
        ):
            raise ValueError("Pacote Excel incompatível")
        book = ET.fromstring(z.read("xl/workbook.xml"))
        if [t.get("name") for t in book.findall(".//{*}sheet")] != ["dados"]:
            raise ValueError("Aba dados não identificada")
        if any(x.get("date1904") in {"1", "true"} for x in book.findall(".//{*}workbookPr")):
            raise ValueError("Sistema de datas inesperado")
        strings = []
        if "xl/sharedStrings.xml" in z.namelist():
            strings = ["".join(v.itertext()) for v in ET.fromstring(z.read("xl/sharedStrings.xml"))]
        with z.open("xl/worksheets/sheet1.xml") as stream:
            if b"<!DOCTYPE" in stream.peek(4096):
                raise ValueError("XML não suportado")
            for _, row in ET.iterparse(stream):
                if not row.tag.endswith("}row"):
                    continue
                d = {}
                for c in row:
                    col = c.get("r", "").rstrip("0123456789")
                    if col not in COLUNAS:
                        continue
                    if col in d or c.find("{*}f") is not None or c.get("t") == "e":
                        raise ValueError("Célula ambígua ou calculada")
                    v = "".join(c.itertext()).strip()
                    if c.get("t") == "s":
                        if not v.isdecimal():
                            raise ValueError("Referência de texto inválida")
                        v = strings[int(v)].strip()
                    d[col] = v
                yield int(row.attrib["r"]), d
                row.clear()


def ler(b, hoje):
    dados = linhas(b)
    if next(dados, (0, {})) != (1, COLUNAS):
        raise ValueError("Cabeçalho do STF mudou")
    edicoes = set()
    recentes = []
    total = 0
    for linha, d in dados:
        if not d.get("A", "").isdecimal():
            raise ValueError("Número do informativo ausente")
        num = int(d["A"])
        edicoes.add(num)
        total += 1
        if num < INICIO:
            continue
        d.update(linha=linha, edicao=num)
        recentes.append(d)
    if total < 11000 or len(edicoes) < 1200 or not recentes or max(edicoes) > 10000:
        raise ValueError("Planilha incompleta")
    for d in recentes:
        if not re.fullmatch(r"[0-9]{4,5}(?:\.\d+)?", d.get("G", "")):
            raise ValueError("Data de julgamento ausente ou inválida")
        dia = date(1899, 12, 30) + timedelta(days=int(d["G"].split(".")[0]))
        divulgacao = DIVULGACAO.get(d["edicao"], hoje.isoformat())
        if dia.year < 1995 or not dia.isoformat() <= divulgacao <= hoje.isoformat():
            raise ValueError("Data de julgamento incompatível")
        d["julgamento"] = dia.isoformat()
    return dict(
        linhas=total,
        modificado=modificado_em(b),
        ultima=max(edicoes),
        edicoes=sorted(n for n in edicoes if n >= INICIO),
        registros=recentes,
    )


def locais(pasta, downloads):
    arquivos = []
    for raiz in (pasta / "entrada-stf", downloads):
        if not raiz or not raiz.is_dir() or raiz.is_symlink():
            continue
        for p in raiz.glob("Dados_InformativosSTF*.xlsx"):
            if (
                re.fullmatch(r"Dados_InformativosSTF(?: \(\d+\))?\.xlsx", p.name, re.I)
                and not p.is_symlink()
                and p.is_file()
            ):
                arquivos.append(p)
    return sorted(arquivos, key=lambda p: p.stat().st_mtime, reverse=True)


def atualizar(pasta, anterior, quando, rede=None, downloads=None):
    """Download identificado ou arquivo com URL de origem exata. Nunca simula um navegador."""
    estado = dict(anterior)
    estado.pop("erro_local", None)
    hoje = date.fromisoformat(quando[:10])
    # Atualiza a base anterior sem fazer nova requisição ou mudar a hora da consulta.
    if "modificado" not in estado and re.fullmatch("[a-f0-9]{64}", estado.get("sha256", "")):
        cache = pasta / "respostas" / estado["sha256"]
        try:
            if cache.is_file() and cache.stat().st_size <= LIMITE:
                b = cache.read_bytes()
                if sha(b) == estado["sha256"]:
                    modificado = modificado_em(b)
                    if modificado:
                        estado["modificado"] = modificado
        except OSError:
            pass

    def incorporar(b, via, data):
        digest = sha(b)
        if digest != estado.get("sha256"):
            lido = ler(b, min(hoje, date.fromisoformat(data[:10])))
            if not set(estado.get("edicoes", [])).issubset(lido["edicoes"]):
                raise ValueError("A nova planilha perdeu edições já recebidas")
            antigos = estado.get("registros", [])
            antes = {chave(d): assinatura(d) for d in antigos}
            atuais = {}
            for d in lido["registros"]:
                k = chave(d)
                if k in atuais and atuais[k] != assinatura(d):
                    raise ValueError("Duas versões do mesmo julgamento no XLSX")
                atuais[k] = assinatura(d)
            if antes.keys() - atuais.keys():
                raise ValueError("A planilha perdeu julgamentos anteriores")
            alterados = set(estado.get("alterados", []))
            for d in lido["registros"]:
                k = chave(d)
                if k in antes and antes[k] != assinatura(d):
                    alterados.add(k)
            arquivo = pasta / "respostas" / digest
            arquivo.parent.mkdir(parents=True, exist_ok=True)
            if not arquivo.exists() or sha(arquivo.read_bytes()) != digest:
                tmp = arquivo.with_suffix(".tmp")
                tmp.write_bytes(b)
                tmp.replace(arquivo)
            estado.update(lido, sha256=digest, via=via, consulta=data, alterados=sorted(alterados))
        estado.update(consulta=data, via=via)

    erros = (
        OSError,
        ValueError,
        KeyError,
        IndexError,
        ET.ParseError,
        zipfile.BadZipFile,
        RuntimeError,
    )
    if rede is not None:
        estado["tentativa"] = quando
        try:
            b = rede.baixar(URL)
            if rede.registros[-1]["url"] != URL:
                raise ValueError("A origem do XLSX mudou")
            incorporar(b, "direta", quando)
            estado["acesso"] = "Download automático verificado"
            return estado
        except erros as e:
            estado["acesso"] = (
                "Download automático recusado (HTTP 403)"
                if getattr(e, "code", None) == 403
                else "Download automático indisponível"
            )
    try:
        for p in locais(pasta, downloads):
            stat = p.stat()
            data = datetime.fromtimestamp(stat.st_mtime).astimezone().isoformat(timespec="seconds")
            if estado.get("consulta", "") >= data:
                break
            try:
                if stat.st_size > LIMITE or data[:10] > hoje.isoformat() or origem(p) != URL:
                    raise ValueError("Origem ou data do arquivo inválida")
                incorporar(p.read_bytes(), "navegador", data)
                break
            except erros:
                estado["erro_local"] = "Arquivo local não validado"
    except OSError:
        estado["erro_local"] = "Pasta de entrada indisponível"
    return estado


def chave(d):
    return "-".join(str(d.get(k, "")) for k in ("A", "B", "C", "D", "E"))


def assinatura(d):
    return sha(repr([d.get(k, "") for k in sorted(COLUNAS)]).encode())


def vinculo(d):
    tema = simples(" ".join(d.get(k, "") for k in ("M", "R", "U")))
    if "prevaricacao" in tema and "Direito Penal" in d.get("Q", "") and re.search(r"\b319\b", tema):
        return "5.24.8", "Prevaricação", "Direito Penal"
    if "improbidade administrativa" in tema and "8.429" in tema:
        return "1.13", "Improbidade administrativa", "Direito Administrativo"
    assunto = simples(d["M"] + " " + d.get("R", ""))
    possiveis = [(i, t) for i, _, t, p in REGRAS if i.startswith("6.23.") and re.search(p, assunto)]
    if len(possiveis) == 1:
        i, t = possiveis[0]
        return i, t, "Legislação Penal Especial" if i != "6.23.29" else "Direito Administrativo"
    return None


def montar_ficha(d, contato, vinc):
    item, topico, disciplina = vinc
    n = d["edicao"]
    data = DIVULGACAO.get(n)
    ref = d["B"] + " " + format(int(d["C"]), ",").replace(",", ".")
    if d.get("D"):
        ref += " " + d["D"]
    ref += "/" + d["E"]
    if d.get("T"):
        ref += " · Tema " + d["T"]
    julgamento = date.fromisoformat(d["julgamento"]).strftime("%d/%m/%Y")
    titulo, nota = NOTAS.get(sha(d["O"].encode()), (d["M"], ""))
    fontes = [dict(nome="Planilha do STF", url=URL, trecho=d["O"], consulta=contato)]
    if data:
        fontes.append(
            dict(
                nome=f"Informativo {n}",
                url=juris.URL_INF_STF.format(n=n),
                trecho=d["O"],
                consulta=contato,
            )
        )
    return dict(
        id="inf-stf-" + sha(chave(d).encode())[:20],
        origem="STF",
        tipo="oficial",
        titulo=titulo,
        resumo=d["O"],
        referencia=ref,
        fontes=fontes,
        item=item,
        disciplina=disciplina,
        topico=topico,
        data=data or d["julgamento"],
        publicacao=f"Informativo {n}" + ("" if data else " · Julgamento"),
        contexto=f'{d["J"]} · Julgamento em {julgamento} · Planilha, linha {d["linha"]}',
        nota=nota,
        edicao_stf=n,
    )


def separar(estado, existentes):
    """Não repetir processos que a curadoria ou o Senado já cobriram."""
    prontos, fila, vistos, duplicados = [], {}, set(), 0
    ident = " ".join(
        (i["referencia"] + " " + i["titulo"]).replace(".", "")
        for i in existentes
        if i["origem"] == "STF"
    )
    for d in estado.get("registros", []):
        k = chave(d)
        if k in vistos:
            continue
        vistos.add(k)
        ok = (
            all(d.get(c) for c in "BCEMJOQ")
            and d.get("L") == "Concluído"
            and re.fullmatch("[A-Za-z]{2,12}", d["B"])
            and d["C"].isdecimal()
            and re.fullmatch("[A-Z]{2}", d["E"])
        )
        if ok and not d.get("D") and re.search(r"\b" + d["B"] + r"\s+" + d["C"] + r"\b", ident):
            duplicados += 1
            continue
        vinc = vinculo(d) if ok else None
        if vinc and k not in estado.get("alterados", []):
            prontos.append(montar_ficha(d, estado["consulta"][:10], vinc))
        else:
            fila[k] = dict(
                titulo=d.get("M", ""),
                edicao=d["edicao"],
                linha=d["linha"],
                url=URL,
                documento=estado["sha256"],
                consulta=estado["consulta"],
                motivo="alteração"
                if k in estado.get("alterados", [])
                else "conferir vínculo ou identificação",
            )
    monitor = {
        k: estado[k]
        for k in (
            "ultima",
            "modificado",
            "linhas",
            "consulta",
            "via",
            "acesso",
            "tentativa",
            "erro_local",
            "edicoes",
        )
        if k in estado
    }
    monitor.update(
        url=URL,
        cartoes=len(prontos),
        pendencias=len(fila),
        repetidos=duplicados,
        divulgacao=DIVULGACAO.get(estado.get("ultima")),
    )
    return prontos, fila, monitor
