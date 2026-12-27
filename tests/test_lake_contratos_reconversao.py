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

from inep_fetcher import lake  # noqa: E402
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
    assert tabela["nota_enem_ciencias_humanas"].to_list() == [510.1, None]
    assert tabela["nota_enem_linguagens_codigos"].to_list() == [None, 450.2]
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
    assert tabela["nota_enem_ciencias_natureza"].to_list() == [586.1, 500.0]
    assert tabela["nota_enem_ciencias_humanas"].to_list() == [628.8, 510.4]
    assert tabela["nota_enem_linguagens_codigos"].to_list() == [569.2, 520.0]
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
    # as quatro notas, com valores distintos: uma troca de colunas não passa
    assert tabela["nota_enem_ciencias_natureza"].to_list() == [512.3, 400.0]
    assert tabela["nota_enem_ciencias_humanas"].to_list() == [498.0, 410.0]
    assert tabela["nota_enem_linguagens_codigos"].to_list() == [530.5, 420.0]
    assert tabela["nota_enem_matematica"].to_list() == [601.2, 430.0]
    if ano == 2019:
        assert tabela["numero_linha_fonte"].to_list() == [1, 2]
    else:
        assert "numero_linha_fonte" not in tabela.columns


def test_idd_descricoes_dizem_o_que_foi_verificado() -> None:
    campos = {f.name: f for f in contrato("idd").fields}
    linha = campos["numero_linha_fonte"].description or ""
    assert "provavelmente" in linha and "sequencial de 1 a N" in linha
    categoria = campos["codigo_categoria_administrativa"].description or ""
    assert "115 = Pessoa Jurídica de Direito Público - Estadual" in categoria


def test_qualidade_descricoes_dos_anos_e_do_beta() -> None:
    campos = {f.name: f for f in contrato("qualidade-educacao-superior").fields}
    assert "igual à partição" in (campos["ano_indicador"].description or "")
    assert "ano do CPC de cada curso" in (campos["ano_edicao"].description or "")
    assert "IGC de 2008" in (campos["ano_enade"].description or "")
    beta = campos["beta_proporcao_mestrandos_equivalente"].description or ""
    assert "vale 1 em instituição sem doutorado" not in beta
    assert "beta nulo em 2009 e 2010" in beta and "20 linhas de 2019" in beta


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


# ---------------------------------------------------------------------------
# qualidade-educacao-superior
# ---------------------------------------------------------------------------

_CPC_2012 = [
    "Ano",
    "Código da área",
    "Área de enquadramento",
    "Código da IES",
    "Nome da IES",
    "Sigla da IES",
    "Categoria administrativa",
    "Organização acadêmica",
    "Número de cursos da unidade",
    "Código do município do curso",
    "Município do curso",
    "UF do curso",
    "Número concluintes inscritos no Enade",
    "Número concluintes participantes no Enade",
    "Nota bruta de formação geral",
    "Nota bruta de componente específico",
    "Nota bruta geral",
    "Nota padronizada de formação geral",
    "Nota padronizada de componente específico",
    "Nota de concluintes",
    "Número de ingressantes inscritos no Enade",
    "Número de ingressantes participantes no Enem",
    "Nota dos ingressantes no Enem",
    "Escolaridade dos pais (superior) dos ingressantes no Enem",
    "Nota bruta do IDD",
    "Nota padronizada do IDD",
    "% de infraestrutura",
    "Nota padronizada de infraestrutura",
    "% organização didático pedagógica",
    "Nota padronizada de organização didático pedagógica",
    "% doutores",
    "Nota padronizada de doutores",
    "% de mestres",
    "Nota padronizada de mestres",
    "% de regime de trabalho (integral / parcial)",
    "Nota padronizada de regime de trabalho (integral / parcial)",
    "CPC (contínuo)",
    "CPC (faixa)",
]

