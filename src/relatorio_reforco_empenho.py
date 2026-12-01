"""
Relatório de Reforço de Empenho / Anulação de Saldo de Empenho (Bolsas e Auxílios /
Contratos Contínuos).

Camada: regra de negócio de relatório — monta a tabela no formato usado pela PROPLAD para
pedidos de reforço OU anulação (cancelamento) de empenho, para os DOIS TIPOS de relatório
(pedido explícito posterior: mesmo modelo/mecânica do Reforço, só que para anular saldo em
vez de reforçar — ver `TipoRelatorio` mais abaixo, que parametriza o que muda entre os dois:
título/rótulo de coluna/nome de arquivo, nada da estrutura em si). Diferente de
`EspecificacaoRelatorio` (que varia por BASE: Bolsas × Contratos Contínuos), `TipoRelatorio`
varia por TIPO de relatório, independente da base — as duas dimensões são ortogonais
(`gerar_pdf_detalhado`/`gerar_pdf_resumido` recebem as duas).

SUGESTÃO SOMENTE PELA PROJEÇÃO (01/12/2026, pedido do usuário; desenho em
`docs/superpowers/specs/2026-12-01-reforco-pela-projecao-design.md`): o Reforço sugere, por NE,
`despesa projetada até dezembro pela execução − saldo do empenho`, quando positivo
(`sobra_empenho.sugestao_reforco_por_ne`, sobre a mesma tabela da Anulação). Quando negativo, o
Reforço fica zerado e o valor vai para a sugestão de Anulação. A conta anterior (custo contratual até o
mês vigente − empenhado, com reserva empenhado − liquidado) deixou de existir. O total da NE é
dividido entre as linhas dela proporcionalmente ao valor mensal (`ratear_pela_projecao`). Sem
projeção, a sugestão é nula — nunca zero.

Anulação de Saldo de Empenho continua com a tabela começando zerada (pedido explícito anterior) e a
sugestão por NE num quadro à parte, aceita só por clique (`aceitar_sugestao_nas_linhas`). A semente dos
campos de cada tipo vive na camada de UI (`src/ui_relatorio_reforco_empenho.py`).

Os DOIS modelos de PDF em uso (ver histórico da conversa para os PDFs de referência — dois
modelos distintos, os dois precisam ser emitidos, para os dois tipos de relatório):

  * "Detalhado" (`gerar_pdf_detalhado`) — cabeçalho do PDF de referência da PROPLAD: Nº
    Contrato, Nº Processo Empenho, Fornecedor, CNPJ/CPF Fornec, Ação, PTRES, Fonte, ND, UGR, PI,
    Empenho, Item Lic., Empenhar (R$) (sem Unidade, pedido explícito; Nº Contrato/CNPJ em
    branco em Bolsas); Processo/Empenho repetidos em
    toda linha; uma linha por item de licitação (`linhas_para_processo`/`coluna_itens`), em
    ordem alfabética por fornecedor.
  * "Resumido" (`gerar_pdf_resumido`) — Ação, PTRES, Fonte, ND, PI, UGR, Empenhar (R$); layout
    de Tabela Dinâmica do Excel impresso de verdade (pedido explícito de correção — chegou a
    ficar quase idêntico ao detalhado, só com 2 colunas a menos): uma linha por combinação
    única dessas seis colunas, com "Empenhar (R$)" SOMADO entre todos os
    itens/fornecedores daquele grupo — sem coluna de fornecedor/item de despesa, é visão
    orçamentária, não por credor (ver `_agrupado_por_classificacao`). Processo aparece uma vez
    só no cabeçalho da página, não repetido linha a linha; PI antes de UGR (ordem invertida em
    relação ao modelo detalhado).

Não lê planilha, não é interface — recebe o DataFrame já normalizado de
`ler_bolsas_auxilios`/`ler_contratos_continuos` e a tabela da projeção (`sobra_empenho.sobra_por_ne`).

"Meses a empenhar" E "Empenhar (R$)" são editáveis por linha, os dois (pedido explícito). O valor
inicial é o da projeção (exato) e os meses são esse valor ÷ valor mensal; cada linha pode ser ajustada
livremente antes de gerar o relatório (a edição em si mora em `st.session_state`, na página, não
aqui). Editar "Meses a Empenhar" recalcula "Empenhar (R$)" (= meses × valor mensal) e sempre vence
sobre um valor digitado direto antes; editar "Empenhar (R$)" direto fica valendo como está até a
próxima edição de "Meses a Empenhar" na mesma linha.

Contrato público:
    EspecificacaoRelatorio (dataclass) — BOLSAS_AUXILIOS / CONTRATOS_CONTINUOS, prontas
    TipoRelatorio (dataclass) — TIPO_REFORCO / TIPO_ANULACAO, prontos
    linhas_para_processo(df, spec, processo, ano_referencia, projecao=None) -> pd.DataFrame
    ratear_pela_projecao(linhas, projecao) -> pd.DataFrame
    excluir_linhas_zeradas(linhas) -> pd.DataFrame
    gerar_pdf_detalhado(spec, tipo, processo, linhas) -> bytes
    gerar_pdf_resumido(spec, tipo, processo, linhas) -> bytes
"""

from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO

import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet

from datetime import date

from src.contratos_aditivos import (
    aditivos_do_registro,
    dia_de_referencia,
    rateio_vigente_em,
    valor_vigente_em,
    vigencia_efetiva,
)
from src.necessidade_empenho import descricao_vigencia
from src.sobra_empenho import sugestao_reforco_por_ne


