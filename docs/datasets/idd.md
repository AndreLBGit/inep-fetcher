---
dataset:
  id: idd
  fonte: inep
  titulo: IDD — microdados do Indicador da Diferença entre os Desempenhos Observado e Esperado
  resumo: Microdados por estudante concluinte usados no cálculo do IDD (valor agregado dos cursos de graduação), nas edições de 2014 a 2019 e de 2021 a 2023.
  orgao: Instituto Nacional de Estudos e Pesquisas Educacionais Anísio Teixeira (Inep)
  pagina_oficial: https://www.gov.br/inep/pt-br/acesso-a-informacao/dados-abertos/microdados/idd
  licenca: Não informada especificamente para este conjunto; o portal do Inep declara que todo o conteúdo do site está sob a licença Creative Commons Atribuição-SemDerivações 3.0 Não Adaptada (conferido em 2026-11-15).
  periodicidade: anual, acompanhando o ciclo do Enade; o lake tem as edições de 2014 a 2019 e de 2021 a 2023 (o Inep não publica a de 2020)
  cobertura:
    inicio: '2014'
    fim: '2023'
  unidade: um estudante concluinte participante do Enade, com o curso e a instituição em que se graduaria
  granularidade:
    espacial: curso de graduação, com código do curso e da IES (e-Mec) e município de funcionamento do curso
    temporal: ano do Enade da edição
  formato_bruto: 7z (2014 a 2019) ou ZIP (2021 a 2023; o de 2022 é, na verdade, um arquivo RAR com extensão .zip) por edição, com a documentação (manual do usuário e dicionário em xls, xlsx ou ods) e um CSV ou TXT com ponto e vírgula
  lake:
    estado: convertido
    particoes:
    - ano
    chave: []
    colunas: 21
  unidades_de_medida:
    nota_bruta_geral: pontos (0 a 100)
    nota_enem_ciencias_natureza: pontos na escala do Enem
    nota_enem_ciencias_humanas: pontos na escala do Enem
    nota_enem_linguagens_codigos: pontos na escala do Enem
    nota_enem_matematica: pontos na escala do Enem
  dados_pessoais:
  - coluna: nota_bruta_geral
    categoria: nota individual do estudante no Enade
  - coluna: nota_enem_ciencias_natureza
    categoria: nota individual do estudante no Enem
  - coluna: nota_enem_ciencias_humanas
    categoria: nota individual do estudante no Enem
  - coluna: nota_enem_linguagens_codigos
    categoria: nota individual do estudante no Enem
  - coluna: nota_enem_matematica
    categoria: nota individual do estudante no Enem
  - coluna: ano_inicio_graduacao
    categoria: trajetória individual do estudante (ano de início da graduação e ano do Enem)
  - coluna: ano_enem
    categoria: trajetória individual do estudante (ano de início da graduação e ano do Enem)
  - coluna: codigo_municipio_ibge
    categoria: município de funcionamento do curso do estudante
  eras:
  - desde: '2014'
    mudanca: 'primeira edição no lake: CSV com 18 colunas, cabeçalho em minúsculas e entre aspas, com o código da UF e da região do curso (`co_uf_curso`, `co_regiao_curso`) e o ano do Enem em `id_enem`; só concluintes, e o tipo de inscrição vem como 0'
  - desde: '2015'
    mudanca: 'cabeçalho `co_categad`, `co_orgacad`, `co_munic` e `ano_enem`; entra `co_modalidade`; decimais com ponto'
  - desde: '2016'
    mudanca: 'cabeçalho em maiúsculas, o ano de início da graduação em `NU_ANO_INICIO_GRADUACAO` e decimais com vírgula'
  - desde: '2017'
    mudanca: 'entram `IN_REGULAR` e `TP_INSCRICAO_ADM`; o tipo de inscrição passa a ser 1 (concluinte), a categoria administrativa muda de esquema de códigos (1 a 7) e as notas do Enem passam a `VL_NOTA_ENEM_*`'
  - desde: '2018'
    mudanca: 'as notas do Enem voltam a `ENEM_NT_*` e os decimais voltam a vir com vírgula'
  - desde: '2019'
    mudanca: 'as notas do Enem passam a `VL_NT_ENEM_*`, com decimais com ponto, e o arquivo traz, antes de `NU_ANO`, uma coluna sem nome com o número de ordem da linha'
  - desde: '2021'
    mudanca: 'primeira edição no lake: concluintes das licenciaturas e de bacharelados e tecnológicos avaliados no Enade de 2021 (30 áreas); inclui um arquivo TXT com cabeçalho entre aspas'
  - desde: '2022'
    mudanca: áreas de gestão e negócios do ciclo do Enade (26 áreas); o pacote foi reeditado em 2024 (arquivo `_v2`, versão corrigida em 20/08/2024 por adequação a nova metodologia)
  - desde: '2023'
    mudanca: áreas de saúde, engenharias e agrárias do ciclo do Enade (28 áreas); a coluna `ano_inicio_graduacao` passa a `ano_inicio_graduacao`; surge o código 8 (comunitária/confessional) em `codigo_categoria_administrativa`
  revisado_em: '2026-12-27'
  versao_fetcher: 0.7.1
