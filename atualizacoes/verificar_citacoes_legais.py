import unicodedata

def normalizar(s):
    return " " + unicodedata.normalize("NFKD", s).encode("ascii","ignore").decode().lower().strip() + " "

API = 'https://legis.senado.leg.br/dadosabertos/legislacao/'

def _documento(j: dict | None) -> dict | None:
    if not j:
        return None
    docs = ((j.get('DetalheDocumento') or {}).get('documentos') or {}).get('documento')
    if isinstance(docs, list):
        return docs[0] if docs else None
    return docs

TIPOS_IGNORADOS = {'Declaração de Legislação Correlata', 'Declaração de Regulamentação Permanente de Norma'}
