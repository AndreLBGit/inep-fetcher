"""Gera no contrato do Enem as perguntas dos questionários, por época.

Ferramenta de manutenção (não faz parte do pacote). Lê, em cada ZIP anual do bruto, o
cabeçalho do CSV com as perguntas (microdados ou participantes; e o de hábitos de
estudo de 2022) e o dicionário de variáveis (``.xlsx``), agrupa as edições em épocas
(``inep_fetcher.enem_epocas``) e escreve, em
``src/inep_fetcher/contratos/enem.columns.toml``, uma coluna
``resposta_questao_<época>_<NNN>[_<SS>][<letra>]`` por pergunta de cada época
(``resposta_habitos_estudo_<época>_<NNN>[<letra>]`` no questionário de hábitos de
estudo), com a descrição tirada do dicionário da própria época. Troca as colunas de
perguntas que já estavam no contrato e sobe a ``contract_version``.

Cada pergunta leva o enunciado e os códigos de resposta do dicionário, todos, sem corte.
Numa época de mais de uma edição o enunciado e os códigos são os da última edição, e os
códigos que mudam de uma edição para outra (valores em reais, anos) aparecem uma vez
por edição. Pergunta que só algumas edições da época trazem diz quais. Pergunta sem
entrada no dicionário diz que não há.

Uma época é o conjunto de edições em que toda pergunta comum tem o mesmo enunciado. O
script calcula as épocas pelos dicionários e **falha** se a tabela
``inep_fetcher.enem_epocas.EPOCAS`` divergir. Nenhuma linha do dicionário com nome de
pergunta é descartada em silêncio.

Com ``--comparar`` imprime, por par de edições vizinhas, quantas perguntas comuns têm o
mesmo enunciado: a evidência de que as épocas separam questionários diferentes. Com
``--mapa-renomeacao`` grava o mapa das colunas antigas para as novas.

Uso (``fastexcel`` vem do extra ``analysis`` do pacote)::

    python scripts/gerar_contrato_enem_epocas.py <pasta do bruto do enem> \
        [--mapa-renomeacao saida.json] [--comparar] [--sem-gravar]
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
import unicodedata
import zipfile
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import fastexcel

from inep_fetcher.enem_epocas import (
    EPOCAS,
    EPOCAS_HABITOS,
    epoca_aberta,
    nome_da_coluna,
    nome_na_fonte,
)

CONTRATO = (
    Path(__file__).resolve().parents[1] / "src/inep_fetcher/contratos/enem.columns.toml"
)
VERSAO_DO_CONTRATO = 6

#: Colunas do contrato que este script gera: as perguntas por época
#: (``resposta_questao_<época>_...``, época de quatro dígitos, e
#: ``resposta_habitos_estudo_...``) e as que vieram antes delas
#: (``resposta_questao_ate_2010_*`` e ``resposta_questao_NNN`` de 2011 em diante).
#: Rodar de novo troca todas pelas de agora.
_GERADA = re.compile(
    r'^nome = "resposta_(?:questao|habitos_estudo)_'
    r'(?:ate_2010_\d+(?:_\d+)*|\d{4}(?:_\d{4})?_\d{3}(?:_\d{2})?[a-z]?|\d{3}[a-z]?)"$'
)
#: Pergunta, em qualquer época: ``Q19``, ``Q6_1``, ``Q025A``.
_PERGUNTA = re.compile(r"^Q(\d+)(?:_(\d+))?([A-Za-z]?)$", re.IGNORECASE)
_E_PERGUNTA = _PERGUNTA

#: O dicionário lista a mesma variável duas vezes: (edição, nome, ocorrência) -> nome
#: certo. Em 2001, ``Q16_9`` aparece com Freezer e com Telefone fixo; o arquivo tem
#: ``Q16_9`` e ``Q16_10`` nessa ordem, e o dicionário de 2002 dá Q16_10 = Telefone fixo.
CORRECOES_DO_DICIONARIO = {(2001, "Q16_9", 2): "Q16_10"}

#: Acréscimo à descrição de uma pergunta: (edição, cabeçalho) -> texto.
NOTAS = {
    (2001, "Q16_10"): (
        "O dicionário de 2001 lista Q16_9 duas vezes (Freezer e Telefone fixo); a "
        "ordem das colunas do arquivo e o dicionário de 2002 dão Q16_10 = Telefone "
        "fixo."
    ),
}

PARECIDO = 0.9


@dataclass(frozen=True)
class Variavel:
    """Uma variável do dicionário: enunciado e códigos de resposta."""

    nome: str
    enunciado: str
    codigos: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class Fonte:
    """Um arquivo de perguntas de uma edição e a aba do dicionário que o descreve."""

    habitos: bool
    ano: int
    csv: str  # padrão do nome do CSV no ZIP
    aba: int | str
    pular: int = 0  # colunas à esquerda do nome da variável na aba


@dataclass
class Edicao:
    """O que a fonte traz: o cabeçalho das perguntas e o dicionário."""

    fonte: Fonte
    cabecalhos: list[str]
    dicionario: dict[tuple[int, int | None, str], Variavel]


def fontes() -> list[Fonte]:
    """Os arquivos de perguntas de cada edição: socioeconômico e hábitos de estudo."""
    lista = []
    for ano in sorted(EPOCAS):
        csv = (
            rf"dados/participantes_{ano}\.csv$"
            if ano >= 2024
            else rf"dados/microdados_enem_{ano}\.csv$"
        )
        lista.append(Fonte(False, ano, csv, 0))
    lista += [
        Fonte(True, ano, r"dados/quest_hab_estudo\.csv$", "QUEST_HAB_ESTUDO", 1)
        for ano in EPOCAS_HABITOS
    ]
    return lista


def _chave(nome: str) -> tuple[int, int | None, str]:
    """``Q025A`` e ``Q25A`` são a mesma pergunta: (25, None, "A")."""
    m = _PERGUNTA.match(nome)
    assert m is not None, nome
    return int(m.group(1)), int(m.group(2)) if m.group(2) else None, m.group(3).upper()


# --- leitura do bruto -----------------------------------------------------------------


def _limpar(texto: str | None) -> str:
    """Espaços normalizados e sem pontuação final (``.``, ``,``, ``:``, ``;``)."""
    if texto is None:
        return ""
    texto = re.sub(r"\s+", " ", texto.replace("\xa0", " ")).strip()
    return re.sub(r"[\s.,;:]+$", "", texto)


def _codigo(texto: str | None) -> str:
    codigo = _limpar(texto)
    return codigo[:-2] if re.fullmatch(r"\d+\.0", codigo) else codigo


def _zip_da_edicao(bruto: Path, ano: int) -> zipfile.ZipFile:
    arquivos = sorted(bruto.glob(f"enem-microdados_{ano}@*.zip"))
    if not arquivos:
        raise SystemExit(f"sem ZIP do Enem {ano} em {bruto}")
    return zipfile.ZipFile(arquivos[-1])


def _membro(z: zipfile.ZipFile, ano: int, padrao: str) -> str:
    achados = [
        n for n in z.namelist() if re.search(padrao, n, re.IGNORECASE) and "~$" not in n
    ]
    if len(achados) != 1:
        raise SystemExit(f"Enem {ano}: {padrao!r} casa {achados}")
    return achados[0]


def _cabecalho(z: zipfile.ZipFile, fonte: Fonte) -> list[str]:
    nome = _membro(z, fonte.ano, fonte.csv)
    with z.open(nome) as fh:
        linha = fh.readline().decode("latin-1").strip()
    return linha.split(";")


def _linhas_do_dicionario(z: zipfile.ZipFile, fonte: Fonte) -> list[tuple[str, ...]]:
    nome = _membro(z, fonte.ano, r"dicion.rio_microdados_enem_\d{4}\.xlsx$")
    livro = fastexcel.read_excel(z.read(nome))
    # a primeira aba é a do arquivo de microdados; as outras são a tabela de itens da
    # prova, a lista de variáveis renomeadas (1999 e 2004), o resultado (2024 e 2025) e
    # o questionário de hábitos de estudo (2022)
    folha = livro.load_sheet(fonte.aba, header_row=None, dtypes="string")
    return [
        tuple(c or "" for c in linha[fonte.pular :])
        for linha in folha.to_polars().rows()
    ]


def _dicionario(z: zipfile.ZipFile, fonte: Fonte) -> dict[str, Variavel]:
    """Variáveis do dicionário, por nome (maiúsculas e minúsculas como na fonte).

    Nenhuma linha com nome de pergunta é descartada: ou abre uma variável, ou continua
    a anterior (a fonte repete o nome da pergunta na linha de um código que passou da
    quebra, ``Q19`` com a alternativa ``E`` em 2000), ou é um erro.
    """
    ano = fonte.ano
    cabecalho: list[tuple[str, str, list[tuple[str, str]]]] = []
    for linha in _linhas_do_dicionario(z, fonte):
        nome, enunciado, cat, texto_cat, tamanho, tipo = (*linha, "", "", "", "", "")[
            :6
        ]
        nome = nome.strip()
        eh_nome = re.fullmatch(r"[A-Za-z]\w*", nome) is not None
        descreve = enunciado.strip() or tamanho.strip() or tipo.strip()
        if eh_nome and descreve:
            cats = [(_codigo(cat), _limpar(texto_cat))] if cat.strip() else []
            cabecalho.append((nome, enunciado, cats))
        elif eh_nome and (cat.strip() or texto_cat.strip()):
            if cabecalho and cabecalho[-1][0] == nome:
                cabecalho[-1][2].append((_codigo(cat), _limpar(texto_cat)))
            elif _E_PERGUNTA.match(nome):
                raise SystemExit(
                    f"Enem {ano}: o dicionário repete {nome} fora do lugar, com "
                    f"alternativa {cat!r} e sem enunciado"
                )
        elif _E_PERGUNTA.match(nome):
            raise SystemExit(f"Enem {ano}: linha de {nome} que o leitor não entende")
        elif cabecalho and not nome and (cat.strip() or texto_cat.strip()):
            cabecalho[-1][2].append((_codigo(cat), _limpar(texto_cat)))
        elif cabecalho and not nome and enunciado.strip():
            # continuação do enunciado (``1º dígito: região;``)
            nome_a, texto_a, cats_a = cabecalho[-1]
            cabecalho[-1] = (nome_a, f"{texto_a} {enunciado}", cats_a)
    return _sem_repeticao(ano, cabecalho)


def _sem_repeticao(
    ano: int, itens: list[tuple[str, str, list[tuple[str, str]]]]
) -> dict[str, Variavel]:
    variaveis: dict[str, Variavel] = {}
    vistas: dict[str, int] = defaultdict(int)
    for nome, enunciado, cats in itens:
        vistas[nome] += 1
        nome = CORRECOES_DO_DICIONARIO.get((ano, nome, vistas[nome]), nome)
        nova = Variavel(nome, _limpar(enunciado), tuple(cats))
        if nome in variaveis and variaveis[nome] != nova:
            raise SystemExit(
                f"Enem {ano}: o dicionário repete {nome} com outro conteúdo"
            )
        variaveis[nome] = nova
    return variaveis


def ler_edicoes(bruto: Path) -> list[Edicao]:
    edicoes = []
    for fonte in fontes():
        with _zip_da_edicao(bruto, fonte.ano) as z:
            por_nome = _dicionario(z, fonte)
            dicionario: dict[tuple[int, int | None, str], Variavel] = {}
            for nome, variavel in por_nome.items():
                if _PERGUNTA.match(nome):
                    if _chave(nome) in dicionario:
                        raise SystemExit(
                            f"Enem {fonte.ano}: {nome} repete outra pergunta"
                        )
                    dicionario[_chave(nome)] = variavel
            edicoes.append(Edicao(fonte, _cabecalho(z, fonte), dicionario))
    return edicoes


# --- agrupamento por época ------------------------------------------------------------


@dataclass
class PerguntaDaEpoca:
    """Uma pergunta (``Q<N>``, ``Q<N>_<M>`` ou ``Q<N><letra>``) de uma época."""

    habitos: bool
    epoca: str
    numero: int
    item: int | None
    letra: str
    cabecalhos: dict[int, str]  # edição -> cabeçalho na fonte
    variaveis: dict[int, Variavel | None]  # edição -> dicionário (None: sem entrada)
    edicoes_da_epoca: list[int]

    @property
    def coluna(self) -> str:
        return nome_da_coluna(
            self.epoca, self.numero, self.item, self.letra, self.habitos
        )

    @property
    def fonte(self) -> str:
        return nome_na_fonte(
            next(iter(self.cabecalhos.values())), self.epoca, self.habitos
        )


def _epoca(fonte: Fonte) -> str:
    return (EPOCAS_HABITOS if fonte.habitos else EPOCAS)[fonte.ano]


def perguntas_por_epoca(edicoes: list[Edicao]) -> list[PerguntaDaEpoca]:
    achadas: dict[tuple[bool, str, tuple[int, int | None, str]], PerguntaDaEpoca]
    achadas = {}
    for edicao in edicoes:
        fonte = edicao.fonte
        epoca = _epoca(fonte)
        anos = [
            e.fonte.ano
            for e in edicoes
            if e.fonte.habitos == fonte.habitos and _epoca(e.fonte) == epoca
        ]
        for cabecalho in edicao.cabecalhos:
            if _PERGUNTA.match(cabecalho) is None:
                continue
            chave = _chave(cabecalho)
            p = achadas.setdefault(
                (fonte.habitos, epoca, chave),
                PerguntaDaEpoca(
                    fonte.habitos, epoca, chave[0], chave[1], chave[2], {}, {}, anos
                ),
            )
            p.cabecalhos[fonte.ano] = cabecalho
            p.variaveis[fonte.ano] = edicao.dicionario.get(chave)
    return sorted(
        achadas.values(),
        key=lambda p: (
            p.habitos,
            p.epoca,
            p.numero,
            -1 if p.item is None else p.item,
            p.letra,
        ),
    )


def epocas_calculadas(edicoes: list[Edicao]) -> dict[tuple[bool, int], frozenset[int]]:
    """Épocas pelos dicionários: a edição entra na época se toda pergunta que tem em
    comum com as da época tem o mesmo enunciado. Devolve ``(hábitos, ano) -> anos``.
    """
    resultado: dict[tuple[bool, int], frozenset[int]] = {}
    for habitos in (False, True):
        grupo: list[Edicao] = []
        grupos: list[list[Edicao]] = []
        for edicao in sorted(
            (e for e in edicoes if e.fonte.habitos == habitos),
            key=lambda e: e.fonte.ano,
        ):
            if grupo and any(_difere(a, edicao) for a in grupo):
                grupos.append(grupo)
                grupo = []
            grupo.append(edicao)
        if grupo:
            grupos.append(grupo)
        for g in grupos:
            anos = frozenset(e.fonte.ano for e in g)
            for e in g:
                resultado[(habitos, e.fonte.ano)] = anos
    return resultado


def _difere(a: Edicao, b: Edicao) -> bool:
    """Alguma pergunta comum tem enunciado diferente nas duas edições."""
    for chave in set(a.dicionario) & set(b.dicionario):
        textos = {
            a.fonte.ano: a.dicionario[chave].enunciado,
            b.fonte.ano: b.dicionario[chave].enunciado,
        }
        if len(_variantes(textos)) != 1:
            return True
    return False


def conferir_epocas(edicoes: list[Edicao]) -> None:
    """Falha se ``EPOCAS`` não for a que os dicionários dão."""
    tabela: dict[tuple[bool, int], frozenset[int]] = {}
    for habitos, mapa in ((False, EPOCAS), (True, EPOCAS_HABITOS)):
        for ano, epoca in mapa.items():
            tabela[(habitos, ano)] = frozenset(a for a, e in mapa.items() if e == epoca)
    calculada = epocas_calculadas(edicoes)
    if calculada != tabela:
        diferentes = sorted(k for k in tabela if calculada.get(k) != tabela[k])
        raise SystemExit(
            "a tabela de épocas diverge dos dicionários em "
            f"{diferentes}: tabela {[sorted(tabela[k]) for k in diferentes]}, "
            f"dicionários {[sorted(calculada[k]) for k in diferentes]}"
        )


# --- descrição ------------------------------------------------------------------------


def _rotulo_das_edicoes(anos: list[int]) -> str:
    anos = sorted(anos)
    if len(anos) == 1:
        return str(anos[0])
    if anos == list(range(anos[0], anos[-1] + 1)) and len(anos) > 2:
        return f"{anos[0]} a {anos[-1]}"
    return ", ".join(map(str, anos[:-1])) + f" e {anos[-1]}"


def _variantes(textos: dict[int, str]) -> list[tuple[list[int], str]]:
    """Agrupa as edições cujo texto é o mesmo, a menos de grafia.

    Dois textos são o mesmo quando têm os mesmos números (valores em reais, anos) e
    parecem iguais (``freqüência`` e ``frequência``, um ponto a mais). O texto do grupo
    é o da edição mais recente.
    """
    grupos: list[tuple[list[int], str]] = []
    for ano in sorted(textos):
        texto = textos[ano]
        for anos, base in grupos:
            if re.findall(r"\d+", texto) == re.findall(r"\d+", base) and (
                difflib.SequenceMatcher(
                    None, _sem_acento(texto), _sem_acento(base)
                ).ratio()
                >= PARECIDO
            ):
                anos.append(ano)
                break
        else:
            grupos.append(([ano], texto))
        grupos = [(a, textos[max(a)]) for a, _ in grupos]
    return grupos


def _sem_acento(texto: str) -> str:
    nfkd = unicodedata.normalize("NFKD", texto.lower())
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def _texto_com_variantes(variantes: list[tuple[list[int], str]]) -> str:
    if len(variantes) == 1:
        return variantes[0][1]
    return " / ".join(f"{t} ({_rotulo_das_edicoes(a)})" for a, t in variantes)


def _enunciado(p: PerguntaDaEpoca) -> str:
    textos = {a: v.enunciado for a, v in p.variaveis.items() if v is not None}
    return _texto_com_variantes(_variantes(textos))


def _agrupar_codigos(codigos: tuple[tuple[str, str], ...]) -> dict[str, str]:
    """Código (ou conjunto de códigos) -> texto, na ordem do dicionário.

    O dicionário rotula só o primeiro de uma escala (``1 = Nota`` seguido de ``2``,
    ``3``... sem texto): os códigos sem texto entram no conjunto do rótulo anterior
    (``1, 2, 3 = Nota``).
    """
    grupos: list[tuple[list[str], str]] = []
    for codigo, texto in codigos:
        if not texto and grupos:
            grupos[-1][0].append(codigo)
        else:
            grupos.append(([codigo], texto))
    return {", ".join(c): t for c, t in grupos}


def _codigos(p: PerguntaDaEpoca) -> list[str]:
    """``A = texto`` por código, com uma variante por edição onde o texto muda."""
    por_edicao = {
        ano: _agrupar_codigos(v.codigos)
        for ano, v in p.variaveis.items()
        if v is not None
    }
    vistos = list(dict.fromkeys(c for codigos in por_edicao.values() for c in codigos))
    itens = []
    for cod in vistos:
        textos = {a: c[cod] for a, c in por_edicao.items() if cod in c}
        itens.append(f"{cod} = {_texto_com_variantes(_variantes(textos))}")
    return itens


#: Valor em reais e ano: o que muda de edição para edição sem mudar o código.
_MONETARIO = re.compile(r"R\$\s*[\d.,]+")
_ANO = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")


def _sem_valores_da_edicao(texto: str) -> str:
    return _ANO.sub("", _MONETARIO.sub("", texto))


#: Códigos que a detecção acusa e que foram conferidos: o texto muda de edição para
#: edição sem mudar o sentido. (coluna, código) -> o que muda. O que a detecção acusa e
#: não está aqui leva o alerta na descrição.
REVISTOS: dict[tuple[str, str], str] = {
    ("resposta_questao_2005_021", "G"): "o texto de 2008 sai truncado (``aulas )``)",
    (
        "resposta_questao_2005_074",
        "I",
    ): "faixa de anos de conclusão, que varia com a edição",
    ("resposta_questao_2013_003", "C"): "faixa em reais escrita de outro jeito em 2014",
    ("resposta_questao_2015_005", "1"): "o texto de 2016 ganha uma explicação",
    ("resposta_questao_2015_006", "Q"): "valor em reais, com e sem ``R$``",
    ("resposta_questao_2017_006", "Q"): "valor em reais; ``Mais de`` e ``Acima de``",
    ("resposta_questao_2024_018", "C"): "``duas`` e ``dois`` (concordância)",
    **{
        ("resposta_questao_2024_005", str(n)): "o texto de 2025 ganha ``pessoas``"
        for n in range(2, 21)
    },
}


def codigos_que_deslocam(p: PerguntaDaEpoca) -> list[str]:
    """Códigos de mesma letra cujo texto muda, e não só no valor em reais ou no ano.

    ``B = 15 anos`` numa edição e ``B = 14 anos`` na outra: o enunciado é o mesmo e o
    código passa a querer dizer outra coisa. Valores em reais (``R$ 937,00``) e anos
    (``concluirei em 2017``) mudam de edição para edição e não contam.
    """
    por_edicao = {
        ano: _agrupar_codigos(v.codigos) for ano, v in p.variaveis.items() if v
    }
    vistos = list(dict.fromkeys(c for codigos in por_edicao.values() for c in codigos))
    deslocam = []
    for cod in vistos:
        textos = {a: c[cod] for a, c in por_edicao.items() if cod in c}
        if len(textos) < 2 or len(_variantes(textos)) == 1:
            continue
        limpos = {a: _sem_valores_da_edicao(t) for a, t in textos.items()}
        if len(_variantes(limpos)) > 1 and (p.coluna, cod) not in REVISTOS:
            deslocam.append(cod)
    return deslocam


def _periodo(p: PerguntaDaEpoca) -> str:
    """``Edições 2005 a 2008.``; a época aberta diz ``Edições desde 2024.``"""
    anos = sorted(p.edicoes_da_epoca)
    if not p.habitos and p.epoca == epoca_aberta():
        return f"Edições desde {anos[0]}."
    if len(anos) == 1:
        return f"Edição {anos[0]}."
    return f"Edições {_rotulo_das_edicoes(anos)}."


def descricao(p: PerguntaDaEpoca) -> str:
    if all(v is None for v in p.variaveis.values()):
        anos = _rotulo_das_edicoes(list(p.variaveis))
        return f"Pergunta sem entrada no dicionário da fonte (edição de {anos})."
    enunciado = _enunciado(p)
    itens = _codigos(p)
    fim = "" if enunciado.endswith("?") else "."
    texto = f"{enunciado}{fim}"
    if itens:
        prefixo = f"{texto} Códigos: "
        texto = f"{prefixo}{'; '.join(itens)}."
    notas = [_periodo(p)]
    notas += [
        NOTAS[(ano, cab)]
        for ano, cab in sorted(p.cabecalhos.items())
        if (ano, cab) in NOTAS
    ]
    if sorted(p.cabecalhos) != sorted(p.edicoes_da_epoca):
        notas.append(
            f"Só as edições de {_rotulo_das_edicoes(list(p.cabecalhos))} a trazem."
        )
    deslocam = codigos_que_deslocam(p)
    alerta = ""
    if deslocam:
        alerta = (
            f"Atenção: o sentido dos códigos {', '.join(deslocam)} difere entre as "
            f"edições ({_rotulo_das_edicoes(list(p.cabecalhos))}); leia o de cada "
            "edição. "
        )
    return alerta + " ".join([texto, *notas])


# --- contrato -------------------------------------------------------------------------


def _bloco(p: PerguntaDaEpoca) -> str:
    return (
        "[[coluna]]\n"
        f"nome = {json.dumps(p.coluna)}\n"
        f"nome_na_fonte = [{json.dumps(p.fonte, ensure_ascii=False)}]\n"
        'tipo = "string"\n'
        f"descricao = {json.dumps(descricao(p), ensure_ascii=False)}\n"
    )


def reescrever_contrato(texto: str, perguntas: list[PerguntaDaEpoca]) -> str:
    """O contrato com as perguntas antigas trocadas pelas das épocas.

    As novas entram onde estava a primeira antiga; o resto do arquivo não muda.
    """
    blocos = re.split(r"\n(?=\[\[coluna\]\]\n)", texto.rstrip("\n"))
    saida: list[str] = []
    inseridas = False
    novos = "\n".join(_bloco(p) for p in perguntas).rstrip("\n")
    for bloco in blocos:
        if any(_GERADA.match(linha) for linha in bloco.splitlines()):
            if not inseridas:
                saida.append(novos + "\n")
                inseridas = True
            continue
        saida.append(bloco)
    if not inseridas:
        raise SystemExit("o contrato não tem as colunas antigas do questionário")
    resultado = "\n".join(saida).rstrip("\n") + "\n"
    return re.sub(
        r"^contract_version = \d+$",
        f"contract_version = {VERSAO_DO_CONTRATO}",
        resultado,
        count=1,
        flags=re.MULTILINE,
    )


# --- mapa de renomeação ---------------------------------------------------------------


def _coluna_antiga(
    cabecalho: str, ano: int, habitos: bool, compartilhadas: set[tuple[int, int]]
) -> str:
    """Nome que a coluna do cabeçalho tinha no lake antes das épocas."""
    numero, item, letra = _chave(cabecalho)
    if ano >= 2011:
        return f"resposta_questao_{numero:03d}{letra.lower()}"
    if item is not None:
        # só 2001 e 2002 trazem ``Q<N>_<M>``; o cabeçalho que está nos dois arquivos
        # era uma coluna só (``2001_2002``), o que está num só tinha o ano no nome
        epoca = "2001_2002" if (numero, item) in compartilhadas else str(ano)
        return f"resposta_questao_{epoca}_{numero}_{item}"
    if ano == 2010 and numero < 10:
        return f"resposta_questao_2010_{numero:02d}"
    return f"resposta_questao_ate_2010_{numero:03d}"


def _subperguntas(edicao: Edicao) -> set[tuple[int, int]]:
    achadas = set()
    for cabecalho in edicao.cabecalhos:
        m = _PERGUNTA.match(cabecalho)
        if m is not None and m.group(2) is not None:
            achadas.add((int(m.group(1)), int(m.group(2))))
    return achadas


def mapa_de_renomeacao(
    edicoes: list[Edicao], perguntas: list[PerguntaDaEpoca]
) -> dict[str, list[dict[str, object]]]:
    """Coluna antiga -> colunas novas (uma por época em que ela existia)."""
    por_ano = {e.fonte.ano: e for e in edicoes if not e.fonte.habitos}
    compartilhadas = _subperguntas(por_ano[2001]) & _subperguntas(por_ano[2002])
    mapa: dict[str, list[dict[str, object]]] = defaultdict(list)
    for p in perguntas:
        for ano, cabecalho in p.cabecalhos.items():
            antiga = _coluna_antiga(cabecalho, ano, p.habitos, compartilhadas)
            mapa[antiga].append(
                {
                    "edicao": ano,
                    "questionario": "habitos" if p.habitos else "socioeconomico",
                    "cabecalho": cabecalho,
                    "para": p.coluna,
                }
            )
    return dict(mapa)


# --- comparação entre edições ---------------------------------------------------------


def comparar(edicoes: list[Edicao]) -> None:
    """Perguntas comuns com o mesmo enunciado, em edições vizinhas."""
    print("edição A, edição B, perguntas comuns, enunciado igual (a menos de grafia)")
    socio = sorted(
        (e for e in edicoes if not e.fonte.habitos), key=lambda e: e.fonte.ano
    )
    for a, b in zip(socio, socio[1:], strict=False):
        comuns = sorted(set(a.dicionario) & set(b.dicionario))
        iguais = sum(
            len(
                _variantes(
                    {
                        a.fonte.ano: a.dicionario[c].enunciado,
                        b.fonte.ano: b.dicionario[c].enunciado,
                    }
                )
            )
            == 1
            for c in comuns
        )
        print(f"{a.fonte.ano}, {b.fonte.ano}, {len(comuns)}, {iguais}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("bruto", type=Path, help="pasta do bruto do dataset enem")
    ap.add_argument("--mapa-renomeacao", type=Path, help="grava o mapa antigo -> novo")
    ap.add_argument("--comparar", action="store_true", help="imprime a comparação")
    ap.add_argument("--sem-gravar", action="store_true", help="não altera o contrato")
    args = ap.parse_args(argv)
    edicoes = ler_edicoes(args.bruto)
    conferir_epocas(edicoes)
    perguntas = perguntas_por_epoca(edicoes)
    alertas = [(p.coluna, codigos_que_deslocam(p)) for p in perguntas]
    alertas = [(c, k) for c, k in alertas if k]
    print(f"{len(alertas)} perguntas com código que desloca entre as edições:")
    for coluna, codigos in alertas:
        print(f"  {coluna}: {', '.join(codigos)}")
    if args.comparar:
        comparar(edicoes)
    if args.mapa_renomeacao:
        mapa = mapa_de_renomeacao(edicoes, perguntas)
        args.mapa_renomeacao.write_text(
            json.dumps(mapa, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
        )
    if not args.sem_gravar:
        CONTRATO.write_text(
            reescrever_contrato(CONTRATO.read_text(encoding="utf-8"), perguntas),
            encoding="utf-8",
        )
        print(f"{len(perguntas)} perguntas em {CONTRATO}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
