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
    edicao_acima_da_ultima,
    epoca_da_edicao,
    nome_da_coluna,
    nome_na_fonte,
    perguntas_provisorias,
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
        2005: "resposta_questao_2005_010",
        2008: "resposta_questao_2005_010",
        2009: "resposta_questao_2009_010",
        2010: "resposta_questao_2010_010",
    }
    for ano, coluna in esperado.items():
        # cada edição só tem as colunas da sua época
        assert _perguntas(dfs[ano]) == [
            nome_da_coluna(EPOCAS[ano], n) for n in (1, 2, 10)
        ]
        assert coluna in dfs[ano].columns
    # a época 2005 é uma coluna só para duas edições do mesmo questionário
    assert esperado[2005] == esperado[2008]
    # a pergunta 10 de cada época tem enunciado próprio, tirado do dicionário
    campos = {f.name: f for f in contrato("enem").fields}
    enunciados = {
        c: campos[c].description.split(".")[0] for c in set(esperado.values())
    }
    assert len(set(enunciados.values())) == 5
    assert "pai" in enunciados["resposta_questao_1998_010"]
    assert "filho" in enunciados["resposta_questao_2003_010"]
    assert "esposa" in enunciados["resposta_questao_2005_010"]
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
    assert "Enem 1997" in erro and "época do questionário" in erro
    assert not list(pasta.rglob("*.parquet")) if pasta.exists() else True