# colunas que a planilha de 2012 escreve como texto, com ponto decimal e ``.`` sem valor
_TEXTO_DECIMAL = {
    "Nota bruta de formação geral",
    "Nota bruta de componente específico",
    "Nota bruta geral",
    "Nota padronizada de formação geral",
    "Nota padronizada de componente específico",
    "Nota de concluintes",
    "Nota dos ingressantes no Enem",
    "Escolaridade dos pais (superior) dos ingressantes no Enem",
    "Nota bruta do IDD",
    "Nota padronizada do IDD",
    "% de infraestrutura",
    "% organização didático pedagógica",
    "CPC (contínuo)",
}
_TEXTO = {
    "Área de enquadramento",
    "Nome da IES",
    "Sigla da IES",
    "Categoria administrativa",
    "Organização acadêmica",
    "Município do curso",
    "UF do curso",
    "CPC (faixa)",
}


def _linha_cpc_2012(i: int) -> list:
    linha: list = []
    for nome in _CPC_2012:
        if nome in _TEXTO_DECIMAL:
            linha.append("." if i % 8 == 0 else f"{20 + i * 0.731:.9f}")
        elif nome in _TEXTO:
            linha.append("SC" if nome == "CPC (faixa)" else f"{nome} {i}")
        elif nome.startswith("Nota padronizada") or nome.startswith("% "):
            linha.append(round(10 + i * 1.5, 4))
        else:
            linha.append(100 + i)
    return linha


def test_cpc_2012_percentuais_em_texto_com_ponto_decimal(tmp_path: Path) -> None:
    """Os percentuais vêm como texto com ponto decimal, e ``.`` é sem dado."""
    raw = tmp_path / "raw" / QUALIDADE
    _xlsx(
        raw / f"{PREFIXO}cpc-2012-site-2014-03-14-2@20140403.xlsx",
        {"cpc_2012": [_CPC_2012, *[_linha_cpc_2012(i) for i in range(LINHAS)]]},
    )
    tabela = _um(_converter(tmp_path, "qualidade-educacao-superior"))
    sem_dado = len([i for i in range(LINHAS) if i % 8 == 0])
    assert tabela.height == LINHAS
    for coluna in (
        "percentual_infraestrutura",
        "percentual_organizacao_didatico_pedagogica",
        "percentual_ingressantes_pais_ensino_superior",
        "nota_bruta_idd",
        "nota_bruta_geral",
        "nota_enem_ingressantes",
    ):
        assert tabela[coluna].dtype == pl.Float64, coluna
        assert tabela[coluna].null_count() == sem_dado, coluna
    assert tabela["percentual_infraestrutura"][1] == pytest.approx(20.731)
    # os percentuais de docentes já vêm como número
    for coluna in (
        "percentual_doutores",
        "percentual_mestres",
        "percentual_regime_trabalho_integral_parcial",
    ):
        assert tabela[coluna].dtype == pl.Float64, coluna
        assert tabela[coluna].null_count() == 0, coluna


def test_cpc_2013_percentuais_com_o_sinal_de_porcentagem(tmp_path: Path) -> None:
    cabecalho = [
        "Ano",
        "Cód.Área",
        "Cód.IES",
        "Nome da IES",
        "Cód. Município",
        "Nr. Cursos da Unidade",
        "Nota dos Ingressantes no Enem",
        "% de Ingressantes cujos pais têm ensino superior",
        "% de Mestres",
        "Nota Padronizada de Mestres",
        "% de Doutores",
        "Nota Padronizada de Doutores",
        "% regime de trabalho mínimo parcial",
        "Nota padronizada de regime de trabalho",
    ]
    linhas = [
        [
            2013,
            5,
            i,
            f"IES {i}",
            5103403,
            1,
            61.9 + i,
            50.8 + i,
            94.6,
            4.3,
            80.3,
            4.0,
            100.0,
            5.0,
        ]
        for i in range(LINHAS)
    ]
    _xlsx(
        tmp_path
        / "raw"
        / QUALIDADE
        / f"{PREFIXO}cpc2013-atualizado-em-27112017-2@20171204.xlsx",
        {"cpc_2013": [cabecalho, *linhas]},
    )
    tabela = _um(_converter(tmp_path, "qualidade-educacao-superior"))
    assert tabela["percentual_ingressantes_pais_ensino_superior"][0] == pytest.approx(
        50.8
    )
    assert tabela["percentual_mestres"][0] == pytest.approx(94.6)
    assert tabela["percentual_doutores"][0] == pytest.approx(80.3)
    assert (
        tabela["percentual_regime_trabalho_integral_parcial"].to_list()
        == [100.0] * LINHAS
    )
    assert tabela["nota_padronizada_mestres"][0] == pytest.approx(4.3)


