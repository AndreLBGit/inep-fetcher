"""Confere, por um caminho independente do leitor, as descrições do Censo superior.

Ferramenta de manutenção (não faz parte do pacote). Sorteia colunas de código com
semente fixa e, para cada edição em que a coluna existe, compara o que
``gerar_descricoes_censo_superior.py`` leu (questão, rótulo e título do bloco) com o
PDF, lido de outro jeito: ``pdftotext -bbox`` (cada palavra com a posição na página), a
linha da variável pela posição vertical do código e o bloco pelo texto que o PDF tem
**acima** dessa linha (na página e, se ela não tiver questão, nas anteriores). Também
confere que a descrição gravada no contrato cita a questão e o rótulo de cada edição.
Termina com código 1 se alguma conferência falhar.

    python scripts/conferir_descricoes_censo_superior.py <bruto do censo superior> \\
        [--amostra 200] [--semente 20261230]
"""

from __future__ import annotations

import argparse
import html
import importlib.util
import random
import re
import subprocess
import sys
import tempfile
import tomllib
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_AQUI = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location(
    "gerar_descricoes_censo_superior", _AQUI / "gerar_descricoes_censo_superior.py"
)
assert _spec is not None and _spec.loader is not None
gerador: Any = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = gerador
_spec.loader.exec_module(gerador)

Entrada = gerador.Entrada

_PALAVRA = re.compile(
    r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" '
    r'yMax="([\d.]+)">(.*?)</word>'
)
_PAGINA = re.compile(r"<page ")
_TIPO = {"numérica", "numerica", "alfanumérica", "alfanumerica", "numéric", "numeri"}
_TAG = re.compile(
    r"\(\s*(?:Q\s*\d+[A-Za-z]?(?:\s*[-.]\s*[A-Za-z0-9]+)?|QC\s*\.\s*\d+|Campo\s*\d+"
    r"|Bloco\s*\d+)\s*\)|\bQ\s*\(\s*\d+(?:\.[A-Za-z0-9]+)?\s*\)",
    re.IGNORECASE,
)
_ARQUIVO = re.compile(
    r"Pasta\s*:|Arquivos Associados|Dicion[áa]rio de Dados", re.IGNORECASE
)


@dataclass(frozen=True)
class Palavra:
    x0: float
    y0: float
    x1: float
    texto: str


def _chave(texto: str) -> str:
    nfkd = unicodedata.normalize("NFKD", texto.lower())
    sem = "".join(c for c in nfkd if not unicodedata.combining(c))
    return re.sub(r"[\W_]+", "", sem)


def _normalizar_tag(tag: str) -> str:
    cru = re.sub(r"[\s()]+", "", tag).upper()
    cru = cru.replace("Q.", "Q")
    if cru.startswith("CAMPO"):
        return "Campo " + cru[5:]
    if cru.startswith("BLOCO"):
        return "Bloco " + cru[5:]
    return cru


