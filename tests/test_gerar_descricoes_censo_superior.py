"""O gerador das descrições do Censo da Educação Superior.

Só a lógica pura, sobre trechos no formato que o ``pdftotext -layout`` entrega do
``Leia-me``; os PDFs de verdade não vão ao repositório.
"""

from __future__ import annotations

import importlib.util
import re
import sys
import tomllib
from collections import Counter
from pathlib import Path

import pytest

pytest.importorskip("fastexcel")

CAMINHO = Path(__file__).parents[1] / "scripts" / "gerar_descricoes_censo_superior.py"
_spec = importlib.util.spec_from_file_location("gerar_descricoes_censo", CAMINHO)
assert _spec is not None and _spec.loader is not None
g = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = g
_spec.loader.exec_module(g)

CONTRATO = (
    Path(__file__).parents[1]
    / "src/inep_fetcher/contratos/censo-educacao-superior.columns.toml"
)

HDR = """
                                      Variáveis categóricas
 Nome da variável           Descrição                   Início   Tamanho   Tipo
                                      Categoria Descrição
"""


def _var(codigo: str, rotulo: str, inicio: int = 1009) -> str:
    return f"{codigo:<10} {rotulo:<48}  {inicio}   8   Numérica\n"


def _leiame(*blocos: str) -> str:
    return "DICIONÁRIO DAS VARIÁVEIS\n" + "".join(blocos) + "\n    QUESTIONÁRIOS\n"


def _bloco(titulo: str, *vars_: str, sub: str | None = None) -> str:
    lateral = f"                            {sub}\n" if sub else ""
    return f"{titulo}\n{HDR}{lateral}" + "".join(vars_)


TITULO_Q05 = (
    "Distribuição do Númerode Vagas para a Area, no 1º e no 2º semestre de 2003, por "
    "tipo de processo seletivo e por turno- (Q05)"
)
LEIAME_2003 = _leiame(
    _bloco(
        TITULO_Q05,
        _var("C62011", "Vestibular - Diurno"),
        _var("C62012", "Vestibular - Noturno"),
        sub="1º Semestre",
    ),
    _bloco(
        "   Distribuição do Número de alunos novos, por turno e sexo, em 2003 - (Q20)",
        _var("C03011", "Mudança de Curso - Diurno - Feminino"),
    ),
)
LEIAME_2004 = _leiame(
    _bloco(
        TITULO_Q05.replace("2003", "2004"),
        _var("C62011", "Vestibular - Diurno"),
        sub="1º Semestre",
    )
)
LEIAME_2007 = _leiame(
    _bloco(
        "Número de alunos matriculados, por turno e sexo, em 30/04/2007 - (Q09)",
        _var("C62011", "Matrícula - Diurno - Feminino"),
    )
)


def _um(texto: str, codigo: str, ano: int = 2003):
    return [e for e in g.parse_leiame(texto, ano) if e.codigo == codigo]


def test_parse_acha_questao_titulo_semestre_e_rotulo() -> None:
    entradas = g.parse_leiame(LEIAME_2003, 2003)
    por_codigo = {e.codigo: e for e in entradas}
    e = por_codigo["C62011"]
    assert (e.questao, e.subtitulo, e.rotulo) == (
        "Q05",
        "1º Semestre",
        "Vestibular - Diurno",
    )
    # o erro de digitação do Leia-me não vai para a descrição
    assert e.titulo.startswith("Distribuição do Número de Vagas para a Area")
    # outro bloco: a questão muda e o semestre do bloco anterior não passa para ele
    outro = por_codigo["C03011"]
    assert (outro.questao, outro.subtitulo) == ("Q20", None)


