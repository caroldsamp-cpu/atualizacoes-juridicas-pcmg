from __future__ import annotations
import csv, html, io, re
from dataclasses import dataclass
import verificar_citacoes_legais as vl

URL_RG_STF = 'https://portal.stf.jus.br/jurisprudenciaRepercussao/exportarDados.asp'

URL_TEMA_STF = 'https://portal.stf.jus.br/jurisprudenciaRepercussao/tema.asp?num={n}'

URL_SUMULAS_STF = 'https://portal.stf.jus.br/jurisprudencia/sumariosumulas.asp?base=30'

URL_SV_STF = 'https://portal.stf.jus.br/jurisprudencia/sumariosumulas.asp?base=26'

URL_SUMULA_STF = 'https://portal.stf.jus.br/jurisprudencia/sumariosumulas.asp?base={base}&sumula={id}'

URL_INF_STF_ATUAL = 'https://www.stf.jus.br/arquivo/informativo/documento/informativo.htm'

URL_INF_STF = 'https://www.stf.jus.br/arquivo/informativo/documento/informativo{n}.htm'

URL_DATASET_STJ = 'https://dadosabertos.web.stj.jus.br/dataset/precedentes-qualificados'

URL_TEMA_STJ = 'https://processo.stj.jus.br/repetitivos/temas_repetitivos/pesquisa.jsp?novaConsulta=true&tipo_pesquisa=T&cod_tema_inicial={n}&cod_tema_final={n}'

def ws(s: str) -> str:
    return re.sub('\\s+', ' ', (s or '').replace('\xa0', ' ').replace('\u200b', '')).strip()

def _sem_tags(s: str) -> str:
    s = re.sub('(?is)<(script|style)\\b.*?</\\1>', ' ', s or '')
    s = re.sub('(?i)<br\\s*/?>', '\n', s)
    return ws(html.unescape(re.sub('<[^>]+>', ' ', s)))

@dataclass
class TemaOficial:
    tribunal: str
    numero: int
    situacao: str
    tese: str
    titulo: str = ''
    questao: str = ''
    leading: str = ''
    data_tese: str = ''
    data_julgamento: str = ''
    observacao: str = ''
    tese_anterior: str = ''
    orgao: str = ''

    @property
    def url(self) -> str:
        return (URL_TEMA_STF if self.tribunal == 'STF' else URL_TEMA_STJ).format(n=self.numero)

    @property
    def estado(self) -> str:
        """julgado | pendente | cancelado | revisado | tese_reescrita | revisao_possivel"""
        s = vl.normalizar(self.situacao)
        if ' cancelad' in s or ' prejudicad' in s:
            return 'cancelado'
        if ' revisad' in s:
            return 'revisado'
        if 'possivel revisao' in s:
            return 'revisao_possivel'
        if self.tribunal == 'STF' and RE_TESE_REESCRITA.search(self.observacao or ''):
            return 'tese_reescrita'
        if self.tese.strip() or any((k in s for k in (' transito em julgado ', ' acordao de merito publicado ', ' merito julgado ', ' acordao publicado '))):
            return 'julgado'
        return 'pendente'

RE_TESE_REESCRITA = re.compile('(?i)tese (?:modificada|alterada|fixada anteriormente|anteriormente definida)|reda[çc][ãa]o da tese (?:alterada|modificada|elaborada)|tese de repercuss[ãa]o geral alterada')

RE_TESE_ANTERIOR = re.compile('(?is)tese (?:fixada anteriormente|anteriormente definida)\\s*:\\s*[\\"“]?(.+?)[\\"”]?\\s*$')

def parse_rg_stf(texto: str) -> dict[int, TemaOficial]:
    """`RepercussaoGeral.xls` do STF (é uma tabela HTML em UTF-8)."""
    out: dict[int, TemaOficial] = {}
    for linha in re.findall('(?is)<tr[^>]*>(.*?)</tr>', texto):
        c = [_sem_tags(x) for x in re.findall('(?is)<td[^>]*>(.*?)</td>', linha)]
        if len(c) < 15 or not c[0].strip().isdigit():
            continue
        n = int(c[0])
        obs = c[14]
        m = RE_TESE_ANTERIOR.search(obs)
        out[n] = TemaOficial('STF', n, c[11], c[12] if c[12] != '-' else '', titulo=c[3], questao=c[4], leading=c[1], data_tese=c[13], data_julgamento=c[10], observacao=obs, tese_anterior=m.group(1) if m else '')
    return out

def parse_temas_stj(texto: str) -> dict[int, TemaOficial]:
    """`temas.csv` do portal de dados abertos do STJ (só tipoPrecedente == "Tema")."""
    out: dict[int, TemaOficial] = {}
    for r in csv.DictReader(io.StringIO(texto.lstrip('\ufeff'))):
        if (r.get('tipoPrecedente') or '').strip() != 'Tema':
            continue
        try:
            n = int((r.get('numeroPrecedente') or '').strip())
        except ValueError:
            continue
        out[n] = TemaOficial('STJ', n, ws(r.get('situacao', '')), ws(r.get('teseFirmada', '')), questao=ws(r.get('questaoSubmetidaAJulgamento', '')), data_julgamento=r.get('dataJulgamento', ''), data_tese=r.get('dataPublicacaoAcordao', ''), observacao=ws(r.get('informacoesComplementares', '')), orgao=ws(r.get('orgaoJulgador', '')))
    return out

def link_temas_stj(pagina: str) -> str | None:
    m = re.search('href="(https://dadosabertos\\.web\\.stj\\.jus\\.br/dataset/[^"]+/download/temas\\.csv)"', pagina)
    return m.group(1) if m else None

@dataclass
class SumulaOficial:
    numero: int
    vinculante: bool
    status: str
    pagina: str

    @property
    def url(self) -> str:
        return URL_SUMULA_STF.format(base=26 if self.vinculante else 30, id=self.pagina)

    @property
    def rotulo(self) -> str:
        return f"{('Súmula Vinculante' if self.vinculante else 'Súmula')} {self.numero} do STF"

def parse_lista_sumulas_stf(texto: str, vinculante: bool) -> dict[int, SumulaOficial]:
    out: dict[int, SumulaOficial] = {}
    base = 26 if vinculante else 30
    for m in re.finditer(f'(?is)<a[^>]*href="[^"]*sumariosumulas\\.asp\\?base={base}&(?:amp;)?sumula=(\\d+)"[^>]*>(.*?)</a>', texto):
        rot = _sem_tags(m.group(2))
        mm = re.match('(?i)S[úu]mula(?:\\s+Vinculante)?\\s+(\\d+)\\s*(?:\\(([^)]*)\\))?', rot)
        if not mm:
            continue
        st = vl.normalizar(mm.group(2) or '').strip()
        status = next((k for k in ('cancelada', 'revogada', 'superada', 'alterada') if k in st), st or 'vigente')
        out[int(mm.group(1))] = SumulaOficial(int(mm.group(1)), vinculante, status, m.group(1))
    return out

def parse_inf_stf_numero(texto: str) -> int | None:
    m = re.search('INFORMATIVO STF N[º°o]\\s*(\\d{3,4})', _sem_tags(texto)) or re.search('N[º°]\\s*(\\d{3,4})\\b', _sem_tags(texto))
    return int(m.group(1)) if m else None