_IGC_2012 = [
    "Ano",
    "Código da IES",
    "Nome da IES",
    "Sigla da IES",
    "Município",
    "UF",
    "Categoria Administrativa",
    "Organização Acadêmica",
    "Número de Cursos avaliados no triênio",
    "Número de Cursos com CPC no triênio",
    "a (Proporção de Graduandos)",
    "Conceito médio da Graduação",
    "ß (Proporção de Mestrandos - Equivalente)",
    "Conceito Médio do Mestrado",
    "Conceito Médio do doutorado",
    "IGC (Contínuo)",
    "IGC (faixa)",
]


def _linha_igc_2012(i: int) -> list:
    sem_dado = i % 10 == 0
    igc = "2,13 (sub judice)" if i == 7 else "." if sem_dado else f"{2 + i / 50:.9f}"
    return [
        2012,
        33 + i,
        f"FACULDADE {i}",
        f"FAC{i}",
        "SOROCABA",
        "SÃO PAULO",
        "Pública",
        "Faculdade",
        3,
        3,
        "." if sem_dado else "1",
        "." if sem_dado else f"{2.5 + i / 100:.9f}",
        0.0,
        0.0,
        0.0,
        igc,
        "SC" if sem_dado else ("3 (sub judice)" if i == 7 else "3"),
    ]


def test_igc_2012_ponto_sem_dado_e_numero_com_anotacao_sub_judice(
    tmp_path: Path,
) -> None:
    cursos = [
        [
            "Código da IES",
            "Nome da IES",
            "Ano",
            "Código da Área",
            "Área",
            "Código do Município",
            "Município",
            "CPC",
            "Matrícula",
        ]
    ]
    cursos += [
        [
            33 + i,
            f"FACULDADE {i}",
            2012,
            8,
            "ADMINISTRAÇÃO",
            3550308,
            "SAO PAULO",
            2 + i / 100,
            100 + i if i % 4 else 76.5,
        ]
        for i in range(LINHAS)
    ]
    _xlsx(
        tmp_path
        / "raw"
        / QUALIDADE
        / f"{PREFIXO}tabela-igc-2012-30012014@20140226.xlsx",
        {
            "Faculdades": [_IGC_2012, *[_linha_igc_2012(i) for i in range(LINHAS)]],
            "Cursos com CPC": cursos,
        },
    )
    partes = _parquets(_converter(tmp_path, "qualidade-educacao-superior"))
    faculdades = next(t for nome, t in partes.items() if nome.endswith("__faculdades"))
    sem_dado = len([i for i in range(LINHAS) if i % 10 == 0])
    # ``.`` vira nulo; ``2,13 (sub judice)`` guarda o número e a faixa guarda o texto
    assert faculdades["igc_continuo"].null_count() == sem_dado
    assert faculdades["igc_continuo"][7] == pytest.approx(2.13)
    assert faculdades["igc_faixa"][7] == "3 (sub judice)"
    assert faculdades["alfa_proporcao_graduandos"].null_count() == sem_dado
    assert faculdades["conceito_medio_graduacao"].null_count() == sem_dado
    assert faculdades["beta_proporcao_mestrandos_equivalente"].null_count() == 0
    assert faculdades["numero_cursos_avaliados_trienio"].to_list() == [3] * LINHAS
    assert faculdades["numero_cursos_cpc_trienio"].to_list() == [3] * LINHAS
    # a aba de cursos: CPC e matrícula (que traz fração em parte dos cursos)
    cursos_cpc = next(
        t for nome, t in partes.items() if nome.endswith("__cursos_com_cpc")
    )
    assert cursos_cpc["cpc_continuo"].dtype == pl.Float64
    assert cursos_cpc["numero_matriculas_igc"].dtype == pl.Float64
    assert cursos_cpc["numero_matriculas_igc"][0] == 76.5
    assert "numero_matriculas" not in cursos_cpc.columns