@pytest.mark.parametrize(
    ("fim_do_titulo", "questao"),
    [
        ("em 2003 - (Q41).", "Q41"),
        ("em 2004 - ( QC.01).", "QC.01"),
        ("sexo, no 1º e no 2º semestre de 2004 - Q(54.A3).", "Q54.A3"),
        ("sexo, no 1º e no 2º semestre de 2007 - Q(03).", "Q03"),
        ("por sexo - (Q60.A1)", "Q60.A1"),
        ("por sexo - (Q51 - A).", "Q51-A"),
        ("em 2004- (Q28A)", "Q28A"),
        ("em 2004. - ( Q73 ).(Só para IFES ).", "Q73"),
        ("por sexo - ( Q83- B )", "Q83-B"),
        ("em 1998 - (Campo 19)", "Campo 19"),
        ("(Q06)", "Q06"),
    ],
)
def test_cada_formato_de_questao_do_titulo(fim_do_titulo: str, questao: str) -> None:
    texto = _leiame(
        _bloco("Bloco anterior - (Q99)", _var("C0001", "Antes")),
        _bloco(
            f"Número de alunos, por curso, {fim_do_titulo}", _var("C0002", "Depois")
        ),
    )
    antes, depois = (_um(texto, c)[0] for c in ("C0001", "C0002"))
    assert antes.questao == "Q99"
    assert depois.questao == questao
    # o bloco novo não herda o título do anterior
    assert depois.titulo.startswith("Número de alunos, por curso")
    assert "Bloco anterior" not in depois.titulo


def test_titulo_quebrado_com_o_cabecalho_no_meio_nao_herda_o_anterior() -> None:
    texto = _leiame(
        _bloco("Bloco anterior - (Q99)", _var("C0001", "Antes")),
        "Distribuição do Número de Candidatos, no 1º e 2º semestres, por turno e por\n"
        + HDR
        + "   curso e/ou nas habilitações do curso)- (Q07)\n"
        + _var("C0002", "Depois"),
    )
    depois = _um(texto, "C0002")[0]
    assert depois.questao == "Q07"
    assert (
        "habilitações do curso" in depois.titulo
        and "Bloco anterior" not in depois.titulo
    )


def test_titulo_sem_questao_conhecido_nao_tem_questao_nem_herda() -> None:
    texto = _leiame(
        _bloco("Bloco anterior - (Q71.A)", _var("I0001", "Antes")),
        _bloco(
            "Total de Docentes (em exercício e total) da IES, por categoria funcional "
            "e regime jurídico, no 1º semestre de 2004 - SÓ PÚBLICAS.",
            _var("I0002", "Depois"),
        ),
    )
    depois = _um(texto, "I0002")[0]
    assert depois.questao is None and "SÓ PÚBLICAS" in depois.titulo


def test_linha_de_aparencia_de_titulo_sem_padrao_conhecido_derruba_o_script() -> None:
    texto = _leiame(
        _bloco("Bloco anterior - (Q99)", _var("C0001", "Antes")),
        _bloco(
            "Um título novo de bloco que o Leia-me escreve sem a questão no fim",
            _var("C0002", "Depois"),
        ),
    )
    with pytest.raises(g.ParseError, match="não casa com nenhum padrão conhecido"):
        g.parse_leiame(texto, 2005)


def test_sem_o_titulo_do_dicionario_o_script_falha() -> None:
    with pytest.raises(g.ParseError, match="sem o título DICIONÁRIO"):
        g.parse_leiame("nada\n", 2005)


def test_titulo_de_arquivo_zera_o_bloco() -> None:
    texto = _leiame(
        _bloco("Bloco anterior - (Q99)", _var("C0001", "Antes")),
        "Dicionário de Váriáveis. Arquivos Associados à Area de Pessoal\n"
        + HDR
        + _var("I0002", "Depois"),
    )
    depois = _um(texto, "I0002")[0]
    assert depois.questao is None and depois.titulo == ""
    assert g.descricao([depois]) is None  # sem contexto seguro: fica a descrição curta


def test_categoria_na_mesma_linha_da_variavel_sai_do_rotulo() -> None:
    linha = "I33071    Atenção Integral ao Jovem      S Sim     4370   1 Alfanumérica\n"
    texto = _leiame(_bloco("Bloco - (Q93)", linha))
    (e,) = _um(texto, "I33071")
    assert e.rotulo == "Atenção Integral ao Jovem"


def test_linha_de_categoria_nao_vira_titulo_nem_subtitulo() -> None:
    categorias = (
        "                                                          N   Não\n"
        "                                                          S   Sim\n"
    )
    texto = _leiame(
        _bloco("Bloco A - (Q10)", _var("C0001", "Antes") + categorias),
        _bloco("Bloco B por turno - (Q11)", _var("C0002", "Depois")),
    )
    depois = _um(texto, "C0002")[0]
    assert depois.titulo == "Bloco B por turno" and depois.subtitulo is None
    assert "Sim" not in depois.titulo


