"""O gerador das perguntas do Enem por época (``scripts/gerar_contrato_...``).

Só a lógica pura: o dicionário e o bruto de verdade não vão ao repositório.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

pytest.importorskip("fastexcel")

CAMINHO = Path(__file__).parents[1] / "scripts" / "gerar_contrato_enem_epocas.py"
_spec = importlib.util.spec_from_file_location("gerar_contrato_enem_epocas", CAMINHO)
assert _spec is not None and _spec.loader is not None
g = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = g
_spec.loader.exec_module(g)


def _pergunta(epoca: str, variaveis: dict[int, object], so_estas: bool = True):
    cabecalhos = {ano: "Q1" for ano in variaveis}
    anos = sorted(variaveis)
    return g.PerguntaDaEpoca(
        False,
        epoca,
        1,
        None,
        "",
        cabecalhos,
        variaveis,
        anos if so_estas else anos + [0],
    )


def _var(enunciado: str, *codigos: tuple[str, str]) -> object:
    return g.Variavel("Q1", enunciado, tuple(codigos))


def test_pergunta_com_codigos() -> None:
    p = _pergunta("1998", {1998: _var("Sexo", ("A", "Feminino"), ("B", "Masculino"))})
    assert g.descricao(p) == "Sexo. Códigos: A = Feminino; B = Masculino. Edição 1998."


def test_enunciado_que_termina_em_interrogacao_nao_ganha_ponto() -> None:
    p = _pergunta("2009", {2009: _var("Qual o seu sexo?", ("A", "Feminino"))})
    assert g.descricao(p) == "Qual o seu sexo? Códigos: A = Feminino. Edição 2009."


def test_escala_com_codigos_sem_texto_vira_um_conjunto() -> None:
    p = _pergunta(
        "2001",
        {2001: _var("Nota", ("1", "Nota"), ("2", ""), ("3", ""))},
    )
    assert g.descricao(p) == "Nota. Códigos: 1, 2, 3 = Nota. Edição 2001."


def test_pergunta_sem_entrada_no_dicionario_diz_que_nao_ha() -> None:
    p = _pergunta("2001", {2001: None})
    assert g.descricao(p) == (
        "Pergunta sem entrada no dicionário da fonte (edição de 2001)."
    )


def test_codigo_que_muda_entre_edicoes_da_epoca_traz_uma_variante_por_edicao() -> None:
    p = _pergunta(
        "2005",
        {
            2005: _var("Renda", ("A", "Até R$ 300,00")),
            2006: _var("Renda", ("A", "Até R$300,00")),
            2007: _var("Renda", ("A", "Até R$ 380,00")),
        },
    )
    assert g.descricao(p) == (
        "Renda. Códigos: A = Até R$300,00 (2005 e 2006) / Até R$ 380,00 (2007). "
        "Edições 2005 a 2007."
    )


def test_diferenca_so_de_grafia_nao_cria_variante() -> None:
    grupos = g._variantes(
        {2005: "Com que freqüência lê jornais", 2008: "Com que frequência lê jornais"}
    )
    assert len(grupos) == 1 and grupos[0][1].endswith("frequência lê jornais")
    assert len(g._variantes({2005: "Em 1988", 2006: "Em 1989"})) == 2


def test_lista_de_codigos_nunca_e_cortada() -> None:
    codigos = tuple((str(i), "x" * 100) for i in range(40))
    p = _pergunta("2009", {2009: _var("Longa", *codigos)})
    texto = g.descricao(p)
    assert all(f"{i} = " in texto for i in range(40))
    assert "…" not in texto
    assert len(texto) > 4000


def test_reescrever_troca_as_colunas_geradas_e_e_idempotente() -> None:
    contrato = (
        '[dataset]\nid = "enem"\ncontract_version = 4\n\n'
        '[[coluna]]\nnome = "resposta_questao_001"\nnome_na_fonte = ["Q001"]\n'
        'tipo = "string"\ndescricao = "2011 em diante."\n\n'
        '[[coluna]]\nnome = "resposta_questao_ate_2010_001"\nnome_na_fonte = ["Q1"]\n'
        'tipo = "string"\ndescricao = "velha."\n\n'
        '[[coluna]]\nnome = "sexo"\nnome_na_fonte = ["TP_SEXO"]\n'
        'tipo = "string"\ndescricao = "Sexo."\n'
    )
    p = _pergunta("1998", {1998: _var("Sexo", ("A", "Feminino"))})
    um = g.reescrever_contrato(contrato, [p])
    assert "contract_version = 6" in um
    assert "ate_2010" not in um
    assert 'nome = "resposta_questao_1998_001"' in um
    assert 'nome_na_fonte = ["Q1 (época 1998)"]' in um
    # a de 2011 em diante também é gerada: troca por colunas de época
    assert 'nome = "resposta_questao_001"' not in um and 'nome = "sexo"' in um
    assert g.reescrever_contrato(um, [p]) == um


FONTE_2000 = g.Fonte(False, 2000, "", 0)


def _linhas(*linhas: tuple[str, ...]):
    return lambda z, fonte: [tuple(c) for c in linhas]


def test_nome_repetido_numa_linha_de_alternativa_continua_a_pergunta(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``Q19`` com a alternativa ``E`` e sem enunciado (dicionário de 2000)."""
    monkeypatch.setattr(
        g,
        "_linhas_do_dicionario",
        _linhas(
            ("Q19", "Área que o pai trabalha", "A", "Na agricultura", "1", "Alfa"),
            ("", "", "D", "Como empregado", "", ""),
            ("Q19", "", "E", "Como funcionário do governo", "", ""),
            ("", "", "F", "Profissional liberal", "", ""),
            ("Q20", "Posição do pai", "A", "Gerente", "1", "Alfa"),
        ),
    )
    dicionario = g._dicionario(None, FONTE_2000)
    assert [c for c, _ in dicionario["Q19"].codigos] == ["A", "D", "E", "F"]
    assert [c for c, _ in dicionario["Q20"].codigos] == ["A"]


