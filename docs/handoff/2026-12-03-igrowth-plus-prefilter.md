---
type: handoff
date: 2026-12-03
status: pronto per review
seq: 1
prev: nessuno
tags: [igrowth-plus, screener, finviz, web, info-popover, i18n]
---

# iGrowth+ prefiltro screener e icone informative

## Obiettivo

Lo screener di iGrowth+ prendeva un campione fisso (25 titoli per fascia di cap, nessun filtro), il contrario di uno screening fondamentale. Ora si filtra a monte su Finviz con le soglie della scorecard. Poi i fondamentali, e solo dopo gli altri criteri. In più l'interfaccia spiega ogni termine con un'icona "i".

## A che punto siamo

Il branch `feat/igrowth-plus-prefilter` è pushato con 3 commit, PR non aperta:

- `e223483`: prefiltro Finviz opzionale e spareggio per qualità.
- `ba7d238`: icone informative per timing, colonne e codici d'ingresso.
- `726cc2a`: icona SVG allineata al testo.

Verifiche:

- 512 test Python offline, ruff, eslint, 23 test frontend e build passano.
- Screening reale con prefiltro (home temporanea):
  - 82 titoli: small 17, mid 25, large 25, mega 15;
  - 53 PRIMARY, circa 6 minuti, dominati da Yahoo;
  - 18 esclusi per knockout con dati mancanti (KO-01 e KO-03 con Yahoo).
- Lo spareggio ha cambiato il taglio a 20: APP al posto di ANET, entrambi a 87,50.

Non ancora iniziato: multilingua (vedi sotto).

Il server di prova potrebbe essere ancora attivo su 127.0.0.1:3000. Usa la home temporanea della sessione, con PIN 1234 e prefiltro acceso.

## Cosa abbiamo provato che NON ha funzionato

- **Filtro solo sulle regole dure** (USA, cap, prezzo): guadagno quasi nullo, perché il campione era già top-cap per fascia.
- **Prefiltro per ridurre il tempo**: non lo riduce. Il campione resta `sample_per_band` per fascia. Il tempo si riduce solo abbassando `sample_per_band`.
- **Spareggio come in Picking (ROIC + variazione del margine) con Yahoo**: le metriche Yahoo non hanno né ROIC né variazione del margine. Si usa il ROE, come il ripiego di Q-01.
- **Icona "i" fatta con un carattere corsivo dentro un cerchio CSS**: restava sempre disallineata per le metriche del font, anche correggendo `vertical-align`. Sostituita da un SVG.
- **Ripiego generico `_MISSING_DATA` in `termInfo`**: avrebbe mostrato "non sopra la media" per "dati mancanti". Sostituito con voci esplicite.

## Problemi incontrati e come li abbiamo risolti

- **Finviz e codici sconosciuti**: Finviz ignora in silenzio i codici che non conosce. I codici vanno verificati su una pagina registrata con il filtro applicato. È stata fatta: `tests/fixtures/finviz_screener_plus_prefilter.html`, con test sui filtri applicati.
- **Markup dei filtri applicati**: varia tra pagine Finviz (`screener-split-applied-filters` contro `screener-applied-filters`). La regex del test usa solo `applied-filters">`.
- **Banda vuota**: con il prefiltro una banda senza titoli faceva fallire il run con "no rows". Ora viene saltata (`ponytail:` in `providers/plus.py`). Se tutte sono vuote resta l'errore.
- **Fine riga CRLF**: molti file sono CRLF. Gli script Python di modifica devono normalizzare.
- **`\\n` dentro heredoc**: diventava un a capo vero in `criteria.ts` (stringa TS rotta). Usare `chr(92)+"n"`.

## Decisioni prese