def test_igc_2009_cabecalhos_com_letras_e_porcentagem(tmp_path: Path) -> None:
    cabecalho = [
        "Ano",
        "Código da IES",
        "IES",
        "Sigla",
        "UF (Sede)",
        "Município (Sede)",
        "Organização Acadêmica",
        "Dependência Administrativa",
        "Nº de cursos que fizeram Enade nos últimos três anos",
        "Nº de cursos com CPC nos últimos três anos",
        "G - Conceito médio da Graduação",
        "M - Conceito médio do Mestrado",
        "D - Conceito médio do Doutorado",
        "Porcentagem de graduandos no total da IES "
        "(em termos de graduando equivalente) - α",
        "Porcentagem de mestrandos no total da Pós-Graduação da IES "
        "(em termos de graduando equivalente) - β",
        "IGC - Contínuo",
        "IGC - Faixas",
    ]
    linhas = [
        [
            2009,
            1 + i,
            f"UNIVERSIDADE {i}",
            f"U{i}",
            "MT",
            "Cuiabá",
            "Universidade",
            "Federal",
            70,
            58,
            2.7,
            3.5,
            2.8,
            0.9,
            0.88,
            288.6,
            3,
        ]
        for i in range(LINHAS)
    ]
    _xlsx(
        tmp_path / "raw" / QUALIDADE / f"{PREFIXO}igc-2009@20110125.xlsx",
        {"Universidade": [cabecalho, *linhas]},
    )
    tabela = _um(_converter(tmp_path, "qualidade-educacao-superior"))
    assert tabela["conceito_medio_graduacao"][0] == pytest.approx(2.7)
    assert tabela["conceito_medio_mestrado"][0] == pytest.approx(3.5)
    assert tabela["conceito_medio_doutorado"][0] == pytest.approx(2.8)
    assert tabela["alfa_proporcao_graduandos"][0] == pytest.approx(0.9)
    assert tabela["beta_proporcao_mestrandos_equivalente"][0] == pytest.approx(0.88)
    assert tabela["nome_municipio_sede_ies"][0] == "Cuiabá"
    assert tabela["igc_continuo"][0] == pytest.approx(288.6)


_PROGRAMAS = [
    "CO_IES",
    "CO_PROGRAMA",
    "Nota Mestrado",
    "Matriculados Mestrado",
    "Nota Doutorado",
    "Matriculados Doutorado",
]


