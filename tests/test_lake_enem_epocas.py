"""Enem: o questionário de 1998 a 2010 vai para colunas por época.

O mesmo ``Qn`` é outra pergunta em cada questionário (``Q10`` é o grau de estudo do pai
em 1998, o da mãe em 2001 e 2002, se mora com filhos em 1999). As amostras são arquivos
sintéticos com cabeçalhos reais; as descrições conferidas vêm do dicionário de cada
edição.
"""

from __future__ import annotations

import re
import zipfile
from pathlib import Path

import pytest

pytest.importorskip("quantilica.analytics.lake")
pytest.importorskip("duckdb")

import polars as pl  # noqa: E402

from inep_fetcher.enem_epocas import (  # noqa: E402
    EPOCAS,
    EdicaoDesconhecida,
    epoca_da_edicao,
    nome_da_coluna,
    nome_na_fonte,
    traduzir_cabecalho,
)
from inep_fetcher.lake import contrato, converter  # noqa: E402

COMUNS = ["NU_INSCRICAO", "NU_ANO", "TP_SEXO"]

#: edição -> (cabeçalhos das perguntas, linhas de resposta); o mesmo ``Qn`` tem
#: respostas diferentes em cada edição, para que uma coluna única as misturasse
AMOSTRAS: dict[int, tuple[list[str], list[list[str]]]] = {
    1998: (["Q1", "Q2", "Q10"], [["A", "B", "C"], ["B", "A", "D"]]),
    2003: (["Q1", "Q2", "Q10"], [["B", "B", "A"], ["A", "A", "B"]]),
    2005: (["Q1", "Q2", "Q10"], [["F", "G", "H"], ["E", "D", "C"]]),
    2008: (["Q1", "Q2", "Q10"], [["A", "H", "B"], ["B", "I", "A"]]),
    2009: (["Q1", "Q2", "Q10"], [["B", "C", "B"], ["A", "D", "A"]]),
    2010: (["Q01", "Q02", "Q10"], [["E", "D", "0"], ["A", "C", "5"]]),
}


def _csv(raiz: Path, ano: int, perguntas: list[str], linhas: list[list[str]]) -> None:
    pasta = raiz / "raw" / "enem"
    pasta.mkdir(parents=True, exist_ok=True)
    cabecalho = ";".join([*COMUNS, *perguntas])
    corpo = "".join(
        ";".join([str(100 * ano + i), str(ano), "M", *linha]) + "\n"
        for i, linha in enumerate(linhas)
    )
    (pasta / f"enem-microdados_{ano}.csv").write_text(
        cabecalho + "\n" + corpo, encoding="utf-8"
    )


def _converter(raiz: Path):
    result = converter.convert(raiz / "raw", raiz / "lake", datasets=["enem"])
    return result, raiz / "lake" / "inep" / "enem"


def _por_edicao(pasta: Path) -> dict[int, pl.DataFrame]:
    return {
        int(re.search(r"microdados_(\d{4})", p.name).group(1)): pl.read_parquet(p)  # type: ignore[union-attr]
        for p in pasta.rglob("*.parquet")
    }


def _perguntas(df: pl.DataFrame) -> list[str]:
    return [c for c in df.columns if c.startswith("resposta_questao_")]


# --- o mesmo Qn vai para colunas diferentes -----------------------------------------


def test_o_mesmo_qn_cai_em_uma_coluna_por_epoca(tmp_path: Path) -> None:
    for ano, (perguntas, linhas) in AMOSTRAS.items():
        _csv(tmp_path, ano, perguntas, linhas)
    result, pasta = _converter(tmp_path)
    assert result.errors == []
    dfs = _por_edicao(pasta)
    assert sorted(dfs) == sorted(AMOSTRAS)
    esperado = {
        1998: "resposta_questao_1998_010",
        2003: "resposta_questao_2003_010",
        2005: "resposta_questao_2005_2008_010",
        2008: "resposta_questao_2005_2008_010",
        2009: "resposta_questao_2009_010",
        2010: "resposta_questao_2010_010",
    }
    for ano, coluna in esperado.items():
        # cada edição só tem as colunas da sua época
        assert _perguntas(dfs[ano]) == [
            nome_da_coluna(EPOCAS[ano], n) for n in (1, 2, 10)
        ]
        assert coluna in dfs[ano].columns
    # a época 2005_2008 é uma coluna só para duas edições do mesmo questionário
    assert esperado[2005] == esperado[2008]
    # a pergunta 10 de cada época tem enunciado próprio, tirado do dicionário
    campos = {f.name: f for f in contrato("enem").fields}
    enunciados = {
        c: campos[c].description.split(".")[0] for c in set(esperado.values())
    }
    assert len(set(enunciados.values())) == 5
    assert "pai" in enunciados["resposta_questao_1998_010"]
    assert "filho" in enunciados["resposta_questao_2003_010"]
    assert "esposa" in enunciados["resposta_questao_2005_2008_010"]
    assert "esposo" in enunciados["resposta_questao_2009_010"]
    assert "trabalhar" in enunciados["resposta_questao_2010_010"]