def test_subtitulo_depois_do_titulo_no_mesmo_intervalo_nao_gruda_no_titulo() -> None:
    """``REEMBOLSÁVEL`` abre a seção depois do cabeçalho: é subtítulo, não título."""
    texto = _leiame(
        "Número de alunos com financiamento, em 2005- (Q38)\n"
        + HDR
        + "REEMBOLSÁVEL\n"
        + _var("C1511", "FIES")
        + "NÃO REEMBOLSÁVEL\n"
        + _var("C1571", "PROUNI Integral")
    )
    fies, prouni = _um(texto, "C1511", 2005)[0], _um(texto, "C1571", 2005)[0]
    assert fies.titulo == prouni.titulo == "Número de alunos com financiamento, em 2005"
    assert (fies.subtitulo, prouni.subtitulo) == ("REEMBOLSÁVEL", "NÃO REEMBOLSÁVEL")
    texto = g.descricao([prouni]) or ""
    assert "NÃO REEMBOLSÁVEL: Número de alunos" in texto and "2005- " not in texto


def test_titulo_sem_questao_conhecido_ainda_vai_ate_o_cabecalho() -> None:
    texto = _leiame(
        _bloco("Bloco A - (Q10)", _var("I0001", "Antes")),
        "Total de Docentes da IES, por categoria, em 2004 - SÓ PÚBLICAS.\n"
        + HDR
        + "Serviço Eventual\n"
        + _var("I0002", "Depois"),
    )
    (e,) = _um(texto, "I0002", 2004)
    assert e.questao is None and e.titulo.endswith("SÓ PÚBLICAS")
    assert e.subtitulo == "Serviço Eventual"


def test_cabecalho_de_secao_do_arquivo_nao_vira_subtitulo() -> None:
    texto = _leiame(
        _bloco("Número de bibliotecas - (Q82)", _var("I0111", "Centrais")),
        "                                                       INFRAESTRUTURA\n"
        + _bloco("Número de bibliotecas - (Q82)", _var("I0112", "Setoriais")),
    )
    e = _um(texto, "I0112", 2002)[0]
    assert e.subtitulo is None


def test_texto_curto_sem_cabecalho_de_tabela_que_nao_e_subtitulo_derruba_o_script() -> (
    None
):
    texto = _leiame(
        _bloco("Bloco A - (Q10)", _var("C0001", "Antes")),
        "Uma seção nova que ninguém previu\n" + _var("C0002", "Depois"),
    )
    with pytest.raises(g.ParseError, match="subtítulo nem seção conhecidos"):
        g.parse_leiame(texto, 2005)


def test_subtitulo_no_fim_do_titulo_de_outro_bloco_derruba_o_script() -> None:
    e_titulo = g.Entrada(
        2005, "C1", "Rótulo", "Q1", "Número de alunos - REEMBOLSÁVEL", None
    )
    e_sub = g.Entrada(2005, "C2", "Rótulo", "Q1", "Número", "REEMBOLSÁVEL")
    with pytest.raises(g.ParseError, match="no fim do título"):
        g._conferir_subtitulos([e_titulo, e_sub], 2005)


def test_codigo_com_dois_sufixos_e_codigo_numerico() -> None:
    assert g._CODIGO_NUMERICO.match("C215111_D_NOT")
    assert g._CODIGO_NUMERICO.match("C215111_S")
    assert not g._CODIGO_NUMERICO.match("QT_ING")


def test_subtitulo_que_o_rotulo_ja_diz_nao_cria_contexto_novo() -> None:
    """Mesmo rótulo (``1º semestre ...``); o subtítulo só existe em 2001."""

    def edicao(sub: str | None, ano: int) -> object:
        return g.Entrada(ano, "C3611", "1º semestre 90 a 100%", "Q58", "Bolsas", sub)

    texto = g.descricao([edicao("1º Semestre", 2001), edicao(None, 2003)])
    assert texto is not None and "O contexto muda" not in texto