def test_igc_abas_de_programas_da_capes_nao_misturam_com_as_notas_do_cpc(
    tmp_path: Path,
) -> None:
    """``Nota Mestrado`` é a nota Capes no IGC e a nota padronizada no CPC."""
    programas = [
        [
            i + 1,
            f"3100101715{i % 10}P1",
            3 + i % 5,
            20 + i,
            4 + i % 3 if i % 2 else None,
            10 + i if i % 2 else None,
        ]
        for i in range(LINHAS)
    ]
    cursos = [
        [
            "Ano da Edição",
            "Código da IES",
            "Código do Curso",
            "CPC (Contínuo)",
            "Nº de Matrículas",
        ]
    ]
    cursos += [
        [2018 + i % 2, 1 + i, 100 + i, 2.5 + i / 100, 300 + i] for i in range(LINHAS)
    ]
    _xlsx(
        tmp_path / "raw" / QUALIDADE / f"{PREFIXO}igc-2019@20210422.xlsx",
        {"CPC_2017_2018_2019": cursos, "Programas_Capes": [_PROGRAMAS, *programas]},
    )
    cabecalho_cpc = [
        "Ano Enade",
        "Código IES",
        "IES",
        "Sigla IES",
        "Código Área",
        "Sigla UF",
        "Número Cursos Unidade",
        "Proporção Docentes Mestres",
        "Nota Mestrado",
        "Proporção Docentes Doutores",
        "Nota Doutorado",
        "CPC Contínuo",
        "CPC Faixa",
    ]
    linhas_cpc = [
        [
            2011,
            1 + i,
            f"IES {i}",
            f"I{i}",
            5,
            "MT",
            1,
            0.7,
            4.09 + i / 100,
            0.3,
            2.14,
            3.2,
            "4",
        ]
        for i in range(LINHAS)
    ]
    _xlsx(
        tmp_path
        / "raw"
        / QUALIDADE
        / f"{PREFIXO}tabela-enade-cpc-2011-retificado-08-02-13-2@20130221.xlsx",
        {"Sheet1": [cabecalho_cpc, *linhas_cpc]},
    )
    partes = _parquets(_converter(tmp_path, "qualidade-educacao-superior"))
    capes = next(t for nome, t in partes.items() if nome.endswith("__programas_capes"))
    assert capes["codigo_programa_capes"][0] == "31001017150P1"
    assert capes["nota_capes_mestrado"].dtype == pl.Int32
    assert capes["nota_capes_mestrado"][:3].to_list() == [3, 4, 5]
    assert capes["numero_matriculados_mestrado"][0] == 20
    assert capes["nota_capes_doutorado"].null_count() == LINHAS // 2
    assert capes["numero_matriculados_doutorado"].null_count() == LINHAS // 2
    assert "nota_padronizada_mestres" not in capes.columns
    assert "nota_padronizada_doutores" not in capes.columns
    # a mesma palavra no CPC de 2011 segue sendo a nota padronizada (de 0 a 5)
    cpc = next(t for nome, t in partes.items() if "tabela-enade-cpc-2011" in nome)
    assert cpc["nota_padronizada_mestres"][0] == pytest.approx(4.09)
    assert cpc["nota_padronizada_doutores"][0] == pytest.approx(2.14)
    assert "nota_capes_mestrado" not in cpc.columns
    # as abas de cursos com CPC: ano da edição do CPC, código do curso e matrículas
    cursos_cpc = next(
        t for nome, t in partes.items() if nome.endswith("__cpc_2017_2018_2019")
    )
    assert cursos_cpc["ano_edicao"][:2].to_list() == [2018, 2019]
    assert cursos_cpc["codigo_curso"][0] == "100"
    assert cursos_cpc["numero_matriculas_igc"][0] == 300


def test_cabecalhos_ambiguos_por_aba_so_valem_para_aba_de_capes() -> None:
    quase = pl.DataFrame({"Nota Mestrado": [1], "NOTA_DOUTORADO": [2], "Outra": [3]})
    renomeado = lake._cabecalhos_da_aba(
        quase, "qualidade-educacao-superior", "Programas_CAPES"
    )
    assert renomeado.columns == ["Nota Capes Mestrado", "Nota Capes Doutorado", "Outra"]
    assert (
        lake._cabecalhos_da_aba(quase, "qualidade-educacao-superior", "Sheet1").columns
        == quase.columns
    )
    assert (
        lake._cabecalhos_da_aba(quase, "idd", "Programas_Capes").columns
        == quase.columns
    )


