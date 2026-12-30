"""Confere se todo código que aparece no dado do Enem está na descrição da coluna.

Ferramenta de manutenção (não faz parte do pacote). Para cada edição e coluna de
pergunta (``resposta_questao_<época>_...``), lê o Parquet do lake, conta os valores e
exige que todo valor com mais de 0,1% das respostas não nulas apareça entre os códigos
da descrição do contrato. Os valores que o dicionário não explica são conhecidos e
ficam em ``SEM_EXPLICACAO`` (a documentação do dataset os registra): ``.`` e ``*``,
que aparecem nas respostas sem que dicionário ou Leia-me os expliquem, e ``0`` nas
notas de 1 a 10 de ``Q44_x`` de 2001 e 2002. Qualquer outro código fora da descrição
faz o script terminar com código 1.

Com ``--mapa`` (``{coluna antiga: [{edicao, para}]}``, gravado por
``gerar_contrato_enem_epocas.py --mapa-renomeacao``) lê um lake que ainda tem os nomes
antigos das colunas.

    python scripts/conferir_codigos_enem.py <raiz do dataset enem no lake> \\
        [--contrato enem.columns.toml] [--mapa mapa.json] [--de 1998] [--ate 2010]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tomllib
from collections import defaultdict
from pathlib import Path

import duckdb
import pyarrow.parquet as pq

CONTRATO = (
    Path(__file__).resolve().parents[1] / "src/inep_fetcher/contratos/enem.columns.toml"
)
LIMITE = 0.001

#: Valores que os dicionários não explicam: padrão do nome da coluna -> valores.
SEM_EXPLICACAO: tuple[tuple[re.Pattern[str], frozenset[str]], ...] = (
    (
        re.compile(r"^resposta_questao_\d{4}(?:_\d{4})?_\d{3}(?:_\d{2})?$"),
        frozenset(".*"),
    ),
    (re.compile(r"^resposta_questao_(2001|2002)_044_\d{2}$"), frozenset("0")),
)
_CODIGOS = re.compile(r"; (?=[^;=]{1,40} = )")


def codigos_da_descricao(descricao: str) -> set[str]:
    """Os códigos que a descrição lista (``A = ...``, ``1, 2, 3 = Nota``)."""
    if "Códigos: " not in descricao:
        return set()
    resto = descricao.split("Códigos: ", 1)[1]
    codigos: set[str] = set()
    for parte in _CODIGOS.split(resto):
        if " = " in parte[:60]:
            chave = parte.split(" = ", 1)[0]
            codigos.update(x for x in re.split(r"[,\s]+", chave.strip()) if x)
    return codigos


def _explicado_pelo_dado(coluna: str, valor: str) -> bool:
    return any(p.match(coluna) and valor in v for p, v in SEM_EXPLICACAO)


def conferir(
    raiz: Path,
    contrato: Path,
    mapa: dict[str, list[dict[str, object]]] | None,
    de: int,
    ate: int,
) -> int:
    descricoes = {
        c["nome"]: c["descricao"]
        for c in tomllib.loads(contrato.read_text(encoding="utf-8"))["coluna"]
    }
    destino: dict[tuple[str, str], dict[int, str]] = defaultdict(dict)
    for antiga, lista in (mapa or {}).items():
        for m in lista:
            quest = str(m.get("questionario", "socioeconomico"))
            destino[(antiga, quest)][int(str(m["edicao"]))] = str(m["para"])
    con = duckdb.connect()
    con.execute("SET memory_limit='3GB'")
    con.execute("SET threads=4")
    conferidas = 0
    fora: dict[tuple[str, int], list[tuple[str, int, float]]] = {}
    tolerados: dict[tuple[str, int], int] = defaultdict(int)
    for ano in range(de, ate + 1):
        for arquivo in sorted(raiz.glob(f"ano={ano}/*.parquet")):
            quest = (
                "habitos" if "quest_hab_estudo" in arquivo.name else "socioeconomico"
            )
            if not re.search(
                r"microdados_enem|participantes|quest_hab_estudo", arquivo.name
            ):
                continue
            for coluna in pq.ParquetFile(arquivo).schema_arrow.names:
                nova = destino[(coluna, quest)].get(ano) if mapa else coluna
                if nova is None or nova not in descricoes:
                    continue
                if not re.match(r"resposta_(questao|habitos_estudo)_\d{4}", nova):
                    continue
                conferidas += 1
                codigos = codigos_da_descricao(descricoes[nova])
                linhas = con.execute(
                    f"select \"{coluna}\", count(*) from read_parquet('{arquivo}') "
                    f'where "{coluna}" is not null group by 1'
                ).fetchall()
                total = sum(n for _, n in linhas)
                for valor, n in linhas:
                    if n / total > LIMITE and valor not in codigos:
                        if _explicado_pelo_dado(nova, valor):
                            tolerados[(valor, ano)] += 1
                        else:
                            fora.setdefault((nova, ano), []).append(
                                (valor, n, round(100 * n / total, 2))
                            )
    por_valor: dict[str, int] = defaultdict(int)
    anos_do_valor: dict[str, set[int]] = defaultdict(set)
    for (valor, ano), n in tolerados.items():
        por_valor[valor] += n
        anos_do_valor[valor].add(ano)
    for valor, n in sorted(por_valor.items()):
        anos = sorted(anos_do_valor[valor])
        print(
            f"  sem explicação no dicionário: {valor!r} em {n} colunas-edição "
            f"({anos[0]} a {anos[-1]})"
        )
    print(
        f"{conferidas} colunas-edição conferidas; {len(fora)} com código > 0,1% "
        "fora da descrição e fora de SEM_EXPLICACAO"
    )
    for (coluna, ano), achados in sorted(fora.items())[:40]:
        print(f"  {coluna} ({ano}): {achados[:6]}")
    return 1 if fora else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("raiz", type=Path, help="raiz do dataset enem no lake")
    ap.add_argument("--contrato", type=Path, default=CONTRATO)
    ap.add_argument("--mapa", type=Path)
    ap.add_argument("--de", type=int, default=1998)
    ap.add_argument("--ate", type=int, default=2025)
    args = ap.parse_args(argv)
    mapa = json.loads(args.mapa.read_text()) if args.mapa else None
    return conferir(args.raiz, args.contrato, mapa, args.de, args.ate)


if __name__ == "__main__":
    sys.exit(main())
