# Reforço pela projeção — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans (execução na própria sessão; `AGENTS.md`:
> "Aprovado" = implementar integralmente).

**Goal:** a sugestão do Reforço vem somente de `projetado até dezembro − saldo` por NE.

**Architecture:** `sobra_empenho` ganha a leitura "falta" da mesma tabela da Anulação; `relatorio_reforco_empenho`
perde a conta contratual e divide o total da NE entre as linhas; a UI recebe a tabela de projeção para os dois tipos.

**Tech Stack:** Python, pandas, Streamlit, pytest.

**Spec:** `docs/superpowers/specs/2026-12-01-reforco-pela-projecao-design.md`

## Global Constraints

- Nulo ≠ zero: sem projeção é "—", nunca 0,00. Fixtures em `tests/fixtures/` não são alteradas.
- Testes: `python -m pytest tests -n 8 --dist loadfile`. Commit/push só com pedido do usuário.

## Review Focus

- NE com vários itens e total que não divide em centavos → a soma das linhas é exatamente o total.
- NE em dois processos → o total não é repetido.
- Sugestão minúscula sobre valor mensal alto → meses 0,01, a linha continua no PDF.
- Saldo desconhecido → sem sugestão (nulo).
- Projeção indisponível → tela avisa, campos "—", sem erro.

### Task 1: sugestão por NE — `src/sobra_empenho.py`, `tests/test_sobra_empenho.py`

Produces: `COLUNAS_REFORCO = ["ne_curta","fornecedor","saldo","projetado","sugestao","sobra","observacoes"]`;
`sugestao_reforco_por_ne(tabela: pd.DataFrame | None, nes: Iterable[str]) -> pd.DataFrame`.
- [ ] testes que falham (falta, sobra, zero, nulo, fora da projeção) · [ ] implementar · [ ] passar

### Task 2: linhas do relatório — `src/relatorio_reforco_empenho.py` e testes

Consumes: Task 1. Produces: `linhas_para_processo(df, spec, processo, ano_referencia, hoje=None, projecao=None)`
com colunas `meses_sugeridos` e `valor_sugerido`.
- [ ] trocar os testes da conta contratual pelos da projeção (falham) · [ ] remover a conta por calendário/vigência
  e os campos `coluna_valor_empenhado`, `coluna_inicio_execucao`, `coluna_meses_no_ano` · [ ] passar
- [ ] `tests/_retrato_contratos.py`: retrato do Reforço compara só NE, item e valor mensal (fixture intacta)

### Task 3: tela e páginas — `src/ui_relatorio_reforco_empenho.py`, `app_pages/{contratos_continuos,bolsas_auxilios}.py`

Consumes: Tasks 1–2. Produces: `render_botao_relatorio(df, spec, chave, ano_referencia, projecao=None)`;
`html_sugestao_reforco(sugestao) -> str`.
- [ ] testes de tela que falham · [ ] implementar quadro, avisos e semente exata · [ ] passar

### Task 4: README, suíte completa e conferência nos dados reais
- [ ] README · [ ] suíte · [ ] recálculo somente leitura: totais de Reforço = necessidade pela execução