@dataclass(frozen=True)
class EspecificacaoRelatorio:
    """O que varia entre Bolsas e Contratos Contínuos para este relatório — o resto do
    esquema (unidade/ação/PTRES/fonte/ND/UGR/PI/empenho) já tem o mesmo nome de coluna nas
    duas bases (ver `COLUNAS_ORIGEM` de cada leitor)."""

    titulo_orgao: str
    titulo_base: str
    #: coluna que vira "PROCESSO" — o processo administrativo que agrupa vários itens de
    #: reforço num mesmo pedido (não o processo de contratação, ver histórico da conversa).
    coluna_processo: str
    #: coluna que vira "ITEM DE DESPESA" — o texto que identifica a linha para quem lê o
    #: relatório (nome do programa de bolsa, ou fornecedor do contrato).
    coluna_item_despesa: str
    coluna_valor_mensal: str
    #: coluna opcional com a lista de itens que rateiam o valor mensal do contrato/NE —
    #: `[{"numero": int, "percentual": float}, ...]`, percentuais somando 100 (ver
    #: `src.contratos_continuos_cadastro`). Pedido explícito de correção do usuário: no SIAFI
    #: o reforço de empenho é feito por item de licitação, mas a liquidação não é dividida por
    #: item — o item não é uma entidade própria no cadastro do contrato (que é 1 registro por
    #: NE inteira), só entra em jogo aqui, na hora de montar o relatório: cada item vira sua
    #: própria linha, com `valor_mensal = despesa_mensal do contrato × percentual do item`.
    #: Ausente em Bolsas e Auxílios (uma NE == um programa, sempre um item só).
    coluna_itens: str | None = None
    #: coluna com o saldo autoritativo da NE (Execução Mensal, com o valor colado na planilha
    #: como reserva; a página monta essa coluna antes de chamar
    #: `render_botao_relatorio`, ver `app_pages/bolsas_auxilios.py`/
    #: `app_pages/contratos_continuos.py`). Pedido explícito: evidenciar o saldo do empenho na
    #: tela do relatório, junto do valor mensal, pra quem emite decidir quanto reforçar/anular
    #: com o dado à vista, sem precisar sair do pop-up. Sempre no nível da NE, nunca rateado por
    #: item de licitação (a liquidação não é dividida por item).
    coluna_saldo: str | None = None
    #: colunas opcionais de status do contrato, fim da vigência, início da execução e data da suspensão
    #: (Contratos Contínuos; ausentes em Bolsas e Auxílios) — só descrevem a situação do contrato na
    #: tela (`_com_situacao`); quem as considera no valor sugerido é a própria projeção.
    coluna_status: str | None = None
    coluna_vigencia_fim: str | None = None
    coluna_inicio_data: str | None = None
    coluna_data_suspensao: str | None = None
    #: coluna opcional com a lista de aditivos do contrato (Contratos Contínuos; 06/10/2026): o valor
    #: mensal da linha passa a ser o VIGENTE e o rateio dos itens o vigente.
    coluna_aditivos: str | None = None
    #: colunas opcionais "Nº CONTRATO" e "CNPJ/CPF FORNEC" do modelo detalhado (cabeçalho do PDF de
    #: referência da PROPLAD) — só existem em Contratos Contínuos; em Bolsas saem em branco.
    coluna_contrato: str | None = None
    coluna_cnpj_cpf: str | None = None


BOLSAS_AUXILIOS = EspecificacaoRelatorio(
    titulo_orgao="PRÓ-REITORIA DE ADMINISTRAÇÃO - PROPLAD",
    titulo_base="BOLSAS, AUXÍLIOS FINANCEIROS E GECC",
    coluna_processo="processo",
    coluna_item_despesa="programa_bolsa",
    coluna_valor_mensal="valor_mensal",
    coluna_saldo="saldo_autoritativo",
)

CONTRATOS_CONTINUOS = EspecificacaoRelatorio(
    titulo_orgao="PRÓ-REITORIA DE ADMINISTRAÇÃO - PROPLAD",
    titulo_base="CONTRATOS CONTÍNUOS",
    coluna_processo="processo_empenho",
    coluna_item_despesa="fornecedor",
    coluna_valor_mensal="despesa_mensal",
    coluna_itens="itens",
    coluna_saldo="saldo_autoritativo",
    coluna_status="status_contrato",
    coluna_vigencia_fim="vigencia_fim",
    coluna_inicio_data="inicio_execucao_data",
    coluna_data_suspensao="data_suspensao",
    coluna_aditivos="aditivos",
    coluna_contrato="contrato_numero",
    coluna_cnpj_cpf="fornecedor_cnpj_cpf",
)

@dataclass(frozen=True)
class TipoRelatorio:
    """O que varia entre os dois relatórios que reaproveitam este mesmo módulo — Reforço de
    Empenho e Anulação de Saldo de Empenho (pedido explícito posterior: "mesmo modelo" do
    Reforço, só que visando anular saldo em vez de reforçar) — independente da BASE (Bolsas ×
    Contratos Contínuos, essa é `EspecificacaoRelatorio`, acima). Nada da estrutura do
    relatório muda entre os dois tipos, só rótulos de coluna/título/nome de arquivo — ver
    `TIPO_REFORCO`/`TIPO_ANULACAO` logo abaixo, os dois já prontos."""

    id: str
    #: linha extra no cabeçalho do PDF, embaixo de `titulo_base` (ver `_novo_documento`) —
    #: maiúsculo, mesmo estilo de `titulo_base`.
    titulo_relatorio: str
    #: rótulo do botão de escolha do relatório (`src/ui_relatorio_reforco_empenho.py`) — mesmo
    #: texto de `titulo_relatorio`, só que em capitalização de leitura normal (não maiúsculo).
    rotulo_escolha: str
    #: última coluna das duas tabelas (detalhado/resumido) — "EMPENHAR (R$)"/"ANULAR (R$)".
    rotulo_coluna_valor: str
    #: rótulo da coluna editável de meses na tela (`src/ui_relatorio_reforco_empenho.py`) —
    #: "Meses a Empenhar"/"Meses a Anular".
    rotulo_coluna_meses: str
    #: rótulo do `st.metric` de total na tela — "Total a Empenhar"/"Total a Anular".
    rotulo_total: str
    #: prefixo do nome do arquivo baixado — "reforco_empenho"/"anulacao_saldo_empenho".
    prefixo_arquivo: str


