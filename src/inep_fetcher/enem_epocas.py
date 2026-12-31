"""Épocas dos questionários do Enem (1998 em diante).

O questionário muda de edição para edição e a numeração das perguntas recomeça: o
cabeçalho ``Q10`` é o grau de estudo do pai em 1998, o da mãe em 2001 e 2002, se mora
com filhos em 1999, 2000, 2003 e 2004, a importância de um motivo para trabalhar em
2010, um bem da casa em 2013 e 2014 e o carro de 2015 a 2023. Um contrato que casasse só
o cabeçalho juntaria, numa coluna, perguntas diferentes. Aqui cada edição pertence a
uma **época**, o conjunto de edições em que toda pergunta comum tem o mesmo enunciado,
e o conversor troca o cabeçalho de cada pergunta por um nome que carrega a época
(``Q1 (época 1998)``, ``Q6_1 (época 2001)``, ``Q010 (época 2017)``) antes de o contrato
casá-lo.

**A época se chama pelo ano da primeira edição**, sempre: ``2005`` para as edições de
2005 a 2008, ``2017`` para as de 2017 a 2023. O nome não muda quando sai uma edição nova
com o mesmo questionário (a época aberta, a da última edição conhecida, só ganha a
edição na tabela e na descrição: "Edições desde 2024"). O contrato
(``contratos/enem.columns.toml``) declara o nome da fonte em ``nome_na_fonte`` e dá à
coluna o nome ``resposta_questao_<época>_<NNN>``; nas subperguntas ``Q<N>_<M>`` de 2001
e 2002, ``resposta_questao_<época>_<NNN>_<SS>``; nas perguntas com letra (``Q025A``),
``resposta_questao_<época>_<NNN><letra>``. O questionário de hábitos de estudo de 2022
(``QUEST_HAB_ESTUDO.csv``) tem a sua época e o seu prefixo,
``resposta_habitos_estudo_<época>_<NNN>``: o cabeçalho ``Q001`` dele não é o do
questionário socioeconômico da mesma edição.

As épocas saem da comparação dos dicionários de cada edição (pergunta, códigos de
resposta e numeração): ver ``scripts/gerar_contrato_enem_epocas.py``, que confere esta
tabela contra os dicionários e falha se ela divergir.

**Edição acima da última conhecida.** Uma edição nova não derruba a fonte: as perguntas
dela saem como texto, com o ano da edição no nome (``resposta_questao_2026_001``), sem
se misturar com nenhuma época, e a conversão avisa no log. Mesmo que os cabeçalhos sejam
iguais aos da época aberta, não se presume o mesmo questionário. Quando a época é
declarada (rodar o gerador contra o dicionário da edição, ajustar a tabela e lançar com
``contract_version`` maior), a reconversão troca o arquivo. Edição anterior à última e
fora da tabela, cabeçalho fora do formato da edição e arquivo de perguntas desconhecido
fazem a conversão do arquivo falhar.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

__all__ = [
    "EPOCAS",
    "EPOCAS_HABITOS",
    "EdicaoDesconhecida",
    "PerguntaProvisoria",
    "edicao_acima_da_ultima",
    "epoca_aberta",
    "epoca_da_edicao",
    "nome_da_coluna",
    "nome_na_fonte",
    "perguntas_provisorias",
    "traduzir_cabecalho",
]

#: Época do questionário socioeconômico de cada edição, pelo ano da primeira edição da
#: época. 2005 a 2008 têm o mesmo questionário (só mudam os valores em reais, os anos de
#: nascimento e de conclusão das alternativas), e o mesmo vale para 2013 e 2014, 2015 e
#: 2016, 2017 a 2023 e 2024 e 2025; ``2003`` e ``2004`` dividem as perguntas de 1 a 130,
#: mas não as demais. A de 2024 é a época aberta.
EPOCAS: dict[int, str] = {
    1998: "1998",
    1999: "1999",
    2000: "2000",
    2001: "2001",
    2002: "2002",
    2003: "2003",
    2004: "2004",
    2005: "2005",
    2006: "2005",
    2007: "2005",
    2008: "2005",
    2009: "2009",
    2010: "2010",
    2011: "2011",
    2012: "2012",
    2013: "2013",
    2014: "2013",
    2015: "2015",
    2016: "2015",
    2017: "2017",
    2018: "2017",
    2019: "2017",
    2020: "2017",
    2021: "2017",
    2022: "2017",
    2023: "2017",
    2024: "2024",
    2025: "2024",
}

#: Época do questionário de hábitos de estudo (``QUEST_HAB_ESTUDO.csv``, só em 2022).
EPOCAS_HABITOS: dict[int, str] = {2022: "2022"}

#: Pergunta, em qualquer época: ``Q1``, ``Q01``, ``Q123``, ``Q6_1``, ``Q025A``.
_PERGUNTA = re.compile(
    r"^Q(?P<numero>\d+)(?:_(?P<item>\d+))?(?P<letra>[A-Za-z]?)$", re.IGNORECASE
)
#: Formato da pergunta até 2010 (``Q1``, ``Q01``, ``Q6_1``) e de 2011 em diante
#: (``Q001``, ``Q025A``).
_ATE_2010 = re.compile(r"^Q(?:[1-9]\d*|0[1-9])(?:_\d+)?$", re.IGNORECASE)
_DE_2011 = re.compile(r"^Q\d{3}[A-Za-z]?$", re.IGNORECASE)
_PRIMEIRA_NUMERACAO_NOVA = 2011

#: Arquivos com perguntas do questionário socioeconômico e o de hábitos de estudo.
_ARQUIVO_SOCIOECONOMICO = re.compile(r"microdados|participantes", re.IGNORECASE)
_ARQUIVO_HABITOS = re.compile(r"quest_hab_estudo", re.IGNORECASE)


class EdicaoDesconhecida(ValueError):
    """O arquivo traz perguntas do questionário e não tem época definida."""


def _tabela(habitos: bool) -> dict[int, str]:
    return EPOCAS_HABITOS if habitos else EPOCAS


def edicao_acima_da_ultima(ano: int, habitos: bool = False) -> bool:
    """A edição é posterior à última que a tabela de épocas conhece."""
    return ano > max(_tabela(habitos))


def epoca_aberta(habitos: bool = False) -> str:
    """A época da última edição conhecida, a que uma edição nova pode vir a entrar."""
    tabela = _tabela(habitos)
    return tabela[max(tabela)]


def epoca_da_edicao(ano: int, habitos: bool = False) -> str:
    """Época do questionário da edição ``ano`` (o de hábitos de estudo, se ``habitos``).

    Raises:
        EdicaoDesconhecida: ``ano`` não está na tabela de épocas.
    """
    tabela = _tabela(habitos)
    try:
        return tabela[ano]
    except KeyError:
        questionario = "de hábitos de estudo" if habitos else "socioeconômico"
        raise EdicaoDesconhecida(
            f"o Enem {ano} não tem época do questionário {questionario} definida "
            f"(épocas de {min(tabela)} a {max(tabela)}: "
            f"{sorted(set(tabela.values()))}); "
            "um questionário novo precisa de uma época em "
            "inep_fetcher.enem_epocas (veja scripts/gerar_contrato_enem_epocas.py)"
        ) from None


def nome_na_fonte(cabecalho: str, epoca: str, habitos: bool = False) -> str:
    """Nome com que o conversor entrega a pergunta ao contrato: ``Q1 (época 1998)``."""
    quando = f"hábitos de estudo {epoca}" if habitos else f"época {epoca}"
    return f"{cabecalho.strip()} ({quando})"


def nome_da_coluna(
    epoca: str,
    numero: int,
    item: int | None = None,
    letra: str = "",
    habitos: bool = False,
) -> str:
    """Coluna do lake: ``resposta_questao_<época>_<NNN>[_<SS>][<letra>]``."""
    prefixo = "resposta_habitos_estudo" if habitos else "resposta_questao"
    base = f"{prefixo}_{epoca}_{numero:03d}"
    if item is not None:
        base = f"{base}_{item:02d}"
    return f"{base}{letra.lower()}"


def _formato_da_edicao(ano: int, cabecalho: str) -> bool:
    formato = _DE_2011 if ano >= _PRIMEIRA_NUMERACAO_NOVA else _ATE_2010
    return formato.match(cabecalho) is not None


def _arquivo_de_habitos(arquivo: str | None) -> bool:
    return arquivo is not None and _ARQUIVO_HABITOS.search(arquivo) is not None


def _conferir_arquivo(ano: int, arquivo: str | None, perguntas: list[str]) -> None:
    if (
        arquivo is not None
        and not _arquivo_de_habitos(arquivo)
        and _ARQUIVO_SOCIOECONOMICO.search(arquivo) is None
    ):
        raise EdicaoDesconhecida(
            f"o arquivo {arquivo} do Enem {ano} traz perguntas ({perguntas[0]}...) "
            "e não é o do questionário socioeconômico nem o de hábitos de estudo; "
            "a época dele não está definida (inep_fetcher.enem_epocas)"
        )


def _conferir_formato(ano: int, perguntas: list[str]) -> None:
    fora = [c for c in perguntas if not _formato_da_edicao(ano, c.strip())]
    if fora:
        esperado = "Q001" if ano >= _PRIMEIRA_NUMERACAO_NOVA else "Q1 ou Q6_1"
        raise EdicaoDesconhecida(
            f"o Enem {ano} traz perguntas fora do formato da edição "
            f"({', '.join(fora[:5])}{'...' if len(fora) > 5 else ''}): "
            f"{esperado} era o esperado; "
            "o questionário dessa edição mudou e a época dele não está definida "
            "(inep_fetcher.enem_epocas)"
        )


def traduzir_cabecalho(
    ano: int, cabecalho: Sequence[str], arquivo: str | None = None
) -> list[str]:
    """Troca o cabeçalho de cada pergunta pelo nome da época da edição ``ano``.

    ``arquivo`` é o nome do CSV; sem ele, o arquivo é o do questionário
    socioeconômico. As colunas que não são perguntas passam como vieram. Numa edição
    acima da última conhecida (:func:`edicao_acima_da_ultima`) a "época" é o próprio
    ano: ``Q001 (época 2026)``.

    Raises:
        EdicaoDesconhecida: o arquivo traz perguntas e a edição é anterior à última e
            não está na tabela de épocas; ou traz pergunta fora do formato da edição
            (``Q1`` em 2012, ``Q001`` em 2005); ou é um arquivo de perguntas que não é
            nem o socioeconômico nem o de hábitos de estudo. Em todos os casos o
            conversor para em vez de juntar perguntas diferentes numa coluna.
    """
    perguntas = [c for c in cabecalho if _PERGUNTA.match(c.strip())]
    if not perguntas:
        return list(cabecalho)
    habitos = _arquivo_de_habitos(arquivo)
    _conferir_arquivo(ano, arquivo, perguntas)
    epoca = str(ano) if edicao_acima_da_ultima(ano, habitos) else None
    if epoca is None:
        epoca = epoca_da_edicao(ano, habitos)
    _conferir_formato(ano, perguntas)
    return [
        nome_na_fonte(c, epoca, habitos) if _PERGUNTA.match(c.strip()) else c
        for c in cabecalho
    ]


@dataclass(frozen=True)
class PerguntaProvisoria:
    """Pergunta de uma edição acima da última conhecida, ainda sem época."""

    coluna: str
    nome_na_fonte: str
    descricao: str


def perguntas_provisorias(
    ano: int, cabecalho: Sequence[str], arquivo: str | None = None
) -> list[PerguntaProvisoria]:
    """As colunas de pergunta de uma edição acima da última conhecida.

    Vazio se a edição está na tabela de épocas (ou se não traz perguntas). Cada
    pergunta ganha o ano da edição no nome (``resposta_questao_2026_001``), tipo texto e
    uma descrição provisória: o questionário não foi conferido com o dicionário.
    """
    habitos = _arquivo_de_habitos(arquivo)
    if not edicao_acima_da_ultima(ano, habitos):
        return []
    achadas = []
    for c in cabecalho:
        m = _PERGUNTA.match(c.strip())
        if m is None:
            continue
        coluna = nome_da_coluna(
            str(ano),
            int(m["numero"]),
            int(m["item"]) if m["item"] else None,
            m["letra"],
            habitos,
        )
        achadas.append(
            PerguntaProvisoria(
                coluna,
                nome_na_fonte(c, str(ano), habitos),
                f"Pergunta {c.strip()}: questionário da edição {ano} ainda não "
                "conferido com o dicionário; a resposta vem como a fonte grava, e o "
                "enunciado e os códigos não foram lidos.",
            )
        )
    return achadas