def _aba_cursos_cpc(cabecalho_ano: str, anos: list[int]) -> list[list]:
    """Aba de cursos com CPC das tabelas do IGC: o ano é o do CPC de cada curso."""
    cabecalho = [
        "Código da IES",
        "Nome da IES",
        cabecalho_ano,
        "Código da Área",
        "Área",
        "Código do Município",
        "Município",
        "CPC",
        "Matrícula",
    ]
    corpo = [
        [
            33 + i,
            f"FACULDADE {i}",
            anos[i % len(anos)],
            8,
            "ADMINISTRAÇÃO",
            3550308,
            "SAO PAULO",
            2 + i / 100,
            100 + i,
        ]
        for i in range(LINHAS)
    ]
    return [cabecalho, *corpo]


@pytest.mark.parametrize(
    ("arquivo", "ano", "aba", "cabecalho_ano", "anos_cpc"),
    [
        ("igc-2010-16-10-2012", 2010, "Cursos com CPC", "Ano", [2008, 2009, 2010]),
        ("igc-2013-09022015", 2013, "Cursos com CPC", "Ano", [2011, 2012, 2013]),
        (
            "igc-2015-portal-04-12-2017",
            2015,
            "Unidades com CPC 2013 e 2014",
            "Ano",
            [2013, 2014],
        ),
        (
            "resultado-igc-2016-11042018",
            2016,
            "Cursos com CPC 2014_2015_2016",
            "nu_ano",
            [2014, 2015, 2016],
        ),
    ],
)
def test_igc_aba_de_cursos_com_cpc_guarda_o_ano_do_cpc_em_ano_edicao(
    tmp_path: Path, arquivo, ano, aba, cabecalho_ano, anos_cpc
) -> None:
    """``Ano`` dessas abas é o ano do CPC de cada curso, o mesmo de ``Ano da Edição``.

    ``ano_indicador`` fica só com o ano da tabela (aba de instituições), que é a
    partição ``ano``; quem filtra ou cruza por ela não pega o CPC de outro ano.
    """
    instituicoes = [
        ["Ano", "Código da IES", "Nome da IES", "Sigla da IES", "IGC (Contínuo)"],
        *[[ano, 1 + i, f"IES {i}", f"I{i}", 2.5 + i / 100] for i in range(LINHAS)],
    ]
    _xlsx(
        tmp_path / "raw" / QUALIDADE / f"{PREFIXO}{arquivo}@20150210.xlsx",
        {
            "Universidades e Ifet": instituicoes,
            aba: _aba_cursos_cpc(cabecalho_ano, anos_cpc),
        },
    )
    partes = _parquets(_converter(tmp_path, "qualidade-educacao-superior"))
    cursos = next(t for nome, t in partes.items() if "cpc" in nome.rsplit("__", 1)[1])
    assert sorted(cursos["ano_edicao"].unique().to_list()) == anos_cpc
    assert "ano_indicador" not in cursos.columns
    iguais = next(
        t for nome, t in partes.items() if nome.endswith("__universidades_e_ifet")
    )
    assert iguais["ano_indicador"].unique().to_list() == [ano]
    assert "ano_edicao" not in iguais.columns


def test_tabela_do_cpc_mantem_o_ano_em_ano_indicador(tmp_path: Path) -> None:
    """A aba do CPC (não a de cursos do IGC) traz o ano da tabela em ``Ano``."""
    cpc = [
        ["Ano", "Código da IES", "Nome da IES", "CPC (Contínuo)", "CPC (Faixa)"],
        *[[2018, 1 + i, f"IES {i}", 2.5 + i / 100, "3"] for i in range(LINHAS)],
    ]
    _xlsx(
        tmp_path
        / "raw"
        / QUALIDADE
        / f"{PREFIXO}portal-cpc-edicao2018-2@20210430.xlsx",
        {"CPC": cpc},
    )
    tabela = _um(_converter(tmp_path, "qualidade-educacao-superior"))
    assert tabela["ano_indicador"].unique().to_list() == [2018]
    assert "ano_edicao" not in tabela.columns


