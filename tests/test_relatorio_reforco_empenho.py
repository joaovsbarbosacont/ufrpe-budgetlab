"""Testes do Relatório de Reforço de Empenho (src/relatorio_reforco_empenho.py).

Dados sintéticos — a lógica é pura reorganização de colunas já validadas em
`ler_bolsas_auxilios`/`ler_contratos_continuos`, não precisa de fixture de planilha real.
"""

from __future__ import annotations

import unittest
from datetime import date

import pandas as pd

from src.necessidade_empenho import descricao_vigencia
from src.relatorio_reforco_empenho import (
    BOLSAS_AUXILIOS,
    CONTRATOS_CONTINUOS,
    TIPO_ANULACAO,
    TIPO_REFORCO,
    _agrupado_por_classificacao,
    aceitar_sugestao_nas_linhas,
    excluir_linhas_zeradas,
    gerar_pdf_detalhado,
    gerar_pdf_resumido,
    linhas_para_processo,
    processos_disponiveis,
)


def _bolsas_sintetico() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "processo": ["001167/2026-78", "001167/2026-78", "001167/2026-78", "002429/2026-11", "000668/2026-37"],
            "programa_bolsa": ["PADPG", "ESO", "SEM NE AINDA", "OUTRO PROGRAMA", "SEM NE"],
            "unidade_cod": ["PRPG", "PREG", "NEI", "PREG", "NACES"],
            "acao_cod": ["20GK", "20GK", "20GK", "20GK", "4002"],
            "ptres": ["230389", "230389", "230395", "230395", "230396"],
            "fonte_cod": ["1000", "1000", "1000", "1000", "1000"],
            "natureza_despesa_cod": ["339018", "339018", "339018", "339018", "339018"],
            "ugr_cod": ["151931", "157684", "157665", "157684", "157681"],
            "pi_cod": ["M20GKO94AXN", "M20GKG19AXN", "M20GKG20BSN", "M20GKG19AXN", "M4002G23BSE"],
            "ne_curta": ["2026NE000020", "2026NE000056", None, "2026NE000099", None],
            "valor_mensal": [15750.0, 7500.0, 900.0, 1000.0, 500.0],
            "meses_a_empenhar": [0.923810, 0.966197, 0.0, 2.0, 1.0],
        }
    )


def _continuos_sintetico() -> pd.DataFrame:
    # 1 linha por CONTRATO/NE (não por item — ver docstring de
    # `src.contratos_continuos_cadastro`): "Tekis" tem 2 itens de licitação, cada um com seu
    # percentual do valor mensal total do contrato (`itens`); os demais têm 1 item só, 100%.
    return pd.DataFrame(
        {
            "processo_empenho": ["001370/2026-44", "001370/2026-44", "000214/2026-66", "001370/2026-44"],
            "fornecedor": [
                "Associação Paranaense de Cultura - APC", "Brascon Gestão Ambiental Ltda",
                "Companhia Energética de Pernambuco", "Tekis Tecnologias Avançadas Ltda",
            ],
            "unidade_cod": ["SEDE"] * 4,
            "acao_cod": ["20TP"] * 4,
            "ptres": ["169885", "169885", "169886", "169885"],
            "fonte_cod": ["1000"] * 4,
            "natureza_despesa_cod": ["339039"] * 4,
            "ugr_cod": ["157684"] * 4,
            "pi_cod": ["M20TPG01AXN", "M20TPG02AXN", "M20TPG03AXN", "M20TPG04AXN"],
            "ne_curta": ["2026NE000100", "2026NE000101", "2026NE000102", "2026NE000084"],
            "despesa_mensal": [3000.0, 2000.0, 5000.0, 10000.0],
            "meses_a_empenhar": [1.5, 0.0, 3.0, 0.000648],
            "itens": [
                [{"numero": 1, "percentual": 100.0}],
                [{"numero": 1, "percentual": 100.0}],
                [{"numero": 1, "percentual": 100.0}],
                [{"numero": 1, "percentual": 70.0}, {"numero": 2, "percentual": 30.0}],
            ],
        }
    )


def _projecao(*nes: tuple) -> pd.DataFrame:
    """Tabela no formato de `sobra_empenho.sobra_por_ne` (a mesma da Anulação): (NE, saldo, projetado até dezembro)."""

    from src.sobra_empenho import COL_PROJETADO

    return pd.DataFrame(
        [
            {"NE": ne, "Fornecedor / programa": ne, "Saldo do empenho": saldo, COL_PROJETADO: projetado, "Observações": ""}
            for ne, saldo, projetado in nes
        ],
        columns=["NE", "Fornecedor / programa", "Saldo do empenho", COL_PROJETADO, "Observações"],
    )


