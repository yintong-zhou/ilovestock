# Astra Strategy: specifica tecnica

Regole di selezione dei titoli (stock picking), ingresso e uscita per un orizzonte da settimane ad anni.
Derivata da `astra-strategy.md`, riscritta come specifica: input, formule, soglie, ordine di valutazione e
stato di ogni decisione.

> Strumento educativo, non consulenza finanziaria. Tutte le soglie sono **ipotesi operative da verificare**
> con il protocollo della sezione 7. Nessuna garantisce un rendimento.

## 1. Panoramica

Due strategie ("sleeve") con orizzonte, criteri e contabilità separati, che condividono solo i limiti di
esposizione (sezione 5).

| | Value | Position trading |
|---|---|---|
| Orizzonte | 3–5 anni (anno di uscita fissato prima dell'ordine) | da qualche settimana a 13 settimane |
| Domanda a cui risponde | Il prezzo lascia margine a un errore di stima del valore? | Ci sono compratori che sostengono il prezzo e un livello che mi dice presto se ho sbagliato? |
| Cadenza | Revisione a fine mese; ricalcolo a ogni trimestrale | Selezione a fine settimana; segnali sul grafico giornaliero |
| Dati chiave | Bilanci (5 anni), trimestrali, prezzo | Prezzi/volumi settimanali e giornalieri, ATR, calendario utili |
| Perdita pianificata | 1% del portafoglio nello scenario prudente | 0,5% del capitale allo stop |
| Uscita | Tesi smentita o rendimento residuo < 12% | Stop, obiettivo, 13 settimane, vigilia dei risultati, segnale annullato |

Regola trasversale: ogni acquisto riceve il proprio orizzonte **prima** dell'ordine. Un trade che scatta
lo stop non diventa un investimento pluriennale; un acquisto pluriennale è una decisione autonoma.

## 2. Parametri

Da congelare prima di ogni test. Stato: **I** = ipotesi operativa da testare, **F** = fisso per costruzione.

| ID | Parametro | Valore | Stato |
|---|---|---|---|
| V1 | Universo | azioni ordinarie USA su NYSE, Nasdaq, NYSE American | F |
| V2 | Limite per ordine | ≤ 1% del controvalore giornaliero mediano, ultime 60 sedute | I |
| V3 | Filtro prezzo | terzo superiore del comparto per FCF yield **o** EBIT yield, ≥ 6 comparabili | I |
| V4 | Qualità cassa | FCF > 0 in ≥ 3 degli ultimi 5 esercizi e cumulato 5 anni > 0 | I |
| V5 | Qualità ROIC | mediana 5 anni del ROIC > WACC alla data | I |
| V6 | Stress operativo | EBIT −25% (o peggior calo annuo di un ciclo comparabile, se più severo), orizzonte 24 mesi | I |
| V7 | Sconto, impresa prevedibile | prezzo ≤ 80% del valore centrale | I |
| V8 | Sconto, ciclica o tesi di recupero margini | prezzo ≤ 70% del valore centrale | I |
| V9 | Rendimento minimo scenario centrale | 12% composto annuo | I |
| V10 | Anno di uscita | tra il 3° e il 5°, legato alla tesi | I |
| V11 | Perdita massima per posizione nello scenario prudente | 1% del portafoglio | I |
| V12 | Tetto per emittente / per settore | 10% / 20% (contando anche i trade) | I |
| V13 | Leva | nessuna | F |
| T1 | Trend settimanale | prezzo e indice sopra SMA 30 settimane, entrambe le SMA più alte di 4 settimane prima | I |
| T2 | Forza relativa | rendimento 13 settimane > indice (e > settore), stessa valuta, stesso trattamento dei dividendi | I |
| T3 | Base minima | ≥ 4 settimane di oscillazione nella fascia | I |
| T4 | Volume breakout | ≥ 1,5 × media 20 sedute precedenti | I |
| T5 | Volume pullback | < media 20 sedute precedenti il ritracciamento | I |
| T6 | Tolleranza | 0,5 × ATR(14 sedute), fissata alla chiusura della rottura e non ricalcolata | I |
| T7 | Rapporto guadagno/perdita | ≥ 2 a 1 al netto dei costi | I |
| T8 | Rischio per trade | ≤ 0,5% del capitale | I |
| T9 | Esposizione totale per emittente | ≤ 10% (trade + value) | I |
| T10 | Durata massima | 13 settimane, o ultima seduta utile prima dei risultati se prima | I |

Benchmark: S&P 500 Total Return, in USD, dividendi reinvestiti. Per i piccoli titoli, affiancare un indice
total return della stessa fascia di capitalizzazione.

## 3. Sleeve Value (3–5 anni)

### 3.1 Pipeline

```text
fine mese
  universo (V1, V2)
    -> filtri di ammissione (3.2, banche 3.3)
      -> stress di solvibilità (3.4)
        -> valore centrale = min(multipli, DCF)   (3.5)
          -> prezzo massimo = min(tetto sconto, tetto rendimento)   (3.6)
            -> graduatoria (3.7) -> sizing (3.8) -> ordine
ogni trimestrale: ricalcolo dal prezzo corrente (3.9)
```

Se un dato decisivo manca, il titolo resta **in osservazione** fino alla pubblicazione del dato. Un dato
mancante non vale mai come superato.

### 3.2 Filtri di ammissione (imprese operative)

Tutti e tre devono essere soddisfatti.

**Prezzo rispetto ai concorrenti** (almeno uno dei due nel terzo più alto del comparto):

```text
FCF yield = cassa libera per l'azionista / capitalizzazione
EBIT yield = EBIT normalizzato / valore d'impresa
valore d'impresa = capitalizzazione + debiti finanziari + azioni privilegiate
                   + interessenze di terzi - cassa eccedente
```

Numeratori e denominatori positivi; comparto con ≥ 6 società con attività e contabilità comparabili.

**Qualità degli utili:** V4 e V5. Per le cicliche il confronto vale su un ciclo intero e il filtro di prezzo
usa utili e cassa di metà ciclo.

**Solvibilità:** nessun fabbisogno scoperto nello stress 3.4.

Definizione di cassa libera per l'azionista (anche per la tabella "Quanta cassa per azione"):

```text
FCF = flusso di cassa operativo dopo interessi pagati
      - investimenti materiali e immateriali
      - quota capitale dei leasing (se classificata fra i flussi finanziari)
```

Si confronta FCF e utili cumulati su 5 anni e si segue la FCF per azione **diluita**. Segnali di
attenzione: tempi d'incasso che si allungano, azioni in aumento continuo.

### 3.3 Banche

Filtro dedicato; assicurazioni e fondi immobiliari quotati esclusi dalla v1.

```text
P/TBV nel terzo più basso tra istituti comparabili per attività e rischio di credito
TBV > 0
RoTCE normalizzato > costo del capitale proprio
```

Stress: maggiori perdite su crediti applicate al CET1. **Scarto** se nello scenario prudente serve un
aumento di capitale per rispettare il requisito applicabile, buffer inclusi. Controllo di valore: sconto al
costo del capitale proprio delle distribuzioni sostenibili, dopo aver finanziato la crescita e mantenuto il
capitale richiesto.

### 3.4 Stress di solvibilità a 24 mesi

```text
EBIT_stress = EBIT x (1 - 25%)        # o il peggior calo annuo di un ciclo comparabile, se più severo
per ogni scadenza nei 24 mesi:
    risorse = liquidità libera + linee impegnate ancora utilizzabili
              + cassa disponibile a quella data (dopo interessi, imposte, investimenti)
    fabbisogno = rimborsi in scadenza - risorse
    se fabbisogno > 0  ->  SCARTA (a prescindere dallo sconto)
```

### 3.5 Valore centrale

**A) Multipli, tre scenari.** Utile normalizzato per azione diluita × multiplo P/E ricavato da comparabili
per crescita, indebitamento e fabbisogno di investimenti. Per le cicliche: volumi e margini di metà ciclo.
Controllo: FCF normalizzata per azione / prezzo. Se gli investimenti assorbono cassa per anni con poco
beneficio all'utile per azione, si riduce il multiplo.

