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

- Coluna que está em mais de uma edição com o contexto igual: uma descrição só. Com
  contexto diferente (a mesma coluna é outra pergunta numa edição), a descrição
  lista o contexto de cada grupo de edições. Nos textos de mais de uma edição o ano da
  edição vira ``AAAA`` (e o anterior, ``AAAA-1``).
- Coluna sem entrada no ``Leia-me`` (de 2009 em diante, ou sem código) fica como está,
  salvo as que repetiam a descrição de outra: essas ganham a tabela do dicionário em
  XLSX (``AJUSTES``).
- ``Sem descrição no dicionário publicado pela fonte.`` fica como está.

Precisa do ``pdftotext`` (poppler) e do ``fastexcel`` (extra ``analysis``)::

    python scripts/gerar_descricoes_censo_superior.py <pasta do bruto do censo superior>
"""

from __future__ import annotations

import argparse
import difflib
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
EDICOES_PDF = range(1995, 2009)
#: Edições cujo dicionário é uma planilha.
EDICOES_XLSX = range(2009, 2026)

SEM_DESCRICAO = "Sem descrição no dicionário publicado pela fonte."
PARECIDO = 0.9

#: Linha de variável do dicionário: código, rótulo, posição inicial e tamanho (o tipo,
#: às vezes cortado pelo PDF, é opcional).
_VARIAVEL = re.compile(
    r"^\s*(?P<cod>[A-Za-z][A-Za-z0-9_]{1,24})\s{2,}(?P<rotulo>\S.*?)\s{2,}"
    r"(?P<ini>\d{1,6})\s+(?P<tam>\d{1,3})(?:\s+\S+)?\s*$"
)
#: Fim do título de um bloco: ``(Q05)``, ``(Q78-C)``, ``(Campo 19)``.
_QUESTAO = re.compile(
    r"\(\s*(?P<q>Q\s?\d+(?:\s*-\s*[A-Za-z0-9]+)?[A-Za-z]?|Campo\s*\d+[A-Za-z]?)\s*\)\s*$",
    re.IGNORECASE,
)
_CODIGO_NUMERICO = re.compile(r"^[CI]\d+(?:_[A-Za-z]+)?$", re.IGNORECASE)
#: Linhas do cabeçalho de página e da tabela que não são subtítulo.
_CABECALHO = re.compile(
    r"vari[aá]veis\s+categ|nome da vari|^\s*categoria|^\s*descri[cç][aã]o\s*$|"
    r"dicion[aá]rio|dados da educa|pasta\s*:|microdados do censo|^\s*\d+\s*$|"
    r"in[ií]cio|tamanho|^\s*[A-Za-z0-9]{1,2}\s{2,}\S|question[aá]rio|observa",
    re.IGNORECASE,
)
_SEMESTRE = re.compile(r"\d+º\s*semestre", re.IGNORECASE)
_SUBTITULO_MAX = 60

#: Erros de digitação do ``Leia-me`` que não valem ser repetidos na descrição.
TEXTOS = (
    ("Númerode", "Número de"),
    ("Váriáveis", "Variáveis"),
    ("Distribuíção", "Distribuição"),
    ("Instituíção", "Instituição"),
    ("Instituíções", "Instituições"),
    ("INSTITUÍÇÕES", "INSTITUIÇÕES"),
)

#: Colunas cujo dicionário repete a descrição de outra coluna: código da fonte ->
#: (texto que vale no lugar do dicionário, ressalva com a evidência).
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


def parse_leiame(texto: str, edicao: int) -> list[Entrada]:
    """Variáveis do dicionário do ``Leia-me``, com o bloco em que cada uma está."""
    entradas: list[Entrada] = []
    questao: str | None = None
    titulo = ""
    subtitulo: str | None = None
    anteriores: list[str] = []
    for linha in texto.splitlines():
        m = _VARIAVEL.match(linha)
        if m is not None:
            entradas.append(
                Entrada(
                    edicao,
                    m["cod"].upper(),
                    _corrigir(m["rotulo"]),
                    questao,
                    titulo,
                    subtitulo,
                )
            )
            anteriores = []
            continue
        corrida = linha.strip()
        if not corrida:
            anteriores = []
            continue
        fim = _QUESTAO.search(corrida)
        if fim is not None:
            partes = [*anteriores, corrida[: fim.start()]]
            titulo = _corrigir(" ".join(partes)).strip(" -–")
            questao = re.sub(r"\s+", " ", fim["q"]).upper()
            if questao.startswith("CAMPO"):
                questao = "Campo " + questao.split()[-1]
            subtitulo = None
            anteriores = []
            continue
        anteriores = [*anteriores, corrida][-3:]
        if titulo and _subtitulo(corrida):
            subtitulo = _corrigir(corrida)
    return entradas


def _subtitulo(linha: str) -> bool:
    """A linha, entre as variáveis de um bloco, que muda o contexto (semestre etc.)."""
    if len(linha) > _SUBTITULO_MAX or _CABECALHO.search(linha):
        return False
    return bool(_SEMESTRE.search(linha)) or linha.isupper() or "-" in linha


# --- descrição ------------------------------------------------------------------------


def _sem_acento(texto: str) -> str:
    nfkd = unicodedata.normalize("NFKD", texto.lower())
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def _com_ano_generico(texto: str, ano: int) -> str:
    texto = re.sub(rf"(?<!\d){ano}(?!\d)", "AAAA", texto)
    return re.sub(rf"(?<!\d){ano - 1}(?!\d)", "AAAA-1", texto)


def _chave(texto: str) -> str:
    return re.sub(r"[\W_]+", " ", _sem_acento(texto)).strip()


def _parecidos(a: str, b: str) -> bool:
    if re.findall(r"\d+", a) != re.findall(r"\d+", b):
        return False
    return difflib.SequenceMatcher(None, _chave(a), _chave(b)).ratio() >= PARECIDO


def _mesmo_contexto(a: Entrada, b: Entrada) -> bool:
    """Mesma questão, semestre, rótulo e título, a menos de grafia e do ano."""
    if a.questao != b.questao:
        return False
    if _chave(a.subtitulo or "") != _chave(b.subtitulo or ""):
        return False
    return all(
        _parecidos(_com_ano_generico(x, a.edicao), _com_ano_generico(y, b.edicao))
        for x, y in ((a.rotulo, b.rotulo), (a.titulo, b.titulo))
    )


def _rotulo_das_edicoes(anos: list[int]) -> str:
    anos = sorted(set(anos))
    if len(anos) == 1:
        return str(anos[0])
    if anos == list(range(anos[0], anos[-1] + 1)) and len(anos) > 2:
        return f"{anos[0]} a {anos[-1]}"
    return ", ".join(map(str, anos[:-1])) + f" e {anos[-1]}"


def _grupos(entradas: list[Entrada]) -> list[list[Entrada]]:
    """Agrupa as entradas de mesmo contexto, na ordem da primeira edição de cada uma."""
    grupos: list[list[Entrada]] = []
    for e in sorted(entradas, key=lambda e: e.edicao):
        for g in grupos:
            if _mesmo_contexto(g[-1], e):
                g.append(e)
                break
        else:
            grupos.append([e])
    return grupos


def _frase(e: Entrada, generico: bool) -> str:
    """``Rótulo. Questão Q05, 1º Semestre: título do bloco.``"""
    rotulo, titulo, subtitulo = e.rotulo, e.titulo, e.subtitulo or ""
    if generico:
        rotulo = _com_ano_generico(rotulo, e.edicao)
        titulo = _com_ano_generico(titulo, e.edicao)
        subtitulo = _com_ano_generico(subtitulo, e.edicao)
    rotulo = rotulo.rstrip(" .;,")
    rotulo = rotulo[:1].upper() + rotulo[1:]
    contexto = []
    if e.questao:
        contexto.append(
            e.questao if e.questao.startswith("Campo") else f"Questão {e.questao}"
        )
    if subtitulo and _chave(subtitulo) not in _chave(rotulo):
        contexto.append(subtitulo)
    cabeca = ", ".join(contexto)
    titulo = titulo.rstrip(" .;,")
    if cabeca and titulo:
        return f"{rotulo}. {cabeca}: {titulo}."
    if cabeca or titulo:
        return f"{rotulo}. {cabeca or titulo}."
    return f"{rotulo}."


def descricao(entradas: list[Entrada]) -> str:
    """Descrição da coluna a partir de tudo o que as edições dizem dela."""
    edicoes = sorted({e.edicao for e in entradas})
    generico = len(edicoes) > 1
    grupos = _grupos(entradas)
    # o texto de um grupo é o da edição mais recente dele
    textos = [(sorted({e.edicao for e in g}), _frase(g[-1], generico)) for g in grupos]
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
) -> dict[str, str]:
    """``nome`` da coluna -> descrição nova, nas colunas que o dicionário descreve."""
    colunas = tomllib.loads(texto)["coluna"]
    repetidas = _descricoes_repetidas(colunas)
    novas: dict[str, str] = {}
    for c in colunas:
        entradas = [
            e for cod in c["nome_na_fonte"] for e in por_codigo.get(cod.upper(), [])
        ]
        codigo = c["nome_na_fonte"][0].upper()
        if entradas and _CODIGO_NUMERICO.match(codigo):
            novas[c["nome"]] = descricao(entradas)
        elif c["descricao"] in repetidas:
            novas[c["nome"]] = _ajuste(c, entradas, codigo, bruto)
    return _distinguir({n: d for n, d in novas.items() if d}, colunas)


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


def _ajuste(
    c: dict[str, object], entradas: list[Entrada], codigo: str, bruto: Path
) -> str:
    if codigo in AJUSTES:
        texto, ressalva = AJUSTES[codigo]
        return f"{texto} {ressalva}"
    if entradas:
        return descricao(entradas)
    return descricao_do_xlsx(codigo, bruto) or str(c["descricao"])


def _descricoes_repetidas(colunas: list[dict[str, object]]) -> set[str]:
    contagem: dict[str, int] = defaultdict(int)
    for c in colunas:
        contagem[str(c["descricao"])] += 1
    return {d for d, n in contagem.items() if n > 1 and d != SEM_DESCRICAO}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("bruto", type=Path, help="pasta do bruto do censo superior")
    ap.add_argument("--sem-gravar", action="store_true", help="não altera o contrato")
    args = ap.parse_args(argv)
    texto = CONTRATO.read_text(encoding="utf-8")
    novas = descricoes_novas(texto, ler_entradas(args.bruto), args.bruto)
    resultado, mudou = reescrever(texto, novas)
    print(f"{len(novas)} colunas com descrição nova, {mudou} mudaram")
    if not args.sem_gravar:
        CONTRATO.write_text(resultado, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