---

# IDD — microdados do Indicador da Diferença entre os Desempenhos Observado e Esperado

## Resumo

Microdados do Indicador da Diferença entre os Desempenhos Observado e Esperado (IDD), o indicador com que o Inep mede o valor agregado pelo curso de graduação ao desenvolvimento dos concluintes, comparando o desempenho no Enade com o desempenho esperado a partir do desempenho do mesmo estudante no Enem. Cada edição acompanha o ciclo do Enade e cobre só as áreas avaliadas naquele ano. O arquivo traz, por estudante concluinte, o curso e a instituição, a nota bruta no Enade e as notas das quatro provas objetivas do Enem do ano selecionado; o indicador do curso não vem no arquivo, e sim a base para calculá-lo.

## Ficha técnica

<!-- gerado:ficha -->

| Campo | Valor |
|---|---|
| Dataset | `inep/idd` |
| Órgão | Instituto Nacional de Estudos e Pesquisas Educacionais Anísio Teixeira (Inep) |
| Página oficial | https://www.gov.br/inep/pt-br/acesso-a-informacao/dados-abertos/microdados/idd |
| Licença | Não informada especificamente para este conjunto; o portal do Inep declara que todo o conteúdo do site está sob a licença Creative Commons Atribuição-SemDerivações 3.0 Não Adaptada (conferido em 2026-11-15). |
| Periodicidade | anual, acompanhando o ciclo do Enade; o lake tem as edições de 2014 a 2019 e de 2021 a 2023 (o Inep não publica a de 2020) |
| Cobertura | 2014 a 2023 |
| Unidade (uma linha) | um estudante concluinte participante do Enade, com o curso e a instituição em que se graduaria |
| Granularidade | espacial: curso de graduação, com código do curso e da IES (e-Mec) e município de funcionamento do curso; temporal: ano do Enade da edição |
| Formato bruto | 7z (2014 a 2019) ou ZIP (2021 a 2023; o de 2022 é, na verdade, um arquivo RAR com extensão .zip) por edição, com a documentação (manual do usuário e dicionário em xls, xlsx ou ods) e um CSV ou TXT com ponto e vírgula |
| Estado no lake | convertido |
| Partições | `ano` |
| Chave | — |
| Colunas | 21 |
| Unidades de medida | `nota_bruta_geral`: pontos (0 a 100); `nota_enem_ciencias_natureza`: pontos na escala do Enem; `nota_enem_ciencias_humanas`: pontos na escala do Enem; `nota_enem_linguagens_codigos`: pontos na escala do Enem; `nota_enem_matematica`: pontos na escala do Enem |
| Dados pessoais | `nota_bruta_geral` (nota individual do estudante no Enade); `nota_enem_ciencias_natureza` (nota individual do estudante no Enem); `nota_enem_ciencias_humanas` (nota individual do estudante no Enem); `nota_enem_linguagens_codigos` (nota individual do estudante no Enem); `nota_enem_matematica` (nota individual do estudante no Enem); `ano_inicio_graduacao` (trajetória individual do estudante (ano de início da graduação e ano do Enem)); `ano_enem` (trajetória individual do estudante (ano de início da graduação e ano do Enem)); `codigo_municipio_ibge` (município de funcionamento do curso do estudante) |
| Eras | 2014: primeira edição no lake: CSV com 18 colunas, cabeçalho em minúsculas e entre aspas, com o código da UF e da região do curso (`co_uf_curso`, `co_regiao_curso`) e o ano do Enem em `id_enem`; só concluintes, e o tipo de inscrição vem como 0; 2015: cabeçalho `co_categad`, `co_orgacad`, `co_munic` e `ano_enem`; entra `co_modalidade`; decimais com ponto; 2016: cabeçalho em maiúsculas, o ano de início da graduação em `NU_ANO_INICIO_GRADUACAO` e decimais com vírgula; 2017: entram `IN_REGULAR` e `TP_INSCRICAO_ADM`; o tipo de inscrição passa a ser 1 (concluinte), a categoria administrativa muda de esquema de códigos (1 a 7) e as notas do Enem passam a `VL_NOTA_ENEM_*`; 2018: as notas do Enem voltam a `ENEM_NT_*` e os decimais voltam a vir com vírgula; 2019: as notas do Enem passam a `VL_NT_ENEM_*`, com decimais com ponto, e o arquivo traz, antes de `NU_ANO`, uma coluna sem nome com o número de ordem da linha; 2021: primeira edição no lake: concluintes das licenciaturas e de bacharelados e tecnológicos avaliados no Enade de 2021 (30 áreas); inclui um arquivo TXT com cabeçalho entre aspas; 2022: áreas de gestão e negócios do ciclo do Enade (26 áreas); o pacote foi reeditado em 2024 (arquivo `_v2`, versão corrigida em 20/08/2024 por adequação a nova metodologia); 2023: áreas de saúde, engenharias e agrárias do ciclo do Enade (28 áreas); a coluna `ano_inicio_graduacao` passa a `ano_inicio_graduacao`; surge o código 8 (comunitária/confessional) em `codigo_categoria_administrativa` |
| Revisado em | 2026-12-27 |
| Versão do fetcher | 0.7.1 |