| Scenario | Utile norm. | P/E | Valore |
|---|---|---|---|
| Prudente | 2,40 | 15 | 36,00 |
| Centrale | 3,00 | 20 | 60,00 |
| Favorevole | 3,40 | 22 | 74,80 |

(Esempio illustrativo, valuta e multipli ipotetici.) Si fa anche un test del multiplo: a 16× e utile 3,00 il
valore centrale scende a 48.

**B) DCF a 5 anni.**

```text
FCFF_t   = EBIT_t x (1 - aliquota) + ammortamenti_t - investimenti_t - aumento circolante operativo_t
WACC     = E/(D+E) x Ke + D/(D+E) x Kd x (1 - aliquota)      # pesi a valori di mercato
Ke       = rf (nella valuta dei flussi) + premio di mercato x beta
TV_5     = FCFF_6 / (WACC - g)          # g < WACC, coerente con valuta e maturità del settore
EV_0     = sum_{t=1..5} FCFF_t/(1+WACC)^t + TV_5/(1+WACC)^5
valore/az = (EV_0 + cassa eccedente - debiti - altre pretese sul capitale) / azioni diluite
```

FCFF_6 è un flusso sostenibile e include gli investimenti necessari alla crescita. Leasing: pagamenti e
debito trattati in modo coerente, impegno contato una sola volta. Ogni ipotesi (rf, premio, beta, Kd) va
registrata con fonte e data.

