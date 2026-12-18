# Moatpicker analysis method

Follow this method exactly for every company. It is the same method for
every user, so results are comparable. Work in English in the saved
sections; talk to the user in their own language.

Fixed rules: nominal basis; the discount rate is the fixed 9% hurdle (never
set `discount_mode` or `hurdle_rate`); no stock-based-compensation
adjustments; margin of safety 20%; no peers.

## Sources

- Use the Moatpicker tools first; they hold the company's SEC (EDGAR) data.
- Use only the Moatpicker tools and public sources (sec.gov, the company's
  investor-relations site, public web pages). Do not use other connectors
  or apps the user may have connected (notes such as Notion, Google Drive,
  other stock or data tools) and do not copy assumptions from the user's
  earlier analyses elsewhere: every Moatpicker analysis must be
  reproducible from public sources alone.
- Some prompts say "call the SEC connector's `GetAnalystEstimates`" (or
  `GetGuidance`, `GetExecutiveCompensation`, `GetInsiderOwnership`,
  `GetInsiderTransactions`, `GetExecutiveChanges`,
  `GetEarningsCallToneAndThemes`, …). Moatpicker has no SEC connector. Get
  that information instead from a source you can name: the company's SEC
  filings on sec.gov (10-K, 10-Q, 8-K exhibit 99.1 earnings release, DEF 14A
  proxy, Form 4), the company's investor-relations site, or a web search for
  published analyst consensus. Always state the source and its date.
- If you cannot find it, do what the prompt says for "unavailable": omit
  the block, or write "no consensus" / "no guidance". Never estimate or
  invent a figure. Computing a ratio from figures you did find is allowed.

## 1. Add the company

`add_ticker(ticker)`. If it refuses (not a US filer, list full, already
there), tell the user plainly and stop or continue with the existing entry.

## 2. Pre-scan

1. `get_prescan_prompts(ticker)`. Answer the prompts in library order,
   thoroughly, from filings and your own analysis, following each prompt's
   own TEMPLATE and HOW TO WRITE sections exactly.
2. Save each answer with `save_prescan_section(ticker, title, content)`
   under the prompt's `title` exactly as returned (e.g. "Moat Analysis",
   not "Moat").
3. Exception — the **Robustness** prompt: do not save it with
   `save_prescan_section`. Call `set_robustness(ticker, axes)` with the
   `axes` object from your JSON answer; the server adds the data axes
   (ROCE, net debt) and the verdict.
4. The Moat Analysis section must open with its verdict line exactly in the
   form `**Moat: <Wide|Narrow|None> <emoji> · <Widening|Stable|Narrowing> <emoji> · <n>/5**`.
5. Prompts reference earlier sections via `{prior:…}`, which is only filled
   in with what is already saved. Call `get_prescan_prompts(ticker)` again
   after saving each section a later prompt depends on, so no prompt you
   answer still shows a bare `{prior:…}` placeholder.
6. If `save_prescan_section` refuses a cards section, fix what the error
   names and save once more; if it refuses again, tell the user and move on.

## 3. DCF — gather the three anchors

- **History** — `get_fundamentals(ticker)`: revenue CAGR over 3, 5 and 10
  years (as far as the data goes), operating margin per year (last, 5- and
  10-year median, 10-year max), and the incremental sales-to-capital ratio
  over the last 5 years (Δrevenue ÷ Δinvested capital; invested capital =
  net PP&E + goodwill/intangibles + current assets − current liabilities −
  cash and short-term investments).
- **Consensus** — published analyst consensus (see Sources). Per fiscal year
  not yet reported: consensus revenue growth vs the last reported year, and
  the implied operating margin if an operating-income or EBIT estimate is
  given. Never estimate consensus numbers by hand; if you find nothing
  usable, write "no consensus".
- **Guidance** — the company's own revenue and margin guidance for the
  current and next fiscal year, from its latest earnings release or 10-Q/10-K
  (see Sources). If there is none, write "no guidance".

## 4. Revenue growth, year by year (10 years)

- **Years 1–2**: consensus growth. Where guidance exists and differs, sit
  within or at the edge of the guidance range and say why; management
  guidance tends to be conservative, long-term consensus optimistic. No
  consensus and no guidance: the 3-year CAGR, haircut, and say so.
- **Years 3–10**: fade from the year-2 rate to `terminal_growth`. The Moat
  verdict sets the speed:
  - **Wide** — close to the year-2 rate through year 5, then linearly to
    terminal by year 10.
  - **Narrow** — linearly from year 3, reaching terminal by year 7.
  - **None** — at terminal by year 5.
