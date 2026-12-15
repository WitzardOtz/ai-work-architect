# Profilo dell'ambiente OpenAI dots

[English](../../../environments/dots.md) | [Italiano](dots.md)

Ultima revisione: 2026-12-03. Evidenze: un test di interoperabilità eseguito dal manutentore e l'annuncio di OpenAI dei dots (29 settembre 2026). Verificare di nuovo dopo modifiche al prodotto.

I dots sono gli agenti sempre attivi di OpenAI. Si usano da ChatGPT (e, secondo OpenAI, da Slack e Teams), lavorano su un proprio computer e browser nel cloud, si collegano alle app tramite plugin e agiscono entro regole che decidono quando procedere e quando chiedere approvazione. Per AWA un dot è un **ambiente cloud**: non vede la cartella locale del Vault né la configurazione dell'utente, salvo che quell'accesso sia stato verificato nella sessione.

## Verificato nel test

- Ha letto la skill AWA installata e ha raggiunto il registro pubblico delle risorse.
- Tramite un connettore Google Drive ha elencato le cartelle del Vault condiviso, decodificato un evento esistente e, dopo un'autorizzazione esplicita, creato una cartella mensile e un nuovo file di evento, poi lo ha riletto con dimensione e SHA-256 identici. Uno strumento separato ha confermato i metadati del file.
- Il suo computer cloud ha riportato shell, Python e Git funzionanti. Non era presente una configurazione AWA locale, quindi lì la CLI non poteva aprire il Vault.
- Una ricerca generica su Drive non ha restituito file JSON, mentre l'elenco diretto della cartella ha funzionato.

## Non verificato

- Che un file scritto da un dot arrivi sul computer dell'utente tramite sincronizzazione, e la direzione inversa.
- L'accesso al computer dell'utente, anche dove il prodotto lo offre.
- Il comportamento tra sessioni e qualsiasi attività ricorrente per AWA.

## Come usare AWA qui

- Seguire [cloud-adapters.md](../references/cloud-adapters.md): elencare direttamente le cartelle invece di fidarsi della ricerca, scrivere un nuovo evento per file, rileggerlo e confrontarne l'hash.
- Dato che Python è disponibile, controllare ogni evento con `python scripts/awa_cli.py validate-event <file>` prima del caricamento; non richiede la configurazione del Vault.
- Un dot può agire di propria iniziativa. Le sue regole di approvazione non sostituiscono quelle di AWA: scrivere nel Vault solo entro un permesso dato dall'utente per quella scrittura, creare cartelle solo se autorizzato e non avviare attività ricorrenti né registrare osservazioni non confermate dall'utente.
- Usare un Vault di prova separato per i test di interoperabilità. Se un evento di prova finisce nel Vault reale, ritirarlo con `event.retracted` dopo il consenso dell'utente (vedere [persistence.md](../references/persistence.md)).
- Riferire le capacità separatamente: lettura dei metadati, download, creazione di cartelle, caricamento, rilettura e sincronizzazione sono distinte e nessuna implica le altre.

## Note 0.8.0 su Fast-Path e sola lettura

- **Progressive Enhancement (Livello 1 + Connettore)**: Funzionare in modo completo anche senza shell, Python locale, SQLite o selettori di modello per sottoagenti. Leggere prima gli indici mirati (`index/manifest.json`, `index/patterns.json`) prima dei file canonici grezzi.
- **Fast-Path ricorrente**: Sui Dot ricorrenti con strategia validata (`strategy.<slug>`), controllare freschezza e ritiri con letture mirate (`1–2` letture se gli indici sono allineati) anziché scansionare tutto il Vault; rivalutare subito se cambiano obiettivi, volumi, fonti, qualità, revoche o errori.
- **Onestà sulla persistenza**: Usare `EXCEPTION_OR_MILESTONE` solo con permessi di scrittura attivi; in assenza di scritture autorizzate dichiarare `DEGRADED` (`NONE_OBSERVED`) elencando in uscita le lezioni candidate.
