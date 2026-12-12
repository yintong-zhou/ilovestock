# Strategia di stock picking "3Q+": specifica per l'implementazione

Versione 1.0 · 1 dicembre 2026 · Base: "Stock Picking Strategy" (tecnica delle 3Q), rivisto con l'aggiunta di qualità, valutazione, regime di mercato, rischio di portafoglio e misurazione contro l'S&P 500.

---

## 0. Istruzioni per il coding agent

**Obiettivo.** Estendere l'applicazione esistente perché implementi questa strategia in modo configurabile, testabile e confrontabile con le regole originali del corso, così da misurare se e di quanto batte l'S&P 500.

**Primo passo.** Prima di modificare codice, esplora il codebase e produci una gap analysis: per ogni sezione dalla 3 alla 12 indica cosa esiste già, cosa va modificato e cosa manca, e quali campi della sezione 4 sono disponibili dal provider di dati attuale. Proponi poi un piano a fasi.

**Autonomia.** Puoi leggere il codice, aggiungere moduli, configurazione e test senza chiedere. Chiedi conferma all'utente prima di: cambiare lo schema di dati già esistenti, aggiungere dipendenze o provider di dati a pagamento, rimuovere funzionalità, cambiare il comportamento attuale dell'app.

**Vincoli.**

- Ogni soglia e parametro vive in configurazione, perché le soglie vanno calibrate e confrontate tra profili. Vale anche per i numeri dentro le tabelle e le formule delle sezioni 5-9: i valori di questo documento sono i default. La sezione 3 elenca i parametri principali.
- Implementa due profili selezionabili: `improved` (questo documento) e `baseline_course` (regole originali, 3.2). Il confronto tra i due è il modo per sapere se le modifiche aiutano.
- Un dato mancante non si stima e non si sostituisce: il criterio prende lo stato `MISSING_DATA` (6.3) e il motivo viene registrato.
- Nessun look-ahead: ogni calcolo usa solo informazioni disponibili alla data di valutazione (data di pubblicazione dei conti, non fine trimestre).
- Il comportamento attuale dell'app resta invariato finché il nuovo profilo non viene attivato da configurazione.

**Verifica.** Ogni regola ha almeno un test unitario; i casi minimi sono nella sezione 13. Esegui la suite di test del progetto prima di chiudere ogni fase.

**Precedenza.** Le istruzioni dirette dell'utente prevalgono su questo documento. Se una regola è ambigua o in conflitto con il codice esistente, chiedi invece di scegliere tu. I punti ancora aperti sono nella sezione 14.

---

## 1. Convenzioni

- `t` = data di valutazione. `q` = ultimo trimestre con conti pubblicati entro `t`; `q-1` il trimestre precedente; `q-4` lo stesso trimestre dell'anno prima.
- TTM = somma degli ultimi 4 trimestri per le voci di flusso (ricavi, utili, cash flow). Per le voci patrimoniali (debito, cassa, patrimonio netto) si usa il valore a `q`, oppure la media tra `q` e `q-4` dove indicato.
- YoY = confronto con lo stesso trimestre dell'anno precedente. Su Finviz il campo "EPS Q/Q" / "Sales Q/Q" è in realtà YoY sullo stesso trimestre: nel codice usa nomi espliciti (`revenue_growth_yoy`, `revenue_growth_seq`) per eliminare l'ambiguità.
- R = rischio iniziale per azione = `entry_price - initial_stop`. I risultati dei trade si misurano in multipli di R.
- Giorni = giorni di borsa, salvo "giorni di calendario".
- Percentuali in configurazione come decimali (0.20 = 20%).
- Classi di capitalizzazione (USD): nano < 50M, micro 50M-300M, small 300M-2B, mid 2B-10B, large 10B-200B, mega > 200B.

---

## 2. Pipeline

```mermaid
flowchart LR
  A["Stadio 0<br>Universo e liquidità"] --> B["Stadio 1<br>Filtri eliminatori"]
  B --> C["Stadio 2<br>Scheda a punteggio"]
  C --> D["Stadio 3<br>Regime e segnali"]
  D --> E["Stadio 4<br>Size e vincoli"]
  E --> F["Stadio 5<br>Gestione e uscite"]
  F --> G["Stadio 6<br>Diario e misurazione"]
  G -. calibrazione dei pesi .-> C

```


| 3Q del corso      | Stadi         | Novità rispetto al corso                                                                  |
| ----------------- | ------------- | ----------------------------------------------------------------------------------------- |
| Quali             | 0, 1, 2       | Liquidità, bilancio, qualità degli utili, valutazione, punteggio                          |
| Quando            | 3, 5          | Filtro di regime, volumi sul breakout, ingresso post-trimestrale, uscita per fondamentali |
| Quanto            | 4             | Rischio di gap, rischio aperto totale, limite per industria                               |
| (nuova) Funziona? | 6, sezione 11 | Benchmark corretto, costi e tasse, calibrazione, validazione                              |


Frequenza di calcolo: stadi 0-2 ogni settimana e a ogni nuova trimestrale del titolo; stadi 3-5 ogni giorno a chiusura; stadio 6 a ogni evento (trade, chiusura giornaliera).

---

## 3. Configurazione

### 3.1 Profilo `improved` (default)

