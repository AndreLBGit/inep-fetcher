"""O gerador das descrições do Censo da Educação Superior.

Só a lógica pura, sobre trechos no formato que o ``pdftotext -layout`` entrega do
``Leia-me``; os PDFs de verdade não vão ao repositório.
"""

from __future__ import annotations

import importlib.util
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

LEIAME_2003 = """\
 Distribuição do Númerode Vagas para a Area, no 1º e no 2º semestre de 2003, por
 tipo de processo seletivo e por turno- (Q05)


                                      Variáveis categóricas
 Nome da variável           Descrição                   Início   Tamanho   Tipo
                                      Categoria Descrição
                            1º Semestre
C62011     Vestibular - Diurno                           1009       8     Numérica
C62012     Vestibular - Noturno                          1017       8     Numérica
                            2º Semestre
C62111     Vestibular - Diurno                           1025       8     Numérica
   Distribuição do Número de alunos novos, por turno e sexo, em 2003 - (Q20)

 Nome da variável           Descrição                   Início   Tamanho   Tipo
C03011     Mudança de Curso - Diurno - Feminino          5809       8     Numérica
"""

LEIAME_2004 = """\
 Distribuição do Número de Vagas para a Area, no 1º e no 2º semestre de 2004, por
 tipo de processo seletivo e por turno- (Q05)

 Nome da variável           Descrição                   Início   Tamanho   Tipo
                            1º Semestre
C62011     Vestibular - Diurno                           1009       8     Numérica
"""

LEIAME_2007 = """\
 Número de alunos matriculados, por turno e sexo, em 30/04/2007 - (Q09)
 Nome da variável           Descrição                   Início   Tamanho   Tipo
C62011     Matrícula - Diurno - Feminino                 1009       8     Numérica
"""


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
    assert por_codigo["C62111"].subtitulo == "2º Semestre"
    # outro bloco: a questão muda e o semestre do bloco anterior não passa para ele
    outro = por_codigo["C03011"]
    assert (outro.questao, outro.subtitulo) == ("Q20", None)


def test_descricao_de_uma_edicao_traz_rotulo_semestre_questao_e_titulo() -> None:
    entradas = [e for e in g.parse_leiame(LEIAME_2003, 2003) if e.codigo == "C62011"]
    assert g.descricao(entradas) == (
        "Vestibular - Diurno. Questão Q05, 1º Semestre: Distribuição do Número de "
        "Vagas para a Area, no 1º e no 2º semestre de 2003, por tipo de processo "
        "seletivo e por turno."
    )


def test_mesmo_contexto_em_duas_edicoes_vira_uma_descricao_com_ano_generico() -> None:
    entradas = [
        e
        for texto, ano in ((LEIAME_2003, 2003), (LEIAME_2004, 2004))
        for e in g.parse_leiame(texto, ano)
        if e.codigo == "C62011"
    ]
    texto = g.descricao(entradas)
    assert "O contexto muda" not in texto
    assert "semestre de AAAA" in texto and texto.endswith(" AAAA é o ano da edição.")


def test_contexto_diferente_entre_edicoes_e_dito_por_edicao() -> None:
    entradas = [
        e
        for texto, ano in ((LEIAME_2003, 2003), (LEIAME_2007, 2007))
        for e in g.parse_leiame(texto, ano)
        if e.codigo == "C62011"
    ]
    texto = g.descricao(entradas)
    assert texto.startswith(
        "O contexto muda entre as edições. 2003: Vestibular - Diurno."
    )
    assert "2007: Matrícula - Diurno - Feminino. Questão Q09:" in texto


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
    assert set(repetidas) <= {g.SEM_DESCRICAO}, list(repetidas)[:3]
    assert repetidas[g.SEM_DESCRICAO] == 65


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