def test_nenhuma_resposta_some_nem_muda(tmp_path: Path) -> None:
    for ano, (perguntas, linhas) in AMOSTRAS.items():
        _csv(tmp_path, ano, perguntas, linhas)
    result, pasta = _converter(tmp_path)
    assert result.errors == []
    dfs = _por_edicao(pasta)
    for ano, (perguntas, linhas) in AMOSTRAS.items():
        df = dfs[ano].sort("codigo_inscricao")
        assert df.height == len(linhas)
        for i, pergunta in enumerate(perguntas):
            numero = int(pergunta[1:])
            coluna = nome_da_coluna(EPOCAS[ano], numero)
            assert df[coluna].to_list() == [linha[i] for linha in linhas], (ano, coluna)
    # no lake inteiro (uniões por nome), cada resposta de cada edição está numa só
    # célula: o total de células preenchidas é o das amostras
    todas = pl.concat(dfs.values(), how="diagonal")
    preenchidas = sum(todas[c].drop_nulls().len() for c in _perguntas(todas))
    assert preenchidas == sum(len(p) * len(ls) for p, ls in AMOSTRAS.values())
    # nenhuma coluna recebe respostas de edições de épocas diferentes
    for coluna in _perguntas(todas):
        epoca = re.match(r"resposta_questao_(\d{4}(?:_\d{4})?)_", coluna).group(1)  # type: ignore[union-attr]
        anos = todas.filter(pl.col(coluna).is_not_null())["ano_realizacao"]
        assert {EPOCAS[a] for a in anos.to_list()} == {epoca}, coluna


def test_subperguntas_e_perguntas_de_numero_igual_ficam_separadas(
    tmp_path: Path,
) -> None:
    _csv(
        tmp_path,
        2002,
        ["Q6_7", "Q67", "Q16_10", "Q68"],
        [["B", "C", "D", "E"], ["A", "F", "G", "H"]],
    )
    result, pasta = _converter(tmp_path)
    assert result.errors == []
    df = _por_edicao(pasta)[2002].sort("codigo_inscricao")
    assert df["resposta_questao_2002_006_07"].to_list() == ["B", "A"]
    assert df["resposta_questao_2002_067"].to_list() == ["C", "F"]
    assert df["resposta_questao_2002_016_10"].to_list() == ["D", "G"]
    assert df["resposta_questao_2002_068"].to_list() == ["E", "H"]


def test_a_conversao_de_um_zip_troca_o_cabecalho_do_membro(tmp_path: Path) -> None:
    pasta = tmp_path / "raw" / "enem"
    pasta.mkdir(parents=True)
    texto = ";".join([*COMUNS, "Q1", "Q10"]) + "\n1;2009;M;A;B\n2;2009;F;B;A\n"
    with zipfile.ZipFile(pasta / "enem-microdados_2009@20240101.zip", "w") as z:
        z.writestr("DADOS/MICRODADOS_ENEM_2009.csv", texto.encode("latin-1"))
    result, lake = _converter(tmp_path)
    assert result.errors == []
    (parquet,) = lake.rglob("*.parquet")
    df = pl.read_parquet(parquet).sort("codigo_inscricao")
    assert df["resposta_questao_2009_001"].to_list() == ["A", "B"]
    assert df["resposta_questao_2009_010"].to_list() == ["B", "A"]


# --- edição desconhecida falha, não mistura ------------------------------------------


def test_edicao_anterior_a_1998_com_perguntas_falha_com_mensagem_clara(
    tmp_path: Path,
) -> None:
    _csv(tmp_path, 1997, ["Q1", "Q10"], [["A", "B"]])
    result, pasta = _converter(tmp_path)
    assert result.converted == 0
    assert len(result.errors) == 1
    erro = result.errors[0]
    assert "enem-microdados_1997.csv" in erro
    assert "Enem 1997" in erro and "época do questionário definida" in erro
    assert not list(pasta.rglob("*.parquet")) if pasta.exists() else True


def test_edicao_nova_com_perguntas_no_formato_antigo_falha(tmp_path: Path) -> None:
    _csv(tmp_path, 2012, ["Q1", "Q10"], [["A", "B"]])
    result, pasta = _converter(tmp_path)
    assert result.converted == 0
    assert len(result.errors) == 1
    assert "Enem 2012" in result.errors[0]
    assert "formato das edições de até 2010" in result.errors[0]
    assert not list(pasta.rglob("*.parquet")) if pasta.exists() else True


def test_traduzir_cabecalho_levanta_edicao_desconhecida() -> None:
    with pytest.raises(EdicaoDesconhecida, match="1997"):
        traduzir_cabecalho(1997, ["NU_INSCRICAO", "Q1"])
    with pytest.raises(EdicaoDesconhecida, match="2011 em diante"):
        traduzir_cabecalho(2015, ["NU_INSCRICAO", "Q1"])
    with pytest.raises(EdicaoDesconhecida):
        epoca_da_edicao(1997)


