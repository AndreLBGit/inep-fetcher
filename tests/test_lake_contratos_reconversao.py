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

from inep_fetcher.lake import contrato, converter  # noqa: E402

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


# ---------------------------------------------------------------------------
# idd: microdados de 2014 a 2019 em .zip no desenho da fonte
# ---------------------------------------------------------------------------


def _zip_idd(raiz: Path, ano: int, membro: str, texto: str) -> None:
    pasta = raiz / "raw" / "idd"
    pasta.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(pasta / f"idd-microdados_{ano}@20220909.zip", "w") as z:
        z.writestr(membro, texto.encode("latin-1"))


def _csv(cabecalho: list[str], linhas: list[list[str]], *, aspas: bool = False) -> str:
    def campo(texto: str) -> str:
        return f'"{texto}"' if aspas else texto

    corpo = [";".join(campo(c) for c in cabecalho)]
    corpo += [";".join(linha) for linha in linhas]
    return "\r\n".join(corpo) + "\r\n"


def test_idd_2014_cabecalhos_minusculos_e_colunas_do_curso(tmp_path: Path) -> None:
    cabecalho = (
        "nu_ano;co_grupo;co_ies;co_catad;co_orgac;co_munic_curso;co_uf_curso;"
        "co_regiao_curso;co_curso;ano_in_grad;id_enem;tp_inscricao;tp_pres;nt_ger;"
        "enem_nt_cn;enem_nt_ch;enem_nt_lc;enem_nt_mt"
    ).split(";")
    linhas = [
        [
            "2014",
            "21",
            "1",
            "10002",
            "10028",
            "5103403",
            "51",
            "5",
            "13",
            "2011",
            "2010",
            "0",
            "555",
            "52.2",
            "480.5",
            "510.1",
            "",
            "",
        ],
        [
            "2014",
            "21",
            "1",
            "10002",
            "10028",
            "5103403",
            "51",
            "5",
            "13",
            "2011",
            "2010",
            "0",
            "555",
            "47.0",
            "",
            "",
            "450.2",
            "498.7",
        ],
    ]
    _zip_idd(
        tmp_path,
        2014,
        "idd/dados/microdados_idd_2014.csv",
        _csv(cabecalho, linhas, aspas=True),
    )
    tabela = _um(_converter(tmp_path, "idd"))
    assert tabela.height == 2
    assert tabela["codigo_categoria_administrativa"].to_list() == ["10002", "10002"]
    assert tabela["codigo_organizacao_academica"].to_list() == ["10028", "10028"]
    assert tabela["codigo_uf_curso"].to_list() == ["51", "51"]
    assert tabela["codigo_regiao_curso"].to_list() == ["5", "5"]
    # id_enem é o ano do Enem selecionado, como ANO_ENEM nas edições seguintes
    assert tabela["ano_enem"].to_list() == [2010, 2010]
    assert tabela["nota_bruta_geral"].to_list() == pytest.approx([52.2, 47.0])
    assert tabela["nota_enem_ciencias_natureza"].to_list() == [480.5, None]
    assert tabela["nota_enem_matematica"].to_list() == [None, 498.7]


def test_idd_2016_virgula_decimal_e_cabecalhos_do_curso(tmp_path: Path) -> None:
    cabecalho = (
        "NU_ANO;CO_IES;CO_CATEGAD;CO_ORGACAD;CO_CURSO;CO_GRUPO;CO_MUNIC;CO_MODALIDADE;"
        "TP_INSCRICAO;NU_ANO_INICIO_GRADUACAO;TP_PRES;NT_GER;ANO_ENEM;ENEM_NT_CN;"
        "ENEM_NT_CH;ENEM_NT_LC;ENEM_NT_MT"
    ).split(";")
    linhas = [
        [
            "2016",
            "1",
            "10002",
            "10028",
            "13",
            "21",
            "5103403",
            "1",
            "0",
            "2012",
            "555",
            "64,5",
            "2011",
            "586,1",
            "628,8",
            "569,2",
            "635,1",
        ],
        [
            "2016",
            "2",
            "10002",
            "10028",
            "14",
            "21",
            "5300108",
            "1",
            "0",
            "2013",
            "555",
            "50",
            "2012",
            "500",
            "510,4",
            "520",
            "530",
        ],
    ]
    _zip_idd(
        tmp_path, 2016, "idd/2.Dados/microdados_idd_2016.csv", _csv(cabecalho, linhas)
    )
    tabela = _um(_converter(tmp_path, "idd"))
    assert tabela["codigo_municipio_ibge"].to_list() == ["5103403", "5300108"]
    assert tabela["ano_inicio_graduacao"].to_list() == [2012, 2013]
    assert tabela["nota_bruta_geral"].to_list() == [64.5, 50.0]
    assert tabela["nota_enem_ciencias_humanas"].to_list() == [628.8, 510.4]
    assert tabela["nota_enem_matematica"].to_list() == [635.1, 530.0]


