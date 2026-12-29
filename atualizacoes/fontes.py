"""Fontes públicas da coleta local. Sem sessão autenticada ou redirecionamento livre."""

import hashlib
import time
from datetime import date
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from urllib.robotparser import RobotFileParser

ROOT = Path(__file__).resolve().parents[1]
import verificar_jurisprudencia as juris  # noqa: E402
from robots_txt import Robots  # noqa: E402

PASTA = ROOT / "output" / "monitor-juridico"
UA = "Mozilla/5.0 (compatible; juridico-pcmg/1.0; estudo pessoal)"
PLANALTO = "https://www.planalto.gov.br/ccivil_03/"
STJ = "https://scon.stj.jus.br/jurisprudencia/externo/informativo/?ativa=1"
MG = "https://www.almg.gov.br/legislacao-mineira/texto/"
HOSTS = {
    "www.planalto.gov.br",
    "legis.senado.leg.br",
    "www.almg.gov.br",
    "www.tjsp.jus.br",
    "api.tjsp.jus.br",
    "portal.stf.jus.br",
    "www.stf.jus.br",
    "scon.stj.jus.br",
    "dadosabertos.web.stj.jus.br",
}
DIPLOMAS = {
    "CP": "DEL/2848/1940",
    "CPP": "DEL/3689/1941",
    "CF": "579494",
    "Maria da Penha": "LEI/11340/2006",
    "Drogas": "LEI/11343/2006",
    "Execução penal": "LEI/7210/1984",
    "Organizações criminosas": "LEI/12850/2013",
    "Abuso de autoridade": "LEI/13869/2019",
    "Crimes hediondos": "LEI/8072/1990",
    "Desarmamento": "LEI/10826/2003",
    "Prisão temporária": "LEI/7960/1989",
    "Tortura": "LEI/9455/1997",
    "Interceptação": "LEI/9296/1996",
    "Lavagem de dinheiro": "LEI/9613/1998",
    "ECA": "LEI/8069/1990",
    "Código Civil": "LEI/10406/2002",
    "Improbidade": "LEI/8429/1992",
    "Licitações": "LEI/14133/2021",
    "Crimes ambientais": "LEI/9605/1998",
    "Trânsito": "LEI/9503/1997",
    "Crimes tributários": "LEI/8137/1990",
}


def fontes(hoje=None):
    ano = (hoje or date.today()).year
    paginas = {
        "STJ · Informativos": STJ,
        "STJ · Repetitivos": juris.URL_DATASET_STJ,
        "STF · Repercussão geral": juris.URL_RG_STF,
        "STF · Informativos": juris.URL_INF_STF_ATUAL,
        "STF · Súmulas vinculantes": juris.URL_SV_STF,
        "STF · Súmulas": juris.URL_SUMULAS_STF,
        "ALMG · Constituição": MG + "CON/1989/1989/?cons=1",
        "ALMG · LC 129": MG + "LCP/129/2013/?cons=1",
        "ALMG · Lei 5.406": MG + "LEI/5406/1969/?cons=1",
        "Planalto · CP": PLANALTO + "decreto-lei/del2848compilado.htm",
        "Planalto · CPP": PLANALTO + "decreto-lei/del3689compilado.htm",
        "Planalto · CF": PLANALTO + "constituicao/constituicao.htm",
        "Planalto · Maria da Penha": PLANALTO + "_ato2004-2006/2006/lei/l11340.htm",
        "Planalto · Leis complementares": PLANALTO + "leis/lcp/quadro_lcp.htm",
        "Planalto · Emendas": PLANALTO + "constituicao/emendas/emc/quadro_emc.htm",
    }
    # A virada do ano não deve retirar cartões ou perder publicações de dezembro.
    for ano_leis in range(min(ano, 2026), ano + 1):
        inicio = ano_leis - (ano_leis - 2023) % 4
        paginas[f"Planalto · Leis {ano_leis}"] = (
            PLANALTO + f"_ato{inicio}-{inicio+3}/{ano_leis}/lei/_leis{ano_leis}.htm"
        )
    for nome, caminho in DIPLOMAS.items():
        paginas["Senado · " + nome] = juris.vl.API + caminho + ".json"
    return paginas