```yaml
profile: improved
base_currency: EUR

markets:
  US:
    regime_index: SP500
    benchmark_rs: SP500                 # forza relativa
    benchmark_primary: SP500_TR         # obiettivo: battere l'S&P 500 total return
    benchmark_secondary: SP600_TR       # oppure RUSSELL2000_TR
    min_price: 5.0                      # USD
    min_adv_value: 5000000              # controvalore medio 50 gg, USD
    min_market_cap: 300000000           # USD
  IT:
    regime_index: FTSE_ITALIA_ALL_SHARE
    benchmark_rs: STOXX600              # come nel corso
    benchmark_primary: SP500_TR
    benchmark_secondary: FTSE_ITALIA_SMALL_CAP_TR
    min_price: 1.0                      # EUR, da calibrare
    min_adv_value: 500000               # EUR, da calibrare
    min_market_cap: 100000000           # EUR, da calibrare

universe:
  min_quarters_history: 8
  max_position_pct_of_adv: 0.01
  allow_micro_caps: false
  exclude_types: [ETF, FUND, SPAC_PRE_MERGER, PREFERRED, WARRANT]

knockout:
  max_net_debt_to_ebitda: 3.0
  min_cash_runway_years: 2.0            # solo se cash flow operativo TTM < 0
  max_share_dilution_yoy: 0.10

growth:
  mode: yoy                             # yoy | sequential_strict (punto aperto 14.1)
  sequential_min_consecutive: 4
  eps_min_base: 0.05                    # EPS di confronto sotto soglia = base non valida

scoring:
  weights_version: "1.1"
  tiers: {primary: 70, secondary: 55}
  max_missing_points: 20
  allow_secondary_when_primary_empty: true
  revisions_lookback_days: 60           # giorni di calendario
  insider_lookback_days: 180            # giorni di calendario
  sector_min_members: 15
  valuation_expensive_percentile: 0.80
  default_tax_rate: 0.21                # per il ROIC se l'aliquota effettiva non è calcolabile
  reverse_dcf:
    discount_rate: 0.10
    terminal_growth: 0.03
    years: 10
    mature_fcf_margin: 0.15
    max_implied_growth_full: 0.20
    max_implied_growth_partial: 0.30

regime:
  index_sma_days: 200
  breadth_threshold: 0.50
  states:
    FULL:     {max_gross_exposure: 1.00, allow_new_entries: true}
    HALF:     {max_gross_exposure: 0.50, allow_new_entries: true}
    RISK_OFF: {allow_new_entries: false}
  force_reduce_on_state_change: false

technical:
  require_rs_line_above_sma: true
  rs_line_sma_weeks: 52
  require_close_above_sma200: true
  use_adx_filter: false                 # se true: regola del corso + DI+ > DI-
  adx_period: 18
  volume_avg_days: 50
  breakout_volume_multiple: 1.5
  max_chase_pct: 0.05
  pivot_fallback: donchian_10w
  donchian_entry_weeks: 10
  base:
    prior_advance_min_pct: 0.30         # aggiunta: il corso non quantifica "l'esplosione"
    prior_advance_max_days: 65
    prior_advance_volume_multiple: 1.2
    max_lookback_days: 65
    type1: {max_retracement: 0.50, min_days: 20, max_days: 65}
    type2: {max_retracement: 0.38, min_days: 5, max_days: 21}
  pullback: {window_days: 10, zone_above_pivot: 0.03, zone_below_pivot: 0.03}
  post_earnings: {max_days_after: 3, min_gap_pct: 0.04, volume_multiple: 2.0}
  earnings_blackout_days: 10
  unknown_earnings_block_after_days: 80 # data trimestrale ignota e ultimo report > 80 gg fa: niente ingresso

risk:
  risk_per_trade: 0.0075
  min_risk_fraction: 0.25               # sotto questa frazione del rischio pieno il trade si salta
  max_weight: 0.10
  max_gap_loss: 0.025
  gap_assumption_default: 0.25
  gap_assumption_high_risk: 0.40
  high_risk_atr_pct: 0.06               # ATR(14)/prezzo
  high_risk_industries: [BIOTECHNOLOGY]
  high_risk_max_market_cap: 300000000   # USD; sotto questa capitalizzazione si usa il gap alto
  max_open_heat: 0.07
  max_positions: 20
  max_sector_weight: 0.25
  max_positions_per_industry: 2
  allow_leverage: false
  stop:
    buffer_pct: 0.005
    min_atr_multiple: 1.0
    max_distance_pct: 0.15
  scale_in: {enabled: true, only_if_in_profit: true}

exits:
  trailing: {mode: donchian_weekly, donchian_weeks: 10}   # donchian_weekly | sma50_close | swing_lows
  partials:
    - {fraction: 0.3333, trigger_r: 2.5, or_extension_over_sma50: 0.25}
  earnings: {check_days_before: 3, hold_if_profit_r_at_least: 1.5, reduce_fraction_otherwise: 0.5}
  fundamental: {deceleration_quarters: 2, require_negative_revisions: true, action: halve}  # halve | exit
  time_stop: {enabled: false, days: 20, min_profit_r: 0.5}

circuit_breakers:
  max_drawdown_from_peak: 0.10
  max_consecutive_losses: 7
  pause_calendar_days: 30

costs_and_taxes:                        # inserire i valori reali del proprio broker
  commission_pct: 0.001
  commission_min: 2.0
  fx_cost_pct: 0.001
  half_spread_by_adv:                   # stima se lo spread reale non è disponibile
    - {min_adv: 50000000, half_spread: 0.0005}
    - {min_adv: 5000000,  half_spread: 0.0015}
    - {min_adv: 0,        half_spread: 0.0040}
  capital_gains_tax: 0.26
  loss_carryforward_years: 4

evaluation:
  review_after_trades: 100
  rolling_window_months: 36
  risk_free: EUR_3M
  core_satellite: {enabled: false, core_weight: 0.60, core_instrument: SP500_UCITS_ACC_EUR, rebalance: annual}

```

### 3.2 Profilo `baseline_course` (regole originali)

Serve solo come termine di paragone.

```yaml
profile: baseline_course
fundamental_filters:
  eps_growth_yoy_min: 0.15              # "EPS growth Q/Q > 15%" (su Finviz = YoY stesso trimestre)
  sales_growth_yoy_min: 0.20
  roe_min: 0.15
  institutional_ownership_max: 0.80
  institutional_transactions_min_exclusive: 0.0
  dividend_yield_must_be_zero: true
  market_cap_classes: [micro, small, mid]
technical:
  rs_line_sma_weeks: 52                 # FR settimanale vs S&P500 (USA) / Stoxx600 (EU) > SMA 52
  donchian_entry_weeks: 10              # chiusura settimanale > banda superiore
  adx: {period: 18, rule: rising_and_below_both_di, rising_lookback_days: 1}
  sma_days: 200
  base: {type1: {max_retracement: 0.50, min_days: 20, max_days: 65},
         type2: {max_retracement: 0.38, min_days: 5, max_days: 21}}
  breakout_requires_volume_expansion: true
  earnings_blackout_days: 10
risk:
  risk_per_trade: 0.01                  # il corso ammette fino al 2%
  max_weight: 0.10
  max_sector_weight: 0.20
  stop_rule: below_most_important_prior_low
  partials: [{fraction: 0.5, trigger_r: 1.0}, {fraction: 0.5, trigger_r: 3.0}]
  trailing: {mode: donchian_weekly, donchian_weeks: 10}
  scale_in: {enabled: true, only_if_in_profit: true}
circuit_breakers: {max_drawdown_from_peak: 0.10, max_consecutive_losses: 7, pause_calendar_days: 30}

```

---

## 4. Dati richiesti

Ogni riga di dati fondamentali deve avere `period_end` e `available_date` (data di pubblicazione). Un dato è utilizzabile alla data `t` solo se `available_date <= t`.


| Gruppo             | Campi                                                                                                                                                                      | Frequenza                 | Usato in   |
| ------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------- | ---------- |
| Prezzi             | open, high, low, close, volume, rettificati per split; dividendi per il total return                                                                                       | Giornaliera               | 3, 5, 7, 9 |
| Benchmark          | S&P 500 (prezzo e total return), S&P 600 o Russell 2000 TR, Stoxx 600, FTSE Italia All-Share e Small Cap; ETF UCITS S&P 500 ad accumulazione in EUR                        | Giornaliera               | 5, 7, 10   |
| Cambio             | EURUSD (USD per 1 EUR)                                                                                                                                                     | Giornaliera               | 8, 10      |
| Conto economico    | revenue, gross\_profit, operating\_income (EBIT), depreciation\_amortization, pretax\_income, income\_tax\_expense, net\_income, eps\_diluted                              | Trimestrale               | 5, 6       |
| Cash flow          | cfo (cash flow operativo), capex                                                                                                                                           | Trimestrale               | 5, 6       |
| Stato patrimoniale | total\_debt, cash\_and\_short\_term\_investments, total\_equity, shares\_diluted\_weighted, shares\_outstanding                                                            | Trimestrale               | 5, 6       |
| Stime              | consensus EPS anno fiscale corrente (FY1) e successivo (FY2) con storico; crescita attesa di lungo periodo se disponibile; consensus EPS e ricavi del trimestre pubblicato | Giornaliera o settimanale | 6, 9       |
| Calendario         | data della prossima trimestrale (confermata o stimata), data e ora dell'ultima                                                                                             | Giornaliera               | 7, 9       |
| Proprietà          | insider ownership %, acquisti/vendite insider (6 mesi), institutional ownership %, variazione istituzionali (13F, disponibili fino a 45 gg dopo il trimestre)              | Settimanale               | 6          |
| Classificazione    | settore, industria, tipo di strumento, stato di quotazione (inclusi delistati)                                                                                             | Settimanale               | 0, 6, 8    |