def test_edicoes_sem_pergunta_ou_do_questionario_novo_passam_como_vieram() -> None:
    itens = ["CO_ITEM", "TX_GABARITO", "NU_PARAM_A"]
    assert traduzir_cabecalho(2009, itens) == itens
    assert traduzir_cabecalho(1997, ["NU_INSCRICAO"]) == ["NU_INSCRICAO"]
    novo = ["NU_INSCRICAO", "Q001", "Q002", "Q025A", "Q076"]
    assert traduzir_cabecalho(2015, novo) == novo
    assert epoca_da_edicao(2011) is None


# --- tradução do cabeçalho ----------------------------------------------------------


def test_traducao_do_cabecalho_leva_a_epoca() -> None:
    assert traduzir_cabecalho(1998, ["TP_SEXO", "Q1", "Q137"]) == [
        "TP_SEXO",
        "Q1 (1998)",
        "Q137 (1998)",
    ]
    assert traduzir_cabecalho(2006, ["Q6_1", "q61"]) == [
        "Q6_1 (2005-2008)",
        "q61 (2005-2008)",
    ]
    assert traduzir_cabecalho(2010, ["Q01"]) == ["Q01 (2010)"]
    assert nome_na_fonte("Q1", "2005_2008") == "Q1 (2005-2008)"
    assert nome_da_coluna("2001", 6, 1) == "resposta_questao_2001_006_01"
    assert nome_da_coluna("2005_2008", 293) == "resposta_questao_2005_2008_293"


# --- o contrato ---------------------------------------------------------------------


def _campos():
    return {f.name: f for f in contrato("enem").fields}


def test_contrato_sem_as_colunas_que_juntavam_edicoes() -> None:
    nomes = _campos()
    assert not [n for n in nomes if "ate_2010" in n or "2001_2002" in n]
    # o questionário de 2011 em diante segue como era
    assert "resposta_questao_001" in nomes and "resposta_questao_025a" in nomes


def test_contrato_tem_as_dez_epocas_e_cada_coluna_aponta_para_a_sua() -> None:
    campos = _campos()
    epocas = sorted(set(EPOCAS.values()))
    assert len(epocas) == 10
    padrao = re.compile(r"^resposta_questao_(\d{4}(?:_\d{4})?)_(\d{3})(?:_(\d{2}))?$")
    por_epoca: dict[str, list[str]] = {}
    for nome, campo in campos.items():
        m = padrao.match(nome)
        if m is None:
            continue
        epoca = m.group(1)
        por_epoca.setdefault(epoca, []).append(nome)
        rotulo = epoca.replace("_", "-")
        (fonte,) = campo.nome_na_fonte
        assert fonte.endswith(f" ({rotulo})"), nome
        assert re.fullmatch(r"Q\d+(?:_\d+)? \(\d{4}(?:-\d{4})?\)", fonte), nome
        assert campo.description.strip(), nome
    assert sorted(por_epoca) == epocas
    contagens = {e: len(v) for e, v in por_epoca.items()}
    # perguntas de cada questionário, do cabeçalho de cada edição
    assert contagens == {
        "1998": 137,
        "1999": 129,
        "2000": 127,
        "2001": 242,
        "2002": 219,
        "2003": 188,
        "2004": 205,
        "2005_2008": 223,
        "2009": 293,
        "2010": 57,
    }


def test_contrato_a_descricao_de_cada_epoca_e_a_do_seu_dicionario() -> None:
    campos = _campos()
    q10 = {
        e: campos[f"resposta_questao_{e}_010"].description
        for e in ("1998", "1999", "2001", "2005_2008", "2009", "2010")
    }
    assert q10["1998"].startswith("O grau de escolaridade do pai do candidato")
    assert q10["1999"].startswith("Quem mora com você?: filhos")
    assert q10["2001"].startswith("O grau de escolaridade de mãe do candidato")
    assert q10["2005_2008"].startswith("Mora com esposa / marido / companheiro(a)")
    assert q10["2009"].startswith("Mora com esposo(a) / companheiro(a)")
    assert q10["2010"].startswith("Grau de importância")
    assert len(set(q10.values())) == 6


def test_contrato_valores_que_mudam_entre_as_edicoes_de_uma_epoca_dizem_a_edicao() -> (
    None
):
    renda = _campos()["resposta_questao_2005_2008_023"].description
    for edicao in ("(2005 e 2006)", "(2007)", "(2008)"):
        assert edicao in renda
    assert "R$ 415,00" in renda and "R$ 300,00" in renda


def test_contrato_pergunta_que_o_dicionario_lista_com_outro_nome_diz_o_que_fez() -> (
    None
):
    q16_10 = _campos()["resposta_questao_2001_016_10"].description
    assert "Telefone fixo" in q16_10
    assert "lista Q16_9 duas vezes" in q16_10