TIPO_REFORCO = TipoRelatorio(
    id="reforco",
    titulo_relatorio="REFORÇO DE EMPENHO",
    rotulo_escolha="Reforço de Empenho",
    rotulo_coluna_valor="EMPENHAR (R$)",
    rotulo_coluna_meses="Meses a Empenhar",
    rotulo_total="Total a Empenhar",
    prefixo_arquivo="reforco_empenho",
)

TIPO_ANULACAO = TipoRelatorio(
    id="anulacao",
    titulo_relatorio="ANULAÇÃO DE SALDO DE EMPENHO",
    rotulo_escolha="Anulação de Saldo de Empenho (Cancelamento)",
    rotulo_coluna_valor="ANULAR (R$)",
    rotulo_coluna_meses="Meses a Anular",
    rotulo_total="Total a Anular",
    prefixo_arquivo="anulacao_saldo_empenho",
)


def _cabecalho_detalhado(tipo: TipoRelatorio) -> list[str]:
    """Colunas do modelo detalhado, já com o nome final de exibição — nesta ordem. "ITEM
    LIC." (pedido explícito: "o item da licitação tem que ser uma coluna do modelo
    detalhado") — só no modelo detalhado; o modelo resumido (`_cabecalho_resumido`) não pediu
    essa coluna. Em branco para Bolsas e Auxílios (sem esse conceito, ver `item_licitacao` em
    `linhas_para_processo`) e para contrato de item único (não chega a ficar redundante porque
    "ITEM DE DESPESA" só ganha o sufixo "— Item N" quando o contrato tem mais de um item)."""

    return [
        "Nº CONTRATO", "Nº PROCESSO EMPENHO", "FORNECEDOR", "CNPJ/CPF FORNEC", "AÇÃO", "PTRES",
        "FONTE", "ND", "UGR", "PI", "EMPENHO", "ITEM LIC.", tipo.rotulo_coluna_valor,
    ]


def processos_disponiveis(df: pd.DataFrame, spec: EspecificacaoRelatorio) -> list[str]:
    """Processos distintos da base, com NE reconhecível (sem NE não há o que reforçar) —
    para popular o seletor da página, ordenados do mais frequente para o menos frequente
    (processo que agrupa mais itens de reforço primeiro, atalho útil no dia a dia)."""

    com_ne = df[df["ne_curta"].notna() & df[spec.coluna_processo].notna()]
    return com_ne[spec.coluna_processo].value_counts().index.tolist()


_COLUNAS_LINHAS = [
    "processo", "item_despesa", "item_despesa_base", "unidade_cod", "acao_cod", "ptres",
    "fonte_cod", "natureza_despesa_cod", "ugr_cod", "pi_cod", "ne_curta", "valor_mensal",
    "saldo", "meses_sugeridos", "valor_sugerido", "item_licitacao", "contrato", "cnpj_cpf",
]

#: colunas intermediárias, usadas só por `_com_situacao` — descartadas do resultado final.
_COLUNAS_SITUACAO = [
    "_status_contrato", "_vigencia_fim", "_inicio_execucao_data", "_data_suspensao", "_situacao_aditivo",
]


def _linha_base(linha: pd.Series, spec: EspecificacaoRelatorio) -> dict:
    return {
        "processo": linha[spec.coluna_processo],
        "contrato": linha.get(spec.coluna_contrato) if spec.coluna_contrato else None,
        "cnpj_cpf": linha.get(spec.coluna_cnpj_cpf) if spec.coluna_cnpj_cpf else None,
        "unidade_cod": linha["unidade_cod"],
        "acao_cod": linha["acao_cod"],
        "ptres": linha["ptres"],
        "fonte_cod": linha["fonte_cod"],
        "natureza_despesa_cod": linha["natureza_despesa_cod"],
        "ugr_cod": linha["ugr_cod"],
        "pi_cod": linha["pi_cod"],
        "ne_curta": linha["ne_curta"],
        # saldo é sempre no nível da NE inteira — nunca rateado por item (a liquidação não é dividida
        # por item, ver docstring de `coluna_itens`/`coluna_saldo`), mesmo valor repetido em toda
        # linha expandida do mesmo contrato.
        "saldo": linha.get(spec.coluna_saldo) if spec.coluna_saldo else None,
        # preenchidos por `ratear_pela_projecao`; sem projeção ficam nulos.
        "meses_sugeridos": None,
        "valor_sugerido": None,
        "item_licitacao": None,
        # "ITEM DE DESPESA" sem o sufixo "— Item N" — usado só pelo modelo detalhado do PDF
        # (`gerar_pdf_detalhado`), que já tem "ITEM LIC." como coluna própria (pedido
        # explícito de correção: o sufixo ali ficou redundante com a coluna nova). O editor na
        # tela e o modelo resumido (sem essa coluna) continuam usando `item_despesa` (com
        # sufixo) — ver `_linhas_expandidas_por_item`.
        "item_despesa_base": None,
        "_status_contrato": linha.get(spec.coluna_status) if spec.coluna_status else None,
        "_vigencia_fim": linha.get(spec.coluna_vigencia_fim) if spec.coluna_vigencia_fim else None,
        "_inicio_execucao_data": linha.get(spec.coluna_inicio_data) if spec.coluna_inicio_data else None,
        "_data_suspensao": linha.get(spec.coluna_data_suspensao) if spec.coluna_data_suspensao else None,
        "_situacao_aditivo": None,
    }