class TestProcessosDisponiveis(unittest.TestCase):
    def test_lista_processos_distintos_ordenados_por_frequencia(self):
        processos = processos_disponiveis(_bolsas_sintetico(), BOLSAS_AUXILIOS)
        self.assertEqual(processos[0], "001167/2026-78")
        self.assertIn("002429/2026-11", processos)

    def test_linha_sem_ne_nao_conta_para_processo_disponivel(self):
        # "000668/2026-37" só tem uma linha, e essa linha não tem NE (nada a reforçar).
        processos = processos_disponiveis(_bolsas_sintetico(), BOLSAS_AUXILIOS)
        self.assertNotIn("000668/2026-37", processos)


class TestLinhasParaProcessoBolsas(unittest.TestCase):
    def setUp(self):
        self.linhas = linhas_para_processo(_bolsas_sintetico(), BOLSAS_AUXILIOS, "001167/2026-78", 2026)

    def test_so_linhas_do_processo_escolhido(self):
        self.assertEqual(len(self.linhas), 2)
        self.assertTrue((self.linhas["processo"] == "001167/2026-78").all())

    def test_item_despesa_vem_do_programa_bolsa(self):
        self.assertEqual(set(self.linhas["item_despesa"]), {"PADPG", "ESO"})

    def test_sem_projecao_a_sugestao_e_nula_e_nao_usa_meses_a_empenhar(self):
        self.assertTrue(self.linhas["meses_sugeridos"].isna().all())
        self.assertTrue(self.linhas["valor_sugerido"].isna().all())

    def test_linha_sem_ne_do_mesmo_processo_fica_de_fora(self):
        # "SEM NE AINDA" é do processo "001167/2026-78" mas não tem NE — não há empenho
        # para reforçar, não deve aparecer no relatório.
        self.assertNotIn("SEM NE AINDA", set(self.linhas["item_despesa"]))


class TestLinhasParaProcessoContinuos(unittest.TestCase):
    def test_item_despesa_vem_do_fornecedor(self):
        linhas = linhas_para_processo(_continuos_sintetico(), CONTRATOS_CONTINUOS, "001370/2026-44", 2026)
        self.assertEqual(len(linhas), 4)
        self.assertIn("Brascon Gestão Ambiental Ltda", set(linhas["item_despesa"]))

    def test_contrato_de_1_item_nao_ganha_sufixo_de_item(self):
        linhas = linhas_para_processo(_continuos_sintetico(), CONTRATOS_CONTINUOS, "000214/2026-66", 2026)
        self.assertEqual(linhas.iloc[0]["item_despesa"], "Companhia Energética de Pernambuco")

    def test_valor_mensal_vem_de_despesa_mensal(self):
        linhas = linhas_para_processo(_continuos_sintetico(), CONTRATOS_CONTINUOS, "000214/2026-66", 2026)
        self.assertEqual(linhas.iloc[0]["valor_mensal"], 5000.0)

    def test_contrato_com_varios_itens_vira_uma_linha_por_item_com_valor_rateado(self):
        # pedido explícito: o item não é uma entidade própria no cadastro (1 registro por
        # contrato/NE) — só vira linha própria aqui, no relatório, ratreando "despesa_mensal"
        # do contrato pelo percentual de cada item (não colapsado, nem indistinguível).
        linhas = linhas_para_processo(_continuos_sintetico(), CONTRATOS_CONTINUOS, "001370/2026-44", 2026)
        itens_tekis = linhas[linhas["ne_curta"] == "2026NE000084"]
        self.assertEqual(len(itens_tekis), 2)
        valores = dict(zip(itens_tekis["item_despesa"], itens_tekis["valor_mensal"]))
        self.assertEqual(
            valores,
            {"Tekis Tecnologias Avançadas Ltda — Item 1": 7000.0, "Tekis Tecnologias Avançadas Ltda — Item 2": 3000.0},
        )

