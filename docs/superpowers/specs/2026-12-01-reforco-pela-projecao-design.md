# Reforço de empenho somente pela projeção — desenho (aprovado em 01/12/2026)

## Intenção

A sugestão do Relatório de Reforço de Empenho (Contratos Contínuos e Bolsas e Auxílios) deixa de usar o custo
contratual até o mês vigente e passa a vir **somente** da projeção pela execução. Pedidos do usuário: "quero que
passe a ser somente pela projeção" e "se o valor for negativo, ele tem que ir pra sugestão de anulação".

## Regra

Por NE: **projetado até dezembro − saldo do empenho**, da mesma tabela que a Anulação já usa
(`sobra_empenho.sobra_por_ne`, com os ajustes manuais vigentes, sem contrato antecessor).

| Resultado | Reforço | Anulação (inalterada) |
|---|---|---|
| Positivo | preenchido, dividido entre as linhas da NE | sem sugestão |
| Negativo | zerado, aviso "sobra: ver Anulação" | sugere o valor absoluto |
| Zero | zerado | nada a anular |
| Sem projeção ou saldo desconhecido, ou NE fora da projeção | "—" com aviso, nunca zero | "—" com aviso |

- Divisão entre as linhas da NE: proporcional ao valor mensal de cada linha (para itens de licitação é o percentual
  vigente), em centavos, somando exatamente o total. Sem valor mensal utilizável: total na primeira linha.
  NE presente em mais de um processo: divide entre todas as linhas, para o total não ser pedido duas vezes.
- Meses a empenhar: valor ÷ valor mensal da linha (2 casas, mínimo 0,01; sem valor mensal, 1,00). O valor sugerido
  é o exato, não recalculado a partir dos meses arredondados.
- A tela do Reforço ganha o quadro "Sugestão de reforço por NE" (saldo, projetado, sugestão, observações).
- Edição por linha, PDFs, quadros de Necessidade de Empenho e a Anulação não mudam.

## Abordagens

1. **Reaproveitar a projeção da Anulação (escolhida):** um só cálculo; uma NE nunca aparece dos dois lados.
2. Cálculo próprio no módulo do Reforço: descartada, risco de divergência entre Reforço e Anulação.

## Fora do escopo

Mudar o filtro do PDF do Reforço (meses **e** valor), aplicar contrato antecessor, remover
`necessidade_ate_mes_vigente` (fica sem uso na produção).