## Origem e coleta

- O fetcher baixa `https://download.inep.gov.br/microdados/microdados_IDD_<ano>.zip` para 2021, 2022 e 2023 e `microdados_IDD_<ano>.7z` para 2014 a 2019 (o nome com `.zip` responde 404 nessas edições; HEAD de 2026-12-14: 7z de 1,8 a 4,8 MB, com a assinatura de um 7z). As seis edições de 2014 a 2019 foram convertidas por inteiro: um CSV (2014 a 2016) ou TXT (2017 a 2019) com ponto e vírgula por edição, com 155.971 (2014), 224.049 (2015), 131.129 (2016), 284.602 (2017), 297.269 (2018) e 291.326 (2019) linhas de dado, mais o dicionário (xls em 2014, xlsx nas demais), o manual e os programas de leitura. O Inep não lista edição de 2020.
- **2021:** ZIP de 4.085.569 bytes (modificado na fonte em 2022-09-12). Tem `1.LEIA-ME` (manual do usuário, dicionário em xlsx e ods) e `2.DADOS/MICRODADOS_IDD_2021_LGPD.txt` (16.612.726 bytes; 189.522 linhas de dados). O manual cita também uma nota técnica do cálculo do IDD, que não vem no ZIP.
- **2022:** a URL termina em `.zip`, mas o arquivo é um RAR (versão 5), com 3.942.384 bytes (modificado em 2024-08-20); `file` o identifica como "RAR archive data, v5" e um leitor de ZIP o recusa. Tem a mesma estrutura de pastas, com `MICRODADOS_IDD_2022_LGPD_v2.txt` (20.129.893 bytes; 235.891 linhas). O manual registra versão original de 02/04/2024 e versão corrigida de 20/08/2024, por adequação à nova metodologia.
- **2023:** ZIP de 4.296.066 bytes (modificado em 2025-04-11) com `MICRODADOS_IDD_2023_LGPD.txt` (21.551.851 bytes; 248.889 linhas).
- No bruto, os arquivos se chamam `idd/idd-microdados_<ano>@AAAAMMDD.zip`, em que o sufixo é a data de modificação na fonte. Contagens de linhas conferidas nos TXT da fonte em 2026-11-15; os arquivos usam CRLF e, em 2014 e 2021, o cabeçalho vem entre aspas.