def _linhas_expandidas_por_item(
    filtrado: pd.DataFrame, spec: EspecificacaoRelatorio, ano_referencia: int, hoje: date | None = None,
) -> list[dict]:
    """Uma linha por item de licitação do contrato — o item não existe como registro próprio
    no cadastro (`spec.coluna_itens`, lista de `{"numero","percentual"}` dentro do registro do
    contrato/NE), só aqui na hora do relatório: `valor_mensal` do item é o valor mensal do
    contrato inteiro rateado pelo percentual daquele item. "Fornecedor" vira
    "Fornecedor — Item N" só quando o contrato tem mais de um item (senão o número só
    acrescentaria ruído a uma informação que já é óbvia)."""

    linhas = []
    for _, linha in filtrado.iterrows():
        itens = linha[spec.coluna_itens]
        if not isinstance(itens, list) or not itens:
            itens = [{"numero": 1, "percentual": 100.0}]
        rotulo_base = str(linha[spec.coluna_item_despesa])
        valor_mensal_total = linha[spec.coluna_valor_mensal]
        aditivos = aditivos_do_registro(linha.get(spec.coluna_aditivos)) if spec.coluna_aditivos else []
        if aditivos:
            linhas.extend(_linhas_do_contrato_com_aditivos(linha, spec, itens, aditivos, ano_referencia, hoje))
            continue
        varios = len(itens) > 1
        for item in itens:
            percentual = float(item.get("percentual", 100.0))
            rotulo = f"{rotulo_base} — Item {item.get('numero')}" if varios else rotulo_base
            base = _linha_base(linha, spec)
            base["item_despesa"] = rotulo
            base["item_despesa_base"] = rotulo_base
            base["item_licitacao"] = item.get("numero")
            base["valor_mensal"] = (
                float(valor_mensal_total) * percentual / 100 if pd.notna(valor_mensal_total) else float("nan")
            )
            linhas.append(base)
    return linhas


def _linhas_do_contrato_com_aditivos(
    linha: pd.Series, spec: EspecificacaoRelatorio, itens_base: list[dict], aditivos: list,
    ano_referencia: int, hoje: date | None,
) -> list[dict]:
    """Linhas de um contrato COM aditivos (06/10/2026): uma por item do rateio vigente no dia de referência
    (hoje limitado ao exercício); `valor_mensal` = valor vigente do contrato × percentual vigente do item;
    `_vigencia_fim` = vigência efetiva; `_situacao_aditivo` = "<nº> desde <data>" (+ " (previsto)") do
    aditivo que define o valor."""

    dia_ref = dia_de_referencia(ano_referencia, hoje)
    despesa_total = linha[spec.coluna_valor_mensal]
    valor_vigente, definidor = valor_vigente_em(despesa_total, aditivos, dia_ref)
    rateio = rateio_vigente_em(itens_base, aditivos, dia_ref)
    varios = len(rateio) > 1
    rotulo_base = str(linha[spec.coluna_item_despesa])
    vigencia_ef = vigencia_efetiva(linha.get(spec.coluna_vigencia_fim), aditivos)[0]
    situacao = None
    if definidor is not None:
        situacao = f"{definidor.numero} desde {definidor.data_inicio:%d/%m/%Y}" + (" (previsto)" if definidor.previsto else "")

    linhas = []
    for item in rateio:
        percentual = float(item["percentual"])
        numero = int(item["numero"])
        valor_item = float("nan") if valor_vigente is None else valor_vigente * percentual / 100
        base = _linha_base(linha, spec)
        base["item_despesa"] = f"{rotulo_base} — Item {numero}" if varios else rotulo_base
        base["item_despesa_base"] = rotulo_base
        base["item_licitacao"] = numero
        base["valor_mensal"] = valor_item
        base["_vigencia_fim"] = vigencia_ef
        base["_situacao_aditivo"] = situacao
        linhas.append(base)
    return linhas


def _com_situacao(resultado: pd.DataFrame, ano_referencia: int) -> pd.DataFrame:
    """Acrescenta `situacao_vigencia` (texto para a tela: status, vigência, início da execução e aditivo
    que define o valor; nulo quando nada há a informar). Não muda nenhum valor. Sem as colunas de
    status/vigência (Bolsas e Auxílios) fica nulo."""

    resultado["situacao_vigencia"] = pd.Series(dtype=object)
    if resultado.empty or "_status_contrato" not in resultado.columns:
        return resultado

    def coluna(nome: str, vazio: object) -> pd.Series:
        return resultado[nome] if nome in resultado.columns else pd.Series(vazio, index=resultado.index)

    textos = []
    for status, fim, inicio, suspensao, aditivo in zip(
        resultado["_status_contrato"], resultado["_vigencia_fim"], coluna("_inicio_execucao_data", pd.NaT),
        coluna("_data_suspensao", pd.NaT), coluna("_situacao_aditivo", None),
    ):
        partes = (descricao_vigencia(status, fim, ano_referencia, inicio, suspensao), aditivo)
        textos.append(" · ".join(parte for parte in partes if isinstance(parte, str)) or None)
    resultado["situacao_vigencia"] = pd.Series(textos, index=resultado.index, dtype=object)
    return resultado