**Valore centrale = min(A, B).** Sensibilità obbligatoria: WACC +1 punto e g −1 punto. Se anche così il
prezzo risulta caro, annotare quale margine o crescita il prezzo richiede e quale dato di bilancio potrebbe
giustificarli.

### 3.6 Prezzo massimo d'acquisto

Due tetti sullo stesso prezzo; si usa il **minore**.

```text
Tetto A (margine di sicurezza) = 80% x valore centrale          # 70% per cicliche / recupero margini
                                  (non si compra se lo scenario prudente mostra rischio di insolvenza)

Tetto B (rendimento) = [ EPS_uscita x multiplo_uscita + dividendi attesi - costi ] / 1,12^N
                       con N = anni a uscita (3..5), 12% = V9
Rendimento centrale  = (ricavo netto / prezzo)^(1/N) - 1   >= 12%

Prezzo massimo = min(Tetto A, Tetto B)         # arrotondato per difetto al centesimo
```

Esempio verificato (valore centrale 60, utile da 3,00 a 3,60 in 3 anni, uscita a 19×, 0,10 di costi):

| Voce | Valore |
|---|---|
| Ricavo netto | 3,60 × 19 − 0,10 = 68,30 |
| Tetto A (80% × 60) | 48,00 |
| Tetto B, N = 3 | 68,30 / 1,12³ = 48,61 |
| **Prezzo massimo** | **48,00** (rendimento centrale 12,5% annuo) |
| Tetto B, N = 5 | 68,30 / 1,12⁵ = **38,75**; a 48 il rendimento scende a 7,3% |

Lo stesso sconto porta a una decisione diversa se i clienti ordinano con due anni di ritardo.

### 3.7 Graduatoria e registro della tesi

Tra le candidate che superano entrambi i tetti: priorità al **rendimento annuo centrale più alto**; a parità,
alla **minore perdita % nello scenario prudente**. Prima di assegnare capitale si registra per ciascuna:

1. motivo dello sconto;
2. fatto osservabile che potrebbe ridurlo;
3. data attesa;
4. fatto che smentirebbe la tesi.

La tesi è verificabile con grandezze di bilancio (es. impianti già pagati: volumi e margine operativo devono
salire insieme; due trimestri di volumi in crescita con margini in discesa → riesame). Se l'aumento degli
utili dipende da riacquisti a debito, si rifanno i conti con interessi e rimborsi.

### 3.8 Dimensionamento

```text
L        = (prezzo - valore prudente) / prezzo            # perdita % nello scenario prudente
w_perdita = 1% / L
w_emitt   = 10% - esposizione già detenuta sull'emittente (value + trade)
w_settore = 20% - esposizione già detenuta nel settore (value + trade)
peso      = min(w_perdita, w_emitt, w_settore)
```