## Conteúdo

- **Um arquivo de dados por edição**, com 17 a 20 colunas contando o ano (19 de 2017 em diante, e 20 em 2019, que traz a coluna do número de ordem da linha): dados da IES e do curso (`codigo_ies`, `codigo_categoria_administrativa`, `codigo_organizacao_academica`, `codigo_area_enquadramento_enade`, `codigo_curso`, `codigo_modalidade_ensino`, `codigo_municipio_ibge`) e dados do estudante (inscrição e presença, ano de início da graduação, nota no Enade e notas do Enem).
- **O IDD em si não vem no arquivo.** A coluna `nota_bruta_geral` é a nota bruta do estudante no Enade, e as quatro `enem_nt_*` são as notas do Enem do ano indicado em `ano_enem`; o desempenho esperado e o indicador do curso saem da metodologia descrita na nota técnica de cada edição (Nota Técnica nº 8/2022 para 2021, nº 29/2023 para 2022 e nº 7/2024 para 2023, citadas pelos manuais).
- **Quem entra.** Só estudantes concluintes (`codigo_tipo_inscricao` 1 de 2017 em diante e 0 em 2014 a 2016), com inscrição regular (`inscricao_regular` 1, de 2017 em diante) e presença com resultado válido (`codigo_presenca` 555), (nenhuma linha tem a nota do Enem em branco). Cada edição cobre as áreas do ciclo do Enade daquele ano, conforme os manuais: 2021, licenciaturas e bacharelados como Ciências Biológicas, Ciência da Computação, Ciências Sociais, Design, Educação Física, Filosofia, Geografia, História, Química e Sistemas de Informação, mais três tecnológicos de informática; 2022, bacharelados de negócios, direito, psicologia, jornalismo e áreas afins (Administração, Direito, Psicologia, Ciências Contábeis e Econômicas, entre outros) e tecnológicos de gestão e design; 2023, bacharelados da saúde, das engenharias e das ciências agrárias, arquitetura e tecnológicos da área.

Arquivos do lake por ano (conferido na conversão inteira das nove edições, 2026-12-27):

| Ano | Arquivos (colunas) |
|---|---|
| 2014 | `microdados_idd_2014` (18) |
| 2015 | `microdados_idd_2015` (17) |
| 2016 | `microdados_idd_2016` (17) |
| 2017 | `microdados_idd_2017` (19) |
| 2018 | `microdados_idd_2018` (19) |
| 2019 | `microdados_idd_2019` (20) |
| 2021 | `microdados_idd_lgpd` (19) |
| 2022 | `microdados_idd_lgpd_v2` (19) |
| 2023 | `microdados_idd_lgpd` (19) |

## Variáveis

As descrições e os códigos vêm do dicionário de variáveis (xlsx) de cada edição, que lista as mesmas 19 variáveis; a lista de áreas de `codigo_area_enquadramento_enade`, que muda por edição, está só no dicionário. O dicionário também traz uma planilha de municípios (código, nome e UF) que o lake não carrega.
As colunas `ano_inicio_graduacao` (2021 e 2022) e `ano_inicio_graduacao` (2023) são a mesma variável com nomes diferentes; veja a coluna *Período*.