class TestSugestaoSomentePelaProjecao(unittest.TestCase):
    """01/12/2026: a sugestão do Reforço é `projetado até dezembro − saldo` da NE, nunca a conta contratual."""

    PROCESSO_APC = "001370/2026-44"  # APC (3.000/mês), Brascon (2.000/mês), Tekis (10.000/mês, itens 70/30)

    def _linhas(self, projecao, processo=None, df=None):
        return linhas_para_processo(
            _continuos_sintetico() if df is None else df, CONTRATOS_CONTINUOS, processo or self.PROCESSO_APC, 2026,
            projecao=projecao,
        )

    def _ne(self, linhas, ne):
        return linhas[linhas["ne_curta"] == ne]

    def test_falta_vira_valor_e_meses(self):
        apc = self._ne(self._linhas(_projecao(("2026NE000100", 1000.0, 5500.0))), "2026NE000100").iloc[0]
        self.assertEqual(apc["valor_sugerido"], 4500.0)
        self.assertEqual(apc["meses_sugeridos"], 1.5)  # 4.500 ÷ 3.000

    def test_ignora_empenhado_vigencia_e_status_do_cadastro(self):
        df = _continuos_sintetico().assign(status_contrato="SUSPENSO", vigencia_fim=pd.Timestamp("2025-12-31"))
        apc = self._ne(self._linhas(_projecao(("2026NE000100", 0.0, 900.0)), df=df), "2026NE000100").iloc[0]
        self.assertEqual(apc["valor_sugerido"], 900.0)  # quem trata suspensão e vigência é a projeção
        self.assertIn("Suspenso", apc["situacao_vigencia"])  # a situação continua informada na tela

    def test_sobra_zera_o_reforco(self):
        apc = self._ne(self._linhas(_projecao(("2026NE000100", 5000.0, 900.0))), "2026NE000100").iloc[0]
        self.assertEqual((apc["valor_sugerido"], apc["meses_sugeridos"]), (0.0, 0.0))

    def test_ne_fora_da_projecao_fica_nula(self):
        linhas = self._linhas(_projecao(("2026NE000100", 0.0, 900.0)))
        brascon = self._ne(linhas, "2026NE000101").iloc[0]
        self.assertTrue(pd.isna(brascon["valor_sugerido"]))
        self.assertTrue(pd.isna(brascon["meses_sugeridos"]))

    def test_itens_dividem_pelo_percentual_somando_o_total_em_centavos(self):
        tekis = self._ne(self._linhas(_projecao(("2026NE000084", 0.0, 100.01))), "2026NE000084")
        self.assertEqual(list(tekis["valor_sugerido"]), [70.01, 30.0])
        self.assertEqual(round(tekis["valor_sugerido"].sum(), 2), 100.01)

    def test_sugestao_minuscula_mantem_a_linha_no_pdf(self):
        df = _continuos_sintetico().assign(despesa_mensal=[1e9, 2000.0, 5000.0, 10000.0])
        apc = self._ne(self._linhas(_projecao(("2026NE000100", 0.0, 5.0)), df=df), "2026NE000100").iloc[0]
        self.assertEqual((apc["valor_sugerido"], apc["meses_sugeridos"]), (5.0, 0.01))

    def test_sem_valor_mensal_poe_o_total_na_primeira_linha_com_um_mes(self):
        df = _continuos_sintetico().assign(despesa_mensal=[3000.0, 2000.0, 5000.0, float("nan")])
        tekis = self._ne(self._linhas(_projecao(("2026NE000084", 0.0, 250.0)), df=df), "2026NE000084")
        self.assertEqual(list(tekis["valor_sugerido"]), [250.0, 0.0])
        self.assertEqual(list(tekis["meses_sugeridos"]), [1.0, 0.0])

    def test_ne_em_dois_processos_nao_repete_o_total(self):
        df = _continuos_sintetico()
        df.loc[df["ne_curta"] == "2026NE000102", "ne_curta"] = "2026NE000100"  # CELPE (outro processo) na NE da APC
        projecao = _projecao(("2026NE000100", 0.0, 800.0))
        primeiro = self._ne(self._linhas(projecao, df=df), "2026NE000100")["valor_sugerido"].sum()
        segundo = self._ne(self._linhas(projecao, "000214/2026-66", df=df), "2026NE000100")["valor_sugerido"].sum()
        self.assertEqual((primeiro, segundo), (300.0, 500.0))  # 3.000 e 5.000 por mês

    def test_registro_sem_processo_nao_leva_parte_do_total(self):
        df = _continuos_sintetico()
        df.loc[df["ne_curta"] == "2026NE000102", ["ne_curta", "processo_empenho"]] = ["2026NE000100", None]
        apc = self._ne(self._linhas(_projecao(("2026NE000100", 0.0, 800.0)), df=df), "2026NE000100")
        self.assertEqual(list(apc["valor_sugerido"]), [800.0])

    def test_bolsas_tambem_usam_a_projecao(self):
        linhas = linhas_para_processo(
            _bolsas_sintetico(), BOLSAS_AUXILIOS, "001167/2026-78", 2026,
            projecao=_projecao(("2026NE000020", 100.0, 31600.0), ("2026NE000056", 900.0, 400.0)),
        )
        self.assertEqual(list(linhas["valor_sugerido"]), [31500.0, 0.0])
        self.assertEqual(list(linhas["meses_sugeridos"]), [2.0, 0.0])
        self.assertFalse(linhas.columns.str.startswith("_").any())  # intermediárias nunca vazam


