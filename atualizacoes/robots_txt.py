from __future__ import annotations
import urllib.error, urllib.parse, urllib.request
from collections.abc import Callable
from urllib import robotparser

HOSTS_PROIBIDOS: dict[str, str] = {'processo.stj.jus.br': 'robots.txt de processo.stj.jus.br proíbe robôs em todo o site'}

Buscar = Callable[[str, str], 'tuple[int | None, str]']

def buscar_robots(url_robots: str, user_agent: str) -> tuple[int | None, str]:
    """(status, texto). status None = sem resposta (rede/timeout)."""
    req = urllib.request.Request(url_robots, headers={'User-Agent': user_agent, 'Accept': 'text/plain,*/*'})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return (r.status, r.read(500000).decode('utf-8', errors='replace'))
    except urllib.error.HTTPError as e:
        return (e.code, '')
    except (urllib.error.URLError, TimeoutError, OSError):
        return (None, '')

class Robots:
    """Decide se `url` pode ser acessada por programa com um dado User-Agent. Um robots.txt por host por run."""

    def __init__(self, buscar: Buscar=buscar_robots) -> None:
        self._buscar = buscar
        self._por_host: dict[str, robotparser.RobotFileParser | str | None] = {}

    def _regras(self, esquema: str, host: str, ua: str):
        chave = f'{esquema}://{host}'
        if chave not in self._por_host:
            status, texto = self._buscar(f'{chave}/robots.txt', ua)
            if status == 200:
                rp = robotparser.RobotFileParser()
                rp.parse(texto.splitlines())
                self._por_host[chave] = rp
            elif status is not None and 400 <= status < 500:
                self._por_host[chave] = None
            else:
                self._por_host[chave] = f"robots.txt de {host} indisponível (HTTP {status or 'sem resposta'}); na dúvida, não acessar"
        return self._por_host[chave]

    def permitido(self, url: str, ua: str) -> tuple[bool, str]:
        """(pode, motivo). `motivo` vazio quando pode."""
        p = urllib.parse.urlparse(url)
        host = p.netloc.lower()
        if host in HOSTS_PROIBIDOS:
            return (False, HOSTS_PROIBIDOS[host])
        regras = self._regras(p.scheme or 'https', host, ua)
        if regras is None:
            return (True, '')
        if isinstance(regras, str):
            return (False, regras)
        if regras.can_fetch(ua, url):
            return (True, '')
        return (False, f"robots.txt de {host} proíbe robôs em {p.path or '/'}")
