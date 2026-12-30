"""Gera no contrato do Enem as perguntas do questionário de 1998 a 2010, por época.

Ferramenta de manutenção (não faz parte do pacote). Lê, em cada ZIP anual do bruto, o
cabeçalho do CSV de microdados e o dicionário de variáveis (``.xlsx``), agrupa as
edições em épocas (``inep_fetcher.enem_epocas.EPOCAS``) e escreve, em
``src/inep_fetcher/contratos/enem.columns.toml``, uma coluna
``resposta_questao_<época>_<NNN>[_<SS>]`` por pergunta de cada época, com a descrição
tirada do dicionário da própria época. Troca as colunas antigas
(``resposta_questao_ate_2010_*``, ``resposta_questao_2001_*``, ``_2002_*``,
``_2001_2002_*`` e ``_2010_NN``) pelas novas e sobe a ``contract_version``.

Cada pergunta leva o enunciado e os códigos de resposta do dicionário. Numa época de
mais de uma edição (2005 a 2008) o enunciado e os códigos são os da última edição, e
os códigos que mudam de uma edição para outra (valores em reais, anos) aparecem uma
vez por edição. Pergunta sem entrada no dicionário diz que não há.

Com ``--comparar`` imprime, por par de edições vizinhas, quantas perguntas de mesmo
cabeçalho têm o mesmo enunciado: a evidência de que as épocas separam questionários
diferentes. Com ``--mapa-renomeacao`` grava o mapa das colunas antigas para as novas.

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

from inep_fetcher.enem_epocas import EPOCAS, nome_da_coluna, nome_na_fonte

CONTRATO = (
    Path(__file__).resolve().parents[1] / "src/inep_fetcher/contratos/enem.columns.toml"
)
VERSAO_DO_CONTRATO = 5

#: Colunas do contrato que este script gera: as perguntas por época
#: (``resposta_questao_<época>_...``, época de quatro dígitos) e as antigas de até 2010
#: (``resposta_questao_ate_2010_*``, ``_2001_*``, ``_2002_*``, ``_2001_2002_*``,
#: ``_2010_NN``). Rodar de novo troca todas pelas de agora. O questionário de 2011 em
#: diante (``resposta_questao_001``) não tem ano no nome e fica como está.
_GERADA = re.compile(r'^nome = "resposta_questao_(?:ate_2010|\d{4})_\d+(?:_\d+)*"$')
_PERGUNTA = re.compile(r"^Q(\d+)(?:_(\d+))?$", re.IGNORECASE)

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


@dataclass
class Edicao:
    """O que a edição traz: o cabeçalho das perguntas e o dicionário."""

    ano: int
    cabecalhos: list[str]
    dicionario: dict[str, Variavel]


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


def _cabecalho(z: zipfile.ZipFile, ano: int) -> list[str]:
    nome = _membro(z, ano, rf"dados/microdados_enem_{ano}\.csv$")
    with z.open(nome) as fh:
        linha = fh.readline().decode("latin-1").strip()
    return linha.split(";")


def _linhas_do_dicionario(z: zipfile.ZipFile, ano: int) -> list[tuple[str, ...]]:
    nome = _membro(z, ano, r"dicion.rio_microdados_enem_\d{4}\.xlsx$")
    livro = fastexcel.read_excel(z.read(nome))
    # a primeira aba é a do arquivo de microdados; as outras são a tabela de itens da
    # prova (2009 e 2010) e a lista de variáveis renomeadas (1999 e 2004)
    folha = livro.load_sheet(0, header_row=None, dtypes="string")
    return [tuple(c or "" for c in linha) for linha in folha.to_polars().rows()]


def _dicionario(z: zipfile.ZipFile, ano: int) -> dict[str, Variavel]:
    """Variáveis do dicionário, por nome (maiúsculas e minúsculas como na fonte).

    Nenhuma linha com nome de pergunta é descartada: ou abre uma variável, ou continua
    a anterior (a fonte repete o nome da pergunta na linha de um código que passou da
    quebra, ``Q19`` com a alternativa ``E`` em 2000), ou é um erro.
    """
    cabecalho: list[tuple[str, str, list[tuple[str, str]]]] = []
    for linha in _linhas_do_dicionario(z, ano):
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
            if not cabecalho or cabecalho[-1][0] != nome:
                raise SystemExit(
                    f"Enem {ano}: o dicionário repete {nome} fora do lugar, com "
                    f"alternativa {cat!r} e sem enunciado"
                )
            cabecalho[-1][2].append((_codigo(cat), _limpar(texto_cat)))
        elif _PERGUNTA.match(nome):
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


def ler_edicoes(bruto: Path) -> dict[int, Edicao]:
    edicoes = {}
    for ano in sorted(EPOCAS):
        with _zip_da_edicao(bruto, ano) as z:
            edicoes[ano] = Edicao(ano, _cabecalho(z, ano), _dicionario(z, ano))
    return edicoes


# --- agrupamento por época ------------------------------------------------------------


@dataclass
class PerguntaDaEpoca:
    """Uma pergunta (``Q<N>`` ou ``Q<N>_<M>``) de uma época e o que cada edição diz."""

    epoca: str
    numero: int
    item: int | None
    cabecalhos: dict[int, str]  # edição -> cabeçalho na fonte
    variaveis: dict[int, Variavel | None]  # edição -> dicionário (None: sem entrada)

    @property
    def coluna(self) -> str:
        return nome_da_coluna(self.epoca, self.numero, self.item)

    @property
    def fonte(self) -> str:
        return nome_na_fonte(next(iter(self.cabecalhos.values())), self.epoca)


def perguntas_por_epoca(edicoes: dict[int, Edicao]) -> list[PerguntaDaEpoca]:
    achadas: dict[tuple[str, int, int | None], PerguntaDaEpoca] = {}
    for ano, edicao in edicoes.items():
        epoca = EPOCAS[ano]
        for cabecalho in edicao.cabecalhos:
            m = _PERGUNTA.match(cabecalho)
            if m is None:
                continue
            item = int(m.group(2)) if m.group(2) else None
            chave = (epoca, int(m.group(1)), item)
            p = achadas.setdefault(
                chave, PerguntaDaEpoca(epoca, chave[1], item, {}, {})
            )
            p.cabecalhos[ano] = cabecalho
            p.variaveis[ano] = edicao.dicionario.get(cabecalho)
    for epoca in set(EPOCAS.values()):
        anos = [a for a, e in EPOCAS.items() if e == epoca]
        for p in achadas.values():
            if p.epoca == epoca and sorted(p.cabecalhos) != anos:
                raise SystemExit(
                    f"{p.coluna}: a pergunta não está em todas as edições da época "
                    f"({sorted(p.cabecalhos)} de {anos}); a época não é uma só"
                )
    return sorted(
        achadas.values(),
        key=lambda p: (p.epoca, p.numero, -1 if p.item is None else p.item),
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

#: Códigos que a detecção acusa e que foram conferidos: o texto muda de edição para
#: edição sem mudar o sentido. (coluna, código) -> o que muda. O que a detecção acusa e
#: não está aqui leva o alerta na descrição.
REVISTOS: dict[tuple[str, str], str] = {
    ("resposta_questao_2005_021", "G"): "o texto de 2008 sai truncado (``aulas )``)",
    (
        "resposta_questao_2005_074",
        "I",
    ): "faixa de anos de conclusão, que varia com a edição",
}


def _sem_valores_da_edicao(texto: str) -> str:
    return _ANO.sub("", _MONETARIO.sub("", texto))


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
    """``Edições 2005 a 2008.``"""
    anos = sorted(a for a, e in EPOCAS.items() if e == p.epoca)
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


def _colunas_antigas(
    cabecalho: str, ano: int, compartilhadas: set[tuple[int, int]]
) -> str:
    """Nome que a coluna do cabeçalho tinha no lake antes das épocas."""
    m = _PERGUNTA.match(cabecalho)
    assert m is not None
    numero = int(m.group(1))
    if m.group(2) is not None:
        item = int(m.group(2))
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
    edicoes: dict[int, Edicao], perguntas: list[PerguntaDaEpoca]
) -> dict[str, list[dict[str, object]]]:
    """Coluna antiga -> colunas novas (uma por época em que ela existia)."""
    compartilhadas = _subperguntas(edicoes[2001]) & _subperguntas(edicoes[2002])
    mapa: dict[str, list[dict[str, object]]] = defaultdict(list)
    for p in perguntas:
        for ano, cabecalho in p.cabecalhos.items():
            antiga = _colunas_antigas(cabecalho, ano, compartilhadas)
            mapa[antiga].append(
                {"edicao": ano, "cabecalho": cabecalho, "para": p.coluna}
            )
    return dict(mapa)


# --- comparação entre edições ---------------------------------------------------------


def comparar(edicoes: dict[int, Edicao]) -> None:
    """Perguntas de mesmo cabeçalho com o mesmo enunciado, em edições vizinhas."""
    print("edição A, edição B, cabeçalhos comuns, enunciado igual (a menos de grafia)")
    anos = sorted(edicoes)
    for a, b in zip(anos, anos[1:], strict=False):
        comuns = [
            c
            for c in edicoes[a].cabecalhos
            if _PERGUNTA.match(c) and c in edicoes[b].cabecalhos
        ]
        iguais = 0
        for c in comuns:
            va, vb = edicoes[a].dicionario.get(c), edicoes[b].dicionario.get(c)
            if va and vb and len(_variantes({a: va.enunciado, b: vb.enunciado})) == 1:
                iguais += 1
        print(f"{a}, {b}, {len(comuns)}, {iguais}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("bruto", type=Path, help="pasta do bruto do dataset enem")
    ap.add_argument("--mapa-renomeacao", type=Path, help="grava o mapa antigo -> novo")
    ap.add_argument("--comparar", action="store_true", help="imprime a comparação")
    ap.add_argument("--sem-gravar", action="store_true", help="não altera o contrato")
    args = ap.parse_args(argv)
    edicoes = ler_edicoes(args.bruto)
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