def test_descricao_de_uma_edicao_traz_rotulo_semestre_questao_e_titulo() -> None:
    assert g.descricao(_um(LEIAME_2003, "C62011")) == (
        "Vestibular - Diurno. Questão Q05, 1º Semestre: Distribuição do Número de "
        "Vagas para a Area, no 1º e no 2º semestre de 2003, por tipo de processo "
        "seletivo e por turno."
    )


def test_so_a_questao_muda_entre_edicoes_nao_e_contexto_diferente() -> None:
    outra = _leiame(
        _bloco(
            TITULO_Q05.replace("2003", "2004").replace("(Q05)", "(Q50)"),
            _var("C62011", "Vestibular - Diurno"),
            sub="1º Semestre",
        )
    )
    entradas = _um(LEIAME_2003, "C62011") + _um(outra, "C62011", 2004)
    texto = g.descricao(entradas)
    assert texto is not None and "O contexto muda" not in texto
    assert "Questão Q05 (2003) ou Q50 (2004), 1º Semestre:" in texto
    assert texto.endswith(" AAAA é o ano da edição.")


def test_mesmo_contexto_em_duas_edicoes_vira_uma_descricao_com_ano_generico() -> None:
    entradas = _um(LEIAME_2003, "C62011") + _um(LEIAME_2004, "C62011", 2004)
    texto = g.descricao(entradas)
    assert texto is not None and "O contexto muda" not in texto
    assert "semestre de AAAA" in texto and texto.endswith(" AAAA é o ano da edição.")


def test_contexto_diferente_entre_edicoes_e_dito_por_edicao() -> None:
    entradas = _um(LEIAME_2003, "C62011") + _um(LEIAME_2007, "C62011", 2007)
    texto = g.descricao(entradas)
    assert texto is not None
    assert texto.startswith(
        "O contexto muda entre as edições. 2003: Vestibular - Diurno."
    )
    assert "2007: Matrícula - Diurno - Feminino. Questão Q09:" in texto


def test_rotulos_de_sentido_diferente_nao_se_fundem_por_semelhanca() -> None:
    def leiame(rotulo: str) -> str:
        return _leiame(
            _bloco(
                "Número de docentes afastados, no 1º semestre - (Q78)",
                _var("I1131", rotulo),
            )
        )

    mestrado = _um(
        leiame("Número de docentes afastados - Para Mestrado - Na IES"), "I1131"
    )
    doutorado = _um(
        leiame("Número de docentes afastados - Para Doutorado - Na IES"), "I1131", 2004
    )
    texto = g.descricao(doutorado + mestrado)
    assert texto is not None and texto.startswith("O contexto muda entre as edições.")
    assert "Doutorado" in texto and "Mestrado" in texto
    masculino = _um(leiame("Total - Outros - Masculino"), "I1131")
    feminino = _um(leiame("Total - Outros - Feminino"), "I1131", 2004)
    texto = g.descricao(masculino + feminino)
    assert texto is not None and "Masculino" in texto and "Feminino" in texto


def test_grafia_e_ano_iguais_nao_criam_contexto_novo() -> None:
    a = _um(
        _leiame(
            _bloco(
                "Número de alunos, no 1º e no 2º semestres de 2003 - (Q05)",
                _var("C0001", "Concluintes - Diurno"),
            )
        ),
        "C0001",
    )
    b = _um(
        _leiame(
            _bloco(
                "Número de alunos, no 1º e no 2º semestre de 2004 - (Q05)",
                _var("C0001", "Concluintes - Diurno."),
            )
        ),
        "C0001",
        2004,
    )
    texto = g.descricao(a + b)
    assert texto is not None and "O contexto muda" not in texto


def test_reescrever_troca_so_a_descricao_das_colunas_pedidas() -> None:
    contrato = (
        '[[coluna]]\nnome = "c62011"\nnome_na_fonte = ["C62011"]\ntipo = "int32"\n'
        'descricao = "Vestibular - Diurno."\n\n'
        '[[coluna]]\nnome = "ano"\nnome_na_fonte = ["ANO"]\ntipo = "int32"\n'
        'descricao = "Ano."\n'
    )
    novo, mudou = g.reescrever(contrato, {"c62011": 'Com "aspas". Questão Q05.'})
    assert mudou == 1
    assert tomllib.loads(novo)["coluna"][0]["descricao"] == 'Com "aspas". Questão Q05.'
    assert tomllib.loads(novo)["coluna"][1]["descricao"] == "Ano."
    assert g.reescrever(novo, {"c62011": 'Com "aspas". Questão Q05.'})[1] == 0


