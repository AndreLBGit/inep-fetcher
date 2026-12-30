"""Épocas do questionário socioeconômico do Enem (1998 a 2010).

O questionário muda de edição para edição e a numeração das perguntas recomeça: o
cabeçalho ``Q10`` é o grau de estudo do pai em 1998, o da mãe em 2001 e 2002, se mora
com filhos em 1999, 2000, 2003 e 2004 e a importância de um motivo para trabalhar em
2010. Um contrato que casasse só o cabeçalho juntaria, numa coluna, perguntas
diferentes. Aqui cada edição pertence a uma **época**, o conjunto de edições com o
mesmo questionário, e o conversor troca o cabeçalho de cada pergunta por um nome que
carrega a época (``Q1 (época 1998)``, ``Q6_1 (época 2001)``, ``Q1 (época 2005)``)
antes de o contrato casá-lo.

**A época se chama pelo ano da primeira edição**, sempre: ``2005`` para as edições de
2005 a 2008. O contrato (``contratos/enem.columns.toml``) declara o nome da fonte em
``nome_na_fonte`` e dá à coluna o nome ``resposta_questao_<época>_<NNN>``; nas
subperguntas ``Q<N>_<M>`` de 2001 e 2002, ``resposta_questao_<época>_<NNN>_<SS>``. O
período real fica na descrição da coluna (``Edições 2005 a 2008.``).

As épocas saem da comparação dos dicionários de cada edição (pergunta, códigos de
resposta e numeração): ver ``scripts/gerar_contrato_enem_epocas.py``. De 2011 em
diante o questionário tem outra numeração (``Q001``...) e não passa por aqui.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

__all__ = [
    "EPOCAS",
    "PRIMEIRA_EDICAO_SEM_EPOCA",
    "EdicaoDesconhecida",
    "epoca_da_edicao",
    "nome_da_coluna",
    "nome_na_fonte",
    "traduzir_cabecalho",
]

#: Época de cada edição, pelo ano da primeira edição da época. 2005 a 2008 têm o mesmo
#: questionário; só mudam os valores em reais, os anos de nascimento e de conclusão das
#: alternativas.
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
}

#: Primeira edição cujo questionário não passa pelas épocas (``Q001``, com zeros).
PRIMEIRA_EDICAO_SEM_EPOCA = 2011

#: Pergunta do questionário até 2010: ``Q1``, ``Q01``, ``Q123``, ``Q6_1``.
_PERGUNTA = re.compile(r"^Q(?P<numero>\d+)(?:_(?P<item>\d+))?$", re.IGNORECASE)

#: Pergunta no formato de até 2010 numa edição de 2011 em diante: sem zero à frente
#: (``Q1``, ``Q12``) ou com sufixo ``_M``. O questionário de 2011 em diante usa
#: ``Q001``..``Q076``.
_PERGUNTA_ANTIGA = re.compile(r"^Q(?:[1-9]\d*(?:_\d+)?|\d+_\d+)$", re.IGNORECASE)


class EdicaoDesconhecida(ValueError):
    """A edição traz perguntas do questionário e não tem época definida."""


def epoca_da_edicao(ano: int) -> str | None:
    """Época do questionário da edição ``ano``.

    Devolve ``None`` de 2011 em diante, cujo questionário não usa épocas.

    Raises:
        EdicaoDesconhecida: ``ano`` é anterior a 2011 e não está em :data:`EPOCAS`.
    """
    if ano >= PRIMEIRA_EDICAO_SEM_EPOCA:
        return None
    try:
        return EPOCAS[ano]
    except KeyError:
        raise EdicaoDesconhecida(
            f"o Enem {ano} não tem época do questionário definida (épocas de "
            f"{min(EPOCAS)} a {max(EPOCAS)}: {sorted(set(EPOCAS.values()))})"
        ) from None


def nome_na_fonte(cabecalho: str, epoca: str) -> str:
    """Nome com que o conversor entrega a pergunta ao contrato: ``Q1 (época 1998)``."""
    return f"{cabecalho.strip()} (época {epoca})"


def nome_da_coluna(epoca: str, numero: int, item: int | None = None) -> str:
    """Coluna do lake: ``resposta_questao_<época>_<NNN>[_<SS>]``."""
    base = f"resposta_questao_{epoca}_{numero:03d}"
    return base if item is None else f"{base}_{item:02d}"


def traduzir_cabecalho(ano: int, cabecalho: Sequence[str]) -> list[str]:
    """Troca o cabeçalho de cada pergunta pelo nome da época da edição ``ano``.

    As colunas que não são perguntas do questionário passam como vieram. De 2011 em
    diante nada muda.

    Raises:
        EdicaoDesconhecida: a edição é anterior a 2011, não está em :data:`EPOCAS` e
            traz perguntas; ou é de 2011 em diante e traz perguntas no formato de
            até 2010 (um questionário que as épocas não conhecem). Nos dois casos
            o conversor para em vez de juntar perguntas diferentes numa coluna.
    """
    perguntas = [c for c in cabecalho if _PERGUNTA.match(c.strip())]
    if ano >= PRIMEIRA_EDICAO_SEM_EPOCA:
        antigas = [c for c in cabecalho if _PERGUNTA_ANTIGA.match(c.strip())]
        if antigas:
            raise EdicaoDesconhecida(
                f"o Enem {ano} traz perguntas no formato das edições de até 2010 "
                f"({', '.join(antigas[:5])}{'...' if len(antigas) > 5 else ''}), "
                "que não é o de 2011 em diante (Q001...); a época do questionário "
                "dessa edição não está definida (inep_fetcher.enem_epocas.EPOCAS)"
            )
        return list(cabecalho)
    if not perguntas:
        return list(cabecalho)
    epoca = epoca_da_edicao(ano)
    assert epoca is not None
    return [
        nome_na_fonte(c, epoca) if _PERGUNTA.match(c.strip()) else c for c in cabecalho
    ]