def paginas(pdf: Path) -> list[list[Palavra]]:
    """Palavras de cada página, com a posição, lidas de ``pdftotext -bbox``."""
    saida = subprocess.run(
        ["pdftotext", "-bbox", str(pdf), "-"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    pedacos = _PAGINA.split(saida)[1:]
    return [
        [
            Palavra(float(a), float(b), float(c), html.unescape(t))
            for a, b, c, _d, t in _PALAVRA.findall(p)
        ]
        for p in pedacos
    ]


def _linhas(palavras: list[Palavra]) -> list[list[Palavra]]:
    """Agrupa as palavras em linhas pela posição vertical, na ordem de leitura."""
    linhas: list[list[Palavra]] = []
    for p in sorted(palavras, key=lambda p: (round(p.y0), p.x0)):
        if linhas and abs(linhas[-1][0].y0 - p.y0) <= 3:
            linhas[-1].append(p)
        else:
            linhas.append([p])
    return [sorted(linha, key=lambda p: p.x0) for linha in linhas]


def contexto_no_pdf(
    paginas_do_pdf: list[list[Palavra]], codigo: str
) -> list[tuple[str, str]]:
    """``(rótulo da linha, texto acima dela)`` de cada linha do dicionário do código."""
    achados = []
    for n, palavras in enumerate(paginas_do_pdf):
        linhas = _linhas(palavras)
        for i, linha in enumerate(linhas):
            if linha[0].texto.upper() != codigo:
                continue
            tipos = {p.texto.lower() for p in linha}
            if not (tipos & _TIPO) and not any(p.texto.isdigit() for p in linha[2:]):
                continue
            rotulo = " ".join(
                p.texto for p in linha[1:] if p.texto.lower() not in _TIPO
            )
            acima = [" ".join(p.texto for p in ln) for ln in linhas[:i]]
            for anterior in range(n - 1, max(n - 25, -1), -1):
                if any(_TAG.search(t) for t in acima):
                    break
                acima = [
                    " ".join(p.texto for p in ln)
                    for ln in _linhas(paginas_do_pdf[anterior])
                ] + acima
            achados.append((rotulo, "\n".join(acima)))
    return achados


def questao_acima(acima: str) -> str | None:
    """A última questão escrita acima da variável, se o arquivo não recomeçou depois."""
    achadas = list(_TAG.finditer(acima))
    if not achadas:
        return None
    return _normalizar_tag(achadas[-1].group(0))


def conferir(bruto: Path, contrato: Path, amostra: int, semente: int) -> int:
    colunas = tomllib.loads(contrato.read_text(encoding="utf-8"))["coluna"]
    descricao = {c["nome"]: c["descricao"] for c in colunas}
    por_codigo = gerador.ler_entradas(bruto)
    candidatas = sorted(
        c["nome"]
        for c in colunas
        if c["nome_na_fonte"][0].upper() in por_codigo
        and re.fullmatch(
            r"[CI]\d+(?:_[A-Za-z]+)?", c["nome_na_fonte"][0], re.IGNORECASE
        )
    )
    sorteadas = random.Random(semente).sample(candidatas, min(amostra, len(candidatas)))
    fonte = {c["nome"]: c["nome_na_fonte"][0].upper() for c in colunas}
    cache: dict[int, list[list[Palavra]]] = {}
    erros: list[str] = []
    conferidas = sem_contexto = 0
    for nome in sorteadas:
        entradas = por_codigo[fonte[nome]]
        if any(not e.titulo for e in entradas):
            sem_contexto += 1
            continue
        for e in entradas:
            if e.edicao not in cache:
                cache[e.edicao] = _paginas_da_edicao(bruto, e.edicao)
            candidatos = contexto_no_pdf(cache[e.edicao], fonte[nome])
            conferidas += 1
            erro = _comparar(e, candidatos, descricao[nome])
            if erro:
                erros.append(f"{nome} ({e.edicao}): {erro}")
    print(
        f"amostra {len(sorteadas)} colunas (semente {semente}): {conferidas} pares "
        f"coluna-edição conferidos; {sem_contexto} colunas ficam com a descrição "
        f"anterior (sem contexto seguro); {len(erros)} erros"
    )
    for erro in erros[:40]:
        print("  ERRO", erro)
    return 1 if erros else 0


def _comparar(
    e: Entrada, candidatos: list[tuple[str, str]], descricao: str
) -> str | None:
    rotulo = _chave(e.rotulo)
    titulo = _chave(e.titulo)[:40]
    if not candidatos:
        return "variável não achada no PDF"
    # a linha do dicionário é a que tem o rótulo lido (o código pode repetir)
    certos = [
        c for c in candidatos if rotulo[:30] in _chave(c[0]) or _chave(c[0]) in rotulo
    ]
    if not certos:
        return f"rótulo {e.rotulo!r} não confere com {candidatos[0][0]!r}"
    sem_questao = e.questao is None and any(
        p.search(e.titulo) for p in gerador.TITULOS_SEM_QUESTAO
    )
    erros = []
    for _rotulo_pdf, acima in certos:
        pdf_q = questao_acima(acima)
        if (pdf_q == e.questao or sem_questao) and titulo in _chave(acima):
            erros = []
            break
        erros.append(f"questão do PDF {pdf_q!r}, lida {e.questao!r}; título {titulo!r}")
    if erros:
        return "; ".join(erros)
    if e.questao and e.questao not in descricao:
        return f"a descrição não cita a questão {e.questao}"
    if gerador._forma(e.rotulo, e.edicao) not in gerador._forma(descricao, 99999):
        return f"a descrição não traz o rótulo {e.rotulo!r} desta edição"
    sub = gerador._subtitulo_mostrado(e)
    if sub and gerador._forma(sub, e.edicao) not in gerador._forma(descricao, 99999):
        return f"a descrição não traz o subtítulo {sub!r} desta edição"
    return None


def _paginas_da_edicao(bruto: Path, ano: int) -> list[list[Palavra]]:
    z = gerador._zip_da_edicao(bruto, ano)
    assert z is not None
    with z, tempfile.TemporaryDirectory() as tmp:
        nome = next(
            n
            for n in z.namelist()
            if re.search(r"leia[-_ ]?me.*\.pdf$", n, re.IGNORECASE)
            and "nota informativa" not in n.lower()
        )
        pdf = Path(tmp) / "leiame.pdf"
        pdf.write_bytes(z.read(nome))
        return paginas(pdf)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("bruto", type=Path)
    ap.add_argument("--amostra", type=int, default=200)
    ap.add_argument("--semente", type=int, default=20261230)
    ap.add_argument("--contrato", type=Path, default=gerador.CONTRATO)
    args = ap.parse_args(argv)
    return conferir(args.bruto, args.contrato, args.amostra, args.semente)


if __name__ == "__main__":
    sys.exit(main())