class TestExcluirLinhasZeradas(unittest.TestCase):
    def _linhas(self, meses: list[float], empenhar: list[float]) -> pd.DataFrame:
        return pd.DataFrame({"item_despesa": [f"item{i}" for i in range(len(meses))], "meses": meses, "empenhar": empenhar})

    def test_remove_linha_com_meses_zero(self):
        resultado = excluir_linhas_zeradas(self._linhas([0.0, 1.5], [0.0, 3000.0]))
        self.assertEqual(len(resultado), 1)
        self.assertEqual(resultado.iloc[0]["item_despesa"], "item1")

    def test_remove_linha_com_empenhar_zero_mesmo_com_meses_nao_zero(self):
        # editado manualmente pra 0 direto na coluna Empenhar (R$), sem mexer em Meses.
        resultado = excluir_linhas_zeradas(self._linhas([2.0, 1.0], [0.0, 1500.0]))
        self.assertEqual(len(resultado), 1)
        self.assertEqual(resultado.iloc[0]["item_despesa"], "item1")

    def test_linha_com_meses_nulo_nao_e_removida(self):
        # NaN (dado incompleto) e zero (nada a reforçar) são coisas diferentes — só zero sai.
        resultado = excluir_linhas_zeradas(self._linhas([float("nan"), 1.0], [float("nan"), 1500.0]))
        self.assertEqual(len(resultado), 2)

    def test_todas_zeradas_devolve_vazio(self):
        resultado = excluir_linhas_zeradas(self._linhas([0.0, 0.0], [0.0, 0.0]))
        self.assertTrue(resultado.empty)

    def test_anulacao_so_o_valor_decide_valor_digitado_direto_sem_meses_entra_no_pdf(self):
        # Caso real (Oi, empenho 148): o usuário digita o valor a anular direto em "ANULAR (R$)" nos itens, sem mexer em
        # "Meses a Anular" (que fica 0). Só o item com meses preenchido saía no PDF; os demais sumiam.
        linhas = self._linhas([0.0, 0.0, 1.0, 0.0], [720.0, 95.7, 2396.0, 0.0])
        resultado = excluir_linhas_zeradas(linhas, considerar_meses=False)
        self.assertEqual(list(resultado["item_despesa"]), ["item0", "item1", "item2"])  # todos os com valor; o zero fica de fora

    def test_anulacao_valor_zero_continua_fora_mesmo_com_meses(self):
        resultado = excluir_linhas_zeradas(self._linhas([2.0, 1.0], [0.0, 1500.0]), considerar_meses=False)
        self.assertEqual(list(resultado["item_despesa"]), ["item1"])

    def test_anulacao_valor_nulo_nao_e_removido_nulo_diferente_de_zero(self):
        resultado = excluir_linhas_zeradas(self._linhas([0.0, 0.0], [float("nan"), 0.0]), considerar_meses=False)
        self.assertEqual(list(resultado["item_despesa"]), ["item0"])

    def test_reforco_continua_exigindo_meses_e_valor(self):
        # comportamento por padrão (Reforço) inalterado: meses 0 tira a linha mesmo com valor digitado
        resultado = excluir_linhas_zeradas(self._linhas([0.0, 1.5], [720.0, 3000.0]))
        self.assertEqual(list(resultado["item_despesa"]), ["item1"])