- **Prefiltro** `[improved.universe] sample_prefilter = false` di default. Scartati: sempre acceso (cambia il significato di V-01) e `sample_growth_filter` con solo le vendite (l'utente ha voluto tutti i filtri possibili).
- **Filtri**:
  - vendite e EPS `o20`, ROI `o10` (sostituisce il ROIC), PEG `u2`, prezzo `o5`;
  - bucket più largo, come Picking;
  - esclusi debito/EBITDA, diluizione e FCF, che non hanno un equivalente Finviz.
- **Campione**: per banda sui titoli filtrati, scelto dall'utente. Scartato il modello di Picking (cap decrescente con tetto).
- **Validazione**: prefiltro con `growth.mode = "sequential_strict"` dà `ConfigError`, perché Finviz ha solo YoY.
- **Spareggio**: per qualità (ROIC, altrimenti ROE, più la variazione del margine). Scartato l'ordine alfabetico.
- **Icona**: Lucide "info" come SVG inline. Scartata la dipendenza `lucide-react`, che richiederebbe l'OK per una nuova dipendenza.
- **Branch**: lavoro su un branch e non su `main`, per le istruzioni di sessione.

## File toccati

- `src/ilovestock/providers/plus.py`: `sample_filters()`, filtri nell'URL del campione e nel nome del file di cache, salto delle bande vuote.
- `src/ilovestock/strategy_config.py`: `sample_prefilter` nei DEFAULTS e validazione con la modalità di crescita.
- `src/ilovestock/plus.py`: `_tie_break()` e ordinamento dello screener.
- `execution/record_fixtures.py`: modalità `--plus-sample`.
- Test e fixture:
  - `tests/test_plus_provider.py`, `tests/test_strategy_profiles.py`, `tests/test_plus_pipeline.py`;
  - `tests/fixtures/finviz_screener_plus_prefilter.html`.
- `web/src/criteria.ts`: `terms` e `termInfo()` per colonne, fasi, codici d'ingresso e campi.
- `web/src/components.tsx`: `InfoTip` con SVG e ricerca su `termInfo`; `Field` mostra l'icona se l'etichetta ha una spiegazione.
- `web/src/index.css`: `.info-tip` (SVG, `align-[-0.175em]`) e `.info-popover` con `whitespace-pre-line`.
- `web/src/PlusResults.tsx` e `web/src/pages/{Screener,Analysis,Watchlist,History}.tsx`: icone sulle colonne e sui dettagli.
- `web/src/criteria.test.ts`: copertura delle nuove voci.

## Dove vogliamo andare

1. **Multilingua:** aggiungi l'italiano come seconda lingua dell'interfaccia web, con l'inglese come lingua principale.
   - Prima decidi l'approccio: dizionario proprio in `web/src` oppure una libreria i18n. Una libreria è una nuova dipendenza, quindi chiedi l'OK.
   - Poi stabilisci dove l'utente sceglie la lingua (Settings?) e come la si salva.
   - I testi da tradurre includono `criteria.ts` (`about` e `terms`), le etichette delle pagine e i messaggi dell'API mostrati in pagina.
   - Il disclaimer "not financial advice" deve restare in ogni lingua.
2. **PR e merge:** apri la PR di `feat/igrowth-plus-prefilter`, fai il merge su `main`, poi decidi con l'utente se accendere `sample_prefilter` nella config reale.

## Da sapere prima di toccare qualcosa

- **Richieste live:** ogni richiesta a Finviz o Yahoo (screening reale, registrazione di fixture, `pytest -m slow`) richiede l'OK esplicito dell'utente, ogni volta.
- **Prove manuali:** puntare `USERPROFILE`/`HOME` a una cartella temporanea, così config, cache e storico reali restano intatti. Il PIN si imposta con `PinStore(PIN_PATH).set("1234")` dentro quell'ambiente.
- **Comandi in background:** `ilovestock serve` e lo screening lanciati in background da Bash con `( ... &)` sopravvivono alla notifica "completed". Per fermarli cerca i processi `python.exe` con `ilovestock serve` nella riga di comando (sono 2: il launcher del venv e il processo figlio).
- **Build web:** dopo ogni modifica al frontend serve `npm run build` in `web/`. Il server serve `src/ilovestock/static/`, che git ignora, quindi poi Ctrl+F5 nel browser.
- **Verifiche visive:** si fanno con Chrome headless (`chrome.exe --headless=new --force-device-scale-factor=5 --screenshot`) su una pagina HTML che carica il CSS compilato.
- **iGrowth+ con Yahoo:** molte metriche usate da Picking qui non esistono (ROIC, variazione del margine). Non dare per scontato che una metrica Picking abbia un equivalente in iGrowth+.