def sha(dados):
    return hashlib.sha256(dados).hexdigest()


class SemDesvio(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class ConsultaSuspensa(PermissionError):
    """O servidor já recusou uma consulta nesta rodada."""


class Rede:
    def __init__(self, pasta=PASTA):
        self.arquivos = pasta / "respostas"
        self.abrir = build_opener(SemDesvio()).open
        self.robots = Robots(self._regras)
        self.ultimo = {}
        self.intervalos = {"dadosabertos.web.stj.jus.br": 10}
        self.registros = []
        self.bloqueados = set()
        self.repetidas = set()

    def _obter(self, url, limite):
        host = urlsplit(url).netloc
        espera = self.intervalos.get(host, 1) - (time.monotonic() - self.ultimo.get(host, 0))
        if espera > 0:
            time.sleep(espera)
        self.ultimo[host] = time.monotonic()
        req = Request(url, headers={"User-Agent": UA, "Accept-Encoding": "identity"})
        with self.abrir(req, timeout=20) as r:
            dados = r.read(limite + 1)
            if r.status != 200 or len(dados) > limite:
                raise ValueError("Resposta parcial ou acima do limite")
            return dados

    def _regras(self, url, ua):
        try:
            conteudo = self._obter(url, 500_000).decode("utf-8-sig", "replace")
        except HTTPError as e:
            return (None if e.code == 429 else e.code), ""
        except (OSError, ValueError):
            return None, ""
        regras = RobotFileParser()
        regras.parse(conteudo.splitlines())
        host = urlsplit(url).netloc
        self.intervalos[host] = max(regras.crawl_delay(ua) or 1, self.intervalos.get(host, 1))
        return 200, conteudo

    def baixar(self, url):
        for _ in range(4):
            parsed = urlsplit(url)
            if parsed.scheme != "https" or parsed.netloc not in HOSTS:
                raise ValueError("Origem não autorizada")
            if parsed.netloc in self.bloqueados:
                raise ConsultaSuspensa("Consulta suspensa após recusa no mesmo servidor")
            ok, motivo = self.robots.permitido(url, UA)
            if not ok:
                raise PermissionError(motivo)
            try:
                dados = self._obter(url, 32_000_000)
            except HTTPError as e:
                if e.code in {502, 503, 504} and url not in self.repetidas:
                    # No máximo uma segunda leitura. Prazos longos ficam para a próxima rodada.
                    prazo = (e.headers or {}).get("Retry-After", "4")
                    if prazo.isdecimal() and len(prazo) < 3 and int(prazo) <= 10:
                        self.repetidas.add(url)
                        e.close()
                        time.sleep(max(2, int(prazo)))
                        continue
                if e.code in {401, 403, 429}:
                    self.bloqueados.add(parsed.netloc)
                if e.code in (301, 302, 303, 307, 308) and e.headers.get("Location"):
                    url = urljoin(url, e.headers["Location"])
                    continue
                raise
            except (TimeoutError, URLError) as e:
                if url in self.repetidas or not isinstance(getattr(e, "reason", e), TimeoutError):
                    raise
                self.repetidas.add(url)
                time.sleep(4)
                continue
            if not dados:
                raise ValueError("Resposta vazia")
            digest = sha(dados)
            self.arquivos.mkdir(exist_ok=True, parents=True)
            arquivo = self.arquivos / digest
            if not arquivo.exists() or sha(arquivo.read_bytes()) != digest:
                temp = arquivo.with_suffix(".tmp")
                temp.write_bytes(dados)
                temp.replace(arquivo)
            registro = {"url": url, "sha256": digest}
            if url in self.repetidas:
                registro["segunda_leitura"] = True
            self.registros.append(registro)
            return dados
        raise ValueError("Redirecionamentos em excesso")