def _meses_do_valor(valor: float, valor_mensal: object) -> float:
    """Meses que acompanham um valor sugerido (`valor ÷ valor mensal`, 2 casas): zero para valor zero; senão no
    mínimo 0,01, porque `excluir_linhas_zeradas` tira do PDF a linha com meses zero; sem valor mensal, 1,00."""

    if valor == 0:
        return 0.0
    if pd.isna(valor_mensal) or float(valor_mensal) <= 0:
        return 1.0
    return max(0.01, round(valor / float(valor_mensal), 2))


def _em_centavos_proporcionais(total: float, pesos: list[float]) -> list[float]:
    """Divide `total` proporcionalmente aos `pesos`, em centavos inteiros que somam exatamente o total (os centavos
    que sobram vão para as maiores frações). Peso nulo ou negativo, ou soma zero: tudo na primeira posição."""

    if any(pd.isna(peso) or peso < 0 for peso in pesos) or sum(pesos) <= 0:
        return [total] + [0.0] * (len(pesos) - 1)
    centavos = round(total * 100)
    exatos = [centavos * peso / sum(pesos) for peso in pesos]
    partes = [int(exato + 1e-9) for exato in exatos]
    por_fracao = sorted(range(len(pesos)), key=lambda i: exatos[i] - partes[i], reverse=True)
    for i in por_fracao[: centavos - sum(partes)]:
        partes[i] += 1
    return [parte / 100 for parte in partes]


def ratear_pela_projecao(linhas: pd.DataFrame, projecao: pd.DataFrame | None) -> pd.DataFrame:
    """Cópia de `linhas` com `valor_sugerido` e `meses_sugeridos` vindos SOMENTE da projeção (`projecao`: saída de
    `sobra_empenho.sobra_por_ne`; `None` = projeção indisponível). O total de cada NE (`sugestao_reforco_por_ne`) é
    dividido entre as linhas dela em `linhas`, proporcional ao valor mensal — nos itens de licitação, o percentual
    vigente. NE sem sugestão (sem projeção, saldo desconhecido, fora da projeção) fica nula, nunca zero. Não altera
    as entradas."""

    resultado = linhas.reset_index(drop=True).copy()
    valores = [float("nan")] * len(resultado)
    meses = [float("nan")] * len(resultado)
    sugestao = sugestao_reforco_por_ne(projecao, resultado["ne_curta"].dropna())
    totais = {str(linha.ne_curta): linha.sugestao for linha in sugestao.itertuples()}
    for ne, grupo in resultado.groupby(resultado["ne_curta"].astype(str), sort=False):
        total = totais.get(ne)
        if total is None or pd.isna(total):
            continue
        mensais = pd.to_numeric(grupo["valor_mensal"], errors="coerce").tolist()
        for posicao, valor, mensal in zip(grupo.index, _em_centavos_proporcionais(float(total), mensais), mensais):
            valores[posicao] = valor
            meses[posicao] = _meses_do_valor(valor, mensal)
    resultado["valor_sugerido"] = pd.Series(valores, index=resultado.index, dtype="float64")
    resultado["meses_sugeridos"] = pd.Series(meses, index=resultado.index, dtype="float64")
    return resultado


