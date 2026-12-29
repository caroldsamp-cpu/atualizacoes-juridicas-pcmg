"""Coleta local de alterações oficiais para o monitor PCMG, sem IA."""

import json
from datetime import date, datetime, timedelta
from urllib.error import HTTPError

import controle_stf as stf
import entrada_stf
import estudo
import gerar
import planilha_stf as xlsx
import repercussao
from extrair import ler
from fontes import PASTA, ConsultaSuspensa, Rede, fontes, juris, sha
from triagem import REGRAS, ficha

# IDs do material que já passou por edição humana. Não criar uma segunda ficha.
MANUAIS = {
    ("STJ · Informativos", "nota-023203"),
    ("STJ · Repetitivos", "1258"),
    ("Planalto · Leis 2024", "l14994"),
    ("Planalto · Leis 2026", "l15383"),
}
JANELA = 45


def gravar(path, obj):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    temp.replace(path)


def agora():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def hash_obj(obj):
    return sha(json.dumps(obj, ensure_ascii=False, sort_keys=True).encode())


def obter(rede, nome, url):
    if nome == repercussao.NOME:
        return repercussao.consultar(rede)
    if nome.startswith(stf.PREFIXO):
        return stf.consultar(rede, nome, url)
    b = rede.baixar(url)
    if nome == "STJ · Repetitivos":
        caminho = juris.link_temas_stj(b.decode("utf-8"))
        if not caminho or not caminho.startswith("https://dadosabertos.web.stj.jus.br/dataset/"):
            raise ValueError("Link para temas.csv ausente")
        b = rede.baixar(caminho)
    return ler(nome, url, b)


def transicao(nome, anterior, registros, origem, quando):
    """Uma falha aqui não altera o último estado válido da fonte."""
    antes = anterior.get("assinaturas", {})
    inicial = not anterior.get("sucesso")
    controle = nome.startswith(stf.PREFIXO)
    if nome == repercussao.NOME and origem["tabela"] < anterior.get("tabela", ""):
        raise ValueError("Tabela anterior à última versão verificada")
    if not registros and not controle:
        raise ValueError("Nenhum registro reconhecido")
    if (
        not controle
        and nome not in {"STJ · Informativos", "STF · Informativos"}
        and len(registros) < len(antes) * 0.9
    ):
        raise ValueError("Queda de mais de 10% nos registros, conferir formato")
    if nome == "STJ · Repetitivos" and len(registros) < 1000:
        raise ValueError("Tabela de temas incompleta")
    hoje = date.fromisoformat(quando[:10])
    limite = (hoje - timedelta(days=JANELA)).isoformat()
    publicado = dict(anterior.get("publicado", {}))
    fila = dict(anterior.get("fila", {}))
    hashes = {}
    novos = mudancas = 0
    if controle:
        anteriores = {f["url"]: f["sha256"] for f in anterior.get("fontes", [])}
        antes = antes.copy()
    for chave, reg in registros.items():
        if controle:
            # A API pode mudar os metadados da resposta sem alterar o acórdão.
            digest = hash_obj({k: v for k, v in reg.items() if k != "documento"})
            # Reconhece a base inicial que incluía o hash bruto na assinatura.
            bruto = anteriores.get(reg["url"])
            if bruto and antes.get(chave) == hash_obj(dict(reg, documento=bruto)):
                antes[chave] = digest
                if chave in fila:
                    fila[chave] = {**fila[chave], "registro": digest}
            for codigo in reg.get("codigos", []):
                fila.pop("pendente-" + codigo, None)
                antes.pop("pendente-" + codigo, None)
        else:
            # O fundamento suplementar não altera a identidade de uma nota antiga do STJ.
            digest = hash_obj({k: v for k, v in reg.items() if k != "fundamento"})
        hashes[chave] = digest
        if antes.get(chave) == digest:
            if (
                chave not in fila
                and chave not in publicado
                and (nome, chave) not in MANUAIS
                and limite <= reg["data"] <= hoje.isoformat()
            ):
                adicional = ficha(nome, chave, reg, origem["url"], quando[:10])
                if adicional:
                    publicado[chave] = adicional
            continue
        motivo = "alteração" if chave in antes else "inclusão"
        if not inicial:
            novos += int(chave not in antes)
            mudancas += int(chave in antes)
        recente = limite <= reg["data"] <= hoje.isoformat()
        if inicial and not recente and reg["tipo"] != "pendente":
            continue
        if (nome, chave) in MANUAIS and chave not in antes:
            continue
        candidato = ficha(nome, chave, reg, origem["url"], quando[:10])
        if candidato and (nome, chave) not in MANUAIS and recente and chave not in antes:
            publicado[chave] = candidato
            fila.pop(chave, None)
        elif (
            not inicial
            or reg["tipo"] in {"referência", "pendente", "acordao"}
            or (reg["tipo"] == "destaque" and "PENAL" in reg.get("ramo", ""))
        ):
            publicado.pop(chave, None)
            fila[chave] = dict(
                motivo="base recente" if inicial else motivo,
                titulo=reg["titulo"],
                data=reg["data"],
                trecho=reg["texto"][:600],
                url=reg.get("url", origem["url"]),
                consulta=quando,
                documento=reg.get("documento", origem["sha256"]),
                registro=digest,
                anterior=antes.get(chave),
            )
    if nome in {"STJ · Informativos", "STF · Informativos"} or controle:
        # A página é rotativa. Uma edição que saiu da capa não foi revogada.
        hashes = {**antes, **hashes}
    else:
        for chave in antes.keys() - hashes.keys():
            publicado.pop(chave, None)
            fila[chave] = dict(
                motivo="ausente na resposta atual",
                anterior=antes[chave],
                url=origem["url"],
                consulta=quando,
            )
    for chave, item in publicado.items():
        fundamento = registros.get(chave, {}).get("fundamento")
        if fundamento and len(fundamento) <= 24000:
            publicado[chave] = dict(item, fundamento=fundamento)
    return dict(
        assinaturas=hashes,
        fila=fila,
        publicado=publicado,
        sucesso=quando,
        registros=len(registros),
        novos=novos,
        mudancas=mudancas,
        resultado="base inicial" if inicial else "verificada",
    )