Esempio: prezzo 48, prudente 36 → L = 25% → peso massimo 4%. Se il valore prudente è ≥ prezzo si applicano i
limiti di concentrazione e si **ripete lo stress con un calo più severo** prima dell'ordine. Liquidità
residua senza leva. Prima di ogni aggiunta: ricalcolare il costo medio e il rischio residuo
sull'intera posizione, dal prezzo corrente al valore prudente aggiornato.

### 3.9 Gestione e uscita

A ogni trimestrale si ricalcolano valore, perdita prudente e rendimento prospettico **dal prezzo corrente**,
mantenendo la scadenza originaria finché i fatti la giustificano.

| Condizione | Azione |
|---|---|
| Tesi smentita | Vendere (anche in perdita) |
| Rendimento residuo < 12% | Vendere |
| Perdita duratura dei clienti su cui si contava, o emissione di azioni per finanziare l'attività | Vendere (anche in perdita) |
| Rendimento residuo ≥ 12% e tesi valida, anche dopo forte rialzo | Tenere |
| Posizione oltre i limiti di concentrazione | Ridurre alla revisione mensile |

## 4. Sleeve Position trading (settimane–mesi)

### 4.1 Selezione a fine settimana

Sull'ultima settimana conclusa, un titolo è **idoneo al rialzo** se:

```text
close_titolo > SMA30w(titolo)   e   SMA30w(titolo) > SMA30w(titolo, 4 settimane fa)
close_indice > SMA30w(indice)   e   SMA30w(indice) > SMA30w(indice, 4 settimane fa)
```

Precedenza a chi ha rendimento 13 settimane superiore all'indice (poi al settore), con serie nella stessa
valuta e con lo stesso trattamento dei dividendi.

### 4.2 Livelli da segnare prima della seduta

- **Tetto** della fascia già toccato in due rialzi distinti;
- **ultimo minimo crescente**;
- **resistenza successiva** visibile sul grafico settimanale.

Obiettivo `T = min(resistenza successiva, valore fondamentale centrale)`.
Tolleranza `tol = 0,5 × ATR(14)` (ATR include i salti rispetto alla chiusura precedente), fissata alla
chiusura della rottura e mantenuta anche nell'eventuale ritracciamento.

### 4.3 Segnali d'ingresso (grafico giornaliero)

| Ingresso | Condizione | Stop `S` |
|---|---|---|
| Breakout | ≥ 4 settimane di oscillazione nella fascia, poi **chiusura sopra il tetto** con volume ≥ 1,5 × media 20 sedute precedenti | ultimo minimo crescente − `tol` |
| Pullback | dopo un breakout valido, ritorno verso il vecchio tetto con volume medio < media 20 sedute precedenti il ritracciamento; segnale = chiusura sopra il tetto **e** sopra il massimo del giorno prima | minimo del ritracciamento − `tol` (il prezzo massimo si ricalcola con questo nuovo stop) |

### 4.4 Prezzo massimo e rapporto guadagno/perdita

Con `P` = prezzo in lettera, `c` = costo complessivo stimato per azione (commissioni + scostamento di
esecuzione, anche in funzione dello spread osservato, contato una sola volta):

```text
perdita  = P - S + c
guadagno = T - P - c
condizione: guadagno / perdita >= 2
prezzo massimo P_max = (T + 2 x S) / 3 - c        # arrotondato per difetto al prezzo negoziabile
```

Verifica: `T − P − c ≥ 2(P − S + c)` ⇒ `P ≤ (T + 2S)/3 − c`. Esempio: T = 56, S = 47,50, c = 0,10 →
P_max = 50,23; a 50,24 il rapporto è già < 2.

### 4.5 Decisione alla seduta successiva al segnale

Macchina a stati, valutata prima dell'invio dell'ordine:

```text
dato il segnale (tetto R, tolleranza tol, P_max):

COMPRA   se lettera > R  e  lettera <= P_max          # R:R >= 2 al netto dei costi
         ordine a limite, esecuzione immediata, cancellazione del residuo (IOC);
         verifica la lettera al momento dell'invio

ATTENDI  se l'apertura è fuori dalla fascia d'ingresso [R, P_max]
         -> nuovo segnale
ATTENDI  se chiusura in [R - tol, R] (estremi inclusi)
         -> sospesi i nuovi acquisti; posizione aperta mantenuta con stop attivo;
            per rientrare serve la conferma del pullback

ANNULLA  alla prima chiusura < R - tol
         -> nuovo acquisto solo dopo una nuova base;
            se in posizione: uscita alla seduta successiva (salvo stop già eseguito)
```