def test_nome_repetido_fora_do_lugar_derruba_o_gerador(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        g,
        "_linhas_do_dicionario",
        _linhas(
            ("Q19", "Área", "A", "Na agricultura", "1", "Alfa"),
            ("Q20", "Posição", "A", "Gerente", "1", "Alfa"),
            ("Q19", "", "E", "Como funcionário", "", ""),
        ),
    )
    with pytest.raises(SystemExit, match="repete Q19 fora do lugar"):
        g._dicionario(None, FONTE_2000)


def test_contrato_gravado_nao_perde_codigo_do_dicionario() -> None:
    import tomllib

    texto = (
        Path(__file__).parents[1] / "src/inep_fetcher/contratos/enem.columns.toml"
    ).read_text(encoding="utf-8")
    d = {c["nome"]: c["descricao"] for c in tomllib.loads(texto)["coluna"]}
    assert "E = Como funcionário do governo federal" in d["resposta_questao_2000_019"]
    for nome in ("resposta_questao_2005_023", "resposta_questao_2005_047"):
        assert "G = " in d[nome] and "H = " in d[nome] and "…" not in d[nome]


def test_pergunta_que_so_algumas_edicoes_da_epoca_trazem_diz_quais() -> None:
    p = _pergunta(
        "2017",
        {
            2017: _var("Escola", ("A", "Pública")),
            2018: _var("Escola", ("A", "Pública")),
        },
        so_estas=False,
    )
    assert g.descricao(p).endswith("Só as edições de 2017 e 2018 a trazem.")


def test_questionario_de_habitos_tem_prefixo_proprio() -> None:
    p = _pergunta("2022", {2022: _var("Hábito", ("A", "Sim"))})
    p.habitos = True
    assert p.coluna == "resposta_habitos_estudo_2022_001"
    assert p.fonte == "Q1 (hábitos de estudo 2022)"


def test_chave_de_pergunta_ignora_zeros_e_caixa() -> None:
    assert g._chave("Q025A") == g._chave("q25a") == (25, None, "A")
    assert g._chave("Q6_1") == (6, 1, "")


def test_epocas_da_tabela_batem_com_as_do_dicionario(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def edicao(ano: int, enunciado: str) -> object:
        return g.Edicao(
            g.Fonte(False, ano, "", 0),
            ["Q1"],
            {(1, None, ""): g.Variavel("Q1", enunciado, ())},
        )

    edicoes = [edicao(2011, "Sexo"), edicao(2012, "Sexo"), edicao(2013, "Cor")]
    assert g.epocas_calculadas(edicoes)[(False, 2011)] == frozenset({2011, 2012})
    assert g.epocas_calculadas(edicoes)[(False, 2013)] == frozenset({2013})
    monkeypatch.setattr(
        g, "EPOCAS", {2011: "2011_2012", 2012: "2011_2012", 2013: "2013"}
    )
    monkeypatch.setattr(g, "EPOCAS_HABITOS", {})
    g.conferir_epocas(edicoes)
    monkeypatch.setattr(g, "EPOCAS", {2011: "2011", 2012: "2012", 2013: "2013"})
    with pytest.raises(SystemExit, match="a tabela de épocas diverge"):
        g.conferir_epocas(edicoes)


def test_epoca_aberta_diz_desde_quando() -> None:
    p = _pergunta(
        "2024", {2024: _var("Quarto", ("A", "Não")), 2025: _var("Quarto", ("A", "Não"))}
    )
    assert g.descricao(p).endswith("Edições desde 2024.")
    p = _pergunta(
        "2013", {2013: _var("Casa", ("A", "Não")), 2014: _var("Casa", ("A", "Não"))}
    )
    assert g.descricao(p).endswith("Edições 2013 e 2014.")


def test_codigo_que_desloca_entre_as_edicoes_abre_a_descricao_com_o_alerta() -> None:
    p = _pergunta(
        "2015",
        {
            2015: _var("Idade em que começou", ("B", "15 anos"), ("C", "16 anos")),
            2016: _var("Idade em que começou", ("B", "14 anos"), ("C", "15 anos")),
        },
    )
    assert g.codigos_que_deslocam(p) == ["B", "C"]
    assert g.descricao(p).startswith(
        "Atenção: o sentido dos códigos B, C difere entre as edições (2015 e 2016); "
        "leia o de cada edição. Idade em que começou."
    )


def test_valor_em_reais_e_ano_nao_sao_codigo_que_desloca() -> None:
    p = _pergunta(
        "2005",
        {
            2005: _var(
                "Renda",
                ("B", "Até 1 salário mínimo (até R$ 300,00)"),
                ("C", "Concluirei em 2005"),
            ),
            2006: _var(
                "Renda",
                ("B", "Até 1 salário mínimo (até R$ 350,00)"),
                ("C", "Concluirei em 2006"),
            ),
        },
    )
    assert g.codigos_que_deslocam(p) == []
    assert not g.descricao(p).startswith("Atenção")


def test_codigo_conferido_na_lista_revista_nao_leva_alerta(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    p = _pergunta(
        "2005",
        {
            2005: _var("Casa", ("G", "Em casa (aulas particulares)")),
            2006: _var("Casa", ("G", "Em casa (aulas )")),
        },
    )
    assert g.codigos_que_deslocam(p) == ["G"]
    monkeypatch.setitem(g.REVISTOS, ("resposta_questao_2005_001", "G"), "truncado")
    assert g.codigos_que_deslocam(p) == []