def lacunas_planilha(resumo, direto):
    conhecidas = {int(n) for n in direto.get("assinaturas", {}) if n.isdecimal()}
    recentes = set(range(xlsx.INICIO, resumo.get("ultima", 0) + 1))
    return sorted(
        (recentes | {n for n in conhecidas if n >= xlsx.INICIO}) - set(resumo.get("edicoes", []))
    )


def executar(
    pasta=PASTA,
    saida=gerar.SAIDA,
    rede=None,
    lista=None,
    complemento=False,
    rever_stf=False,
    recuperar=False,
    receber=False,
    planilha=False,
):
    pasta.mkdir(parents=True, exist_ok=True)
    arquivo = pasta / "estado.json"
    rede = rede or Rede(pasta)
    anterior = json.loads(arquivo.read_text(encoding="utf-8")) if arquivo.exists() else {}
    estado = dict(anterior) if complemento or rever_stf or recuperar or receber or planilha else {}
    adicionais = {stf.PREFIXO + c: stf.lista(c, date.today().year) for c in stf.CLASSES}
    canais = (
        adicionais
        if complemento
        else (lista or {**fontes(), **adicionais, repercussao.NOME: repercussao.URL})
    )
    if rever_stf:
        canais = {
            n: u for n, u in canais.items() if n.startswith("STF · ") or n == repercussao.NOME
        }
    if recuperar:
        canais = {
            n: u
            for n, u in canais.items()
            if anterior.get(n, {}).get("resultado") == "falha"
            and any(
                trecho in anterior[n].get("erro", "")
                for trecho in ("HTTP Error 502:", "HTTP Error 503:", "HTTP Error 504:", "timed out")
            )
        }
    if receber or planilha:
        canais = {}
    anterior_xlsx = anterior.get(entrada_stf.INFO, {}).get("planilha", {})
    dados_xlsx = anterior_xlsx
    if pasta == PASTA and lista is None and not (recuperar or complemento):
        dados_xlsx = xlsx.atualizar(
            pasta, anterior_xlsx, agora(), None if receber else rede, xlsx.PASTA_DOWNLOAD
        )
    for nome, url in canais.items():
        leitura = agora()
        inicio = len(rede.registros)
        ultimo = anterior.get(nome, {})
        try:
            registros = obter(rede, nome, url)
            atual = transicao(nome, ultimo, registros, rede.registros[-1], leitura)
            atual["fontes"] = rede.registros[inicio:]
            if ultimo.get("resultado") == "falha" or any(
                f.get("segunda_leitura") for f in atual["fontes"]
            ):
                atual["resultado"] = "recuperada"
            if nome == repercussao.NOME:
                atual["tabela"] = rede.registros[-1]["tabela"]
        except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError) as e:
            atual = {
                **ultimo,
                "resultado": "falha",
                "erro": f"{type(e).__name__}: {e}"[:220],
                "novos": 0,
                "mudancas": 0,
                "tentativa_fontes": rede.registros[inicio:],
            }
            if isinstance(e, ConsultaSuspensa):
                atual["erro"] = str(e)
            elif isinstance(e, HTTPError) and e.code == 403:
                atual["erro"] = "Servidor recusou o acesso automático (HTTP 403)"
        atual.update(url=url, tentativa=leitura)
        estado[nome] = atual
        print(nome, atual["resultado"], atual.get("erro", atual.get("registros")), flush=True)

    if dados_xlsx and entrada_stf.INFO in estado:
        estado[entrada_stf.INFO]["planilha"] = dados_xlsx
    resumo = []
    fichas = []
    fila = {}
    for nome, info in estado.items():
        resumo.append(
            {
                "nome": nome,
                "pendencias": len(info.get("fila", {})),
                **{
                    k: info.get(k)
                    for k in (
                        "resultado",
                        "tentativa",
                        "sucesso",
                        "url",
                        "registros",
                        "novos",
                        "mudancas",
                        "erro",
                        "tabela",
                    )
                },
            }
        )
        fichas.extend(info.get("publicado", {}).values())
        if info.get("fila"):
            fila[nome] = info["fila"]
    rodada = agora()
    selecao = gerar.carregar()
    extratos, revisar, resumo_xlsx = xlsx.separar(dados_xlsx, selecao["itens"] + fichas)
    fichas.extend(extratos)
    if revisar:
        fila["STF · Planilha"] = revisar
    try:
        recebidos, recusados = entrada_stf.receber(pasta, rodada)
        cobertura = entrada_stf.cobertura(
            selecao["itens"], recebidos, recusados, estado.get(entrada_stf.INFO, {})
        )
    except (OSError, ValueError, KeyError, AttributeError, TypeError) as erro:
        print("Entrada suplementar indisponível", type(erro).__name__)
        cobertura = {"erro": True}
    if dados_xlsx:
        cobertura["planilha"] = resumo_xlsx
        if not cobertura.get("erro"):
            edicoes = set(resumo_xlsx.get("edicoes", []))
            cobertura["previstas_sem_registro"] = sorted(
                set(cobertura["previstas_sem_registro"]) - edicoes
            )
            cobertura["lacunas_xlsx"] = lacunas_planilha(
                resumo_xlsx, estado.get(entrada_stf.INFO, {})
            )
    if receber or planilha:
        print(json.dumps(cobertura, ensure_ascii=False))
    if recuperar or receber or planilha:
        rodada = max(f["tentativa"] for f in resumo)
    vinculos = {i: [t, p] for i, p, t, _ in REGRAS}
    vinculos.update({i: [t, p] for _, i, t, p in stf.CLASSES.values()})
    vinculos["5.25"] = ["Legislação penal especial", 52]
    vinculos.update(xlsx.ITENS)
    edicao = dict(
        fichas=fichas, vinculos=vinculos, monitor=dict(hora=rodada, fontes=resumo, stf=cobertura)
    )
    if not (rever_stf or receber or planilha or complemento):
        pendentes = estudo.completar(fichas, rede, rodada[:10])
        if pendentes:
            fila["Planalto · Íntegras"] = pendentes
    dados = gerar.combinar(selecao, edicao)
    gerar.validar(dados)
    gravar(pasta / "estado.json", estado)
    gravar(pasta / "fila.json", fila)
    gravar(pasta / "edicao.json", edicao)
    falhas = sum(f["resultado"] == "falha" for f in resumo)
    with (pasta / "historico.jsonl").open("a", encoding="utf-8") as log:
        log.write(json.dumps(edicao["monitor"], ensure_ascii=False) + "\n")
    print(f"{len(fichas)} fichas automáticas. {falhas} fontes com falha em {len(resumo)}.")
    return edicao