Lo stop protettivo del breakout può scattare **anche durante la seduta**. Un'apertura sotto lo stop può
produrre una perdita superiore a quella pianificata.

### 4.6 Uscite e calendario

Il trade si chiude alla **prima** di queste condizioni:

1. stop colpito (intraday);
2. obiettivo `T` raggiunto (vendita integrale);
3. segnale annullato (chiusura < R − tol → vendita alla seduta successiva);
4. 13 settimane dall'ingresso;
5. ultima seduta utile prima dei risultati.

Regole sui risultati:

- nelle 5 sedute precedenti l'annuncio non si apre un nuovo segnale: si aspetta la prima seduta completa
  dopo la pubblicazione;
- se restano 12 sedute utili per raggiungere `T`, si confronta il rialzo richiesto `T/P − 1` con quelli
  osservati in precedenti finestre di 12 sedute; se rialzi simili si sono visti solo in occasione delle
  trimestrali, si aspettano i conti.

### 4.7 Dimensionamento del trade

```text
rischio_ammesso = 0,5% x capitale
n_azioni = floor( rischio_ammesso / (P - S + c) )
vincolo: (esposizione esistente sull'emittente + n_azioni x P) <= 10% x capitale
si applica il più restrittivo dei due limiti
```

Esempio: capitale 50.000, rischio 250, P = 50, S = 47,50, c = 0,10 → perdita unitaria 2,60 → 96 azioni
(250 / 2,60 = 96,15), esborso 4.800 (9,6%), perdita allo stop 249,60.

## 5. Interazione fra le due strategie

- Limiti di concentrazione (emittente 10%, settore 20%) calcolati sulla **somma** di value e trade.
- Un titolo può essere in entrambe le sleeve solo con due ordini, due registri, due orizzonti e due
  motivazioni; il rischio del trade (0,5%) non riduce il rischio del value (1%) ma entrambi contano nei tetti.
- Lo scatto dello stop di un trade non genera un acquisto value, né viceversa.
- Il filtro tecnico non condiziona l'ingresso value; il valore fondamentale centrale limita però
  l'**obiettivo** del trade (`T ≤ valore centrale`).

## 6. Esempio completo (produttore ipotetico, valore centrale 60)

| Passo | Value | Trade |
|---|---|---|
| Prezzo massimo | 48,00 (sezione 3.6) | 50,23 con T = 56, S = 47,50 (4.4) |
| Segnale | n/a: si compra se il prezzo ≤ 48 | chiusura 50 con volumi 1,6× la media; ATR 0,60 → tol 0,30; tetto 49,50 |
| Annullamento | tesi smentita o rendimento < 12% | chiusura < 49,20 |
| Stop | n/a | 47,80 − 0,30 = 47,50 |
| Dimensione | max 4% del portafoglio | 96 azioni su 50.000 |
| Uscita | trimestrale / anno 3–5 | T = 56 (resistenza settimanale, sotto i 60) o 13 settimane |

Con prezzo disponibile 50,00: perdita 2,60, guadagno 5,90, rapporto 2,27 → apre. A 52,00: perdita 4,60,
guadagno 3,90, rapporto 0,85 → attende un nuovo ingresso. Chiusura a 49,35 (tra 49,20 e 49,50): posizione
mantenuta, nessun nuovo acquisto fino al pullback confermato.

## 7. Validazione

1. **Congelare** filtri, soglie, regole di uscita e benchmark prima della prova.
2. **Point-in-time:** a ogni fine mese ricostruire i titoli allora quotati (anche i poi falliti, acquisiti o
   ritirati) e usare i bilanci nella versione disponibile alla data di pubblicazione. Archiviare ipotesi e
   valutazioni con la data della decisione; dove mancano stime qualitative datate, usare un portafoglio
   simulato in tempo reale.
3. **Esecuzione realistica:** ordini dalla seduta successiva, rispetto dei limiti di prezzo e liquidità
   (V2), commissioni, spread e scostamento.