def test_edicao_anterior_a_ultima_e_fora_da_tabela_falha(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delitem(EPOCAS, 2020)
    _csv(tmp_path, 2020, ["Q001", "Q002"], [["A", "B"]])
    result, pasta = _converter(tmp_path)
    assert result.converted == 0 and len(result.errors) == 1
    assert "Enem 2020" in result.errors[0]
    assert "não tem época do questionário" in result.errors[0]


def test_pergunta_fora_do_formato_da_edicao_falha(tmp_path: Path) -> None:
    _csv(tmp_path, 2012, ["Q1", "Q10"], [["A", "B"]])
    result, pasta = _converter(tmp_path)
    assert result.converted == 0
    assert len(result.errors) == 1
    assert "Enem 2012" in result.errors[0]
    assert "fora do formato da edição" in result.errors[0]
    assert not list(pasta.rglob("*.parquet")) if pasta.exists() else True


def test_traduzir_cabecalho_levanta_edicao_desconhecida() -> None:
    with pytest.raises(EdicaoDesconhecida, match="1997"):
        traduzir_cabecalho(1997, ["NU_INSCRICAO", "Q1"])
    with pytest.raises(EdicaoDesconhecida, match="fora do formato"):
        traduzir_cabecalho(2015, ["NU_INSCRICAO", "Q1"])
    with pytest.raises(EdicaoDesconhecida, match="fora do formato"):
        traduzir_cabecalho(2005, ["NU_INSCRICAO", "Q001"])
    with pytest.raises(EdicaoDesconhecida, match="fora do formato"):
        traduzir_cabecalho(2026, ["NU_INSCRICAO", "Q1"])
    with pytest.raises(EdicaoDesconhecida, match="hábitos de estudo"):
        traduzir_cabecalho(1999, ["Q001"], "QUEST_HAB_ESTUDO.csv")
    with pytest.raises(EdicaoDesconhecida, match="não é o do questionário"):
        traduzir_cabecalho(2022, ["Q001"], "QUESTIONARIO_NOVO.csv")
    with pytest.raises(EdicaoDesconhecida):
        epoca_da_edicao(1997)


def test_arquivos_sem_pergunta_passam_como_vieram() -> None:
    itens = ["CO_ITEM", "TX_GABARITO", "NU_PARAM_A"]
    assert traduzir_cabecalho(2009, itens) == itens
    assert traduzir_cabecalho(1997, ["NU_INSCRICAO"]) == ["NU_INSCRICAO"]
    assert traduzir_cabecalho(2026, ["NU_INSCRICAO", "NU_NOTA_CN"]) == [
        "NU_INSCRICAO",
        "NU_NOTA_CN",
    ]


# --- tradução do cabeçalho ----------------------------------------------------------


def test_traducao_do_cabecalho_leva_a_epoca() -> None:
    assert traduzir_cabecalho(1998, ["TP_SEXO", "Q1", "Q137"]) == [
        "TP_SEXO",
        "Q1 (época 1998)",
        "Q137 (época 1998)",
    ]
    assert traduzir_cabecalho(2006, ["Q6_1", "q61"]) == [
        "Q6_1 (época 2005)",
        "q61 (época 2005)",
    ]
    assert traduzir_cabecalho(2010, ["Q01"]) == ["Q01 (época 2010)"]
    assert nome_na_fonte("Q1", "2005") == "Q1 (época 2005)"
    assert nome_da_coluna("2001", 6, 1) == "resposta_questao_2001_006_01"
    assert nome_da_coluna("2005", 293) == "resposta_questao_2005_293"
    assert traduzir_cabecalho(2018, ["Q001", "Q025A"]) == [
        "Q001 (época 2017)",
        "Q025A (época 2017)",
    ]
    assert traduzir_cabecalho(2022, ["Q001"], "QUEST_HAB_ESTUDO.csv") == [
        "Q001 (hábitos de estudo 2022)"
    ]
    assert traduzir_cabecalho(2022, ["Q001"], "MICRODADOS_ENEM_2022.csv") == [
        "Q001 (época 2017)"
    ]
    assert traduzir_cabecalho(2025, ["Q001"], "PARTICIPANTES_2025.csv") == [
        "Q001 (época 2024)"
    ]
    assert nome_da_coluna("2017", 25, letra="A") == "resposta_questao_2017_025a"
    assert (
        nome_da_coluna("2022", 33, letra="J", habitos=True)
        == "resposta_habitos_estudo_2022_033j"
    )


# --- o contrato ---------------------------------------------------------------------


def _campos():
    return {f.name: f for f in contrato("enem").fields}


def test_contrato_sem_as_colunas_que_juntavam_edicoes() -> None:
    nomes = _campos()
    assert not [n for n in nomes if "ate_2010" in n or "2001_2002" in n]
    assert not [n for n in nomes if re.fullmatch(r"resposta_questao_\d{3}[a-z]?", n)]


def test_contrato_tem_as_dezesseis_epocas_e_cada_coluna_aponta_para_a_sua() -> None:
    campos = _campos()
    epocas = sorted(set(EPOCAS.values()))
    assert len(epocas) == 16
    padrao = re.compile(
        r"^resposta_(questao|habitos_estudo)_(\d{4}(?:_\d{4})?)_(\d{3})(?:_(\d{2}))?[a-z]?$"
    )
    por_epoca: dict[tuple[str, str], list[str]] = {}
    for nome, campo in campos.items():
        m = padrao.match(nome)
        if m is None:
            continue
        questionario, epoca = m.group(1), m.group(2)
        por_epoca.setdefault((questionario, epoca), []).append(nome)
        quando = (
            f"hábitos de estudo {epoca}"
            if questionario == "habitos_estudo"
            else f"época {epoca}"
        )
        (fonte,) = campo.nome_na_fonte
        assert fonte.endswith(f" ({quando})"), nome
        assert re.fullmatch(r"Q\d+(?:_\d+)?[A-Z]? \(.+\)", fonte), nome
        assert campo.description.strip(), nome
    assert sorted(e for q, e in por_epoca if q == "questao") == epocas
    assert [e for q, e in por_epoca if q == "habitos_estudo"] == ["2022"]
    contagens = {f"{q}:{e}": len(v) for (q, e), v in por_epoca.items()}
    # perguntas de cada questionário, do cabeçalho de cada edição
    assert contagens == {
        "questao:1998": 137,
        "questao:1999": 129,
        "questao:2000": 127,
        "questao:2001": 242,
        "questao:2002": 219,
        "questao:2003": 188,
        "questao:2004": 205,
        "questao:2005": 223,
        "questao:2009": 293,
        "questao:2010": 57,
        "questao:2011": 75,
        "questao:2012": 62,
        "questao:2013": 76,
        "questao:2015": 50,
        "questao:2017": 27,
        "questao:2024": 23,
        "habitos_estudo:2022": 84,
    }


def test_contrato_o_mesmo_q010_de_2011_a_2025_e_uma_coluna_por_epoca() -> None:
    campos = _campos()
    q010 = {
        e: campos[f"resposta_questao_{e}_010"].description
        for e in ("2011", "2012", "2013", "2015", "2017", "2024")
    }
    assert "carro" in q010["2017"] and "carro" in q010["2015"]
    assert "Microcomputador" in q010["2013"]
    assert "quarto" in q010["2024"]
    assert q010["2013"] != q010["2017"] != q010["2024"]


def test_contrato_a_descricao_de_cada_epoca_e_a_do_seu_dicionario() -> None:
    campos = _campos()
    q10 = {
        e: campos[f"resposta_questao_{e}_010"].description
        for e in ("1998", "1999", "2001", "2005", "2009", "2010")
    }
    assert q10["1998"].startswith("O grau de escolaridade do pai do candidato")
    assert q10["1999"].startswith("Quem mora com você?: filhos")
    assert q10["2001"].startswith("O grau de escolaridade de mãe do candidato")
    assert q10["2005"].startswith("Mora com esposa / marido / companheiro(a)")
    assert q10["2009"].startswith("Mora com esposo(a) / companheiro(a)")
    assert q10["2010"].startswith("Grau de importância")
    assert len(set(q10.values())) == 6


def test_contrato_valores_que_mudam_entre_as_edicoes_de_uma_epoca_dizem_a_edicao() -> (
    None
):
    renda = _campos()["resposta_questao_2005_023"].description
    for edicao in ("(2005 e 2006)", "(2007)", "(2008)"):
        assert edicao in renda
    assert "R$ 415,00" in renda and "R$ 300,00" in renda


def test_contrato_pergunta_que_o_dicionario_lista_com_outro_nome_diz_o_que_fez() -> (
    None
):
    q16_10 = _campos()["resposta_questao_2001_016_10"].description
    assert "Telefone fixo" in q16_10
    assert "lista Q16_9 duas vezes" in q16_10


# --- 2011 em diante e o questionário de hábitos de estudo ---------------------------


def test_o_mesmo_q010_de_2011_a_2025_cai_em_uma_coluna_por_epoca(
    tmp_path: Path,
) -> None:
    anos = {2011: "2011", 2012: "2012", 2013: "2013", 2014: "2013"}
    anos |= {2015: "2015", 2018: "2017", 2023: "2017", 2025: "2024"}
    for ano in anos:
        _csv(tmp_path, ano, ["Q001", "Q010"], [["A", f"X{ano}"], ["B", f"Y{ano}"]])
    result, pasta = _converter(tmp_path)
    assert result.errors == []
    dfs = _por_edicao(pasta)
    for ano, epoca in anos.items():
        assert _perguntas(dfs[ano]) == [
            f"resposta_questao_{epoca}_001",
            f"resposta_questao_{epoca}_010",
        ]
        df = dfs[ano].sort("codigo_inscricao")
        assert df[f"resposta_questao_{epoca}_010"].to_list() == [f"X{ano}", f"Y{ano}"]
    # duas edições da mesma época vão para a mesma coluna; as demais, para outras
    todas = pl.concat(dfs.values(), how="diagonal")
    assert todas["resposta_questao_2013_010"].drop_nulls().len() == 4
    assert todas["resposta_questao_2017_010"].drop_nulls().len() == 4


def test_habitos_de_estudo_de_2022_nao_cai_nas_colunas_do_socioeconomico(
    tmp_path: Path,
) -> None:
    pasta = tmp_path / "raw" / "enem"
    pasta.mkdir(parents=True)
    micro = ";".join([*COMUNS, "Q001", "Q025"]) + "\n1;2022;M;A;B\n2;2022;F;C;D\n"
    habitos = ";".join(["NU_INSCRICAO", "Q001", "Q033J"]) + "\n1;E;F\n2;G;H\n"
    with zipfile.ZipFile(pasta / "enem-microdados_2022@20240101.zip", "w") as z:
        z.writestr("DADOS/MICRODADOS_ENEM_2022.csv", micro.encode("latin-1"))
        z.writestr("DADOS/QUEST_HAB_ESTUDO.csv", habitos.encode("latin-1"))
    result, lake = _converter(tmp_path)
    assert result.errors == []
    arquivos = {
        p.name: pl.read_parquet(p).sort("codigo_inscricao")
        for p in lake.rglob("*.parquet")
    }
    socio = next(df for n, df in arquivos.items() if "microdados_enem" in n)
    hab = next(df for n, df in arquivos.items() if "quest_hab_estudo" in n)
    assert _perguntas(socio) == [
        "resposta_questao_2017_001",
        "resposta_questao_2017_025",
    ]
    assert socio["resposta_questao_2017_001"].to_list() == ["A", "C"]
    assert _perguntas(hab) == []
    assert hab["resposta_habitos_estudo_2022_001"].to_list() == ["E", "G"]
    assert hab["resposta_habitos_estudo_2022_033j"].to_list() == ["F", "H"]


# --- edição acima da última conhecida ------------------------------------------------


def _converter_enem_2025_e_2026(tmp_path: Path):
    # 2026 com os cabeçalhos de 2025: ainda assim não se presume o mesmo questionário
    _csv(tmp_path, 2025, ["Q001", "Q010"], [["A", "X"], ["B", "Y"]])
    _csv(tmp_path, 2026, ["Q001", "Q010"], [["C", "Z"], ["D", "W"]])
    return _converter(tmp_path)


def test_edicao_acima_da_ultima_sai_com_o_proprio_ano_e_avisa_no_log(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level("WARNING"):
        result, pasta = _converter_enem_2025_e_2026(tmp_path)
    assert result.errors == []
    dfs = _por_edicao(pasta)
    assert _perguntas(dfs[2025]) == [
        "resposta_questao_2024_001",
        "resposta_questao_2024_010",
    ]
    df = dfs[2026].sort("codigo_inscricao")
    assert _perguntas(df) == ["resposta_questao_2026_001", "resposta_questao_2026_010"]
    assert df["resposta_questao_2026_010"].to_list() == ["Z", "W"]
    assert df.schema["resposta_questao_2026_001"] == pl.String
    avisos = [r.getMessage() for r in caplog.records if r.levelname == "WARNING"]
    assert any("Enem 2026" in a and "edição acima da última" in a for a in avisos)
    assert not any("Enem 2025" in a for a in avisos)


def test_edicao_acima_da_ultima_nao_muda_as_outras_edicoes(tmp_path: Path) -> None:
    _csv(tmp_path / "so2025", 2025, ["Q001", "Q010"], [["A", "X"], ["B", "Y"]])
    _, sozinha = _converter(tmp_path / "so2025")
    result, junto = _converter_enem_2025_e_2026(tmp_path / "ambas")
    assert result.errors == []
    assert _por_edicao(junto)[2025].equals(_por_edicao(sozinha)[2025])


def test_edicao_acima_da_ultima_com_cabecalho_fora_do_formato_ainda_falha(
    tmp_path: Path,
) -> None:
    _csv(tmp_path, 2026, ["Q1", "Q10"], [["A", "B"]])
    _csv(tmp_path, 2025, ["Q001"], [["A"]])
    result, pasta = _converter(tmp_path)
    assert result.converted == 1  # o de 2025 sai; só o arquivo de 2026 falha
    assert len(result.errors) == 1 and "fora do formato da edição" in result.errors[0]
    assert sorted(_por_edicao(pasta)) == [2025]


def test_auditoria_de_colunas_nao_acusa_os_nomes_provisorios(tmp_path: Path) -> None:
    from quantilica.analytics.lake_audit import lake_audit

    _, pasta = _converter_enem_2025_e_2026(tmp_path)
    relatorio = lake_audit(
        tmp_path / "lake", checks_de_colunas=True, readers=False, integrity=False
    )
    achados = [
        a for a in relatorio.findings if a.category in {"nome_coluna", "tipo_proibido"}
    ]
    assert achados == []


def test_declarar_a_epoca_troca_o_arquivo_sem_misturar(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, pasta = _converter_enem_2025_e_2026(tmp_path)
    antes = sorted(p.name for p in pasta.rglob("*2026*.parquet"))
    assert len(antes) == 1
    # a edição 2026 entra na época aberta (2024): a tabela a declara
    monkeypatch.setitem(EPOCAS, 2026, "2024")
    result, _ = _converter(tmp_path)
    assert result.errors == []
    arquivos = sorted(p.name for p in pasta.rglob("*2026*.parquet"))
    assert arquivos == antes  # o mesmo arquivo, trocado
    df = _por_edicao(pasta)[2026]
    assert _perguntas(df) == ["resposta_questao_2024_001", "resposta_questao_2024_010"]
    assert not [c for c in df.columns if "_2026_" in c]
    todas = pl.concat(_por_edicao(pasta).values(), how="diagonal")
    assert todas["resposta_questao_2024_010"].drop_nulls().len() == 4


def test_provisorias_so_para_edicao_acima_da_ultima() -> None:
    assert perguntas_provisorias(2025, ["Q001"]) == []
    (p,) = perguntas_provisorias(2026, ["NU_INSCRICAO", "Q025A"])
    assert p.coluna == "resposta_questao_2026_025a"
    assert p.nome_na_fonte == "Q025A (época 2026)"
    assert (
        "questionário da edição 2026 ainda não conferido com o dicionário"
        in p.descricao
    )
    (h,) = perguntas_provisorias(2023, ["Q001"], "QUEST_HAB_ESTUDO.csv")
    assert h.coluna == "resposta_habitos_estudo_2023_001"
    assert edicao_acima_da_ultima(2026) and not edicao_acima_da_ultima(2025)