def test_cabecalho_de_ano_so_muda_nas_abas_de_cursos_com_cpc() -> None:
    dataset = "qualidade-educacao-superior"
    for ano in ("Ano", "nu_ano"):
        df = pl.DataFrame({ano: [2011], "Outra": [3]})
        for aba in (
            "Cursos com CPC",
            "Unidades com CPC 2013 e 2014",
            "cursos com cpc 2015",
            "Cursos com CPC 2014_2015_2016",
        ):
            mudou = lake._cabecalhos_da_aba(df, dataset, aba)
            assert mudou.columns == ["Ano da Edição", "Outra"], aba
        for aba in (
            "Universidades",
            "CPC",
            "cpc_2013",
            "Programas Capes 2016",
            "Sheet1",
        ):
            assert lake._cabecalhos_da_aba(df, dataset, aba).columns == df.columns, aba
    # as abas de 2008 e 2009 não têm ``Ano``: ``Ano IGC`` e ``Ano Enade`` ficam
    antigas = pl.DataFrame({"Ano IGC": [2009], "Ano Enade": [2008], "CPC": [2.0]})
    antigas_aba = "Cursos com CPC (2007-2008-2009)"
    assert (
        lake._cabecalhos_da_aba(antigas, dataset, antigas_aba).columns
        == antigas.columns
    )


def test_enade_2016_aba_tecnica_de_cabecalhos_curtos(tmp_path: Path) -> None:
    legivel = [
        "Ano",
        "Código da IES",
        "Código do Curso",
        "Concluintes Inscritos",
        "Concluintes Participantes",
        "Nota Bruta - FG",
        "Nota Padronizada - FG",
        "Nota Bruta - CE",
        "Nota Padronizada - CE",
        "Conceito Enade (Contínuo)",
        "Conceito Enade (Faixa)",
    ]
    tecnica = [
        "co_grupo",
        "co_ies",
        "co_curso",
        "nt_fg",
        "nt_ce",
        "nt_ger",
        "n_con_p",
        "n_con_i",
        "n_nt_fg",
        "n_nt_ce",
        "nc",
        "fx_nc",
    ]
    base = [(100 + i, 7 + i, 30 + i, 28 + i, 39.3 + i, 59.6 + i) for i in range(LINHAS)]
    _xlsx(
        tmp_path
        / "raw"
        / QUALIDADE
        / f"{PREFIXO}resultado-enade2016-portal-06-09-2017-2@20171010.xlsx",
        {
            "Enade": [
                legivel,
                *[
                    [2016, ies, curso, ins, par, fg, 2.2 + i / 100, ce, 3.4, 3.1, "4"]
                    for i, (ies, curso, ins, par, fg, ce) in enumerate(base)
                ],
            ],
            "Sheet1": [
                tecnica,
                *[
                    [
                        8,
                        ies,
                        curso,
                        fg,
                        ce,
                        0.25 * fg + 0.75 * ce,
                        par,
                        ins,
                        2.2 + i / 100,
                        3.4,
                        3.1,
                        "4",
                    ]
                    for i, (ies, curso, ins, par, fg, ce) in enumerate(base)
                ],
            ],
        },
    )
    partes = _parquets(_converter(tmp_path, "qualidade-educacao-superior"))
    tecnica_pq = next(t for nome, t in partes.items() if nome.endswith("__sheet1"))
    assert tecnica_pq["codigo_curso"][0] == "7"
    assert tecnica_pq["numero_concluintes_inscritos"][0] == 30
    assert tecnica_pq["numero_concluintes_participantes"][0] == 28
    assert tecnica_pq["nota_bruta_formacao_geral"][0] == pytest.approx(39.3)
    assert tecnica_pq["nota_padronizada_formacao_geral"][0] == pytest.approx(2.2)
    assert tecnica_pq["conceito_enade_continuo"][0] == pytest.approx(3.1)
    assert tecnica_pq["conceito_enade_faixa"][0] == "4"