| Coluna no lake | Na fonte | Tipo | Descrição | Unidade / códigos | Período |
|---|---|---|---|---|---|
| `ano` | `NU_ANO` | inteiro | Ano de realização do Enade da edição; é também a partição `ano` do lake. | — | — |
| `codigo_ies` | `CO_IES` | texto | Código da IES (e-Mec). | — | 2014 a 2023 |
| `codigo_categoria_administrativa` | `CO_CATEGAD` / `CO_CATAD` | texto | Código da categoria administrativa da IES. De 2017 em diante: 1. Pública Federal; 2. Pública Estadual; 3. Pública Municipal; 4. Privada com fins lucrativos; 5. Privada sem fins lucrativos; 7. Especial; 8. Comunitária/Confessional. Em 2014 a 2016 (cabeçalho CO_CATAD em 2014, CO_CATEGAD em 2015 e 2016) o dicionário da fonte usa outro esquema, de 13 códigos por edição: 93 = Pessoa Jurídica de Direito Público - Federal; 115 = Pessoa Jurídica de Direito Público - Estadual (definido nos dicionários de 2015 e 2016 e presente nos dados de 2015 e 2016); 116 = Pessoa Jurídica de Direito Público - Municipal; 118 = Pessoa Jurídica de Direito Privado - Com fins lucrativos - Sociedade Civil; 121 = Pessoa Jurídica de Direito Privado - Sem fins lucrativos - Fundação; 10001 = Pessoa Jurídica de Direito Público - Estadual; 10002 = Pessoa Jurídica de Direito Público - Federal; 10003 = Pessoa Jurídica de Direito Público - Municipal; 10004 = Pessoa Jurídica de Direito Privado - Com fins lucrativos - Associação de Utilidade Pública; 10005 = Privada com fins lucrativos; 10006 = Pessoa Jurídica de Direito Privado - Com fins lucrativos - Sociedade Mercantil ou Comercial; 10007 = Pessoa Jurídica de Direito Privado - Sem fins lucrativos - Associação de Utilidade Pública; 10008 = Privada sem fins lucrativos; 10009 = Pessoa Jurídica de Direito Privado - Sem fins lucrativos - Sociedade (10004 só aparece nos dados de 2014). A coluna guarda o código de cada edição. | — | 2014 a 2023 |
| `codigo_organizacao_academica` | `CO_ORGACAD` / `CO_ORGAC` | texto | Código da organização acadêmica da IES. Códigos: 10019 = Centro Federal de Educação Tecnológica; 10020 = Centro Universitário; 10022 = Faculdade; 10026 = Instituto Federal de Educação, Ciência e Tecnologia; 10028 = Universidade. | — | 2014 a 2023 |
| `codigo_area_enquadramento_enade` | `CO_GRUPO` | texto | Código da Área de enquadramento do curso no Enade. Códigos: 5 = Medicina Veterinária (Bacharelado); 6 = Odontologia (Bacharelado); 12 = Medicina (Bacharelado); 17 = Agronomia (Bacharelado); 19 = Farmácia (Bacharelado); 21 = Arquitetura E Urbanismo (Bacharelado); 23 = Enfermagem (Bacharelado); 27 = Fonoaudiologia (Bacharelado); 28 = Nutrição (Bacharelado); 36 = Fisioterapia (Bacharelado); 51 = Zootecnia (Bacharelado); demais códigos no dicionário da fonte. | — | 2014 a 2023 |
| `codigo_curso` | `CO_CURSO` | texto | Código do curso (e-Mec). | — | 2014 a 2023 |
| `codigo_modalidade_ensino` | `CO_MODALIDADE` | texto | Modalidade de Ensino. Códigos: 0 = EaD; 1 = Presencial. | — | 2015 a 2023 |
| `codigo_municipio_ibge` | `CO_MUNIC_CURSO` / `CO_MUNIC` | texto | Código IBGE (7 dígitos) do município de funcionamento do curso. | — | 2014 a 2023 |
| `codigo_tipo_inscricao` | `TP_INSCRICAO` | texto | Tipo de inscrição. De 2017 em diante: 1 = Concluinte. Em 2014 a 2016 o dicionário da fonte chama a coluna de indicador de concluinte ou ingressante (0 = Concluinte, 1 = Ingressante) e todos os registros trazem 0; a coluna guarda o código de cada edição, então 0 em 2014 a 2016 e 1 em 2017 em diante querem dizer concluinte. | — | 2014 a 2023 |
| `inscricao_regular` | `IN_REGULAR` | lógico | Indica se a inscrição do estudante é regular; na fonte o único valor é 1 (regular). | — | 2017 a 2023 |
| `codigo_origem_inscricao` | `TP_INSCRICAO_ADM` | texto | Tipo da origem da inscrição. Códigos: 0 = Tradicional; 2 = Administrativo. | — | 2017 a 2023 |
| `ano_inicio_graduacao` | `ANO_IN_GRAD` / `ANO_INICIO_GRAD` / `NU_ANO_INICIO_GRADUACAO` | inteiro | Ano de início da graduação. | — | 2014 a 2023 |
| `codigo_presenca` | `TP_PRES` | texto | Tipo de presença. Códigos: 555 = Presente com resultado válido. | — | 2014 a 2023 |
| `nota_bruta_geral` | `NT_GER` | número | Nota bruta da prova do Enade: média ponderada da formação geral (25%) e do componente específico (75%), de 0 a 100. | pontos (0 a 100) | 2014 a 2023 |
| `ano_enem` | `ANO_ENEM` / `ID_ENEM` | inteiro | Identificação do ano de Enem selecionado. | — | 2014 a 2023 |
| `nota_enem_ciencias_natureza` | `ENEM_NT_CN` / `VL_NOTA_ENEM_CN` / `VL_NT_ENEM_CN` | número | Nota da prova de Ciências da Natureza. | pontos na escala do Enem | 2014 a 2023 |
| `nota_enem_ciencias_humanas` | `ENEM_NT_CH` / `VL_NOTA_ENEM_CH` / `VL_NT_ENEM_CH` | número | Nota da prova de Ciências Humanas. | pontos na escala do Enem | 2014 a 2023 |
| `nota_enem_linguagens_codigos` | `ENEM_NT_LC` / `VL_NOTA_ENEM_LC` / `VL_NT_ENEM_LC` | número | Nota da prova de Linguagens e Códigos. | pontos na escala do Enem | 2014 a 2023 |
| `nota_enem_matematica` | `ENEM_NT_MT` / `VL_NOTA_ENEM_MT` / `VL_NT_ENEM_MT` | número | Nota da prova de Matemática. | pontos na escala do Enem | 2014 a 2023 |
| `codigo_uf_curso` | `CO_UF_CURSO` | texto | Código da UF de funcionamento do curso, no esquema de 2 dígitos do IBGE (11 = Rondônia, 28 = Sergipe, e assim por diante). Só a edição de 2014 traz a coluna. | — | 2014 |
| `codigo_regiao_curso` | `CO_REGIAO_CURSO` | texto | Código da região de funcionamento do curso. Códigos: 1 = Norte; 2 = Nordeste; 3 = Sudeste; 4 = Sul; 5 = Centro-Oeste. Só a edição de 2014 traz a coluna. | — | 2014 |
| `numero_linha_fonte` | `column00` | inteiro | Número de ordem da linha (1 a N) na primeira coluna do arquivo de 2019, a única sem nome no cabeçalho. Verificado nos 291.326 registros: é sequencial de 1 a N, sem repetição e na ordem do arquivo; provavelmente é o rótulo de linha deixado pela exportação, mas a fonte não documenta a coluna (o dicionário de 2019 não a lista). | — | 2019 |