Mappatura Finviz utile: `EPS Q/Q` → `eps_growth_yoy`, `Sales Q/Q` → `revenue_growth_yoy`, `Inst Own` → `institutional_ownership`, `Inst Trans` → `institutional_change`, `Insider Own` → `insider_ownership`, `Insider Trans` → `insider_change`.


**Fonte Yahoo Finance (default dell'app).** Senza SEC EDGAR non ci sono otto trimestri datati. Lo score usa:

- G-01 ricavi (`Total Revenue`) e G-02 EPS diluito dal conto economico trimestrale di Yahoo, ultimo trimestre contro lo stesso trimestre dell'anno prima (8 punti pieni o 0);
- KO-03 e Q-06 con le azioni diluite medie degli stessi due trimestri;
- G-04, Q-01, Q-05, Q-07, V-02, M-02…M-04 dai dati correnti di Yahoo, e V-01, M-01, M-05 solo nello Screener.

Uno split dopo il trimestre di un anno prima rende EPS e diluizione `MISSING_DATA`: Yahoo potrebbe non averli rettificati. G-03, Q-02…Q-04, V-03, V-04 e U-05 non si valutano, quindi `maximum` scende a 68 nello Screener e a 54 in Analysis. Il quote osservato dopo la chiusura vale per l'ultima seduta.

**Fonte automatica (Yahoo, poi SEC EDGAR).** Lo score resta quello della fonte Yahoo. Se Yahoo non dà la coppia di trimestri per ricavi, EPS o azioni diluite, il valore anno su anno viene dai depositi EDGAR Companyfacts: G-01, G-02, Q-06 e KO-03. Valgono solo i depositi disponibili prima della seduta, con EPS e azioni allineati agli split come nella fonte SEC. I criteri di crescita confrontano sempre la stessa coppia di trimestri (tolleranza 7 giorni sulla data di chiusura):

- stesso ultimo trimestre: EDGAR completa solo i valori che mancano su Yahoo;
- trimestre EDGAR più recente, o nessun trimestre su Yahoo: i valori di Yahoo sono vecchi, quindi ricavi, EPS e azioni vengono tutti da EDGAR, e la reazione agli utili si lega al trimestre EDGAR;
- trimestre Yahoo più recente (risultati annunciati, deposito non ancora disponibile): non si completa nulla e il criterio resta `MISSING_DATA`. Ogni risultato elenca i criteri valutati su dati SEC EDGAR. Un errore di EDGAR lascia il dato `MISSING_DATA` senza escludere il titolo.

Con un contatto SEC configurato, KO-03 cerca in EDGAR Companyfacts le azioni diluite medie ponderate quando Yahoo non può calcolare la diluizione. Se serve, cerca anche nell'allegato ai risultati di un 8-K, quando periodi, valori e unità sono riconoscibili. Il confronto richiede due trimestri dello stesso deposito, disponibile prima della seduta, con una base azionaria univoca. Se è disponibile solo il dato recente o se l'arrotondamento può cambiare l'esito, il dettaglio mostra il valore e il deposito e KO-03 resta `MISSING_DATA`.

---

## 5. Definizioni delle metriche

Notazione: `x[q-k]` è il valore del trimestre `q-k`; `ttm(x, q)` la somma da `q-3` a `q`.

### 5.1 Crescita

```text
yoy(x, k) = (x[q-k] - x[q-k-4]) / abs(x[q-k-4])            k = 0, 1, 2

Validità ricavi:  x[q-k-4] > 0, altrimenti NOT_APPLICABLE
Validità EPS:     eps[q-k-4] >= eps_min_base  AND  eps[q-k] > 0, altrimenti NOT_APPLICABLE
                  (evita percentuali assurde su basi minime o negative)

accel(x) = yoy(x, 0) > yoy(x, 1)                             entrambi validi

sequential_strict(x, n) = x[q] > x[q-1] > ... > x[q-n]       n aumenti consecutivi (n+1 trimestri)

```

Nota su `sequential_strict`: con n = 4 la regola implica anche `x[q] > x[q-4]`, quindi è immune alla stagionalità, ma esclude i settori stagionali. Con n < 4 la stagionalità può produrre falsi positivi (test TC-01).

### 5.2 Qualità

```text
gm_ttm(q) = ttm(gross_profit, q) / ttm(revenue, q)
om_ttm(q) = ttm(ebit, q) / ttm(revenue, q)

tax_rate  = clamp(ttm(income_tax_expense) / ttm(pretax_income), 0, 0.35)  se ttm(pretax_income) > 0
            altrimenti default_tax_rate
nopat     = ttm(ebit) * (1 - tax_rate)
invested_capital = media su q e q-4 di (total_debt + total_equity - cash)
roic      = nopat / invested_capital                          invested_capital <= 0 → NOT_APPLICABLE
roe       = ttm(net_income) / media(total_equity[q], total_equity[q-4])   equity <= 0 → NOT_APPLICABLE

ebitda_ttm = ttm(ebit) + ttm(depreciation_amortization)
net_debt   = total_debt[q] - cash[q]
nd_ebitda  = net_debt / ebitda_ttm                            se ebitda_ttm > 0
           = 0                                                se ebitda_ttm <= 0 e net_debt <= 0 (cassa netta)
           = +inf                                             se ebitda_ttm <= 0 e net_debt > 0

fcf_ttm    = ttm(cfo) - ttm(capex)                            capex come valore positivo
fcf_margin = fcf_ttm / ttm(revenue)
cash_runway_years = cash[q] / (-fcf_ttm)                      solo se ttm(cfo) < 0 e fcf_ttm < 0
cash_conversion   = ttm(cfo) / ttm(net_income)                ttm(net_income) <= 0 → NOT_APPLICABLE
dilution_yoy      = shares_diluted_weighted[q] / shares_diluted_weighted[q-4] - 1   (rettificato per split)

```

### 5.3 Valutazione

```text
market_cap = price * shares_outstanding
ev         = market_cap + total_debt - cash   (+ interessi di minoranza e privilegiate se disponibili)
ev_sales   = ev / ttm(revenue)
ev_ebit    = ev / ttm(ebit)                                   solo se ttm(ebit) > 0

valuation_percentile:
  gruppo = titoli dello stesso settore nell'universo liquido (dopo stadio 0, prima dei filtri eliminatori);
           se il settore ha meno di sector_min_members titoli, si usa l'intero universo
  se ev_ebit valido → rango percentile di ev_ebit tra i pari con ev_ebit valido
  altrimenti        → rango percentile di ev_sales tra tutti i pari
  (percentile alto = più caro)

forward_pe = price / eps_fy1_consensus
growth     = crescita attesa di lungo periodo se disponibile, altrimenti eps_fy2 / eps_fy1 - 1
peg        = forward_pe / (growth * 100)                      eps_fy1 <= 0 o growth <= 0 → NOT_APPLICABLE

rule_of_40 = (ttm(revenue, q) / ttm(revenue, q-4) - 1) * 100 + fcf_margin * 100

reverse_dcf_implied_growth:
  F0 = fcf_ttm se > 0, altrimenti ttm(revenue) * mature_fcf_margin (registrare method = revenue_based)
  trovare g in [-0.5, 1.0] con bisezione (tolleranza 1e-4) tale che
    market_cap = Σ_{i=1..N} F0 (1+g)^i / (1+r)^i  +  [F0 (1+g)^N (1+g_t) / (r - g_t)] / (1+r)^N
  con r = discount_rate, g_t = terminal_growth, N = years
  nessuna soluzione nell'intervallo → implied_growth = +inf (criterio non superato)

```

Il flusso di cassa usato (cash flow operativo meno capex) è levered, quindi il confronto corretto è con la capitalizzazione, non con l'EV.

### 5.4 Prezzo e momentum

```text
sma(n), atr14 (Wilder), atr_pct = atr14 / close
vol_avg50  = media del volume degli ultimi 50 giorni, escluso oggi

rs_12_1          = (P[t-21] / P[t-252]) / (B[t-21] / B[t-252]) - 1          B = benchmark_rs
rs_12_1_pctile   = rango percentile di rs_12_1 nell'universo liquido
rs_line_weekly   = close settimanale titolo / close settimanale benchmark_rs
rs_line_ok       = rs_line_weekly > sma(rs_line_weekly, 52 settimane)

trend_template   = close > sma50 > sma200  AND  sma200[t] > sma200[t-21]
near_high        = close >= 0.75 * max(high, ultimi 252 giorni)

donchian_upper(N) = massimo dei massimi settimanali delle N settimane complete precedenti
donchian_lower(N) = minimo dei minimi settimanali delle N settimane complete precedenti

sector_strength  = per settore, mediana del rendimento a 126 giorni dei componenti; rango tra settori
breadth          = quota degli indici S&P 500, Dow Jones e Nasdaq Composite con close > sma200
adx, +di, -di    = DMI di Wilder, periodo adx_period

```

### 5.5 Stime, reazione agli utili, proprietà

```text
rev_fy1 = eps_fy1_cons[t] / eps_fy1_cons[t - revisions_lookback_days] - 1
rev_fy2 = come sopra per FY2
          (se nel periodo l'anno fiscale è cambiato, confrontare la stessa etichetta di anno fiscale)

earnings_reaction = prima seduta che può reagire alla trimestrale (stesso giorno se pubblicata
                    prima dell'apertura, seduta successiva se dopo la chiusura), entro max_days_after.
                    Vale solo se il trimestre più recente nello score è quello pubblicato:
                    0 < data_trimestrale - period_end <= 120 giorni.

insider_ok       = insider_ownership >= 0.05  OR  acquisti netti insider negli ultimi insider_lookback_days > 0
institutional_ok = institutional_ownership < 0.80  AND  institutional_change > 0

```

---

## 6. Stadi 0-2: selezione

### 6.1 Stadio 0: universo

Un titolo entra nell'universo liquido se rispetta tutte le regole. Ogni esclusione registra il codice.


| ID   | Regola                                                                                  |
| ---- | --------------------------------------------------------------------------------------- |
| U-01 | Mercato tra quelli configurati; tipo di strumento non in `exclude_types`                |
| U-02 | `close >= min_price` del mercato                                                        |
| U-03 | Controvalore medio 50 gg `>= min_adv_value`                                             |
| U-04 | `market_cap >= min_market_cap`, salvo `allow_micro_caps: true`; nessun limite superiore |
| U-05 | Almeno `min_quarters_history` trimestri di dati fondamentali disponibili a `t`          |


### 6.2 Stadio 1: filtri eliminatori

Basta un filtro non superato per escludere il titolo. L'output elenca tutti i filtri falliti, perché l'interfaccia deve mostrare il motivo.


| ID    | Regola                                                          | Perché                                                |
| ----- | --------------------------------------------------------------- | ----------------------------------------------------- |
| KO-01 | `nd_ebitda <= max_net_debt_to_ebitda`                           | Debito eccessivo su aziende piccole                   |
| KO-02 | Se `ttm(cfo) < 0`: `cash_runway_years >= min_cash_runway_years` | Evita chi dovrà fare aumenti di capitale a breve      |
| KO-03 | `dilution_yoy <= max_share_dilution_yoy`                        | Oltre questa soglia la crescita va ai nuovi azionisti |


Se un dato necessario a un filtro eliminatorio manca, il titolo è escluso con codice `KO-xx_MISSING_DATA`: la prudenza qui vale più della copertura.

Eccezione per KO-01 con SEC EDGAR: se il debito netto o l'EBITDA esatti mancano, il filtro usa un limite superiore prudente. Il debito è sostituito dalle passività totali (o dal totale del passivo meno il patrimonio netto dello stesso deposito), la liquidità mancante dalla sola cassa e l'ammortamento mancante dalla sola componente dichiarata. KO-01 passa solo se questo limite rispetta la soglia; altrimenti resta `KO-01_MISSING_DATA`.

### 6.3 Stadio 2: scheda a punteggio (100 punti)


| ID                              | Criterio                                                                    | Pieni            | Parziali                                     |
| ------------------------------- | --------------------------------------------------------------------------- | ---------------- | -------------------------------------------- |
| **Crescita**                    |                                                                             | **27**           |                                              |
| G-01                            | `yoy(revenue, k) >= 0.20` per k = 0, 1, 2                                   | 8                | 4 se vale per k = 0 e uno solo tra k = 1, 2  |
| G-02                            | `yoy(eps, k) >= 0.20` con base valida                                       | 8 se k = 0, 1, 2 | 6 se k = 0, 1; 3 se solo k = 0               |
| G-03                            | `accel(revenue)` e `accel(eps)`                                             | 6                | 3 per ciascuno                               |
| G-04                            | Revisioni delle stime: `rev_fy1 > 0` e `rev_fy2 > 0`                        | 5                | 3 per FY1, 2 per FY2                         |
| **Qualità**                     |                                                                             | **30**           |                                              |
| Q-01                            | `roic >= 0.15` (se ROIC non calcolabile: `roe >= 0.15` e `nd_ebitda < 1.5`) | 6                | 3 se `roic` tra 0.10 e 0.15                  |
| Q-02                            | `gm_ttm(q) - gm_ttm(q-4) >= -0.01`                                          | 5                |                                              |
| Q-03                            | `om_ttm(q) > om_ttm(q-4)`                                                   | 5                |                                              |
| Q-04                            | `cash_conversion >= 0.8`                                                    | 5                |                                              |
| Q-05                            | `fcf_ttm > 0`                                                               | 4                | 2 se negativo ma `fcf_ttm(q) > fcf_ttm(q-4)` |
| Q-06                            | `dilution_yoy <= 0.03`                                                      | 3                |                                              |
| Q-07                            | `insider_ok`                                                                | 2                |                                              |
| **Valutazione**                 |                                                                             | **20**           |                                              |
| V-01                            | `valuation_percentile <= valuation_expensive_percentile`                    | 6                |                                              |
| V-02                            | `peg <= 1.5`                                                                | 6                | 3 se tra 1.5 e 2.0                           |
| V-03                            | `rule_of_40 >= 40`                                                          | 4                |                                              |
| V-04                            | `reverse_dcf_implied_growth <= max_implied_growth_full`                     | 4                | 2 se `<= max_implied_growth_partial`         |
| **Momentum e sponsorizzazione** |                                                                             | **23**           |                                              |
| M-01                            | `rs_12_1_pctile >= 0.75`                                                    | 6                | 3 se `>= 0.60`                               |
| M-02                            | `trend_template`                                                            | 5                |                                              |
| M-03                            | `near_high`                                                                 | 4                |                                              |
| M-04                            | `institutional_ok`                                                          | 3                |                                              |
| M-05                            | Settore nel terzo più forte per `sector_strength`                           | 2                |                                              |
| M-06                            | Reazione alla trimestrale: gap e volume oltre soglia, chiusura nella metà alta, minimo tenuto (sostituisce l'earnings surprise G-05). Bonus: compare solo se confermata | 3 |                                              |


Con `growth.mode: sequential_strict`, G-01 e G-02 valgono 8 punti se `sequential_strict(x, sequential_min_consecutive)` è vero (per G-02 con EPS sempre positivo), altrimenti 0. Gli altri criteri non cambiano.

**Stato di ogni criterio:** `PASS`, `PARTIAL`, `FAIL`, `NOT_APPLICABLE` (0 punti, conta nel denominatore: per esempio utile netto negativo), `MISSING_DATA` (il dato non c'è: escluso dal denominatore).

```text
maximum        = somma dei punti pieni dei criteri valutati (100 con SEC EDGAR e tutti i criteri)
missing_points = somma dei punti pieni dei criteri MISSING_DATA
score = 100 * punti_ottenuti / (maximum - missing_points)

tier = INSUFFICIENT_DATA  se missing_points > max_missing_points% di maximum
       PRIMARY            se score >= 70
       SECONDARY          se score >= 55
       REJECT             altrimenti

```

Output per titolo, salvato con data e `weights_version` (serve alla calibrazione, sezione 10.3):

```json
{
  "ticker": "XYZ", "as_of": "2026-12-01", "profile": "improved", "weights_version": "1.1",
  "universe_ok": true, "knockouts_failed": [],
  "score": 74.2, "tier": "PRIMARY", "missing_points": 5,
  "blocks": {"growth": 24, "quality": 21, "valuation": 12, "momentum": 14},
  "criteria": [
    {"id": "G-01", "status": "PASS", "points": 8, "max": 8,
     "values": {"yoy_k0": 0.31, "yoy_k1": 0.27, "yoy_k2": 0.22}},
    {"id": "G-04", "status": "MISSING_DATA", "points": 0, "max": 5, "reason": "nessuno storico delle stime"}
  ]
}

```

---

## 7. Stadio 3: regime di mercato e segnali di ingresso

### 7.1 Regime

Calcolato ogni giorno su `regime_index` (S&P 500) e sull'ampiezza (`breadth`) dei tre indici USA della sezione 5.4.

```text
RISK_OFF  se close(regime_index) < sma200(regime_index)
MISSING_DATA se close(regime_index) > sma200 ma manca un indice per breadth
FULL      se close(regime_index) > sma200  AND  breadth > breadth_threshold
HALF      altrimenti

```

In `RISK_OFF` non si aprono nuove posizioni; quelle aperte restano gestite dai propri stop (nessuna vendita forzata, salvo `force_reduce_on_state_change: true`). Il limite `max_gross_exposure` vale per i nuovi ingressi.

### 7.2 Condizioni per un candidato

Un titolo è candidato all'ingresso se, alla chiusura di `t`, valgono tutte:

1. Tier `PRIMARY`, oppure `SECONDARY` con `allow_secondary_when_primary_empty: true` e nessun candidato `PRIMARY` con segnale valido quel giorno.
2. Il regime consente nuovi ingressi.
3. `rs_line_ok` (se `require_rs_line_above_sma`) e `close > sma200` (se `require_close_above_sma200`).
4. Se `use_adx_filter`: ADX in salita rispetto al giorno prima, ADX sotto sia +DI sia -DI, e +DI > -DI.
5. Nessuna trimestrale nei prossimi `earnings_blackout_days` giorni. Se la data non è nota e l'ultima trimestrale risale a più di `unknown_earnings_block_after_days` giorni, nessun ingresso.
6. Uno dei segnali di 7.4.

### 7.3 Rilevamento del consolidamento (base)

Traduzione deterministica delle regole del corso. È un'approssimazione della lettura del grafico: l'app dovrebbe mostrare base e pivot rilevati sul grafico per un controllo visivo.

```text
p      = indice del massimo più alto negli ultimi max_lookback_days giorni (oggi escluso)
pivot  = high[p]
base   = giorni da p a t-1;  durata = t - p
a      = indice del minimo più basso in [p - prior_advance_max_days, p];  L = low[a]

Movimento precedente valido se:
  pivot / L - 1 >= prior_advance_min_pct
  media volume in [a, p] >= prior_advance_volume_multiple * media volume dei 50 gg prima di a

base_low     = minimo dei low in [p, t-1]
retracement  = (pivot - base_low) / (pivot - L)

Tipo 2 se  type2.min_days <= durata <= type2.max_days  e  retracement <= type2.max_retracement   (si verifica per primo)
Tipo 1 se  type1.min_days <= durata <= type1.max_days  e  retracement <= type1.max_retracement

Contrazione (obbligatoria):
  media volume nell'ultimo terzo della base < media volume nel primo terzo
  atr(10) a t-1 < atr(10) alla fine del primo terzo della base
Flag opzionale contracting_legs: profondità dei ritracciamenti interni decrescente

```

Se non c'è una base valida, `pivot = donchian_upper(donchian_entry_weeks)` e si registra `pivot_source = donchian` (equivale alla condizione del corso "prezzo sopra la banda superiore del Donchian a 10 settimane").

### 7.4 Segnali di ingresso


| Segnale         | Condizione alla chiusura di `t`                                                                                                                                                                                                                                                                                                                           | Stop di riferimento                 |
| --------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------- |
| `BREAKOUT`      | `close > pivot`, `volume >= breakout_volume_multiple * vol_avg50`, `close <= pivot * (1 + max_chase_pct)`                                                                                                                                                                                                                                                 | Minimo dell'ultimo terzo della base |
| `PULLBACK`      | Entro `pullback.window_days` da un breakout valido (preso o no): `low <= pivot * (1 + zone_above_pivot)`, `close >= pivot * (1 - zone_below_pivot)`, `volume < vol_avg50`                                                                                                                                                                                 | Minimo del pullback                 |
| `RESTART`       | Dopo un pullback come sopra: `close >` massimo registrato dal giorno del breakout, `volume >= vol_avg50`                                                                                                                                                                                                                                                  | Minimo del pullback                 |
| `POST_EARNINGS` | Entro `max_days_after` giorni dalla trimestrale: apertura del giorno di reazione `>= close precedente * (1 + min_gap_pct)`, volume di quel giorno `>= volume_multiple * vol_avg50`, chiusura nella metà alta del range del giorno, e il prezzo resta sopra il minimo di quel giorno. Il punteggio va ricalcolato con il nuovo trimestre prima del segnale | Minimo del giorno di reazione       |


**Esecuzione:** il segnale nasce alla chiusura di `t`, l'ingresso avviene all'apertura di `t+1`. Se l'apertura supera `pivot * (1 + max_chase_pct)` (per `POST_EARNINGS`: la chiusura del giorno di reazione per lo stesso fattore), il trade si salta con codice `SKIPPED_CHASE`.

**Priorità** quando i candidati superano la capacità disponibile: punteggio decrescente, poi `rs_12_1_pctile` decrescente.

### 7.5 Timing di ingresso (informativo)

Ogni titolo che supera universo e filtri eliminatori riceve un voto 0-100 e una fase. Il voto non cambia mai la decisione sul candidato.

| ID   | Criterio                                                             | Punti |
| ---- | -------------------------------------------------------------------- | ----- |
| T-01 | Regime: FULL 15, HALF 8, RISK_OFF 0                                  | 15    |
| T-02 | Trend template 20; sopra SMA200 senza template 10                    | 20    |
| T-03 | Linea di forza relativa sopra la sua media                           | 15    |
| T-04 | Segnale 25; prezzo tra il 5% sotto il pivot e `max_chase_pct` sopra 15 | 25    |
| T-05 | Segnale, o giorno in rialzo con volume ≥ `breakout_volume_multiple` 15; volume ≥ media 8 | 15 |
| T-06 | Nessuna trimestrale entro `earnings_blackout_days`                    | 10    |

Fasi in ordine di precedenza: `MISSING_DATA`, `AVOID` (RISK_OFF o sotto SMA200), `WAIT_EARNINGS`, `ENTRY` (segnale e candidato), `BLOCKED` (segnale ma una regola d'ingresso lo blocca), `EXPIRED` (l'apertura successiva è passata), `EXTENDED`, `WATCH`, `EARLY`.

---

## 8. Stadio 4: stop, size e vincoli di portafoglio

### 8.1 Stop iniziale

```text
stop_raw = reference_low * (1 - stop.buffer_pct)                  reference_low dal segnale (7.4)
se (entry - stop_raw) < stop.min_atr_multiple * atr14:  stop = entry - stop.min_atr_multiple * atr14
altrimenti:                                            stop = stop_raw
se (entry - stop) / entry > stop.max_distance_pct:     SKIP con codice STOP_TOO_WIDE
R = entry - stop

```

Il limite minimo in ATR e il limite massimo di distanza sono aggiunte rispetto al corso: evitano stop dentro il rumore giornaliero e posizioni con rischio non controllabile.

### 8.2 Numero di azioni

Tutti i valori in valuta base (EUR). Per i titoli in USD: `prezzo_eur = prezzo_usd / EURUSD`.

```text
equity      = valore di mercato delle posizioni + liquidità
risk_amount = equity * risk_per_trade
gap         = gap_assumption_high_risk  se atr_pct >= high_risk_atr_pct
                                         o industria in high_risk_industries
                                         o market_cap < high_risk_max_market_cap
              gap_assumption_default     altrimenti

n_risk   = floor(risk_amount / R)
n_weight = floor(equity * max_weight / entry)
n_gap    = floor(equity * max_gap_loss / (entry * gap))
n_liq    = floor(adv_value * max_position_pct_of_adv / entry)
n        = min(n_risk, n_weight, n_gap, n_liq)
binding_constraint = il vincolo che ha determinato n (da mostrare nell'interfaccia)

```

### 8.3 Vincoli di portafoglio (verificati dopo il calcolo di n)

```text
open_risk_i = max(0, (prezzo_medio_carico_i - stop_corrente_i) * azioni_i)    in EUR
heat        = Σ open_risk_i / equity

```


| ID   | Vincolo                                                              | Se violato                                                                                             |
| ---- | -------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------ |
| P-01 | `heat` dopo il trade `<= max_open_heat`                              | Ridurre n fino a rispettarlo; se il rischio residuo è `< min_risk_fraction * risk_amount`, `SKIP_HEAT` |
| P-02 | Posizioni aperte `< max_positions`                                   | `SKIP_MAX_POSITIONS`                                                                                   |
| P-03 | Peso del settore dopo il trade `<= max_sector_weight`                | Ridurre n o `SKIP_SECTOR`                                                                              |
| P-04 | Posizioni nella stessa industria `< max_positions_per_industry`      | `SKIP_INDUSTRY`                                                                                        |
| P-05 | Esposizione lorda dopo il trade `<=` `max_gross_exposure` del regime | Ridurre n o `SKIP_EXPOSURE`                                                                            |
| P-06 | Liquidità sufficiente, nessuna leva                                  | Ridurre n o `SKIP_CASH`                                                                                |
| P-07 | Nessun circuit breaker attivo (9.3)                                  | `SKIP_PAUSED`                                                                                          |


### 8.4 Incremento della posizione (scale in)

Consentito solo su un nuovo `BREAKOUT` dello stesso titolo, con posizione in guadagno. Dopo l'acquisto aggiuntivo: peso totale `<= max_weight` e `azioni_totali * (prezzo_medio_carico - nuovo_stop) <= risk_amount`, dove `nuovo_stop` è lo stop calcolato sulla nuova base. Mai aggiungere a una posizione in perdita.

---

## 9. Stadio 5: gestione della posizione e uscite

### 9.1 Ordine di valutazione giornaliero

1. **Stop.** Se `low <= stop`: uscita a `stop`; se l'apertura è già sotto lo stop (gap), uscita all'apertura. Codice `STOP` o `TRAILING_STOP`.
2. **Trimestrale in arrivo.** Se mancano `<= exits.earnings.check_days_before` giorni: se il guadagno non realizzato `>= hold_if_profit_r_at_least * R` si tiene, altrimenti si vende `reduce_fraction_otherwise` all'apertura successiva (`EARNINGS_REDUCE`). Una sola volta per trimestrale.
3. **Uscita parziale.** Se `close >= entry + trigger_r * R` oppure `close >= sma50 * (1 + or_extension_over_sma50)`: si vende `fraction` all'apertura successiva (`PARTIAL_TP`). Ogni tranche si esegue una sola volta.
4. **Trailing stop** (lo stop può solo salire):
   - `donchian_weekly`: a ogni chiusura settimanale `stop = max(stop, donchian_lower(donchian_weeks))`. 8 settimane per un'uscita più rapida, come nel corso.
   - `sma50_close`: uscita all'apertura successiva a una chiusura sotto la `sma50`.
   - `swing_lows`: `stop = max(stop, ultimo minimo confermato)`, dove un minimo è confermato se è il più basso tra i 3 giorni prima e i 3 dopo.
5. **Uscita per fondamentali.** Alla pubblicazione di una nuova trimestrale di un titolo in portafoglio: se `yoy(revenue)` è calato in ciascuno degli ultimi `deceleration_quarters` trimestri e (se `require_negative_revisions`) `rev_fy1 < 0`, si applica `action` (`halve` o `exit`) con codice `FUNDAMENTAL`.
6. **Time stop** (disattivato di default): dopo `days` giorni, se il guadagno è `< min_profit_r * R`, uscita (`TIME_STOP`).

### 9.2 Invarianti

- Lo stop non si abbassa mai.
- Nessun incremento su posizioni in perdita.
- Ogni tranche parziale si esegue al massimo una volta.

### 9.3 Circuit breaker

- **Drawdown:** se `equity <= picco_equity * (1 - max_drawdown_from_peak)`, nessun nuovo ingresso per `pause_calendar_days` giorni di calendario. Alla fine della pausa il riferimento si azzera: `picco_equity = equity` a quella data.
- **Perdite consecutive:** si contano i trade chiusi del tutto con risultato netto `< 0`, in sequenza (le uscite parziali non contano). A `max_consecutive_losses` scatta la stessa pausa; il contatore si azzera alla fine.
- Durante la pausa le posizioni aperte restano gestite normalmente.

---

## 10. Stadio 6: diario, misurazione e benchmark

### 10.1 Diario dei trade


| Campo                                                                                      | Contenuto                                                |
| ------------------------------------------------------------------------------------------ | -------------------------------------------------------- |
| `trade_id`, `ticker`, `market`, `sector`, `industry`                                       | Identificazione                                          |
| `profile`, `weights_version`                                                               | Per confrontare profili e versioni dei pesi              |
| `signal_type`, `pivot_source`, `base_type`                                                 | Da 7.3-7.4                                               |
| `score`, `tier`, `blocks`, `missing_points`                                                | Fotografia della scheda all'ingresso                     |
| `regime_state`, `heat_before`, `heat_after`                                                | Contesto di portafoglio                                  |
| `entry_date`, `entry_price`, `initial_stop`, `R`, `shares`, `weight`, `binding_constraint` | Da 8                                                     |
| `next_earnings_date`                                                                       | All'ingresso                                             |
| `exits[]`                                                                                  | Data, prezzo, quantità, codice motivo per ogni uscita    |
| `result_r`, `pnl_gross`, `costs`, `pnl_net`, `holding_days`                                | Risultato                                                |
| `rule_violations`, `notes`                                                                 | Deviazioni manuali dal piano, per misurare la disciplina |


### 10.2 Metriche di portafoglio

Rendimenti giornalieri time-weighted in EUR, al lordo e al netto di commissioni, spread (stimati da `half_spread_by_adv` se mancano quelli reali), costo del cambio e tasse.

- **Benchmark principale:** S&P 500 total return in EUR. Preferibile la serie di prezzo di un ETF UCITS ad accumulazione in EUR, che include già i costi del fondo.
- **Benchmark secondario:** S&P 600 o Russell 2000 total return in EUR; per il portafoglio Italia, FTSE Italia Small Cap. Serve a capire se il risultato viene dalla scelta dei titoli o solo dall'esposizione alle small cap.
- **Indicatori:** rendimento annuo composto, volatilità, massimo drawdown e sua durata, rendimento/max drawdown (indicatore del corso), Sharpe e Sortino, beta e alfa annualizzato (regressione dei rendimenti settimanali in eccesso sul benchmark), tracking error annualizzato, information ratio, up/down capture, esposizione lorda media, extra-rendimento a 12 mesi mobili contro ciascun benchmark.
- **Statistiche dei trade:** numero, percentuale vincenti, media vincite e perdite in R, rapporto profitti/perdite, aspettativa in R lorda e netta (`win% * media_vincite_R - loss% * media_perdite_R`), durata media di vincenti e perdenti (il corso indica perdite sotto i 20 giorni e profitti oltre i 60), quota di trade con violazioni delle regole.

**Tasse (modello semplificato, da verificare con un professionista):** 26% sulle plusvalenze nette realizzate in ogni anno solare (in EUR, effetto cambio incluso); le minusvalenze nette si riportano per `loss_carryforward_years` anni. Per il benchmark ETF la tassazione si applica una sola volta, alla liquidazione finale. Il confronto netto si fa sul valore di liquidazione al netto delle tasse a fine periodo.

### 10.3 Calibrazione del punteggio

Report sui trade chiusi, per verificare che punteggi più alti producano risultati migliori:

- per fascia di punteggio (55-69, 70-79, 80-89, 90+): numero di trade, percentuale vincenti, aspettativa in R;
- correlazione di rango (Spearman) tra il punteggio di ciascun blocco e `result_r`;
- stesse statistiche per `signal_type`, per `regime_state` e per `pivot_source`.

Se le fasce alte non battono quelle basse, i pesi vanno rivisti con una nuova `weights_version`, mai sovrascrivendo la precedente.

### 10.4 Confronto tra profili e core-satellite

- `baseline_course` contro `improved`: stesso periodo, stesso universo, stessi costi. Tabella affiancata di tutte le metriche di 10.2.
- **Simulazione core-satellite** (se attiva): portafoglio = `core_weight` sull'ETF S&P 500 + resto sulla strategia, ribilanciato secondo `rebalance`. Extra-rendimento atteso circa `(1 - core_weight) * extra-rendimento della strategia`.

### 10.5 Regole di revisione

Dopo `review_after_trades` trade chiusi, l'app mostra lo stato `REVIEW_REQUIRED`, senza cambiare nulla da sola, se:

- l'aspettativa netta in R è `<= 0`; oppure
- l'information ratio contro l'S&P 500 su `rolling_window_months` mesi è negativo; oppure
- l'extra-rendimento è positivo contro l'S&P 500 ma negativo contro il benchmark secondario (il risultato viene dal fattore dimensione, non dalla selezione).

---

## 11. Backtest e validazione

**Requisiti dei dati e della simulazione:**

- fondamentali e stime point-in-time (versione disponibile all'epoca, con `available_date`);
- universo senza survivorship bias, inclusi i titoli delistati e il loro rendimento di uscita;
- split e dividendi gestiti; benchmark total return;
- esecuzione all'apertura successiva al segnale, con spread e commissioni; uscite su gap all'apertura, non allo stop;
- classificazioni settoriali dell'epoca, non quelle attuali;
- periodo di riscaldamento per gli indicatori (almeno 252 giorni prima dell'inizio).

Se lo storico point-in-time delle stime non è disponibile, nel backtest G-04 e V-02 vanno messi in `MISSING_DATA`, non calcolati con valori attuali, e il report lo dichiara.

**Protocollo:**

1. Ogni scelta di parametri si fa solo sul periodo in-sample (per esempio 2010-2018); il periodo out-of-sample (2019 a oggi) si usa una volta sola per la verifica.
2. Test di robustezza su una griglia di parametri vicini, con mappa dei risultati:


| Parametro                   | Valori              |
| --------------------------- | ------------------- |
| `donchian_weeks` (trailing) | 8, 10, 12           |
| `breakout_volume_multiple`  | 1.25, 1.5, 2.0      |
| `type1.max_retracement`     | 0.40, 0.50, 0.60    |
| `tiers.primary`             | 65, 70, 75          |
| `risk_per_trade`            | 0.005, 0.0075, 0.01 |
| `gap_assumption_default`    | 0.20, 0.25, 0.35    |


La strategia è robusta se l'aspettativa out-of-sample resta positiva nella maggior parte delle combinazioni vicine al default, non solo in una. 3. Dopo il backtest: trading simulato o con size ridotta per almeno 6 mesi o 30-50 trade, poi size piena solo se l'aspettativa netta è positiva e la calibrazione (10.3) è coerente.

---

## 12. Interfaccia (viste suggerite, da adattare all'app esistente)

- **Screener:** universo, filtri eliminatori falliti con codice, tier.
- **Scheda titolo:** punteggio per blocco e per criterio, valori calcolati, criteri `MISSING_DATA` con motivo, grafico con base e pivot rilevati.
- **Watchlist:** primaria e secondaria, ordinate per priorità (7.4).
- **Segnali del giorno:** tipo, pivot, ingresso, stop, R, numero di azioni, `binding_constraint`, heat prima e dopo.
- **Portafoglio:** stato del regime, esposizione, heat, pesi per settore e industria, prossime trimestrali dei titoli in portafoglio, stato dei circuit breaker.
- **Diario** e **Performance:** confronto con i benchmark, calibrazione, confronto tra profili, stato di revisione.

---

## 13. Casi di test minimi

Salvo diversa indicazione: profilo `improved`, valuta EUR, `equity = 20000`, `risk_per_trade = 0.0075` (quindi `risk_amount = 150`), `adv_value = 10000000`.


| ID   | Input                                                                                                                                                                                        | Atteso                                                                                                                                                                                                                                                             |
| ---- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| TC-01 | Ricavi A: 100, 104, 108, 160, 125, 130, 135, 200. Ricavi B: 100, 104, 108, 160, 100, 104, 108, 160 (dal più vecchio al più recente)                                                          | `mode: yoy`: A ha `yoy` = 0.25 per k = 0, 1, 2, quindi G-01 = 8; B ha `yoy` = 0, quindi G-01 = 0. `sequential_strict` con n = 4: A e B falliscono (solo 3 aumenti consecutivi). Con n = 3: A e B passano entrambe (falso positivo per B, motivo del default n = 4) |
| TC-02 | EPS: `eps[q-4]` = 0.01, `eps[q]` = 0.05; poi `eps[q-4]` = -0.10, `eps[q]` = 0.20; poi `eps[q-4]` = 0.40, `eps[q]` = 0.52                                                                     | Primi due casi `NOT_APPLICABLE`; terzo `yoy` = 0.30 valido                                                                                                                                                                                                         |
| TC-03 | Entry 50, stop 45, ATR14 = 2                                                                                                                                                                 | `n_risk` 30, `n_weight` 40, `n_gap` 40, `n_liq` 2000; n = 30, peso 7.5%, `binding_constraint = risk`                                                                                                                                                               |
| TC-04 | Entry 50, stop 49, ATR14 = 0.5                                                                                                                                                               | `n_risk` 150, n = 40 (`binding_constraint = weight`), rischio effettivo 40 €                                                                                                                                                                                       |
| TC-05 | Entry 50, reference\_low 49.5, ATR14 = 2                                                                                                                                                     | `stop_raw` = 49.2525, distanza < 1 ATR, quindi stop = 48, R = 2, n = 40                                                                                                                                                                                            |
| TC-06 | Entry 50, stop 40                                                                                                                                                                            | Distanza 20% > 15%: `STOP_TOO_WIDE`                                                                                                                                                                                                                                |
| TC-07 | Entry 50, stop 45, ATR14 = 4 (`atr_pct` 0.08)                                                                                                                                                | Gap 0.40, `n_gap` = 25, n = 25 (`binding_constraint = gap`)                                                                                                                                                                                                        |
| TC-08 | Rischio aperto esistente 1300 €, nuovo trade come TC-03                                                                                                                                       | Limite heat 1400 €, rischio disponibile 100 €, n = 20. Con rischio esistente 1380 €: disponibili 20 € < 37.5 €, quindi `SKIP_HEAT`                                                                                                                                 |
| TC-09 | Indice sopra SMA200 con breadth 0.62; sopra con breadth 0.45; sotto con breadth 0.70                                                                                                         | `FULL`; `HALF`; `RISK_OFF`                                                                                                                                                                                                                                         |
| TC-10 | Punti ottenuti 60, `missing_points` 10; poi `missing_points` 25                                                                                                                              | score 66.67 e tier `SECONDARY`; poi `INSUFFICIENT_DATA`                                                                                                                                                                                                            |
| TC-11 | 40% vincenti, media vincite 2R, media perdite 1R; poi 100 trade con 30% vincenti e rapporto 1:3                                                                                              | Aspettativa 0.2R; risultato +20R (coerente con la tabella del corso)                                                                                                                                                                                               |
| TC-12 | `core_weight` 0.6, extra-rendimento della strategia +5%                                                                                                                                      | Extra-rendimento del portafoglio circa +2%                                                                                                                                                                                                                         |
| TC-13 | Trimestrale tra 2 giorni, guadagno 1.2R; poi guadagno 2.0R                                                                                                                                   | Vendita del 50%; poi nessuna vendita                                                                                                                                                                                                                               |
| TC-14 | Entry 50, stop 45 (R = 5), chiusura a 62.5, poi a 65                                                                                                                                         | Vendita di 1/3 dopo la chiusura a 62.5; nessuna seconda vendita a 65                                                                                                                                                                                               |
| TC-15 | Stop 48; banda inferiore Donchian scende a 46, poi sale a 51                                                                                                                                 | Stop resta 48, poi diventa 51                                                                                                                                                                                                                                      |
| TC-16 | Picco equity 22000, equity 19700; poi equity 19900                                                                                                                                           | Drawdown 10.45%: pausa di 30 giorni; drawdown 9.55%: nessuna pausa                                                                                                                                                                                                 |
| TC-17 | EBIT TTM negativo                                                                                                                                                                            | V-01 usa il percentile di EV/Sales                                                                                                                                                                                                                                 |
| TC-18 | Capitalizzazione calcolata con g = 0.10, F0 = 100, r = 0.10, g\_t = 0.03, N = 10                                                                                                             | Il solutore restituisce 0.10 ± 0.0001                                                                                                                                                                                                                              |
| TC-19 | Trimestre con `period_end` 2024-03-31 e `available_date` 2024-05-08, valutazione al 2024-05-01                                                                                               | Il trimestre non viene usato                                                                                                                                                                                                                                       |
| TC-20 | Debito netto presente, EBITDA mancante                                                                                                                                                       | Esclusione con `KO-01_MISSING_DATA`                                                                                                                                                                                                                                |
| TC-21 | Regime `RISK_OFF`, posizione aperta che tocca lo stop                                                                                                                                        | Nessun nuovo ingresso; lo stop esistente viene eseguito                                                                                                                                                                                                            |
| TC-22 | Nuovo breakout su un titolo in portafoglio in perdita                                                                                                                                        | Scale in rifiutato                                                                                                                                                                                                                                                 |
| TC-23 | Serie sintetica: salita da 20 a 40 in 40 giorni con volume 1.5 volte la media; consolidamento di 40 giorni tra 40 e 31 con volume in calo; poi chiusura a 40.5 con volume doppio della media | Base di tipo 1, ritracciamento 0.45, segnale `BREAKOUT` (è l'esempio del capitolo 5 del corso)                                                                                                                                                                     |


---

## 14. Punti aperti da decidere con l'utente

1. **Regola di crescita del webinar.** "Ogni trimestre crescente rispetto al precedente" va chiarita: valori assoluti in crescita sequenziale (`growth.mode: sequential_strict`) oppure tassi di crescita YoY in aumento (già coperti da G-03). Default attuale: `yoy`.
2. **Provider di dati.** Quali campi della sezione 4 sono disponibili e con quale storico point-in-time; in particolare stime e revisioni.
3. **Mercati.** Solo USA, oppure USA e Italia con portafogli separati come nel corso.
4. **Micro cap.** Se ammetterle (`allow_micro_caps`), sapendo che liquidità e gap peggiorano.
5. **Rischio e struttura.** Valore di `risk_per_trade` (0.5%-1%) e se attivare il core-satellite, con quale `core_weight`.
6. **Costi reali.** Commissioni e costo del cambio del proprio broker.
7. **Tasse.** Il modello di 10.2 è semplificato e va confermato.

---

## 15. Razionale delle modifiche (riferimenti)

- Momentum a 12 mesi come anomalia robusta: Jegadeesh e Titman (1993).
- Drift post-annuncio degli utili, base dell'ingresso `POST_EARNINGS`: Bernard e Thomas (1989).
- Value e momentum poco correlati, combinarli migliora il rapporto rendimento/rischio: Asness, Moskowitz e Pedersen, "Value and Momentum Everywhere" (2013).
- Il premio delle small cap emerge solo controllando la qualità: Asness e coautori, "Size Matters, If You Control Your Junk" (2018).
- Small cap poco redditizie e con investimenti elevati come zona di rendimenti deboli: Fama e French, modello a cinque fattori (2015).
- Crolli del momentum nei cambi di regime, base del filtro di regime: Daniel e Moskowitz, "Momentum Crashes" (2016).
- Difficoltà di battere l'S&P 500: SPIVA U.S. Scorecard di S&P Dow Jones Indices (nel 2025 il 79% dei fondi attivi large cap USA ha fatto peggio dell'indice).