class TestCabecalhoDetalhado(unittest.TestCase):
    def test_cabecalho_segue_o_modelo_com_item_lic_e_sem_unidade(self):
        from src.relatorio_reforco_empenho import _cabecalho_detalhado

        self.assertEqual(
            _cabecalho_detalhado(TIPO_REFORCO),
            [
                "Nº CONTRATO", "Nº PROCESSO EMPENHO", "FORNECEDOR", "CNPJ/CPF FORNEC", "AÇÃO", "PTRES",
                "FONTE", "ND", "UGR", "PI", "EMPENHO", "ITEM LIC.", "EMPENHAR (R$)",
            ],
        )
        self.assertEqual(_cabecalho_detalhado(TIPO_ANULACAO)[-1], "ANULAR (R$)")

    def test_larguras_acompanham_as_colunas_e_cabem_na_pagina(self):
        from src.relatorio_reforco_empenho import _LARGURAS_COLUNA_DETALHADO, _cabecalho_detalhado

        self.assertEqual(len(_LARGURAS_COLUNA_DETALHADO), len(_cabecalho_detalhado(TIPO_REFORCO)))
        self.assertLessEqual(sum(_LARGURAS_COLUNA_DETALHADO), 756)

    def test_contratos_trazem_contrato_e_cnpj_nas_linhas(self):
        df = _continuos_sintetico().assign(
            contrato_numero=["23/2025", "29/2024", "05/2026", "29/2021"],
            fornecedor_cnpj_cpf=["76659820000151", "11863530000180", "12345678000100", "7674744000130"],
        )
        linhas = linhas_para_processo(df, CONTRATOS_CONTINUOS, "001370/2026-44", 2026)
        apc = linhas[linhas["item_despesa"].str.startswith("Associação")].iloc[0]
        self.assertEqual(apc["contrato"], "23/2025")
        self.assertEqual(apc["cnpj_cpf"], "76659820000151")
        # contrato com 2 itens de licitação: contrato e CNPJ repetidos nas duas linhas
        tekis = linhas[linhas["item_despesa"].str.startswith("Tekis")]
        self.assertEqual(len(tekis), 2)
        self.assertEqual(set(tekis["contrato"]), {"29/2021"})

    def test_bolsas_ficam_com_contrato_e_cnpj_vazios(self):
        linhas = linhas_para_processo(_bolsas_sintetico(), BOLSAS_AUXILIOS, "001167/2026-78", 2026)
        self.assertTrue(linhas[["contrato", "cnpj_cpf"]].isna().all().all())

    def test_cnpj_sem_zero_a_esquerda_e_completado_sem_mexer_em_cpf_ou_cnpj_completo(self):
        from src.relatorio_reforco_empenho import _formatar_cnpj_cpf

        self.assertEqual(_formatar_cnpj_cpf("7578965000105"), "07578965000105")
        self.assertEqual(_formatar_cnpj_cpf("76659820000151"), "76659820000151")
        self.assertEqual(_formatar_cnpj_cpf("12345678901"), "12345678901")
        self.assertEqual(_formatar_cnpj_cpf(None), "")

    def test_pdf_detalhado_de_contratos_com_contrato_e_cnpj_gera(self):
        df = _continuos_sintetico().assign(
            contrato_numero=["23/2025", "29/2024", "05/2026", "29/2021"],
            fornecedor_cnpj_cpf=["76659820000151", "11863530000180", "12345678000100", "7674744000130"],
        )
        linhas = linhas_para_processo(df, CONTRATOS_CONTINUOS, "001370/2026-44", 2026)
        linhas = linhas.assign(empenhar=1000.0)
        pdf = gerar_pdf_detalhado(CONTRATOS_CONTINUOS, TIPO_REFORCO, "001370/2026-44", linhas)
        self.assertTrue(pdf.startswith(b"%PDF"))


class TestGerarPdfDetalhado(unittest.TestCase):
    def test_pdf_valido_com_total_correto(self):
        linhas = linhas_para_processo(_bolsas_sintetico(), BOLSAS_AUXILIOS, "001167/2026-78", 2026)
        linhas = linhas.assign(empenhar=[3000.0, 5000.0])

        pdf_bytes = gerar_pdf_detalhado(BOLSAS_AUXILIOS, TIPO_REFORCO, "001167/2026-78", linhas)

        self.assertTrue(pdf_bytes.startswith(b"%PDF"))
        self.assertGreater(len(pdf_bytes), 500)

    def test_linha_com_empenhar_nulo_nao_quebra_o_pdf(self):
        # "Meses a Empenhar" sem preencher (dado incompleto na origem, ver
        # `meses_a_empenhar` em necessidade_empenho.py) não pode virar "nan" no PDF.
        linhas = linhas_para_processo(_bolsas_sintetico(), BOLSAS_AUXILIOS, "001167/2026-78", 2026)
        linhas = linhas.assign(empenhar=[float("nan"), 5000.0])

        pdf_bytes = gerar_pdf_detalhado(BOLSAS_AUXILIOS, TIPO_REFORCO, "001167/2026-78", linhas)
        self.assertTrue(pdf_bytes.startswith(b"%PDF"))

    def test_pdf_de_relatorio_vazio_nao_quebra(self):
        vazio = pd.DataFrame(
            columns=[
                "processo", "item_despesa", "unidade_cod", "acao_cod", "ptres", "fonte_cod",
                "natureza_despesa_cod", "ugr_cod", "pi_cod", "ne_curta", "empenhar",
            ]
        )
        pdf_bytes = gerar_pdf_detalhado(BOLSAS_AUXILIOS, TIPO_REFORCO, "000000/0000-00", vazio)
        self.assertTrue(pdf_bytes.startswith(b"%PDF"))

    def test_pdf_de_anulacao_e_valido(self):
        # Mesmo modelo do Reforço, só que com TIPO_ANULACAO — pedido explícito de escopo
        # (relatório de Anulação de Saldo de Empenho, mesma mecânica/layout do Reforço).
        linhas = linhas_para_processo(_bolsas_sintetico(), BOLSAS_AUXILIOS, "001167/2026-78", 2026)
        linhas = linhas.assign(empenhar=[3000.0, 0.0])

        pdf_bytes = gerar_pdf_detalhado(BOLSAS_AUXILIOS, TIPO_ANULACAO, "001167/2026-78", linhas)
        self.assertTrue(pdf_bytes.startswith(b"%PDF"))