@pytest.mark.parametrize(
    ("ano", "notas"),
    [
        (
            2017,
            [
                "VL_NOTA_ENEM_CN",
                "VL_NOTA_ENEM_CH",
                "VL_NOTA_ENEM_LC",
                "VL_NOTA_ENEM_MT",
            ],
        ),
        (2019, ["VL_NT_ENEM_CN", "VL_NT_ENEM_CH", "VL_NT_ENEM_LC", "VL_NT_ENEM_MT"]),
    ],
)
def test_idd_2017_e_2019_notas_do_enem_com_outro_prefixo(
    tmp_path: Path, ano: int, notas: list[str]
) -> None:
    cabecalho = [
        "NU_ANO",
        "CO_IES",
        "CO_CATEGAD",
        "CO_ORGACAD",
        "CO_GRUPO",
        "CO_CURSO",
        "CO_MODALIDADE",
        "CO_MUNIC_CURSO",
        "TP_INSCRICAO",
        "IN_REGULAR",
        "TP_INSCRICAO_ADM",
        "ANO_IN_GRAD",
        "TP_PRES",
        "NT_GER",
        "ANO_ENEM",
        *notas,
    ]
    linhas = [
        [
            str(ano),
            "1",
            "1",
            "10028",
            "5",
            "3",
            "1",
            "5103403",
            "1",
            "1",
            "0",
            "2015",
            "555",
            "55.5",
            "2014",
            "512.3",
            "498.0",
            "530.5",
            "601.2",
        ],
        [
            str(ano),
            "2",
            "4",
            "10022",
            "5",
            "4",
            "1",
            "5300108",
            "1",
            "1",
            "0",
            "2015",
            "555",
            "40.1",
            "2014",
            "400",
            "410",
            "420",
            "430",
        ],
    ]
    if ano == 2019:
        # a primeira coluna não tem nome no cabeçalho: um número de ordem por linha
        cabecalho = ["", *cabecalho]
        linhas = [[str(i + 1), *linha] for i, linha in enumerate(linhas)]
    _zip_idd(
        tmp_path, ano, f"idd/DADOS/microdados_idd_{ano}.txt", _csv(cabecalho, linhas)
    )
    tabela = _um(_converter(tmp_path, "idd"))
    assert tabela["nota_enem_ciencias_natureza"].to_list() == [512.3, 400.0]
    assert tabela["nota_enem_matematica"].to_list() == [601.2, 430.0]
    if ano == 2019:
        assert tabela["numero_linha_fonte"].to_list() == [1, 2]
    else:
        assert "numero_linha_fonte" not in tabela.columns


def test_idd_contrato_nao_muda_as_colunas_antigas() -> None:
    """Só acréscimo: ``contract_version`` e as 18 colunas anteriores seguem."""
    c = contrato("idd")
    assert c.version == 2
    nomes = [f.name for f in c.fields]
    assert nomes[:18] == [
        "ano",
        "codigo_ies",
        "codigo_categoria_administrativa",
        "codigo_organizacao_academica",
        "codigo_area_enquadramento_enade",
        "codigo_curso",
        "codigo_modalidade_ensino",
        "codigo_municipio_ibge",
        "codigo_tipo_inscricao",
        "inscricao_regular",
        "codigo_origem_inscricao",
        "ano_inicio_graduacao",
        "codigo_presenca",
        "nota_bruta_geral",
        "ano_enem",
        "nota_enem_ciencias_natureza",
        "nota_enem_ciencias_humanas",
        "nota_enem_linguagens_codigos",
    ]
