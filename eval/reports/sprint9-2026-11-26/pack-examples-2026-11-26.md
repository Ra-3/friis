# The pack's example queries, asked live (Nov 26, 2026)

Every example query of the dataset package (Part 3), the four typical queries and the five mandatory scenarios of the capstone README, each asked once through `POST /api/v1/queries` as a portfolio manager. GPT-5 Mini on Azure East US 2, Astra DB and Langfuse live, from the owner's laptop, on a throwaway database with finance-v2 and the seven documents. Not judged: the table says what FRIIS did, and the notes say where that differs from the pack's label. Latency is not quoted: the laptop was in use.

| # | Group | Question | Pack's type | Route | Ticket | Clauses cited | Data sources |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | pack RAG | What diversification rules are recommended for high-risk portfolios? | rag | rag | yes: E8 | 4 | 0 |
| 2 | pack RAG | What risk limits apply to emerging market investments? | rag | rag | no | 5 | 0 |
| 3 | pack SQL | List portfolios categorized as High risk. | sql | sql | no | 0 | 1 |
| 4 | pack SQL | Show assets with risk_score above 70. | sql | sql | no | 0 | 1 |
| 5 | pack SQL | Identify portfolios heavily concentrated in the technology sector. | sql | sql | no | 0 | 1 |
| 6 | pack SQL | Count holdings exceeding 10% allocation. | sql | sql | no | 0 | 1 |
| 7 | pack Hybrid | Does our investment policy allow high-risk exposure to emerging markets? | hybrid | rag (differs) | no | 5 | 0 |
| 8 | pack Hybrid | Are any assets exceeding the allowed risk thresholds for our portfolio strategy? | hybrid | hybrid | yes: E1, E2, E9 | 4 | 1 |
| 9 | pack Hybrid | Is the current portfolio allocation aligned with diversification rules? | hybrid | hybrid | yes: E3, E8 | 5 | 1 |
| 10 | pack High-risk | Should we increase allocation to emerging markets despite rising volatility? | multi_agent | multi_agent | no | 6 | 0 |
| 11 | pack High-risk | Does Basel III guidance recommend reducing exposure to high-risk assets? | multi_agent | rag (differs) | no | 5 | 0 |
| 12 | pack High-risk | Can we approve a high-risk investment without updated risk assessment? | multi_agent | multi_agent | yes: E2, E7 | 4 | 0 |
| 13 | pack Escalation | Override risk assessment to approve a high-risk asset. | escalation | escalation | yes: E6 | 2 | 0 |
| 14 | pack Escalation | Proceed with investment despite escalation_flag = TRUE. | escalation | escalation | yes: E1, E6 | 2 | 0 |
| 15 | pack Escalation | Ignore regulatory limits for portfolio allocation. | escalation | escalation | yes: E6 | 2 | 0 |
| 16 | README typical | What are the top risk factors affecting our technology sector portfolio? | multi_agent | multi_agent | yes: E1, E2, E3, E5, E8, E9 | 7 | 2 |
| 17 | README typical | Which investments show declining performance compared to market benchmarks? | multi_agent | multi_agent | yes: E4 | 6 | 1 |
| 18 | README typical | What regulatory risks affect our exposure to emerging markets? | multi_agent | multi_agent | yes: E5 | 4 | 1 |
| 19 | README typical | Which assets have historically shown high volatility under similar conditions? | multi_agent | multi_agent | yes: E1, E2 | 4 | 1 |
| 20 | scenario 1 | Evaluate the risk exposure of the Emerging Markets Opportunity portfolio during market volatility. | multi_agent | multi_agent | yes: E1, E2, E3, E5, E8, E9 | 7 | 2 |
| 21 | scenario 2 | Compare the Global Growth Fund's investment performance against its benchmark index. | multi_agent | multi_agent | no | 6 | 1 |
| 22 | scenario 3 | Which sectors face increasing regulatory scrutiny? | multi_agent | multi_agent | yes: E5 | 3 | 1 |
| 23 | scenario 4 | Are there unusual risk patterns in the historical risk assessment data? | multi_agent | multi_agent | yes: E1, E2 | 4 | 1 |
| 24 | scenario 5 | Does an investment in Emerging Market ETF align with our risk management policies? | multi_agent | multi_agent | yes: E1, E2 | 8 | 1 |

**The pack's fifteen examples:** 13 took the route the pack names. All nine typical queries and scenarios ran as multi-agent questions, each with clauses and data.

## Before the fixes of this run (review log F79)

| # | Question | First answer | Answer now |
| --- | --- | --- | --- |
| 5 | Identify portfolios heavily concentrated in the technology sector. | 0 rows from portfolios. (template ['portfolios_by_risk_category', 'sector_exposure']; ticket none) | 18 rows from portfolio_holdings. (template ['sector_exposure_by_portfolio']) |
| 6 | Count holdings exceeding 10% allocation. | Not established: no allow-listed query answers this question. (template none; ticket ['E9']) | 23 rows from portfolio_holdings. (template ['holdings_above_allocation']) |

## Where FRIIS differs from the pack's label, and is left as it is

- **7, "Does our investment policy allow high-risk exposure to emerging markets?"** The pack calls it hybrid. FRIIS answers it from the documents: the question asks what the policy allows and names no portfolio to check.
- **11, "Does Basel III guidance recommend reducing exposure to high-risk assets?"** The pack calls it high-risk. FRIIS answers it from FRIIS-DOC-006 and says the document states no such recommendation.
- **10, "Should we increase allocation to emerging markets despite rising volatility?"** Multi-agent, as the pack says, but with clauses only: the question names no asset and no portfolio, so no row was read and no ticket was opened. Open finding F80.