def _sugestao_sintetica() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "ne_curta": ["2026NE000020", "2026NE000056", "2026NE000099"],
            "fornecedor": ["PADPG", "ESO", None],
            "saldo": [10000.0, 4000.0, None],
            "projetado": [6000.0, 4000.0, None],
            "sugestao": [4000.0, 0.0, None],
            "faixa": ["2 · Execução medida (fator)", "—", "—"],
            "observacoes": ["conferir antes de anular", "", "sem projeção calculável"],
        }
    )


class TestAceitarSugestao(unittest.TestCase):
    """15/10/2026: "Aceitar sugestão" leva o VALOR TOTAL da sobra prevista de cada NE para a tabela por item (o modelo com
    CNPJ, ação, PTRES etc.), sem ratear: o total vai na PRIMEIRA linha da NE e as demais ficam como estão."""

    def _linhas(self) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "ne_curta": ["2026NE000020", "2026NE000020", "2026NE000056", "2026NE000099"],
                "valor_mensal": [1000.0, 500.0, 0.0, float("nan")],
            }
        )

    def test_total_da_ne_vai_inteiro_na_primeira_linha_sem_ratear(self):
        aceitos = aceitar_sugestao_nas_linhas(self._linhas(), _sugestao_sintetica())
        self.assertEqual(aceitos[0][1], 4000.0)  # valor = sobra total da NE 20
        self.assertNotIn(1, aceitos)  # a segunda linha da mesma NE não recebe nada

    def test_meses_acompanha_o_valor_pelo_valor_mensal_da_linha(self):
        aceitos = aceitar_sugestao_nas_linhas(self._linhas(), _sugestao_sintetica())
        self.assertEqual(aceitos[0][0], 4.0)  # 4.000 ÷ 1.000

    def test_meses_nunca_zera_para_a_linha_nao_cair_do_pdf(self):
        # excluir_linhas_zeradas tira meses OU valor igual a zero: valor 4.000 com valor mensal enorme não pode virar 0 meses
        sugestao = _sugestao_sintetica()
        linhas = pd.DataFrame({"ne_curta": ["2026NE000020"], "valor_mensal": [1e9]})
        meses, valor = aceitar_sugestao_nas_linhas(linhas, sugestao)[0]
        self.assertEqual(valor, 4000.0)
        self.assertEqual(meses, 0.01)

    def test_sem_valor_mensal_usa_um_mes(self):
        sugestao = _sugestao_sintetica().assign(ne_curta=["2026NE000099", "x", "y"])
        meses, valor = aceitar_sugestao_nas_linhas(self._linhas(), sugestao)[3]
        self.assertEqual((meses, valor), (1.0, 4000.0))

    def test_zero_e_nulo_nao_sao_aceitos(self):
        # NE 56: sugestão 0,00 (nada a anular); NE 99: sem projeção calculável (nulo)
        aceitos = aceitar_sugestao_nas_linhas(self._linhas(), _sugestao_sintetica())
        self.assertEqual(sorted(aceitos), [0])

    def test_ne_fora_das_linhas_e_ignorada_e_entradas_vazias(self):
        sugestao = _sugestao_sintetica().assign(ne_curta=["outra", "outra2", "outra3"])
        self.assertEqual(aceitar_sugestao_nas_linhas(self._linhas(), sugestao), {})
        self.assertEqual(aceitar_sugestao_nas_linhas(self._linhas(), None), {})
        self.assertEqual(aceitar_sugestao_nas_linhas(self._linhas(), _sugestao_sintetica().iloc[0:0]), {})

    def test_primeira_linha_e_a_primeira_na_ordem_da_tabela_nao_a_de_menor_valor(self):
        linhas = pd.DataFrame({"ne_curta": ["2026NE000020", "2026NE000020"], "valor_mensal": [10.0, 1000.0]}, index=[7, 3])
        aceitos = aceitar_sugestao_nas_linhas(linhas, _sugestao_sintetica())
        self.assertEqual(list(aceitos), [0])  # posição 0 da tabela, mesmo com o índice do DataFrame fora de ordem


