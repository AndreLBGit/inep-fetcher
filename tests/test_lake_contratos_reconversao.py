"""Reconversão inteira do lake: cabeçalhos e valores que o contrato recusava.

Cada teste monta o arquivo no desenho da fonte (cabeçalho real, linhas inventadas:
nenhum valor vem do arquivo da fonte) e converte com o conversor do pacote. Os
casos vêm de arquivos que o contrato de colunas recusava na reconversão de todo o
lake: uma coluna da fonte que o contrato não declarava, e um valor que não converte
acima de 0,1% das linhas.
"""

from __future__ import annotations

import zipfile
from pathlib import Path

import polars as pl
import pytest

pytest.importorskip("quantilica.analytics.lake")
pytest.importorskip("duckdb")
xlsxwriter = pytest.importorskip("xlsxwriter")

from inep_fetcher.lake import converter  # noqa: E402

QUALIDADE = "indicadores/qualidade-educacao-superior"
PREFIXO = "indicadores-qualidade-educacao-superior-"
LINHAS = 40


def _xlsx(path: Path, abas: dict[str, list[list]]) -> Path:
    """Planilha de abas ``nome -> linhas`` (a primeira linha é o cabeçalho)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    wb = xlsxwriter.Workbook(path)
    for nome, linhas in abas.items():
        ws = wb.add_worksheet(nome)
        for r, linha in enumerate(linhas):
            for c, valor in enumerate(linha):
                if valor is not None:
                    ws.write(r, c, valor)
    wb.close()
    return path


def _converter(raiz: Path, dataset: str) -> Path:
    resultado = converter.convert(raiz / "raw", raiz / "lake", datasets=[dataset])
    assert resultado.errors == [], resultado.errors
    return raiz / "lake" / "inep" / dataset


def _parquets(pasta: Path) -> dict[str, pl.DataFrame]:
    return {p.stem: pl.read_parquet(p) for p in sorted(pasta.rglob("*.parquet"))}


def _um(pasta: Path) -> pl.DataFrame:
    (tabela,) = _parquets(pasta).values()
    return tabela


# ---------------------------------------------------------------------------
# taxas-nao-resposta: um cabeçalho de nível com a palavra "Total" a menos
# ---------------------------------------------------------------------------


def test_taxas_nao_resposta_2011_medio_nao_seriado(tmp_path: Path) -> None:
    """A planilha de escolas de 2011 chama a coluna de ``Médio Não-Seriado``."""
    topo = [
        "Ano",
        "Região",
        "UF",
        "Código do Município",
        "Município",
        "Localização",
        "Rede",
        "Código da Escola",
        "Nome da Escola",
        "Taxa de Não-Resposta - Ensino Médio",
        None,
        None,
        None,
        None,
        None,
    ]
    nivel2 = [None] * 9 + [
        "Total  Médio",
        "1ª série",
        "2ª série",
        "3ª série",
        "4ª série",
        "Médio Não-Seriado",
    ]
    corpo = [
        [
            "2011",
            "Norte",
            "RO",
            str(1100015 + i),
            "MUNICIPIO TESTE",
            "Rural",
            "Estadual",
            str(11000000 + i),
            f"ESCOLA TESTE {i}",
            "--" if i % 5 == 0 else f"{i / 10:.1f}",
            "--",
            "--",
            "--",
            "--",
            "--" if i % 3 == 0 else "2.5",
        ]
        for i in range(30)
    ]
    planilha = _xlsx(
        tmp_path / "w" / "tx_nao_resposta_escolas_2011.xlsx",
        {
            "NORDESTE - EXCETO BA E MA": [
                [],
                [],
                [],
                [],
                ["Taxa de Não-Resposta - 2011"],
                [],
                topo,
                nivel2,
                [],
                *corpo,
            ]
        },
    )
    raw = tmp_path / "raw" / "indicadores" / "taxas-nao-resposta"
    raw.mkdir(parents=True)
    with zipfile.ZipFile(
        raw / "taxas-nao-resposta-tx-nao-resposta-escolas-2011@20120514.zip", "w"
    ) as z:
        z.write(planilha, planilha.name)
    tabela = _um(_converter(tmp_path, "taxas-nao-resposta"))
    assert tabela.height == 30
    assert tabela["taxa_nao_resposta_medio_nao_seriado"].dtype == pl.Float64
    assert tabela["taxa_nao_resposta_medio_total"].dtype == pl.Float64
    esperado = sum(1 for i in range(30) if i % 3 != 0)
    assert tabela["taxa_nao_resposta_medio_nao_seriado"].drop_nulls().len() == esperado