def linhas_para_processo(
    df: pd.DataFrame, spec: EspecificacaoRelatorio, processo: str, ano_referencia: int, hoje: date | None = None,
    projecao: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Linhas do processo escolhido, no esquema comum do relatório (independente da base de
    origem). Linhas sem NE reconhecível ficam de fora — não há empenho para reforçar (a bolsa/contrato
    ainda não foi empenhado), mesmo critério de `processos_disponiveis`.

    `projecao` (saída de `sobra_empenho.sobra_por_ne`) é a ÚNICA fonte de `valor_sugerido` e
    `meses_sugeridos` (`ratear_pela_projecao`) — ponto de partida para a edição por linha na página, não
    o valor final; sem ela os dois ficam nulos. NE presente em mais de um processo tem o total dividido
    entre todas as linhas com processo, para não ser pedido duas vezes.

    `ano_referencia` é o exercício do cadastro em tela (descrição da vigência e aditivo vigente).

    Um contrato pode virar mais de uma linha aqui — um item de licitação por linha (ver
    `_linhas_expandidas_por_item`/`coluna_itens`), cada uma com o valor mensal do contrato
    rateado pelo percentual daquele item, nunca agregados nem colapsados: o relatório precisa
    mostrar o valor a empenhar de cada item separadamente (pedido explícito). Em Bolsas e
    Auxílios (sem `coluna_itens`), continua uma linha por processo/NE, sem expansão."""

    nes_do_processo = df.loc[df[spec.coluna_processo] == processo, "ne_curta"].dropna()
    filtrado = df[df["ne_curta"].isin(nes_do_processo) & df[spec.coluna_processo].notna()]

    if spec.coluna_itens and spec.coluna_itens in filtrado.columns:
        resultado = pd.DataFrame(
            _linhas_expandidas_por_item(filtrado, spec, ano_referencia, hoje), columns=[*_COLUNAS_LINHAS, *_COLUNAS_SITUACAO]
        )
    else:
        resultado = pd.DataFrame(
            {
                "processo": filtrado[spec.coluna_processo],
                "contrato": (
                    filtrado[spec.coluna_contrato]
                    if spec.coluna_contrato and spec.coluna_contrato in filtrado.columns else pd.NA
                ),
                "cnpj_cpf": (
                    filtrado[spec.coluna_cnpj_cpf]
                    if spec.coluna_cnpj_cpf and spec.coluna_cnpj_cpf in filtrado.columns else pd.NA
                ),
                "item_despesa": filtrado[spec.coluna_item_despesa],
                # sem `coluna_itens` nunca tem sufixo "— Item N" pra tirar — mesmo texto de
                # "item_despesa" (ver docstring de `_linha_base`).
                "item_despesa_base": filtrado[spec.coluna_item_despesa],
                "unidade_cod": filtrado["unidade_cod"],
                "acao_cod": filtrado["acao_cod"],
                "ptres": filtrado["ptres"],
                "fonte_cod": filtrado["fonte_cod"],
                "natureza_despesa_cod": filtrado["natureza_despesa_cod"],
                "ugr_cod": filtrado["ugr_cod"],
                "pi_cod": filtrado["pi_cod"],
                "ne_curta": filtrado["ne_curta"],
                "valor_mensal": filtrado[spec.coluna_valor_mensal],
                "saldo": (
                    filtrado[spec.coluna_saldo]
                    if spec.coluna_saldo and spec.coluna_saldo in filtrado.columns else pd.NA
                ),
                "meses_sugeridos": float("nan"),
                "valor_sugerido": float("nan"),
                # sem `coluna_itens` (Bolsas e Auxílios) não há número de item — coluna
                # presente mas sempre nula, pro esquema ficar igual ao de Contratos Contínuos
                # (`gerar_pdf_detalhado` lê essa coluna pelas duas bases).
                "item_licitacao": pd.NA,
                "_status_contrato": (
                    filtrado[spec.coluna_status]
                    if spec.coluna_status and spec.coluna_status in filtrado.columns else pd.NA
                ),
                "_vigencia_fim": (
                    filtrado[spec.coluna_vigencia_fim]
                    if spec.coluna_vigencia_fim and spec.coluna_vigencia_fim in filtrado.columns else pd.NA
                ),
                "_inicio_execucao_data": (
                    filtrado[spec.coluna_inicio_data]
                    if spec.coluna_inicio_data and spec.coluna_inicio_data in filtrado.columns else pd.NA
                ),
                "_data_suspensao": (
                    filtrado[spec.coluna_data_suspensao]
                    if spec.coluna_data_suspensao and spec.coluna_data_suspensao in filtrado.columns else pd.NA
                ),
            }
        )
    resultado = _com_situacao(resultado, ano_referencia)
    resultado = ratear_pela_projecao(resultado.drop(columns=_COLUNAS_SITUACAO, errors="ignore"), projecao)
    return resultado[resultado["processo"] == processo].reset_index(drop=True)


def excluir_linhas_zeradas(linhas: pd.DataFrame, considerar_meses: bool = True) -> pd.DataFrame:
    """Remove linhas zeradas (pedido explícito) — zero não é "sem dado" (`NaN`, que continua na saída — ver
    `_formatar_valor`), é "não há o que reforçar/anular aqui", então não entra no PDF final. A tela de edição continua
    mostrando essas linhas (a exclusão é só para gerar o relatório, ver `render_botao_relatorio`).

    `considerar_meses=True` (Reforço, padrão): sai a linha com `meses` OU `empenhar` igual a zero.
    `considerar_meses=False` (Anulação, 04/11/2026): só o VALOR (`empenhar`) decide. Na Anulação toda linha abre zerada e
    quem emite pode digitar o valor direto em "ANULAR (R$)" sem tocar em "Meses a Anular" (que é só apoio ao cálculo);
    com o filtro por meses, os itens com valor digitado e meses em 0 sumiam do PDF (caso real: itens da Oi, empenho 148,
    só o item com meses preenchido saía)."""

    if considerar_meses:
        return linhas[(linhas["meses"] != 0) & (linhas["empenhar"] != 0)]
    return linhas[linhas["empenhar"] != 0]


def _formatar_valor(valor: float) -> str:
    # NaN é "sem dado" (linha sem valor calculável) — "—" em vez de "nan" no PDF, mesmo critério
    # de nulo ≠ zero do resto do projeto.
    if pd.isna(valor):
        return "—"
    return f"{valor:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")


#: larguras de coluna (pt) calibradas para landscape(A4) com margem de 15mm dos dois lados
#: (~756pt úteis) — soma abaixo fica dentro desse limite. Sem largura explícita, o reportlab
#: dimensiona cada coluna pelo conteúdo mais largo (a descrição do item de despesa, em geral
#: bem mais longa que as demais colunas), empurrando "EMPENHAR (R$)" para fora da página —
#: por isso "Item de Despesa" (e "Processo", mais curto mas por segurança) usam `Paragraph`
#: em vez de string simples, para quebrar linha dentro da largura fixa, não estourá-la.
_LARGURAS_COLUNA_DETALHADO = [54, 68, 142, 76, 36, 40, 36, 38, 36, 66, 66, 34, 64]


def _texto_ou_vazio(valor) -> str:
    return "" if valor is None or pd.isna(valor) else str(valor)


def _formatar_cnpj_cpf(valor) -> str:
    # A planilha guarda o documento como número e perde zeros à esquerda: 12-13 dígitos só
    # podem ser CNPJ (14) truncado; 11 dígitos é CPF e fica como veio.
    texto = _texto_ou_vazio(valor)
    return texto.zfill(14) if texto.isdigit() and len(texto) in (12, 13) else texto

#: Modelo "resumido" (ver `gerar_pdf_resumido`): sem Unidade/Empenho, Item de Despesa ganha o
#: espaço que sobra.
#: pedido explícito de correção: o modelo resumido tinha virado quase idêntico ao detalhado (1
#: linha por item, só 2 colunas a menos) — "tabela dinâmica" aqui significa de volta ao que
#: era: um rollup orçamentário (Ação/PTRES/Fonte/ND/PI/UGR), sem coluna de fornecedor/item de
#: despesa — ver `_agrupado_por_classificacao`.
def _cabecalho_resumido(tipo: TipoRelatorio) -> list[str]:
    return ["AÇÃO", "PTRES", "FONTE", "ND", "PI", "UGR", tipo.rotulo_coluna_valor]


_LARGURAS_COLUNA_RESUMIDO = [85, 95, 85, 95, 135, 95, 140]
_COLUNAS_CLASSIFICACAO_RESUMIDO = ["acao_cod", "ptres", "fonte_cod", "natureza_despesa_cod", "pi_cod", "ugr_cod"]


def _agrupado_por_classificacao(linhas: pd.DataFrame) -> pd.DataFrame:
    """Uma linha por combinação única de Ação/PTRES/Fonte/ND/PI/UGR, com "empenhar" somado
    entre todos os itens/fornecedores daquele grupo — visão orçamentária pura (pedido
    explícito: "tabela dinâmica", "só com as informações orçamentárias"), diferente das linhas
    de `linhas_para_processo` (1 por item/fornecedor, usadas pelo editor na tela e pelo modelo
    detalhado). Ordenada pelas próprias colunas de classificação, não por valor — mesmo
    critério de leitura de uma Tabela Dinâmica do Excel (agrupada, não ordenada por
    magnitude)."""

    # min_count=1: grupo cujas linhas são todas NaN (sem despesa mensal cadastrada, ver
    # `_formatar_valor`) soma NaN, não 0 — sem isso, "sem dado" (que `excluir_linhas_zeradas`
    # deixa passar de propósito, distinto de zero) virava silenciosamente "0,00" aqui.
    agrupado = linhas.groupby(_COLUNAS_CLASSIFICACAO_RESUMIDO, dropna=False, as_index=False)["empenhar"].sum(
        min_count=1
    )
    return agrupado.sort_values(_COLUNAS_CLASSIFICACAO_RESUMIDO)


def _celula_texto(texto: str, estilo) -> Paragraph:
    return Paragraph(str(texto), estilo)


def _novo_documento(
    spec: EspecificacaoRelatorio, tipo: TipoRelatorio, processo: str
) -> tuple[BytesIO, SimpleDocTemplate, list, object]:
    """Base comum aos dois modelos de PDF — página paisagem, cabeçalho com título/base/tipo, e
    o estilo de célula usado nas colunas de texto livre (quebra de linha dentro da largura
    fixa da coluna, ver `_LARGURAS_COLUNA_*`). `tipo.titulo_relatorio` ("REFORÇO DE EMPENHO"/
    "ANULAÇÃO DE SALDO DE EMPENHO") aparece como uma terceira linha de cabeçalho, embaixo de
    `titulo_base` — só isso muda entre os dois tipos de relatório neste cabeçalho."""

    buffer = BytesIO()
    documento = SimpleDocTemplate(
        buffer, pagesize=landscape(A4),
        leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm, bottomMargin=15 * mm,
    )
    estilos = getSampleStyleSheet()
    estilo_celula = estilos["Normal"].clone("celula")
    estilo_celula.fontSize = 7
    estilo_celula.leading = 8.5

    elementos = [
        Paragraph(spec.titulo_orgao, estilos["Heading3"]),
        Paragraph(spec.titulo_base, estilos["Heading3"]),
        Paragraph(tipo.titulo_relatorio, estilos["Heading4"]),
        Paragraph(f"Processo: {processo}", estilos["Normal"]),
        Spacer(1, 8),
    ]
    return buffer, documento, elementos, estilo_celula


def _estilo_tabela(indice_inicio_alinhamento_direita: int) -> TableStyle:
    return TableStyle(
        [
            ("FONTSIZE", (0, 0), (-1, -1), 7),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#DDDDDD")),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
            ("ALIGN", (indice_inicio_alinhamento_direita, 0), (-1, -1), "RIGHT"),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("ROWBACKGROUNDS", (0, 1), (-1, -2), [colors.white, colors.HexColor("#F5F5F5")]),
        ]
    )


def aceitar_sugestao_nas_linhas(linhas: pd.DataFrame, sugestao: pd.DataFrame | None) -> dict[int, tuple[float, float]]:
    """"Aceitar sugestão" da Anulação (15/10/2026): leva o VALOR TOTAL da sobra prevista de cada NE para a tabela por item,
    sem ratear — o total vai na PRIMEIRA linha da NE (na ordem de `linhas`) e as demais ficam como estão. Devolve
    `{posição da linha em `linhas`: (meses, valor)}`.

    Só entra NE com sugestão maior que zero: zero é "nada a anular" e nulo é "sem projeção calculável" (não há o que aceitar).
    "Meses a Anular" acompanha o valor (`_meses_do_valor`) só para manter a coluna coerente — o valor aceito é o exato."""

    if sugestao is None or sugestao.empty or linhas.empty:
        return {}
    totais = {
        str(linha.ne_curta): float(linha.sugestao)
        for linha in sugestao.itertuples()
        if pd.notna(linha.sugestao) and float(linha.sugestao) > 0
    }
    aceitos: dict[int, tuple[float, float]] = {}
    ja_usadas: set[str] = set()
    for posicao, linha in enumerate(linhas.reset_index(drop=True).itertuples()):
        ne = str(linha.ne_curta)
        if ne not in totais or ne in ja_usadas:
            continue
        ja_usadas.add(ne)
        aceitos[posicao] = (_meses_do_valor(totais[ne], linha.valor_mensal), totais[ne])
    return aceitos


def gerar_pdf_detalhado(spec: EspecificacaoRelatorio, tipo: TipoRelatorio, processo: str, linhas: pd.DataFrame) -> bytes:
    """PDF "modelo detalhado" da PROPLAD — uma linha por item, com Processo/Unidade/Empenho
    repetidos em cada linha, em ordem alfabética por "Item de Despesa" (pedido explícito) —
    case-insensitive (`str.casefold`, mesmo critério de
    `app_pages/contratos_continuos.py`::"Carteira de contratos"), sem alterar a ordem da
    tabela editável na tela nem do modelo resumido (`gerar_pdf_resumido`, não pedido). A
    ordenação usa `item_despesa` (com sufixo "— Item N", que também ordena os itens de um
    mesmo fornecedor entre si), mas a célula exibida é `item_despesa_base` (sem o sufixo —
    pedido explícito de correção: com "ITEM LIC." como coluna própria aqui, o sufixo no nome
    ficou redundante; o editor na tela e o modelo resumido, sem essa coluna, continuam com o
    sufixo). `linhas` já traz a coluna `empenhar` final (após edição por linha na página) —
    esta função só formata e desenha, não recalcula nada. `tipo` só troca o rótulo da última
    coluna e a linha de título (Reforço/Anulação, ver `_novo_documento`) — a estrutura em si é
    idêntica para os dois."""

    buffer, documento, elementos, estilo_celula = _novo_documento(spec, tipo, processo)

    linhas = linhas.sort_values("item_despesa", key=lambda coluna: coluna.str.casefold())

    # cabeçalho do modelo da PROPLAD: negrito, centralizado, sem fundo cinza, grade preta — como
    # `Paragraph` para "Nº PROCESSO EMPENHO" e "CNPJ/CPF FORNEC" quebrarem em duas linhas.
    estilo_cabecalho = estilo_celula.clone("cabecalho_detalhado")
    estilo_cabecalho.fontName = "Helvetica-Bold"
    estilo_cabecalho.alignment = 1
    dados = [[_celula_texto(titulo, estilo_cabecalho) for titulo in _cabecalho_detalhado(tipo)]]
    for linha in linhas.itertuples():
        item_lic = getattr(linha, "item_licitacao", None)
        item_despesa_exibido = getattr(linha, "item_despesa_base", None) or linha.item_despesa
        dados.append(
            [
                _texto_ou_vazio(getattr(linha, "contrato", None)),
                _texto_ou_vazio(linha.processo),
                _celula_texto(item_despesa_exibido, estilo_celula),
                _formatar_cnpj_cpf(getattr(linha, "cnpj_cpf", None)),
                str(linha.acao_cod), str(linha.ptres),
                str(linha.fonte_cod), str(linha.natureza_despesa_cod), str(linha.ugr_cod),
                str(linha.pi_cod), str(linha.ne_curta),
                str(int(item_lic)) if pd.notna(item_lic) else "—",
                _formatar_valor(float(linha.empenhar)),
            ]
        )
    total = float(linhas["empenhar"].sum())
    dados.append([""] * 11 + ["TOTAL", _formatar_valor(total)])

    tabela = Table(dados, colWidths=_LARGURAS_COLUNA_DETALHADO, repeatRows=1)
    tabela.setStyle(
        TableStyle(
            [
                ("FONTSIZE", (0, 0), (-1, -1), 7),
                ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.black),
                ("ALIGN", (0, 0), (-1, 0), "CENTER"),
                ("ALIGN", (-1, 1), (-1, -1), "RIGHT"),
                ("ALIGN", (-2, 1), (-2, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ]
        )
    )
    elementos.append(tabela)
    documento.build(elementos)
    return buffer.getvalue()


def gerar_pdf_resumido(spec: EspecificacaoRelatorio, tipo: TipoRelatorio, processo: str, linhas: pd.DataFrame) -> bytes:
    """PDF "modelo resumido" da PROPLAD — layout de Tabela Dinâmica do Excel impresso (pedido
    explícito de correção): uma linha por combinação única de Ação/PTRES/Fonte/ND/PI/UGR, com
    o valor da última coluna somado entre todos os itens/fornecedores daquele grupo — visão
    orçamentária, não por credor (sem coluna de fornecedor/item de despesa, sem Unidade/
    Empenho). Processo aparece uma vez só no cabeçalho da página, não repetido linha a linha.
    `linhas` já traz a coluna `empenhar` final (após edição por linha na página) — esta função
    só agrupa/soma e desenha, não recalcula o valor de cada linha original (ver
    `_agrupado_por_classificacao`). `tipo` só troca o rótulo da última coluna e a linha de
    título (Reforço/Anulação, ver `_novo_documento`)."""

    buffer, documento, elementos, estilo_celula = _novo_documento(spec, tipo, processo)

    agrupado = _agrupado_por_classificacao(linhas)

    dados = [_cabecalho_resumido(tipo)]
    for linha in agrupado.itertuples():
        dados.append(
            [
                str(linha.acao_cod), str(linha.ptres), str(linha.fonte_cod),
                str(linha.natureza_despesa_cod), str(linha.pi_cod), str(linha.ugr_cod),
                # sem float(...) antes: grupo "sem dado" (min_count=1 em
                # `_agrupado_por_classificacao`) chega aqui como `None`, não `float('nan')` —
                # `float(None)` levanta TypeError; `_formatar_valor` já trata `pd.isna` sozinho.
                _formatar_valor(linha.empenhar),
            ]
        )
    total = float(agrupado["empenhar"].sum())
    dados.append(["", "", "", "", "", "TOTAL", _formatar_valor(total)])

    tabela = Table(dados, colWidths=_LARGURAS_COLUNA_RESUMIDO, repeatRows=1)
    tabela.setStyle(_estilo_tabela(indice_inicio_alinhamento_direita=0))
    elementos.append(tabela)
    documento.build(elementos)
    return buffer.getvalue()