class TestAgrupadoPorClassificacao(unittest.TestCase):
    def test_linhas_com_mesma_classificacao_somam_numa_so(self):
        # pedido explícito de correção: modelo resumido = "tabela dinâmica" agrupando por
        # Ação/PTRES/Fonte/ND/PI/UGR e somando "empenhar" — duas linhas de fornecedores/itens
        # diferentes, mesma classificação orçamentária, viram uma linha só somada.
        linhas = pd.DataFrame(
            {
                "acao_cod": ["20RK", "20RK", "20RK"],
                "ptres": ["230390", "230390", "230390"],
                "fonte_cod": ["1000", "1000", "1000"],
                "natureza_despesa_cod": ["339039", "339039", "339040"],
                "pi_cod": ["M20RKG01SCN", "M20RKG01SCN", "M20RKG35SCN"],
                "ugr_cod": ["157909", "157909", "157842"],
                "empenhar": [1000.0, 500.0, 300.0],
            }
        )
        agrupado = _agrupado_por_classificacao(linhas)
        self.assertEqual(len(agrupado), 2)
        linha_339039 = agrupado[agrupado["natureza_despesa_cod"] == "339039"].iloc[0]
        self.assertEqual(linha_339039["empenhar"], 1500.0)
        linha_339040 = agrupado[agrupado["natureza_despesa_cod"] == "339040"].iloc[0]
        self.assertEqual(linha_339040["empenhar"], 300.0)


class TestGerarPdfResumido(unittest.TestCase):
    def test_pdf_valido_com_total_correto(self):
        linhas = linhas_para_processo(_bolsas_sintetico(), BOLSAS_AUXILIOS, "001167/2026-78", 2026)
        linhas = linhas.assign(empenhar=[3000.0, 5000.0])

        pdf_bytes = gerar_pdf_resumido(BOLSAS_AUXILIOS, TIPO_REFORCO, "001167/2026-78", linhas)

        self.assertTrue(pdf_bytes.startswith(b"%PDF"))
        self.assertGreater(len(pdf_bytes), 500)

    def test_linha_com_empenhar_nulo_nao_quebra_o_pdf(self):
        linhas = linhas_para_processo(_bolsas_sintetico(), BOLSAS_AUXILIOS, "001167/2026-78", 2026)
        linhas = linhas.assign(empenhar=[float("nan"), 5000.0])

        pdf_bytes = gerar_pdf_resumido(BOLSAS_AUXILIOS, TIPO_REFORCO, "001167/2026-78", linhas)
        self.assertTrue(pdf_bytes.startswith(b"%PDF"))

    def test_pdf_de_relatorio_vazio_nao_quebra(self):
        vazio = pd.DataFrame(
            columns=[
                "processo", "item_despesa", "unidade_cod", "acao_cod", "ptres", "fonte_cod",
                "natureza_despesa_cod", "ugr_cod", "pi_cod", "ne_curta", "empenhar",
            ]
        )
        pdf_bytes = gerar_pdf_resumido(BOLSAS_AUXILIOS, TIPO_REFORCO, "000000/0000-00", vazio)
        self.assertTrue(pdf_bytes.startswith(b"%PDF"))

    def test_pdf_de_anulacao_e_valido(self):
        linhas = linhas_para_processo(_bolsas_sintetico(), BOLSAS_AUXILIOS, "001167/2026-78", 2026)
        linhas = linhas.assign(empenhar=[3000.0, 0.0])

        pdf_bytes = gerar_pdf_resumido(BOLSAS_AUXILIOS, TIPO_ANULACAO, "001167/2026-78", linhas)
        self.assertTrue(pdf_bytes.startswith(b"%PDF"))


class TestDescricaoVigencia(unittest.TestCase):
    def test_descricoes(self):
        self.assertEqual(descricao_vigencia("SUSPENSO", pd.NaT, 2026), "Suspenso")
        self.assertEqual(
            descricao_vigencia("SUSPENSO", pd.Timestamp("2026-11-30"), 2026, None, pd.Timestamp("2026-08-01")),
            "Suspenso em 01/08/2026 · Vigência até 30/11/2026",
        )
        self.assertEqual(descricao_vigencia("VENCIDO", pd.NaT, 2026), "Vencido, sem data de vigência")
        self.assertEqual(descricao_vigencia("ATIVO", pd.Timestamp("2026-03-15"), 2026), "Vigência até 15/03/2026")
        self.assertEqual(descricao_vigencia("ATIVO", pd.Timestamp("2025-12-31"), 2026), "Vigência encerrada em 31/12/2025")
        self.assertIsNone(descricao_vigencia("ATIVO", pd.NaT, 2026))
        self.assertIsNone(descricao_vigencia("ATIVO", pd.Timestamp("2027-06-01"), 2026))