# --- o contrato gravado --------------------------------------------------------------


def _colunas() -> list[dict[str, object]]:
    return tomllib.loads(CONTRATO.read_text(encoding="utf-8"))["coluna"]


def test_contrato_so_repete_a_descricao_de_quem_nao_tem_na_fonte() -> None:
    contagem = Counter(str(c["descricao"]) for c in _colunas())
    repetidas = {d: n for d, n in contagem.items() if n > 1}
    # as 65 sem descrição na fonte e as poucas com a descrição curta anterior
    assert g.SEM_DESCRICAO in repetidas and repetidas[g.SEM_DESCRICAO] == 65
    assert sum(n for d, n in repetidas.items() if d != g.SEM_DESCRICAO) == 0


def test_contrato_coluna_de_codigo_traz_questao_e_rotulo() -> None:
    por_nome = {str(c["nome"]): str(c["descricao"]) for c in _colunas()}
    assert por_nome["c161021"].startswith("De 19 a 24 anos - Feminino.")
    assert "Questão Q" in por_nome["c161021"] or "Campo" in por_nome["c161021"]


def test_contrato_nomes_tipos_e_fontes_nao_mudam_com_as_descricoes() -> None:
    colunas = _colunas()
    assert len(colunas) == 8406
    assert len({c["nome"] for c in colunas}) == 8406
    assert (
        tomllib.loads(CONTRATO.read_text(encoding="utf-8"))["dataset"][
            "contract_version"
        ]
        == 2
    )


def test_contrato_a_questao_de_cada_bloco_e_a_do_pdf() -> None:
    d = {str(c["nome"]): str(c["descricao"]) for c in _colunas()}
    assert "Questão Q54.A3" in d["c109054"]
    assert "Questão Q03" in d["c201052"]
    assert "QC.01" in d["c138045"] and "Q41" in d["c138045"]
    assert (
        "2000: Número de Alunos Concluintes - Diurno - Feminino. Questão Q12"
        in d["c1311"]
    )


def test_contrato_rotulos_de_sentido_diferente_ficam_em_grupos_diferentes() -> None:
    d = {str(c["nome"]): str(c["descricao"]) for c in _colunas()}
    i1131 = d["i1131"]
    assert "2001 a 2003: " in i1131 and "Para Doutorado" in i1131
    assert re.search(r"2005 e 2006: .*Para Mestrado", i1131)
    c85170 = d["c85170"]
    assert "Feminino - Noturno" in c85170 and "Masculino - Noturno" in c85170
    assert c85170.startswith("O contexto muda entre as edições.")


def test_contrato_nenhum_subtitulo_gruda_no_titulo_de_outro_bloco() -> None:
    """Varredura: ``REEMBOLSÁVEL`` e semelhantes só aparecem uma vez por contexto."""
    cabeca = re.compile(r"(?<=\.) (?=\d{4}(?: a \d{4}| e \d{4})?: )")
    for c in _colunas():
        for trecho in cabeca.split(str(c["descricao"])):
            assert trecho.count("REEMBOLSÁVEL") <= 1, c["nome"]
            for sub in (
                "Atendimento ao Público em Espaços",
                "Serviço Eventual",
                "MISTO",
            ):
                assert trecho.count(sub) <= 1, (c["nome"], sub)


def test_contrato_sem_categoria_nem_cabecalho_de_pagina_na_descricao() -> None:
    for c in _colunas():
        d = str(c["descricao"])
        assert not re.search(r"\b[SN] (Sim|Não)\b", d), c["nome"]
        assert not re.search(
            r"Dicionário de |Microdados do Censo|Variáveis categ", d
        ), c["nome"]
        assert not re.search(
            r"\bC\d{4,}\b|\bI\d{4,}\b", d.split(". O dicionário da fonte")[0]
        ), c["nome"]
