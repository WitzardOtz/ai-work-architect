# Registro delle modifiche

[English](../../CHANGELOG.md) | [Italiano](CHANGELOG.md)

## Non ancora rilasciato

Modifiche su `main` dopo il tag v0.7.0. Il numero di versione resta 0.7.0; i pacchetti pubblicati della v0.7.0 non cambiano.

Implementato:

- Riuso della conoscenza tra ambienti: `query-context` ora restituisce `pattern_observations` e `skill_observations` (prima registrate ma mai rilette) e completa le osservazioni sulle capacità con `configuration`, `metrics`, `notes`, `applies_when`, i campi delle note già separati (`lesson`), `source_event_id` e `recorded_by`; le esecuzioni aggiungono `failure_mode` e `notes`. Filtri per famiglia di task e per l'ambiente a cui l'osservazione si riferisce (`--environment-key`, `--current-environment-only`). `compact` scrive `index/patterns.json`, aggiunge le note a `capability-view.json` e `recent-runs.json` ed elenca i suoi indici nel manifest. Solo campi aggiunti: campi, eventi e lettori esistenti non cambiano; nessun nuovo tipo di evento, nessuna modifica allo schema.
- `observe-pattern` e `observe-skill` accettano `--environment-key` (l'ambiente a cui l'osservazione si riferisce; l'intestazione dell'evento indica sempre chi l'ha registrata), e tutti i comandi di osservazione accettano `--applies-when`.
- Skill e riferimento sulla registrazione: un controllo esplicito delle lezioni riutilizzabili prima di chiudere un'esecuzione, la convenzione delle note `applies_when / scope / observed / solution / avoid / evidence`, la distinzione tra ambito di sessione, di ambiente e di dispositivo, e un elenco "Lezioni da registrare" nel report quando non è consentito scrivere. Adattatori cloud: come leggere le lezioni dall'indice, applicare i ritiri, aggiungere le lezioni più recenti e ripiegare sugli eventi canonici.
- CLI: `--environment-id` e `--device-id` prima del comando, oppure le variabili `AWA_ENVIRONMENT_ID` e `AWA_DEVICE_ID`, impostano l'identità usata da una chiamata (opzione, poi variabile, poi file di configurazione). Tutti i comandi che scrivono o filtrano eventi la usano; il file di configurazione non viene mai modificato, i valori vuoti sono rifiutati e `status` riporta l'identità in uso e la sua provenienza. Più agenti sullo stesso dispositivo possono condividere una configurazione e un Vault senza registrare eventi a nome di un altro agente. Configurazioni ed eventi esistenti non richiedono modifiche.
- `status` aggiunge `host_hint`: un `environment_id` suggerito in base a variabili dell'host riconosciute (per ora quelle di Antigravity IDE e CLI), mai applicato automaticamente, e una `identity_note` quando differisce dall'identità in uso.
- Capacità: il riferimento ora distingue capacità installate, offerte, accessibili e disponibili solo dopo autorizzazione, con gli stati esistenti e un campo facoltativo `evidence`; `probe` riporta uno strumento come `AVAILABLE` solo se è stato eseguito, non perché è installato. La skill indica la stessa regola.
- Skill: controllare `status` prima di registrare eventi e usare `--environment-id` quando la configurazione appartiene a un altro agente.
- Antigravity: Desktop, IDE e CLI descritti separatamente; verifica su Windows che distingue un `agy` assente da uno che manca dal PATH; installazione come plugin nativo in Antigravity Desktop e IDE, migrazione sicura da un'installazione come skill (collegamenti, junction, backup, ripristino), procedura di aggiornamento manuale e una richiesta per delegare l'installazione all'agente di Antigravity. Profilo dell'ambiente aggiornato distinguendo capacità provate e capacità solo riportate.
- Manifest Antigravity: aggiunge `author`, `homepage`, `repository` e `license`; `$schema` resta, perché lo schema pubblicato da Google lo prevede. Il manifest è valido rispetto a quello schema.
- Marketplace di Claude Code: aggiunge una descrizione (`claude plugin validate` non dà più avvisi).
- Controllo del pacchetto: verifica chiavi, nome, logo e URL dell'autore del manifest Antigravity.
- Descrizione della skill accorciata a 498 caratteri: ChatGPT rifiuta descrizioni più lunghe di 500. Il controllo del pacchetto ora impone 500 invece di 1024.

Provato:

- L4a su un Vault isolato (`tests/l4a_test.py`, eseguito anche dal test di regressione): cinque lezioni (restrizione, fallimento, soluzione, alternativa, condizione di applicabilità), una registrata da un ambiente diverso da quello a cui si riferisce, recuperate da una seconda identità tramite `query-context`, `index/patterns.json` e un lettore simulato senza CLI (indice, lezioni più recenti, ripiego sugli eventi canonici); un ritiro escluso da ogni percorso; risultati identici dopo `rebuild-cache`. Non è provata la lettura da parte di un client reale solo connettore (Dot).
- Nuovo test di regressione: due ambienti sullo stesso dispositivo e Vault; tutti i comandi che scrivono eventi, opzione prima della variabile e della configurazione, configurazione invariata, sostituzioni vuote rifiutate, file di configurazione delle versioni precedenti.
- Antigravity Desktop 0.7.0 su Windows 11 (9 dicembre 2026, riferito dall'agente di Antigravity e confermato da schermate): plugin caricato dalla cartella globale dei plugin con versione, logo e comando; migrazione da una cartella di skill collegata senza cancellarne la destinazione; la CLI ha letto un Vault condiviso esistente e ha scritto un profilo d'ambiente valido.
- Antigravity IDE 0.7.0 su Windows 11 (9 dicembre 2026): stesso plugin globale e stesso `SKILL.md` di Desktop; CLI di AWA funzionante e Vault condiviso leggibile (nessun evento scritto); `agy` 1.5.27 presente nella cartella di Antigravity ma non nel PATH.
- Antigravity CLI 1.5.27 su Windows 11, eseguita con il percorso completo: `agy plugin list --json` ha mostrato AWA abilitato, 0.7.0, dalla stessa cartella globale; `/ai-work-architect:ai-work-architect` ha invocato AWA in una sessione interattiva, con persistenza condivisa funzionante (Vault fuori dal workspace raggiunto con un'eccezione alla sandbox autorizzata dall'utente). Una sola installazione serve Desktop, IDE e CLI.
- Antigravity CLI, andata e ritorno sul Vault (9 dicembre 2026): con un'eccezione alla sandbox autorizzata dall'utente è stato pubblicato un profilo d'ambiente della CLI valido, `compact` ha funzionato e `env-list` lo ha mostrato; configurazione e repository invariati. Limiti della sandbox osservati in modalità standard: niente filesystem fuori dal workspace, niente configurazione personale né Vault, niente rete dalla shell.
- Suggerimento dall'host per Antigravity CLI e regola di `probe`: test unitari (variabili della CLI, valori dei percorsi mai ripetuti, variabili condivise da IDE e CLI ignorate, strumenti installati ma bloccati non disponibili).
- Suggerimento dall'host: test unitari con le variabili di Antigravity IDE, senza variabili, con una variabile condivisa da più host e con variabili in conflitto.

Non ancora verificato:

- CLI di Antigravity: installazione di AWA da zero (`agy plugin install`, `validate`) e aggiornamento da una fonte remota; installazione da GitHub e aggiornamenti diversi dalla copia della cartella; altri sistemi operativi; stabilità delle variabili dell'host di Antigravity IDE e CLI.
- Installazione e aggiornamenti in Claude Code; aggiornamento di Codex dalla 0.6.2 tramite il marketplace.

## 0.7.0 — 9 dicembre 2026

- Aggiungere manifest Antigravity e procedura di validazione/installazione locale; test nativo da eseguire.

- Aggiungere marketplace Claude Code e manifest generati; test di installazione nativa da eseguire.

- Codex può installare il plugin direttamente da questo repository GitHub: il repository ora contiene un catalogo Codex (`.agents/plugins/marketplace.json`) e la cartella del plugin `plugins/ai-work-architect/`, generati da `python scripts/build_release.py --sync-plugin`. L'autoverifica del pacchetto fallisce se la cartella non è aggiornata. L'installazione da GitHub è stata verificata nell'app desktop di Codex su Windows; README e guide pratiche ora la consigliano. Nessuna modifica al comportamento della skill.

## 0.6.2 — 3 dicembre 2026

- Aggiungere l'evento `event.retracted` e i comandi CLI `retract` e `retracted`. Un ritiro esclude un evento di prova o sbagliato da tutte le viste (stato delle esecuzioni, profili d'ambiente, osservazioni, indici) senza modificarne o cancellarne il file. Sta nel Vault, quindi lo applica ogni ambiente, e dà lo stesso risultato qualunque sia l'ordine di arrivo dei file. Ritirare `run.started` elimina l'esecuzione; ritirare `run.closed` la riapre.
- Aggiungere `schemas/event.schema.json`, lo schema pubblico di un evento del Vault, e il comando CLI `validate-event`, che controlla i file di evento rispetto allo schema, compresi nome del file e cartella mensile, e riporta dimensione e SHA-256. Non richiede configurazione, quindi possono usarlo gli agenti cloud che scrivono eventi tramite un connettore Drive.
- La CLI ora controlla ogni evento rispetto allo schema prima di scriverlo; gli eventi non validi non lasciano alcun file.
- Indicazioni per gli adattatori cloud: verificare prima del caricamento, rileggere e confrontare l'hash, evitare scritture doppie dopo un caricamento dall'esito incerto, creare cartelle mensili solo se autorizzati ed elencare direttamente le cartelle quando la ricerca non restituisce nulla.
- Aggiungere un profilo d'ambiente per OpenAI dots, basato su un test di interoperabilità.
- Pacchetto del plugin per Codex: il manifest ora include descrizione estesa, capacità, colore, prompt suggeriti e icona (`assets/icon.svg`) richiesti da Codex; il controllo del pacchetto le verifica.
- La cache degli eventi viene ricostruita automaticamente al primo uso (versione della cache 0.6). I file di evento e la versione 1.0 dello schema non cambiano. Le versioni precedenti alla 0.6.2 leggono senza errori i Vault che contengono ritiri, ma continuano a mostrare gli eventi ritirati.

## 0.6.1 — 19 novembre 2026

- Aggiungere `scripts/build_release.py`, che crea due pacchetti installabili per ogni versione: `ai-work-architect-skill.zip` (cartella della skill per Claude, Claude Code, Antigravity e altri agenti) e `ai-work-architect-codex-plugin.zip` (struttura di plugin per Codex con `.codex-plugin/plugin.json`, così Codex mostra la versione giusta). Sono inclusi solo i file del pacchetto.
- README e guide pratiche: tabella di installazione per ambiente, con collegamenti ai pacchetti dell'ultima versione; gli archivi sorgente automatici di GitHub non sono più il modo consigliato di installare.
- Il controllo del pacchetto ora crea i due pacchetti e ne verifica struttura e versione del manifest.
- Nessuna modifica al comportamento della skill, alla CLI, alla configurazione, agli eventi o alla cache.

## 0.6.0 — 17 novembre 2026

- Consultare il [registro pubblico delle risorse di AWA](https://github.com/WitzardOtz/awa-resource-registry) prima di indicare un modello: fatti, risultati dei benchmark e indicazioni dei fornitori, ciascuno con data e fonte. Ordine delle evidenze: ambiente corrente, registro, Vault, conoscenze del modello host.
- Le evidenze del Vault prevalgono sui benchmark pubblici per un tipo di lavoro dopo almeno tre esecuzioni chiuse con la stessa risorsa; gli identificatori dei modelli nel registro si usano come identificatori delle risorse nel Vault.
- Aggiungere le indicazioni della guida di Anthropic per Claude Fable 5.2 valide per ogni modello: le impostazioni di impegno di ragionamento non si trasferiscono tra modelli; abbassare l'impegno invece di chiedere al modello di pensare meno; costo dei sottoagenti; proprietà e ampiezza delle modifiche nel contratto del task; una decisione presa non impedisce di segnalare un errore precedente; formulare le regole aziendali come passaggi di approvazione e non come divieti assoluti; eliminare dalle note di progetto le cautele superate.
- Nessuna modifica a CLI, configurazione, eventi o cache.

## 0.5.0 — 12 novembre 2026

- Rilasciare le modifiche alle istruzioni finora elencate come non rilasciate (sotto) e aggiornare la versione del runtime, così che le copie installate siano distinguibili. Gli schemi di configurazione, eventi e cache restano invariati.
- Correggere la dipendenza dello stato delle esecuzioni dall'ordine di acquisizione dei file di eventi. Una ricostruzione della cache o una sincronizzazione fuori ordine poteva lasciare in sospeso esecuzioni chiuse e perderne i dati di raccomandazione/esecuzione; il test di base falliva in modo intermittente per questo motivo. Lo stato deriva ora da tutti gli eventi dell'esecuzione, prevale il profilo d'ambiente verificato più di recente e le cache costruite con la logica precedente vengono ricostruite automaticamente. File di eventi e schemi restano invariati.
- Aggiungere una regola esplicita sulla deperibilità della conoscenza di modelli e strumenti: verificare l'offerta dell'ambiente corrente prima di indicare una risorsa e segnalare come tali i nomi non verificati.
- Documentare i comandi di osservazione (`observe-capability`, `observe-skill`, `observe-pattern`, `query-context`); gli eventi delle esecuzioni non costruiscono da soli la conoscenza delle risorse.
- Rinominare la traduzione italiana della skill in `docs/it/SKILL_IT.md`: un pacchetto con due file chiamati `SKILL.md` viene rifiutato dagli host che installano tramite caricamento, quindi la cartella completa non era installabile lì.
- Richiamare da `SKILL.md` la CLI inclusa e tutti i file di supporto, e definire il comportamento di un'installazione con il solo `SKILL.md`.
- Rivedere i profili degli ambienti Claude, Codex e Antigravity (sessioni Cowork nel cloud, agenti remoti, funzioni multi-agente) e aggiungere le date di revisione.
- Indicare `project.updated` e `artifact.registered` come nomi di evento riservati, non scritti dalla CLI attuale.
- CLI: aggiungere `--version`; segnalare configurazione mancante, esito non valido o JSON non valido con un errore di una riga e codice di uscita 2.
- Aggiungere `tests/package_check.py` e un flusso di integrazione continua; i test stampano la versione letta dal codice. Dichiarare il requisito Python (3.9+).

- Rendere bilingue la documentazione: README, guide pratiche, istruzioni della skill, riferimenti operativi, note sugli ambienti e modelli in inglese e italiano, con collegamenti tra le versioni e indice di copertura. Gli identificatori tecnici restano invariati e il testo legale Apache resta quello ufficiale inglese, con spiegazione italiana separata.
- Fornire al primo configuratore un messaggio copiabile per i colleghi con riferimento condiviso verificato. Gli utenti successivi riusano il contesto aziendale verificando accessi e ambito propri. Riferimenti solo locali producono una bozza esplicita, non una falsa promessa di condivisione.
- Aggiungere il wizard aziendale opzionale: collegare fonti selezionate o creare profili privati, separare vincoli e preferenze, rivedere e attivare per progetto/spazio di lavoro, aggiornare o scollegare senza azzerare la persistenza.
- Aggiungere modelli di profilo aziendale, indice delle fonti e collegamento; integrare i vincoli nel setup, nella scelta delle risorse e nei checkpoint. L'installazione non configura alcuna azienda; i contenuti privati sono esclusi dal pacchetto pubblico e dall'apprendimento globale.
- Distribuire il pacchetto AWA sotto Apache-2.0, aggiungendo licenza completa e metadati. I materiali privati degli utenti non rientrano nella concessione.
- Correggere su Windows la sostituzione di configurazione e indici derivati modificabili, preservando il comportamento di scrittura degli eventi. Aggiungere controlli di regressione per compattazioni ripetute, salvataggio della configurazione ed eventi storici invariati.
- Aggiungere il setup conversazionale iniziale: esaminare profili esistenti, guidare locale/condiviso, verificare ciclo di scrittura/rilettura e distinguere accesso locale e sincronizzazione tra dispositivi. Drive resta opzionale e i problemi non azzerano la configurazione.
- Aggiungere miglioramento controllato opzionale: confronti circoscritti base/candidata, casi separati di validazione, decisioni ADOPT/REVISE/REJECT/KEEP_BASE, budget, condizioni di arresto e riferimenti di ripristino.
- Aggiungere modello di esperimento e metadati comparativi negli eventi Vault esistenti, senza cambiare schemi runtime, esiti e regole contro l'apprendimento silenzioso.
- Attribuire l'ispirazione progettuale a Harness2 senza importarne runtime o rivendicare trasferimenti dei guadagni dei benchmark. Distinguere validità strutturale ed efficacia comportamentale.
- Rendere predefiniti task brevi e verificabili con piano/checkpoint/log nei file del progetto per lavoro distribuito tra sessioni, quote, modelli o agenti.
- Salvare progressi parziali e risultati osservati durante il lavoro affinché un altro agente riprenda dai file.
- Riutilizzare lo stato condiviso del progetto senza un Handoff Pack formale a ogni cambio di modello o ambiente.
- Preservare autorizzazioni, responsabilità attive, privacy e Vault immutabile; non implicare parallelismo o interruzioni quando l'utente esprime una preferenza futura.

## 0.4.0

- Sostituire SQLite vivo sincronizzato come stato canonico con un Vault di eventi immutabili.
- Aggiungere profili di persistenza `LOCAL` e `SHARED_GOOGLE_DRIVE`.
- Aggiungere scelta iniziale una tantum.
- Aggiungere ID ULID e nomi di file sicuri per la sincronizzazione.
- Aggiungere cache/indice SQLite locale eliminabile e ricostruibile dagli eventi.
- Aggiungere indici compatti per recupero efficiente da cloud e in termini di token.
- Separare conoscenza globale delle risorse e disponibilità locale per dispositivo × ambiente.
- Aggiungere profili delle capacità con `last_verified` e metadati di sessione opzionali.
- Aggiungere alternative nella scelta delle risorse: adattamento locale o passaggio a un ambiente noto con la capacità richiesta.
- Aggiungere comandi `awa_cli.py` per ciclo delle esecuzioni, verifiche ambiente, osservazioni su capacità/skill/schemi, compattazione e interrogazioni mirate.
- Rinviare l'Hub HTTPS a opzione futura non obbligatoria, fuori dal runtime v0.4 attivo.
- Preservare Handoff Pack, Task Signature, scomposizione, scelta per passaggio, verifica e apprendimento delle versioni v0.3.x.