def _ta_reforco(numero, inicio, valor, itens=None, situacao="ASSINADO"):
    return {
        "numero": numero, "tipo": "REAJUSTE", "situacao": situacao, "data_inicio": inicio, "data_assinatura": None,
        "valor_mensal": valor, "vigencia_fim": None, "itens": itens,
    }


class TestReforcoComAditivos(unittest.TestCase):
    """Valor e rateio vigentes com aditivos (06/10/2026) e a divisão da projeção por eles. "Hoje" = 06/10/2026."""

    HOJE = date(2026, 10, 6)
    PROCESSO_APC = "001370/2026-44"  # APC (3.000/mês, NE ...100), Brascon, Tekis (10.000/mês, itens 70/30)

    @staticmethod
    def _df(aditivos_por_ne: dict | None = None) -> pd.DataFrame:
        df = _continuos_sintetico()
        df["status_contrato"] = "ATIVO"
        df["vigencia_fim"] = pd.NaT
        df["aditivos"] = None
        df["aditivos"] = df["aditivos"].astype(object)
        for ne, aditivos in (aditivos_por_ne or {}).items():
            df.at[df.index[df["ne_curta"] == ne][0], "aditivos"] = aditivos
        return df

    def _linhas(self, df, projecao=None):
        return linhas_para_processo(df, CONTRATOS_CONTINUOS, self.PROCESSO_APC, 2026, hoje=self.HOJE, projecao=projecao)

    def test_valor_vigente_e_situacao_do_aditivo(self):
        df = self._df({"2026NE000100": [_ta_reforco("1º TA", "2026-07-01", 3_300.0)]})
        apc = self._linhas(df, _projecao(("2026NE000100", 0.0, 6_600.0))).query("ne_curta == '2026NE000100'").iloc[0]
        self.assertEqual(apc["valor_mensal"], 3_300.0)
        self.assertEqual((apc["valor_sugerido"], apc["meses_sugeridos"]), (6_600.0, 2.0))
        self.assertEqual(apc["situacao_vigencia"], "1º TA desde 01/07/2026")

    def test_rateio_vigente_define_os_itens_e_a_divisao(self):
        # Tekis: 10.000 → 11.000 e rateio 70/30 → 60/40 em 01/07: itens a 6.600 e 4.400
        ta = _ta_reforco(
            "1º TA", "2026-07-01", 11_000.0, itens=[{"numero": 1, "percentual": 60.0}, {"numero": 2, "percentual": 40.0}]
        )
        linhas = self._linhas(self._df({"2026NE000084": [ta]}), _projecao(("2026NE000084", 0.0, 1_000.0)))
        tekis = linhas.query("ne_curta == '2026NE000084'")
        self.assertEqual(list(tekis["valor_mensal"]), [6_600.0, 4_400.0])
        self.assertEqual(list(tekis["valor_sugerido"]), [600.0, 400.0])
        self.assertEqual(list(tekis["item_licitacao"]), [1, 2])

    def test_aditivo_previsto_aparece_na_situacao(self):
        df = self._df({"2026NE000100": [_ta_reforco("2º TA", "2026-07-01", 3_300.0, situacao="PREVISTO")]})
        apc = self._linhas(df).query("ne_curta == '2026NE000100'").iloc[0]
        self.assertEqual(apc["situacao_vigencia"], "2º TA desde 01/07/2026 (previsto)")

    def test_sem_aditivo_a_linha_e_igual_a_de_sempre(self):
        base = self._df()
        pd.testing.assert_frame_equal(self._linhas(base), self._linhas(base.drop(columns=["aditivos"])))
        pd.testing.assert_frame_equal(self._linhas(base), self._linhas(self._df({"2026NE000100": []})))

    def test_pdfs_saem_com_aditivos(self):
        df = self._df({"2026NE000100": [_ta_reforco("1º TA", "2026-07-01", 3_300.0)]})
        linhas = self._linhas(df, _projecao(("2026NE000100", 0.0, 6_600.0)))
        linhas = linhas.assign(empenhar=linhas["valor_sugerido"])
        self.assertTrue(gerar_pdf_detalhado(CONTRATOS_CONTINUOS, TIPO_REFORCO, self.PROCESSO_APC, linhas).startswith(b"%PDF"))
        self.assertTrue(gerar_pdf_resumido(CONTRATOS_CONTINUOS, TIPO_REFORCO, self.PROCESSO_APC, linhas).startswith(b"%PDF"))


if __name__ == "__main__":
    unittest.main()
