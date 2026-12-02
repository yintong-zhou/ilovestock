---
type: handoff
date: 2026-12-02
status: pubblicato
seq: 1
prev: nessuno
tags: [web, screener, analysis, logs]
---

## Obiettivo

Rendere iLoveStock più leggibile e pratico per chi usa lo screening didattico di titoli USA. Permettere di impostare il metodo per singola esecuzione e di trovare rapidamente avvisi ed errori.

## A che punto siamo

- `main` e `origin/main` coincidono sul commit `ed3f330` pubblicato su GitHub. Le modifiche richieste sono complete e documentate.
- L'app compilata risponde su `http://127.0.0.1:3000` nel terminale Orca **iLoveStock backend :3000**. Il PIN è configurato. Per lo sviluppo, Vite si avvia a parte.
- Verificati 402 test Python offline, 20 test frontend, build, lint e Ruff. Provati in browser, con dati di test, grafici responsive, passaggio Screener → Analysis e navigazione, filtri e paginazione di Logs.
- `desktop/package-lock.json` ha aggiornamenti locali delle dipendenze separati dal commit pubblicato.

## Cosa abbiamo provato che NON ha funzionato

- `npm run dev` avviato da solo restituiva `502 Bad Gateway` su `/api/pin/status`. Il proxy Vite richiede l'API sulla porta `3000`.
- `@bklitui/ui` restituiva `404` da npm. La geometria Sparkline proviene dal registry ufficiale Bklit ed è inclusa con licenza MIT.

## Problemi incontrati e come li abbiamo risolti

- La `.venv` iniziale mancava di `fpdf2`. `./.venv/Scripts/python.exe -m pip install -e .` ha installato le dipendenze dichiarate. Al primo avvio, il PIN si imposta nel terminale.
- La build web iniziale mancava di `vitest` nelle dipendenze locali. `npm.cmd ci` nella cartella `web/` ha reinstallato le dipendenze dal lockfile.
- Il push HTTPS ha atteso la selezione dell'account in Git Credential Manager. Il push originale è riuscito. L'hash remoto è stato verificato con `git ls-remote`.

## Decisioni prese

- Tema grafite con gerarchia e accenti per i dati. I grafici usano la geometria Bklit e Motion per React gestisce selezione, avanzamento ed entrata con supporto per il movimento ridotto.
- **Entry point** e **Growth basis** sono scelte per esecuzione di **Current 3Q**. I moduli partono da `config.toml` e inviano le scelte nella richiesta. Lo Screener applica Growth basis ai filtri. **Analyze these** porta entrambe le scelte effettive del risultato in Analysis. I profili Course e 3Q+ usano le proprie regole.
- **Logs** filtra e pagina in memoria perché il CSV corrente ruota a circa 1 MB. Offre ricerca anche nei dettagli, filtri per livello e ticker, pagine da 25, 50 o 100 e download del CSV completo. `#logs` è il percorso corrente e `#log` apre la stessa vista.
- **Settings** è sopra **Lock** nel footer desktop. Su mobile i due controlli sono affiancati.

## File toccati

- `web/src/index.css`, `web/src/main.tsx`, `web/src/components.tsx`, `web/src/Sidebar.tsx`, `web/src/PinScreen.tsx` e `web/src/App.tsx` aggiornano tema, layout, navigazione e stati dell'app.
- `web/src/pages/Dashboard.tsx`, `web/src/PlusResults.tsx` e `web/src/charts/` contengono i grafici del dashboard e dei risultati 3Q+.
- `web/src/StrategySelect.tsx`, `web/src/pages/Analysis.tsx`, `web/src/pages/Screener.tsx`, `web/src/pages/Settings.tsx`, `web/src/api.ts`, `web/src/types.ts` e `web/src/strategy.ts` gestiscono i metodi per run e il trasferimento da Screener.
- `src/ilovestock/api/app.py` applica le scelte alla singola richiesta. `tests/test_api.py` e `web/src/strategy.test.ts` coprono compatibilità e configurazione per run.
- `web/src/pages/Logs.tsx` sostituisce `Log.tsx` e implementa ricerca e pagine.
- `web/package*.json` aggiunge Motion. `web/public/bklit-license.txt` conserva la licenza Bklit.
- `README.md` e `brand-guidelines.md` descrivono i flussi e lo stile attuali.

## Dove vogliamo andare

Riparti da `main` e dalla prossima richiesta dell'utente. Verifica prima `git status --short --branch` e tieni distinto l'aggiornamento locale del lockfile desktop. Il lavoro web richiesto in questa sessione è pubblicato.

## Da sapere prima di toccare qualcosa

- Da PowerShell, usa `npm.cmd --prefix web run build` dalla radice. Per lo sviluppo avvia `./.venv/Scripts/ilovestock.exe serve --port 3000` e `npm.cmd --prefix web run dev` in terminali separati. Vite risponde su `5173`.
- Il backend serve gli asset compilati in `src/ilovestock/static/`. Per modifiche al solo frontend bastano build e ricarica. Dopo un riavvio dell'API occorre sbloccare l'app di nuovo.
- Il launcher `py` rileva Python 3.13 e 3.12. La build dell'installer usa 3.12 e resta da verificare se richiesta.
