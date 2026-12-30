"""Reescreve as descrições das colunas do Censo da Educação Superior com o contexto.

Ferramenta de manutenção (não faz parte do pacote). De 1998 a 2008 o Censo publica as
variáveis com código (``C0111``, ``C161021``, ``I40107``): o ``Leia-me`` em PDF traz,
acima de cada grupo de variáveis, o **título do bloco** com o número da questão
(``(Q05)``, ``(Campo 19)``), às vezes o **semestre** (``1º Semestre``) e, em cada linha,
o **rótulo** da variável. O contrato guardava só o rótulo (``Diurno - Feminino``), e
centenas de colunas ficavam com a mesma descrição. Este script lê o ``Leia-me`` de cada
edição, monta a descrição de cada coluna com rótulo, semestre, questão e título do
bloco e a grava em ``src/inep_fetcher/contratos/censo-educacao-superior.columns.toml``.
Nenhum nome, tipo ou ``nome_na_fonte`` muda.

Regras:

- O bloco de cada variável é o que o ``Leia-me`` escreve acima dela. O título pode
  quebrar em várias linhas, com o cabeçalho da tabela no meio. Toda linha entre duas
  variáveis tem de ser reconhecida (título com questão, título sem questão da lista
  ``TITULOS_SEM_QUESTAO``, cabeçalho da tabela, título de arquivo, rótulo de categoria
  ou subtítulo curto); uma linha de aparência de título que não casa com nenhum padrão
  **derruba o script** (``ParseError``), em vez de herdar o título do bloco anterior.
- Duas edições têm o mesmo contexto quando o rótulo, o título e o subtítulo são iguais
  depois de normalizar grafia, pontuação e o ano da edição (``AAAA``). Semelhança de
  texto não decide: ``Mestrado`` e ``Doutorado`` são diferentes. O número da questão
  não separa contextos; ele aparece por edição quando muda.
- A coluna que tem uma entrada sem título, ou que o ``Leia-me`` não traz, fica com a
  descrição que já tinha: sem contexto seguro, a descrição curta anterior.
- ``Sem descrição no dicionário publicado pela fonte.`` fica como está.

Precisa do ``pdftotext`` (poppler) e do ``fastexcel`` (extra ``analysis``). Para
regenerar do zero, parta do contrato anterior a esta ferramenta (as colunas sem
contexto seguro conservam a descrição do arquivo que se lê)::

    python scripts/gerar_descricoes_censo_superior.py <pasta do bruto do censo superior>
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unicodedata
import zipfile
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import fastexcel

CONTRATO = (
    Path(__file__).resolve().parents[1]
    / "src/inep_fetcher/contratos/censo-educacao-superior.columns.toml"
)

#: Edições cujo ``Leia-me`` em PDF traz o dicionário das variáveis.
EDICOES_PDF = range(1998, 2009)
#: Edições cujo dicionário é uma planilha.
EDICOES_XLSX = range(2009, 2026)

SEM_DESCRICAO = "Sem descrição no dicionário publicado pela fonte."

#: Linha de variável do dicionário: código, rótulo, posição inicial e tamanho (o tipo,
#: às vezes cortado pelo PDF, é opcional).
_VARIAVEL = re.compile(
    r"^\s*(?P<cod>[A-Za-z][A-Za-z0-9_]{1,24})\s{2,}(?P<rotulo>\S.*?)\s{2,}"
    r"(?P<ini>\d{1,6})\s+(?P<tam>\d{1,3})(?:\s+\S+)?\s*$"
)
#: Linha de variável sem o espaço duplo que a separa do código (``Nome Rótulo 4370 1
#: Alfanumérica``): não é lida, e não pode virar subtítulo.
_VARIAVEL_COLADA = re.compile(
    r"\s\d{1,6}\s+\d{1,3}\s+(?:Num[ée]rica|Alfanum[ée]rica)\s*$"
)
#: Linha que começa com o código de uma variável cujo rótulo caiu em outra linha.
_CODIGO_SOLTO = re.compile(r"^[CI]\d{3,}\b")
_CODIGO_NUMERICO = re.compile(r"^[CI]\d+(?:_[A-Za-z]+)*$", re.IGNORECASE)

#: Cabeçalho da tabela (``Variáveis categóricas``, ``Nome da variável``...).
_CABECALHO = re.compile(
    r"vari[aá]veis\s+categ|^\s*nome\s+da\s+vari|^\s*categoria\s+descri|"
    r"^\s*descri[cç][aã]o\s+in[ií]cio|^\s*vari[aá]vel\s+categoria",
    re.IGNORECASE,
)
#: Questão no fim do título: ``(Q41)``, ``(Q41).``, ``(QC.01).``, ``Q(54.A3).``,
#: ``Q(03).``, ``(Q60.A1)``, ``(Q51 - A).``, ``(Q28A)``, ``( Q73 ).(Só para IFES ).``,
#: ``(Campo 19)`` e ``(Bloco 1)``.
_QUESTAO = re.compile(
    r"\(\s*(?P<a>QC\s*\.\s*\d+|Q\s*\d+[A-Za-z]?(?:\s*[-.]\s*[A-Za-z0-9]+)?"
    r"|Campo\s*\d+|Bloco\s*\d+)\s*\)"
    r"|\bQ\s*\(\s*(?P<b>\d+(?:\.[A-Za-z0-9]+)?)\s*\)",
    re.IGNORECASE,
)
#: Título de arquivo ou de seção do dicionário (não é bloco de questão).
_ARQUIVO = re.compile(
    r"dicion[aá]rio de v[aá]ri|dicion[aá]rio das vari|pasta\s*:|dados da educa|"
    r"dicion[aá]rio de dados|\barquivo\s*:|[–-] cursos? |[–-] dados sobre|"
    r"CURSOS (DE GRADUA|SEQ)|^INSTITU[IÍ]|^Gradua[cç][aã]o_|^Forme|^Secomple|"
    r"^Institu[ií][cç][oõ]es? [–-]|^Instituicao? [–-]|^Dados_Institu",
    re.IGNORECASE,
)
#: Títulos de bloco que o ``Leia-me`` escreve sem o número da questão.
TITULOS_SEM_QUESTAO = (
    re.compile(r"SÓ (INSTITU[IÍ][ÇC][OÕ]ES )?(PÚBLICAS|PRIVADAS)\.?$"),
    re.compile(
        r"^Número (de )?funcion[aá]rios t[eé]cnico-administrativos, do quadro da IES, "
        r"por (grau de formação e nível contratado|sexo), \(em 30/04/\d{4}\)$"
    ),
)
#: Subtítulos de bloco que o ``Leia-me`` escreve (além do semestre). Texto curto sem
#: cabeçalho de tabela que não esteja aqui, nem em ``SECOES_DO_ARQUIVO``, derruba o
#: script em vez de virar subtítulo em silêncio.
SUBTITULOS_CONHECIDOS = tuple(
    re.compile(p, re.IGNORECASE)
    for p in (
        r"^(NÃO )?REEMBOLSÁVEL$",
        r"^MISTO$",
        r"^Serviço Eventual$",
        r"^Atividade de Propriedade Intelectual$",
        r"^Laudos Técnicos$",
        r"^Exames e Laudos Técnicos$",
        r"^Produtos Audiovisuais$",
        r"^Tipo de Produto$",
        r"^Assist[eê]ncia (Jurídica|a Saúde)$",
        r"^Atendimento (Jurídico|em Saúde (Animal|Humana))$",
        r"^Atendimento ao Público em Espaços de Cultura, Ciência e Tecnologia$",
    )
)
_SECAO = r"( \(Se[cç][aã]o [IVX]+\))?"
#: Cabeçalhos de seção do dicionário (valem para várias perguntas): não são subtítulo.
SECOES_DO_ARQUIVO = tuple(
    re.compile(p, re.IGNORECASE)
    for p in (
        rf"^PESSOAL( DOCENTE| T[ÉE]CNICO ADMINISTRATIVO)?{_SECAO}$",
        rf"^(RECEITAS|DESPESAS|BIBLIOTECAS|INFRAESTRUTURA|INSTITUCIONAIS){_SECAO}$",
        rf"^INSTALA[CÇ][OÕ]ES, EQUIPAMENTOS E RECURSOS INSTITUCIONAIS{_SECAO}$",
        r"^(EXTENS[AÃ]O( UNIVERSIT[AÁ]RIA)?|Extens[aã]o)$",
        r"^(PRESENCIAIS|DIST[AÂ]NCIA|A DIST[AÂ]NCIA\.?)$",
        r"^INSTITU[IÍ][CÇ][OÕ]ES$",
        r"^Cursos de Pós-Graduação LATO SENSU$",
        r"^DADOS FINANCEIROS.*$",
    )
)
_SEMESTRE = re.compile(r"^(?:[\w ]+ - )?\d+º\s*semestre$", re.IGNORECASE)
_TITULO_LONGO = 70
_LEAD_LATERAL = 70
_FRAGMENTO = 25

#: Erros de digitação do ``Leia-me`` que não valem ser repetidos na descrição.
TEXTOS = (
    ("Númerode", "Número de"),
    ("Váriáveis", "Variáveis"),
    ("Distribuíção", "Distribuição"),
    ("Instituíção", "Instituição"),
    ("Instituíções", "Instituições"),
    ("INSTITUÍÇÕES", "INSTITUIÇÕES"),
)
#: Grafias que o ``Leia-me`` troca de uma edição para outra sem mudar o sentido: depois
#: de normalizadas, os textos são iguais (``semestres`` e ``semestre``, por exemplo).
EQUIVALENCIAS = (
    (r"\bsemestres\b", "semestre"),
    (r"\b1 ?o\b", "1"),
    (r"\bno 1 e no 2\b", "no 1 e 2"),
    (r"\bpolo\b", "pólo"),
)

#: Colunas sem entrada no ``Leia-me`` cujo dicionário repetia a descrição de outra:
#: código da fonte -> (texto que vale no lugar do dicionário, ressalva com a evidência).
AJUSTES: dict[str, tuple[str, str]] = {
    "QT_INGR_VEST_MASC_DIURNO": (
        "Quantidade de ingressantes no vestibular do sexo masculino do turno diurno.",
        "O dicionário de 1995 e 1996 dá a esta variável o mesmo texto de "
        "QT_INGR_VEST_FEMI_DIURNO (sexo feminino); o nome da variável (MASC) e as "
        "demais do grupo indicam o sexo masculino.",
    ),
    "QT_INSC_VAGA_NOVA_SEMI_PRES": (
        "Quantidade de inscritos no processo seletivo de vagas novas em cursos "
        "semipresenciais.",
        "O dicionário de 2025 dá a esta variável o mesmo texto de "
        "QT_INSC_VAGA_NOVA_EAD (cursos EAD); a nota do dicionário (não se aplica a "
        "curso presencial nem a curso a distância) e o nome da variável indicam os "
        "cursos semipresenciais.",
    ),
}
#: Colunas de 2009 em diante que repetiam a descrição de outra e ganham a tabela do
#: dicionário em XLSX (``Tabela de IES``, ``Tabela de Local Oferta``...).
COM_TABELA_DO_DICIONARIO = frozenset(
    {
        "QT_ING_NRPFIES",
        "QT_MAT_NRPFIES",
        "QT_CONC_NRPFIES",
        "DS_NUMERO_ENDERECO_IES",
        "DS_COMPLEMENTO_ENDERECO_IES",
        "NO_BAIRRO_IES",
        "NU_CEP_IES",
        "QT_ING_FIN_NAOREEMB_PROG_IES",
        "QT_MAT_FIN_NAOREEMB_PROG_IES",
        "QT_CONC_FIN_NAOREEMB_PROG_IES",
        "QT_INSC_VAGA_NOVA_EAD",
        "DS_NUMERO_ENDERECO_LO",
        "DS_COMPLEMENTO_ENDERECO_LO",
        "NO_BAIRRO_LO",
        "NU_CEP_LO",
    }
)


class ParseError(Exception):
    """Linha de aparência de título de bloco que nenhum padrão conhecido reconhece."""


@dataclass(frozen=True)
class Entrada:
    """Uma variável como o ``Leia-me`` de uma edição a descreve."""

    edicao: int
    codigo: str
    rotulo: str
    questao: str | None
    titulo: str
    subtitulo: str | None


# --- leitura do bruto -----------------------------------------------------------------


def _zip_da_edicao(bruto: Path, ano: int) -> zipfile.ZipFile | None:
    arquivos = sorted(bruto.glob(f"censo-educacao-superior-microdados_{ano}@*.zip"))
    return zipfile.ZipFile(arquivos[-1]) if arquivos else None


def _texto_do_pdf(z: zipfile.ZipFile, ano: int) -> str:
    """O texto do ``Leia-me`` da edição, com o leiaute de colunas preservado."""
    nomes = [
        n
        for n in z.namelist()
        if re.search(r"leia[-_ ]?me.*\.pdf$", n, re.IGNORECASE)
        and "nota informativa" not in n.lower()
    ]
    if len(nomes) != 1:
        raise SystemExit(f"Censo {ano}: Leia-me em PDF: {nomes}")
    with tempfile.TemporaryDirectory() as tmp:
        pdf = Path(tmp) / "leiame.pdf"
        pdf.write_bytes(z.read(nomes[0]))
        saida = subprocess.run(
            ["pdftotext", "-layout", str(pdf), "-"],
            check=True,
            capture_output=True,
            text=True,
        )
    return saida.stdout


def _corrigir(texto: str) -> str:
    for errado, certo in TEXTOS:
        texto = texto.replace(errado, certo)
    return re.sub(r"\s+", " ", texto).strip()


def _rotulo_da_linha(rotulo: str) -> str:
    """O rótulo sem as categorias que o PDF escreve na mesma linha (``S Sim``)."""
    partes = re.split(r"\s{2,}", rotulo.strip())
    mantidas = [partes[0]]
    for parte in partes[1:]:
        if not re.fullmatch(r"[A-Za-z0-9]{1,3}\s+\S.{0,40}", parte):
            mantidas.append(parte)
    return _corrigir(" ".join(mantidas))


# --- blocos ---------------------------------------------------------------------------


def _questao(texto: str) -> tuple[str | None, str]:
    """``(questão normalizada, texto sem ela)`` pela última questão do título."""
    achadas = list(_QUESTAO.finditer(texto))
    if not achadas:
        return None, texto
    m = achadas[-1]
    if m["b"]:  # ``Q(54.A3)``: o número está dentro dos parênteses
        return "Q" + m["b"].upper(), texto[: m.start()] + " " + texto[m.end() :]
    bruto = re.sub(r"\s+", "", m["a"])
    if bruto[:5].lower() == "campo":
        questao = "Campo " + bruto[5:]
    elif bruto[:5].lower() == "bloco":
        questao = "Bloco " + bruto[5:]
    else:
        questao = (
            bruto.upper() if bruto[:2].upper() == "QC" else "Q" + bruto[1:].upper()
        )
    sem = texto[: m.start()] + " " + texto[m.end() :]
    return questao, sem


def _limpar_titulo(texto: str) -> str:
    texto = _corrigir(texto)
    texto = re.sub(r"\s+([,.;)])", r"\1", texto)
    return texto.strip(" -–.;,")


@dataclass
class _Bloco:
    questao: str | None = None
    titulo: str = ""
    subtitulo: str | None = None


def _lateral(texto: str, recuo: int) -> bool:
    """Linha das colunas de categoria ou subtítulo centralizado, à direita."""
    return recuo >= _LEAD_LATERAL and len(texto) < _TITULO_LONGO - 10


def _categoria(texto: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9]{1,3}\s+\S.{0,40}", texto))


def _e_subtitulo_conhecido(texto: str) -> bool:
    return _SEMESTRE.match(texto) is not None or any(
        p.match(texto) for p in SUBTITULOS_CONHECIDOS
    )


def _subtitulos(textos: list[str], edicao: int) -> str | None:
    """O subtítulo do bloco pelos textos curtos depois do título; falha se não conhece.

    Cabeçalho de seção do arquivo (``RECEITAS``, ``INFRAESTRUTURA``) não é subtítulo:
    vale para as perguntas de uma seção inteira e não muda o contexto de nenhuma.
    """
    achados: list[str] = []
    for texto in textos:
        limpo = _corrigir(texto)
        if any(p.match(limpo) for p in SECOES_DO_ARQUIVO):
            continue
        if len(limpo) > _TITULO_LONGO or not _e_subtitulo_conhecido(limpo):
            raise ParseError(
                f"Censo {edicao}: texto sem cabeçalho de tabela que não é título, "
                f"subtítulo nem seção conhecidos: {limpo[:200]!r}"
            )
        achados.append(limpo)
    return " - ".join(achados) if achados else None


def _fechar_intervalo(
    linhas: list[tuple[str, int, bool]],
    bloco: _Bloco,
    edicao: int,
    tem_cabecalho: bool,
) -> None:
    """Atualiza o bloco com o texto entre duas variáveis, ou falha se não o entende.

    ``linhas`` traz, de cada linha, o texto, o recuo e se ela vem depois do cabeçalho
    da tabela. O título vai até a última linha com a questão (o título quebra com o
    cabeçalho no meio); sem questão, são as linhas de antes do cabeçalho. O que vem
    depois do título é subtítulo ou seção, nunca parte do título.
    """
    textos: list[tuple[str, bool]] = []
    laterais: list[str] = []
    arquivo = False
    for texto, recuo, depois in linhas:
        if _VARIAVEL_COLADA.search(texto) or _CODIGO_SOLTO.match(texto):
            continue
        if _ARQUIVO.search(texto):
            # título de arquivo: o bloco anterior acaba e o que veio antes dele no
            # intervalo (fragmentos do próprio título do arquivo) não é título de bloco
            arquivo = True
            textos = []
        elif _QUESTAO.search(texto):
            textos.append((texto, depois))
        elif (
            _SEMESTRE.match(texto)
            or _lateral(texto, recuo)
            or (_categoria(texto) and recuo >= 20)
        ):
            laterais.append(texto)
        else:
            textos.append((texto, depois))
    if arquivo:
        bloco.questao, bloco.titulo, bloco.subtitulo = None, "", None
        # quebra do título do arquivo (``em 2000.``): curta e sem questão
        while (
            textos
            and len(textos[0][0]) < _FRAGMENTO
            and not _QUESTAO.search(textos[0][0])
        ):
            textos.pop(0)
        if not any(_QUESTAO.search(t) for t, _ in textos):
            textos = []
    com_questao = [i for i, (t, _) in enumerate(textos) if _QUESTAO.search(t)]
    if com_questao:
        fim = com_questao[-1] + 1
    elif tem_cabecalho:
        fim = sum(1 for _, depois in textos if not depois)
    else:
        junto = _limpar_titulo(" ".join(t for t, _ in textos))
        fim = len(textos) if any(p.search(junto) for p in TITULOS_SEM_QUESTAO) else 0
    titulo, restante = textos[:fim], [t for t, _ in textos[fim:]]
    if titulo:
        _aplicar_titulo(" ".join(t for t, _ in titulo), bloco, edicao)
    candidatos = restante + [t for t in laterais if _SEMESTRE.match(t) or t.isupper()]
    novo = _subtitulos(candidatos, edicao)
    if novo is not None:
        bloco.subtitulo = novo


def _aplicar_titulo(cru: str, bloco: _Bloco, edicao: int) -> None:
    questao, resto = _questao(cru)
    titulo = _limpar_titulo(resto)
    if questao is not None:
        bloco.questao, bloco.titulo, bloco.subtitulo = questao, titulo, None
    elif any(p.search(titulo) for p in TITULOS_SEM_QUESTAO):
        bloco.questao, bloco.titulo, bloco.subtitulo = None, titulo, None
    else:
        raise ParseError(
            f"Censo {edicao}: linha que parece título de bloco e não casa com nenhum "
            f"padrão conhecido: {titulo[:200]!r}"
        )
    if re.search(r"Dicion|Microdados do Censo|Variáveis categ|Nome da var", titulo):
        raise ParseError(f"Censo {edicao}: cabeçalho de página no título: {titulo!r}")


def parse_leiame(texto: str, edicao: int) -> list[Entrada]:
    """Variáveis do dicionário do ``Leia-me``, com o bloco em que cada uma está.

    Raises:
        ParseError: Há texto de aparência de título que nenhum padrão conhecido
            reconhece (o bloco seguinte herdaria o título do anterior).
    """
    inicio = re.search(r"(?m)^\s*DICION[ÁA]RIO DAS VARI[ÁA]VEIS\s*$", texto)
    if inicio is None:
        raise ParseError(f"Censo {edicao}: sem o título DICIONÁRIO DAS VARIÁVEIS")
    fim = re.search(r"(?m)^\s*QUESTION[ÁA]RIOS?\b", texto[inicio.end() :])
    if fim is None:
        raise ParseError(
            f"Censo {edicao}: sem o título QUESTIONÁRIO(S) depois do dicionário"
        )
    texto = texto[inicio.start() : inicio.end() + fim.start()]
    entradas: list[Entrada] = []
    bloco = _Bloco()
    intervalo: list[tuple[str, int, bool]] = []
    tem_cabecalho = False
    for linha in texto.splitlines():
        if not linha.strip():
            continue
        m = _VARIAVEL.match(linha)
        if m is None:
            if _CABECALHO.search(linha):
                tem_cabecalho = True
            else:
                intervalo.append(
                    (
                        re.sub(r"\s+", " ", linha.strip()),
                        len(linha) - len(linha.lstrip()),
                        tem_cabecalho,
                    )
                )
            continue
        _fechar_intervalo(intervalo, bloco, edicao, tem_cabecalho)
        intervalo, tem_cabecalho = [], False
        entradas.append(
            Entrada(
                edicao,
                m["cod"].upper(),
                _rotulo_da_linha(m["rotulo"]),
                bloco.questao,
                bloco.titulo,
                bloco.subtitulo,
            )
        )
    _conferir_subtitulos(entradas, edicao)
    return entradas


def _conferir_subtitulos(entradas: list[Entrada], edicao: int) -> None:
    """Falha se um subtítulo da edição aparece no fim do título de um bloco.

    Foi assim que ``REEMBOLSÁVEL`` e ``Atendimento ao Público...`` ficavam no fim do
    título e, na mesma descrição, ao lado de ``NÃO REEMBOLSÁVEL`` e ``Serviço
    Eventual``: o subtítulo que abre uma seção não pode grudar no título.
    """
    subs = {
        _forma(e.subtitulo, edicao)
        for e in entradas
        if e.subtitulo and not _SEMESTRE.match(e.subtitulo)
    }
    subs = {s for s in subs if len(s) >= 6}
    for e in entradas:
        titulo = _forma(e.titulo, edicao)
        for sub in subs:
            if titulo.endswith(sub):
                raise ParseError(
                    f"Censo {edicao}: o subtítulo {sub!r} está no fim do título de "
                    f"{e.codigo}: {e.titulo!r}"
                )


# --- descrição ------------------------------------------------------------------------


def _sem_acento(texto: str) -> str:
    nfkd = unicodedata.normalize("NFKD", texto.lower())
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def _com_ano_generico(texto: str, ano: int) -> str:
    texto = re.sub(rf"(?<!\d){ano}(?!\d)", "AAAA", texto)
    return re.sub(rf"(?<!\d){ano - 1}(?!\d)", "AAAA-1", texto)


def _forma(texto: str, ano: int) -> str:
    """Texto normalizado para comparar: grafia, pontuação e ano da edição iguais."""
    texto = _sem_acento(_com_ano_generico(texto, ano))
    texto = re.sub(r"[\W_]+", " ", texto).strip()
    for padrao, troca in EQUIVALENCIAS:
        texto = re.sub(padrao, troca, texto)
    return texto


def _rotulo_das_edicoes(anos: list[int]) -> str:
    anos = sorted(set(anos))
    if len(anos) == 1:
        return str(anos[0])
    if anos == list(range(anos[0], anos[-1] + 1)) and len(anos) > 2:
        return f"{anos[0]} a {anos[-1]}"
    return ", ".join(map(str, anos[:-1])) + f" e {anos[-1]}"


def _subtitulo_mostrado(e: Entrada) -> str:
    """O subtítulo que a descrição mostra: o que o rótulo já não diz."""
    sub = e.subtitulo or ""
    if sub and _forma(sub, e.edicao) in _forma(e.rotulo, e.edicao):
        return ""
    return sub


def _contexto(e: Entrada) -> tuple[str, str, str]:
    return (
        _forma(e.rotulo, e.edicao),
        _forma(e.titulo, e.edicao),
        _forma(_subtitulo_mostrado(e), e.edicao),
    )


def _grupos(entradas: list[Entrada]) -> list[list[Entrada]]:
    """Agrupa as entradas de mesmo contexto, na ordem da primeira edição de cada uma."""
    por_contexto: dict[tuple[str, str, str], list[Entrada]] = {}
    for e in sorted(entradas, key=lambda e: e.edicao):
        por_contexto.setdefault(_contexto(e), []).append(e)
    return list(por_contexto.values())


def _questoes(grupo: list[Entrada]) -> str | None:
    """``Q50 (2001 a 2006) ou Q09 (2007 e 2008)``, ou só a questão, se for uma."""
    por_questao: dict[str, list[int]] = {}
    for e in grupo:
        if e.questao:
            por_questao.setdefault(e.questao, []).append(e.edicao)
    if not por_questao:
        return None
    if len(por_questao) == 1:
        return next(iter(por_questao))
    return " ou ".join(
        f"{q} ({_rotulo_das_edicoes(a)})" for q, a in por_questao.items()
    )


def _frase(grupo: list[Entrada], generico: bool) -> str:
    """``Rótulo. Questão Q05, 1º Semestre: título do bloco.``"""
    e = grupo[-1]
    rotulo, titulo, subtitulo = e.rotulo, e.titulo, _subtitulo_mostrado(e)
    if generico:
        rotulo = _com_ano_generico(rotulo, e.edicao)
        titulo = _com_ano_generico(titulo, e.edicao)
        subtitulo = _com_ano_generico(subtitulo, e.edicao)
    rotulo = rotulo.rstrip(" .;,")
    rotulo = rotulo[:1].upper() + rotulo[1:]
    contexto = []
    questao = _questoes(grupo)
    if questao:
        contexto.append(
            questao if questao.startswith(("Campo", "Bloco")) else f"Questão {questao}"
        )
    if subtitulo:
        contexto.append(subtitulo)
    cabeca = ", ".join(contexto)
    titulo = titulo.rstrip(" .;,")
    if cabeca and titulo:
        return f"{rotulo}. {cabeca}: {titulo}."
    if cabeca or titulo:
        return f"{rotulo}. {cabeca or titulo}."
    return f"{rotulo}."


def descricao(entradas: list[Entrada]) -> str | None:
    """Descrição pelo que as edições dizem da coluna; ``None`` sem contexto seguro."""
    if any(not e.titulo for e in entradas):
        return None
    edicoes = sorted({e.edicao for e in entradas})
    generico = len(edicoes) > 1
    grupos = _grupos(entradas)
    textos = [(sorted({e.edicao for e in g}), _frase(g, generico)) for g in grupos]
    textos.sort(key=lambda t: t[0][0])
    if len(textos) == 1:
        texto = textos[0][1]
    else:
        partes = [f"{_rotulo_das_edicoes(a)}: {t}" for a, t in textos]
        texto = "O contexto muda entre as edições. " + " ".join(partes)
    if _repetidas(entradas):
        texto += " O dicionário de uma edição lista este código mais de uma vez."
    if "AAAA" in texto:
        texto += " AAAA é o ano da edição."
    return texto


def _repetidas(entradas: list[Entrada]) -> set[int]:
    """Edições em que o dicionário lista o mesmo código mais de uma vez."""
    vistas: dict[int, int] = defaultdict(int)
    for e in entradas:
        vistas[e.edicao] += 1
    return {a for a, n in vistas.items() if n > 1}


# --- dicionários em XLSX (2009 em diante) ---------------------------------------------


def _tabelas_do_xlsx(z: zipfile.ZipFile) -> dict[str, tuple[str, str]]:
    """Código -> (aba, descrição) do dicionário da edição."""
    nomes = [
        n
        for n in z.namelist()
        if re.search(r"dicion.rio.*\.xlsx$", n, re.IGNORECASE) and "~$" not in n
    ]
    if len(nomes) != 1:
        return {}
    livro = fastexcel.read_excel(z.read(nomes[0]))
    achados: dict[str, tuple[str, str]] = {}
    for aba in livro.sheet_names:
        linhas = livro.load_sheet(aba, header_row=None, dtypes="string").to_polars()
        for linha in linhas.rows():
            for i, celula in enumerate(linha[:3]):
                if celula and re.fullmatch(r"[A-Z][A-Z0-9_]{3,}", celula.strip()):
                    desc = linha[i + 1] if i + 1 < len(linha) else None
                    if desc:
                        achados.setdefault(celula.strip(), (aba, _corrigir(desc)))
    return achados


def descricao_do_xlsx(codigo: str, bruto: Path) -> str | None:
    """Descrição de uma coluna sem ``Leia-me``: texto do dicionário e a tabela."""
    por_edicao: dict[int, tuple[str, str]] = {}
    for ano in EDICOES_XLSX:
        z = _zip_da_edicao(bruto, ano)
        if z is not None:
            with z:
                achado = _tabelas_do_xlsx(z).get(codigo)
            if achado:
                por_edicao[ano] = achado
    if not por_edicao:
        return None
    aba, texto = por_edicao[max(por_edicao)]
    anos = sorted(por_edicao)
    edicoes = (
        f"edição de {anos[0]}"
        if len(anos) == 1
        else f"edições {_rotulo_das_edicoes(anos)}"
    )
    tabela = aba.replace("_", " ")
    return f"{texto.rstrip(' .')}. Tabela do dicionário: {tabela} ({edicoes})."


# --- contrato -------------------------------------------------------------------------


def ler_entradas(bruto: Path) -> dict[str, list[Entrada]]:
    """Entradas do ``Leia-me`` de 1995 a 2008, por código da fonte (maiúsculas)."""
    if shutil.which("pdftotext") is None:
        raise SystemExit("falta o pdftotext (poppler)")
    por_codigo: dict[str, list[Entrada]] = defaultdict(list)
    for ano in EDICOES_PDF:
        z = _zip_da_edicao(bruto, ano)
        if z is None:
            raise SystemExit(f"sem o ZIP do Censo {ano} em {bruto}")
        with z:
            for e in parse_leiame(_texto_do_pdf(z, ano), ano):
                por_codigo[e.codigo].append(e)
    return por_codigo


_BLOCO = re.compile(r"(?m)^\[\[coluna\]\]\n")
_NOME = re.compile(r'(?m)^nome = "([^"]+)"$')
_FONTE = re.compile(r"(?m)^nome_na_fonte = \[(.*)\]$")
_DESCRICAO = re.compile(r'(?m)^descricao = ("(?:[^"\\]|\\.)*")$')


def reescrever(texto: str, novas: dict[str, str]) -> tuple[str, int]:
    """O contrato com a ``descricao`` trocada nas colunas de ``novas``."""
    partes = _BLOCO.split(texto)
    mudou = 0
    for i, parte in enumerate(partes[1:], start=1):
        nome = _NOME.search(parte)
        if nome is None or nome[1] not in novas:
            continue
        nova = f"descricao = {json.dumps(novas[nome[1]], ensure_ascii=False)}"
        trocada = _DESCRICAO.sub(lambda _m, nova=nova: nova, parte, count=1)
        if trocada != parte:
            mudou += 1
        partes[i] = trocada
    return "[[coluna]]\n".join(partes), mudou


def descricoes_novas(
    texto: str, por_codigo: dict[str, list[Entrada]], bruto: Path
) -> tuple[dict[str, str], list[str]]:
    """``(nome -> descrição nova, nomes que ficam como estão sem contexto seguro)``."""
    colunas = tomllib.loads(texto)["coluna"]
    novas: dict[str, str] = {}
    sem_contexto: list[str] = []
    for c in colunas:
        entradas = [
            e for cod in c["nome_na_fonte"] for e in por_codigo.get(cod.upper(), [])
        ]
        codigo = c["nome_na_fonte"][0].upper()
        if c["descricao"] == SEM_DESCRICAO:
            continue
        if entradas and _CODIGO_NUMERICO.match(codigo):
            nova = descricao(entradas)
            if nova is None:
                sem_contexto.append(c["nome"])
            else:
                novas[c["nome"]] = nova
        elif codigo in AJUSTES:
            novas[c["nome"]] = " ".join(AJUSTES[codigo])
        elif codigo in COM_TABELA_DO_DICIONARIO:
            nova = descricao_do_xlsx(codigo, bruto)
            if nova:
                novas[c["nome"]] = nova
    return _distinguir(novas, colunas), sem_contexto


def _distinguir(
    novas: dict[str, str], colunas: list[dict[str, object]]
) -> dict[str, str]:
    """Aponta, nas colunas de descrição igual, a coluna que o dicionário não separa.

    O dicionário da fonte dá o mesmo rótulo e o mesmo bloco a códigos diferentes (a
    linha ``Outros`` da questão de cotas se repete com códigos novos, sem dizer qual é
    qual). A descrição fica fiel ao dicionário e diz com quais colunas ela coincide.
    """
    fonte = {str(c["nome"]): str(c["nome_na_fonte"][0]) for c in colunas}  # type: ignore[index]
    grupos: dict[str, list[str]] = defaultdict(list)
    for nome, texto in novas.items():
        grupos[texto].append(nome)
    saida = dict(novas)
    for texto, nomes in grupos.items():
        if len(nomes) < 2:
            continue
        for nome in nomes:
            outros = ", ".join(fonte[n] for n in nomes if n != nome)
            saida[nome] = (
                f"{texto} O dicionário da fonte dá o mesmo rótulo e o mesmo bloco a "
                f"{outros}."
            )
    return saida


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("bruto", type=Path, help="pasta do bruto do censo superior")
    ap.add_argument("--sem-gravar", action="store_true", help="não altera o contrato")
    args = ap.parse_args(argv)
    texto = CONTRATO.read_text(encoding="utf-8")
    novas, sem_contexto = descricoes_novas(texto, ler_entradas(args.bruto), args.bruto)
    resultado, mudou = reescrever(texto, novas)
    print(
        f"{len(novas)} colunas com descrição nova, {mudou} mudaram; "
        f"{len(sem_contexto)} ficam com a descrição anterior (sem contexto seguro)"
    )
    if not args.sem_gravar:
        CONTRATO.write_text(resultado, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