## No lake

- **Parquet tipado, com nomes descritivos.** O conversor grava cada coluna com o tipo do contrato de colunas do dataset (`quantilica.schema_version` 2; texto, inteiros, decimais, datas e lógicos, sem coluna nula) e com o nome descritivo da primeira coluna da tabela *Variáveis*; a coluna *Na fonte* lista os nomes que a fonte usa (e o lake anterior, em texto, gravava em minúsculas). Códigos e identificadores seguem como texto, com os zeros à esquerda.
- Dataset `inep/idd`, particionado por `ano`; um Parquet por edição, no padrão `idd-microdados_<ano>__microdados_idd_<ano>_lgpd[_v2].parquet`.
- Todas as colunas são texto (o DuckDB lê o TXT sem inferir tipos); os nomes saem normalizados (minúsculas). O cabeçalho de 2021 chega sem aspas no lake.
- A coluna `ano` é a edição, tirada do nome do arquivo; `ano` é o ano de realização do Enade dentro do dado.

## Cuidados de uso

- **Uma coluna muda de nome em 2023.** `ano_inicio_graduacao` (2021 e 2022) vira `ano_inicio_graduacao` (2023) no arquivo, enquanto o dicionário de 2023 ainda a chama `ANO_IN_GRAD`. Ao empilhar as edições, una por nome com `union_by_name` e junte as duas colunas (`coalesce`); sem isso, cada edição fica com a coluna da outra vazia.
- **O conjunto de cursos muda por edição.** Só entram as áreas avaliadas no Enade daquele ano, de modo que as edições não são comparáveis entre si por área; o `codigo_area_enquadramento_enade` também troca de lista (30, 26 e 28 códigos). Não compare 2021, 2022 e 2023 como uma série.
- **Colunas sem variação.** `codigo_tipo_inscricao` vale 0 em 2014 a 2016 e 1 de 2017 em diante, `inscricao_regular` vale 1 (de 2017 em diante) e `codigo_presenca` vale 555 em todas as linhas de todas as edições (conferido nos arquivos da fonte); `codigo_origem_inscricao` vale 0 em quase todas as linhas e 2 em 27 linhas de 2021 e em 2 de 2022 (em 2023 só há 0).
- **Códigos que mudam entre as edições.** Em 2014 a 2016 o tipo de inscrição é o indicador de concluinte ou ingressante do dicionário (0 = Concluinte) e a categoria administrativa usa um esquema de 13 códigos por edição (93, 115 em 2015 e 2016, 116, 118, 121, 10001 a 10009; o 10004 só consta dos dados de 2014), diferente dos códigos 1 a 8 de 2017 em diante; a coluna guarda o código de cada edição.
- **Colunas de uma edição só.** `codigo_uf_curso` e `codigo_regiao_curso` existem só em 2014; `numero_linha_fonte` (número de ordem da linha, sem definição na fonte) existe só em 2019; `codigo_modalidade_ensino` não existe em 2014, e `inscricao_regular` e `codigo_origem_inscricao` só de 2017 em diante.
- **Decimais.** Os arquivos de 2016 e 2018 escrevem os decimais com vírgula (`64,5`) e os demais com ponto; o contrato aceita os dois.
- **Notas zero existem.** Há linhas com `nota_bruta_geral` igual a 0 (107 em 2021, 89 em 2022 e 37 em 2023) e com notas do Enem iguais a 0; os arquivos não têm valores ausentes, de modo que o zero é um valor lido da fonte.
- **A escala do Enem não é a da prova do Enade.** `nota_bruta_geral` vai de 0 a 100 (o máximo observado é 89,7 em 2021, 96,6 em 2022 e 99,0 em 2023); as notas do Enem estão na escala do Enem (máximo observado de 996,1 em 2021, 996,5 em 2022 e 1008,3 em 2023, em matemática).
- **A edição de 2022 foi substituída.** A versão corrigida de 20/08/2024 (arquivo `_v2`) mudou a metodologia; qualquer cópia anterior a essa data não é equivalente.
- **Download de 2022.** A URL termina em `.zip`, mas o conteúdo é RAR; um leitor de ZIP recusa o arquivo.
- **Não há identificador de estudante, mas cada linha é uma pessoa.** Nenhum identificador direto é publicado e o nome dos arquivos traz o sufixo `LGPD`, mas o conjunto de curso, município, ano de início da graduação, ano do Enem e notas caracteriza o estudante; evite recortes com poucos casos. Não há linhas duplicadas em nenhuma edição (conferido nos TXT da fonte).
- **Sem chave.** Nenhuma coluna ou combinação identifica o estudante, por isso a chave do dataset fica vazia.

## Exemplos

Nota média no Enade por categoria administrativa e modalidade, juntando as três edições (os arquivos de 2023 têm `ano_inicio_graduacao` onde os demais têm `ano_inicio_graduacao`; o `union_by_name` e o `coalesce` tratam a troca de nome):

```python
import duckdb

duckdb.sql("""
    SELECT ano, codigo_categoria_administrativa, codigo_modalidade_ensino, count(*) AS estudantes,
           round(avg(try_cast(nota_bruta_geral AS DOUBLE)), 1) AS media_enade,
           round(avg(try_cast(coalesce(ano_inicio_graduacao, ano_inicio_graduacao) AS INTEGER)), 1) AS ano_medio_de_inicio
    FROM read_parquet('lake/inep/idd/ano=*/*.parquet', union_by_name = true, hive_partitioning = true)
    GROUP BY ALL
    ORDER BY ano, codigo_categoria_administrativa, codigo_modalidade_ensino
""").show()
```

## Referências

- Microdados do IDD: https://www.gov.br/inep/pt-br/acesso-a-informacao/dados-abertos/microdados/idd
- Manual do usuário e dicionário de variáveis de cada edição, dentro de cada pacote em https://download.inep.gov.br/microdados/