4. **Value:** su un periodo cronologico tenuto da parte, confrontare il portafoglio (liquidità inclusa) con
   S&P 500 TR: CAGR di entrambi, differenza in punti, quota di finestre mobili a 5 anni in cui la
   strategia prevale, drawdown massimo di entrambi, rotazione annua, costi, contributo dei 3 titoli migliori
   (se il vantaggio sparisce togliendo un vincitore, ripetere su un altro periodo).
5. **Trade:** rendiconto separato; per breakout e pullback separatamente: frequenza di successo e
   guadagno/perdita medio per unità di rischio, su un periodo diverso da quello usato per scegliere le soglie.
6. **Traguardo value:** ≥ 5 anni osservati, rendimento composto positivo, vantaggio annuo netto ≥ 2 punti
   sull'indice (dopo costi, prima delle imposte personali), con il drawdown sostenuto riportato accanto.

## 8. Punti da definire prima dell'implementazione

Lacune o ambiguità del testo sorgente; le assunzioni di default sono **interpretazioni mie**, da confermare.

| # | Punto | Assunzione di default |
|---|---|---|
| 1 | "Comparto" per il terzo più alto/basso | settore/industria della classificazione dati scelta (es. GICS), ≥ 6 società |
| 2 | "Cassa eccedente" | cassa e titoli liquidi meno una quota di cassa operativa minima, da fissare per settore |
| 3 | "Fascia d'ingresso" | intervallo `[tetto, P_max]` |
| 4 | "Rialzi simili" nelle finestre da 12 sedute | tolleranza ± da fissare; senza, la regola non è automatizzabile |
| 5 | Dividendi nel tetto B | scontati alla data prevista, non tutti a fine periodo |
| 6 | Costo `c` | commissioni + metà spread + slippage stimato, fisso per titolo e ricalcolato a ogni segnale |
| 7 | Precedenza fra più uscite del trade nella stessa seduta | stop e obiettivo intraday prevalgono sulle uscite a fine seduta |
| 8 | Stima del beta e dell'ERP per il WACC | fonte unica e datata (es. dati Damodaran), non ricalcolata ad hoc |
| 9 | Stagionalità nel confronto trimestrale YoY | confronto con lo stesso trimestre dell'anno prima, come da sorgente |
| 10 | Valore prudente per le banche | definito da una sola metrica (es. P/TBV × TBV stressato) |

## 9. Rapporto con il codice esistente

La sezione tecnica di Astra **non coincide** con le regole attuali di `ilovestock` (v. `CLAUDE.md`).
Differenze principali, da risolvere con una decisione (voce in `PROJECT.md`) prima di implementare:

| Tema | Astra | `ilovestock` oggi |
|---|---|---|
| Trend | SMA 30 settimane (titolo e indice) | SMA 200 giorni |
| Rottura | tetto di una base ≥ 4 settimane, volume ≥ 1,5× | Donchian 10 settimane, DMI/ADX 18 giorni |
| Forza relativa | rendimento 13 settimane vs indice | RS SMA 52 settimane |
| Rischio per trade | 0,5% del capitale | `risk_pct` configurabile, rifiutato se > 2 |
| R:R minimo | 2 a 1 al netto dei costi | 2 a 1 (trade scartati sotto) |
| Fondamentali | FCF/EBIT yield, ROIC vs WACC, stress 24 mesi, DCF | regole fondamentali dello screener Finviz |

Regola dura del progetto: gli indicatori sono costanti fisse, non opzioni; i dati mancanti sono `N/D`, mai
`PASS`. Astra è coerente con la seconda; con la prima solo se le soglie T1–T10 sono costanti.

## 10. Fonti

- `astra-strategy.md` (parametri rivisti con Claude Opus 5.5, effort massimo).
- S&P Dow Jones Indices, S&P 500: <https://www.spglobal.com/spdji/en/indices/equity/sp-500/>
- Aswath Damodaran (NYU Stern), definizioni di flussi e capitale:
  <https://pages.stern.nyu.edu/~adamodar/New_Home_Page/definitions.html>
- Aswath Damodaran (NYU Stern), valutazione delle banche:
  <https://pages.stern.nyu.edu/adamodar/New_Home_Page/littlebook/bankvaluedriver.htm>