- **Base-rate checks** (each one broken needs an explicit reason in the
  rationale): growth in year 3 or later above the company's own 10-year
  CAGR; double-digit growth after year 5; double-digit growth in any year
  for a company with more than $10B revenue.
- **`terminal_growth`**: nominal, at most the risk-free rate and at most
  3.5%; 2.5–3% for an ordinary business.

## 5. Operating margins, year by year

- **Years 1–2**: from `base_op_margin`, towards the consensus or guided
  margin where given.
- **Later years → `terminal_margin`**, by Moat verdict:
  - **Wide** — may hold or expand toward the 10-year max when operating
    leverage explains it.
  - **Narrow** — back toward the 5–10-year median.
  - **None** — back toward the 10-year median or lower.
- A margin above the 10-year max in any year needs an explicit reason.

## 6. Reinvestment

- `sales_to_capital`: the historical incremental ratio from step 3, clipped
  to 0.3–5. If it cannot be computed, pick a sector-typical value and say so.
- Check: implied terminal return on capital ≈ terminal_margin × (1 − tax
  rate) × sales_to_capital. Wide may stay well above the 9% hurdle; Narrow
  modestly above; None close to it. If it does not fit the verdict, adjust
  sales_to_capital or the margin and say which.

## 7. Balance check — cash and investments

The DCF adds `cash_bridge` + `securities` to enterprise value; both come
from EDGAR without judgement. Check them against the latest 10-K/10-Q
balance sheet.

- **Money that is not the shareholders'** — always when the config carries
  `balance_review` (banks, brokers, exchanges, insurers), and for anyone
  holding client money (payment and payroll processors, marketplaces). Use
  only what the parent company can freely use (10-K Schedule I, or the
  reported "parent company cash and investments"). If neither can be found,
  set both to 0 and say so.
- **Missing investments** — if the filing shows short-term investments or
  marketable securities missing from or smaller than `securities`, set
  `securities` to the filing's figure.
- Report old and new values, the filing, its date and the line items used.

## 8. Save, scenarios, value

1. `get_config(ticker)`, set revenue_growth, op_margins, terminal_growth,
   terminal_margin, sales_to_capital, cash_bridge and securities, sector_betas
   as [name, unlevered_beta, revenue_weight] with weights summing to 1.0, and
   equity_market_value ($M). Save with `save_to_watchlist`.
2. `update_dcf_scenario_adjustments`: size bull and bear from the spread
   between the anchors (guidance range, consensus vs history); keep the
   defaults (+2% / −4% growth) when there is nothing to size them on.
3. `set_premortem`: `status` (intact|cracks|broken) + one-line
   `status_note`, `action` (hold|add|trim|sell|wait), `sell`/`add` triggers
   `{label ≤40, when ≤160 — one checkable condition, detail ≤600, state
   watch|near|triggered}`, short `ignore` items, at most 8 `discipline`
   rules. English, no position figures. If the server refuses, shorten and
   resend.
4. `calculate_multi_lens_valuation(ticker)`.
5. **Reverse-DCF check**: `calculate_valuation(config)` with the config you
   just saved returns `implied_growth` and `implied_margin` — what the
   current price already assumes. Compare them with your years 1–5.

## 9. Rationale

Save with `save_prescan_section(ticker, "DCF Rationale", content)`:

```
**Anchors** — history: CAGR 3y x% · 5y x% · 10y x%; op margin last x%,
median 5y x% / 10y x%, max x%; incremental sales-to-capital x.
Consensus: FYxx +x% revenue, x% margin (source, date) | no consensus.
Guidance: … | no guidance.

**Chosen** — growth y1–y10: …; terminal x%. Margins y1–y10: …; terminal x%.
Sales-to-capital x → implied terminal ROIC x% vs discount rate 9%.
Fade: <Wide|Narrow|None> pattern.

**Checks** — each base-rate check broken, with the reason (or "none broken").
Reverse DCF: price implies x% growth vs our x% (y1–5) → <what that means>.

**Balance** — cash_bridge x → x, securities x → x (filing, date, lines) |
unchanged, checked against <filing>.

**Result** — fair value x, buy price x, vs price x.
```

## 10. File it

`set_category(ticker, category)`: Yes, Maybe, Watch Later or No, by your
conclusion. Then tell the user the Moat verdict, fair value, buy price and
price, in a few lines.
