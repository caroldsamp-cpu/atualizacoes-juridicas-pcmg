"""A coleta pública não lê arquivos pessoais."""
INFO = "STF · Informativos"
LIMITE = 32_000_000

def origem(arquivo):
    return None

def receber(pasta, quando):
    return {}, 0

def cobertura(*args):
    return {"previstas_sem_registro": []}
