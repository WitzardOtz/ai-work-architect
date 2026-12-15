# Capacità dell'ambiente e semantica della verifica

[English](../../../references/environment-capabilities.md) | [Italiano](environment-capabilities.md)

## Regola di verifica nella sessione

Un eseguibile, connettore, flag CLI o strumento di subdelega è **AVAILABLE** solo dopo aver superato una verifica reale nella sessione corrente — mai soltanto perché presente in configurazione, nel PATH o in un vecchio profilo sul Vault.

Mantenere esplicita la distinzione tra:

- `documented` / `configured` / `exposed` vs `authorized` / `verified_in_session` / `actually_used`.
- Provenienza di modello ed effort: `suggested`, `requested`, `runtime_recorded`, `backend_verified`, `inherited`.
- **Stati delle capacità nei profili del Vault**:
  - `AVAILABLE`: testata e funzionante nella sessione corrente.
  - `AVAILABLE_WITH_APPROVAL`: usabile solo previa autorizzazione esplicita dell'utente o della sandbox (`UNVERIFIED` prima della concessione).
  - `BLOCKED`: bloccata da rete, sandbox, permessi o policy dell'account.
  - `UNAVAILABLE`: assente dal runtime o dispositivo.
  - `UNVERIFIED` / `UNKNOWN`: non ancora verificata in questa sessione.

Annotare evidenze sintetiche nel campo `evidence` (es. `"shell command executed successfully"`, `"connector returned 200"`, `"model selector not exposed"`).

## Verifica reale delle capacità nella CLI (`detect_local_capabilities`)

`scripts/awa_vault.py` controlla il comportamento effettivo di esecuzione invece di fidarsi di PATH o `shutil.which`:

- **Python**: verificato tramite `sys.version`.
- **Shell**: esegue una breve prova reale di sottoprocesso (`/bin/sh -c true` su POSIX o `cmd.exe /c ver` su Windows) invece di limitarsi alla presenza dell'eseguibile; segnala `BLOCKED` o `UNAVAILABLE` se l'esecuzione fallisce o va in timeout.
- **Git / SQLite**: verifica l'esecuzione effettiva e non la sola presenza del binario.
- **Autorizzazioni utente**: eccezioni di sandbox o scritture fuori workspace restano `AVAILABLE_WITH_APPROVAL` finché non autorizzate.

## Controllo del runtime vs influenza di AWA

AWA non simula mai controlli che l'ambiente ospite non espone e degrada in modo pulito anche senza CLI, shell, Python, SQLite, filesystem locale, sottoagenti o scritture sul Vault:

- Nei runtime privi di selezione per modello/effort sui sottoagenti (o dove i sottoagenti ereditano il modello padre), classificare la scelta come `INHERITED` o `UNAVAILABLE` senza dichiarare un routing differenziato mai verificato.
- Dove l'ambiente offre un Orchestrator nativo (separazione pianificatore/esecutore o worker nativi), sfruttare i meccanismi nativi invece di duplicare la gestione dei cicli dentro AWA.
- Senza shell, CLI, Vault locale o telemetria (es. solo istruzioni testuali, connettori read-only o OpenAI Dots senza configurazione locale), applicare scomposizione, aggregazione e verifica senza simulare controlli ineseguiti, scritture o metriche; isolare i processi figli gestiti da AWA con `AWAConfig.child_env()` e verificare separatamente eventuali sottoagenti del runtime.

## Ambienti alternativi noti (vista compatta)

`query-context` restituisce un riepilogo compatto degli altri ambienti registrati (`environment_key`, `known_available_tools`, `known_blocked_or_unavailable`, `supports_subagents`, `supports_shell`) senza caricare profili completi salvo richiesta esplicita tramite `--full-profiles`. Mantenere la discovery proporzionata al compito.
