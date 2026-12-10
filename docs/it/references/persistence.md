# Architettura della persistenza

[English](../../../references/persistence.md) | [Italiano](persistence.md)

## Principio

Lo stato canonico deve sopravvivere alle sessioni senza essere caricato integralmente nel contesto del modello.

AWA usa un **Vault di eventi immutabili** come fonte autorevole. SQLite è solo un indice/cache locale eliminabile.

Per configurazione guidata e verifiche degli adattatori, leggere [first-run-setup.md](first-run-setup.md).

## Scelta al primo utilizzo

Chiedere una volta se l'utente desidera continuità tra dispositivi e ambienti.

- **LOCAL**: Vault canonico su questo dispositivo.
- **SHARED_GOOGLE_DRIVE**: Vault canonico in Google Drive; i client locali usano il filesystem sincronizzato, quelli cloud un connettore Drive verificato.
- **CUSTOM_SHARED**: adattatore futuro.
- **DEGRADED**: archivio canonico configurato non raggiungibile nell'ambiente corrente.

L'utente deve poter scegliere la modalità locale senza collegare obbligatoriamente un archivio cloud.

## Modello degli eventi

Ogni transizione di stato crea un nuovo file. Non aggiungere contenuto a un file condiviso e non aggiornare eventi esistenti.

Tipi di evento iniziali:

- `run.started`
- `run.recommended`
- `run.execution`
- `run.rerouted`
- `run.closed`
- `project.updated`
- `artifact.registered`
- `environment.profile_published`
- `capability.observed`
- `skill.observed`
- `pattern.observed`
- `event.retracted`

`project.updated` e `artifact.registered` sono nomi riservati: la CLI attuale non li scrive e non li proietta. I lettori conservano i tipi di evento che non conoscono e li ignorano nelle viste, quindi una versione precedente non si blocca sugli eventi scritti da una più recente.

Le intestazioni degli eventi restano compatte:

```json
{
  "schema_version": "1.0",
  "event_id": "<ULID>",
  "occurred_at": "<UTC timestamp>",
  "event_type": "run.closed",
  "architect_version": "0.6.2",
  "environment": "claude-cowork",
  "device_id": "MY-PC",
  "run_id": "R_<ULID>",
  "project_id": "EXAMPLE_PROJECT",
  "task_family": "data_to_insight",
  "summary": "Network analysis accepted",
  "payload": {}
}
```

## Nomi dei file

Usare solo `[A-Za-z0-9._-]`. Non usare timestamp ISO grezzi contenenti `:`.

Forma consigliata:

```text
<ULID>__<event_type>__<run_id>__<project_slug>__<environment_slug>.json
```

La chiave semantica di deduplicazione è `event_id`, non il nome del file.

## Schema degli eventi e verifica

`schemas/event.schema.json` descrive un evento valido (JSON Schema, draft 2020-12). La CLI controlla ogni evento con le stesse regole prima di scriverlo. Chi scrive senza la CLI, per esempio un agente cloud che crea file tramite un connettore Drive, dovrebbe controllare ogni nuovo file prima o subito dopo il caricamento:

```text
python scripts/awa_cli.py validate-event <file-evento.json> [altri file]
```

Il comando non richiede configurazione né Vault. Controlla anche che il nome del file inizi con `<event_id>__<event_type>__` e che la cartella `YYYY/MM` corrisponda a `occurred_at`, e riporta dimensione e SHA-256 di ogni file. Due ambienti possono confrontare gli hash per confermare di vedere gli stessi byte. Codice di uscita 0: tutti i file sono validi; 1: almeno uno non lo è.

Dove Python non è disponibile, usare lo schema con un qualsiasi validatore JSON Schema, oppure seguirlo a mano: `event_id` è un ULID di 26 caratteri maiuscoli, `occurred_at` è in UTC e termina con `Z`, `run_id` è null oppure `R_` seguito da un ULID, e l'intestazione non contiene campi diversi da quelli dell'esempio sopra.

## Ritirare un evento

Gli eventi non si modificano e non si cancellano mai, nemmeno quelli di prova o sbagliati. Per escluderne uno da tutte le viste, scrivere un evento `event.retracted` che lo indica:

```text
python scripts/awa_cli.py retract <event_id> --reason "test di interoperabilità, non evidenza reale"
python scripts/awa_cli.py retracted
```

- Il file ritirato resta nel Vault identico; lo escludono solo le proiezioni (stato delle esecuzioni, profili d'ambiente, osservazioni e gli indici che ne derivano). Ritirare `run.started` elimina l'esecuzione; ritirare `run.closed` la riapre.
- Il ritiro sta nel Vault stesso, quindi lo applica ogni ambiente che legge il Vault; non è un'impostazione privata di un dispositivo.
- Il motivo è obbligatorio. Un ritiro non può essere a sua volta ritirato; se era un errore, registrare di nuovo i fatti in un nuovo evento.
- Ritirare solo con il consenso dell'utente e solo eventi che non sono evidenze reali (prove, duplicati, errori evidenti). Non ritirare evidenze perché sfavorevoli.
- La CLI ritira solo eventi che vede già: per un evento scritto altrove, attendere la sincronizzazione. Le versioni precedenti alla 0.6.2 non conoscono i ritiri e continuano a mostrare l'evento ritirato.
- Chi scrive senza la CLI crea il ritiro come qualsiasi altro evento: `event_type` `event.retracted`, `run_id` null e un payload con `target_event_id` e `reason` (facoltativo `target_event_type`).

## Più ambienti sullo stesso dispositivo

Un file di configurazione contiene la posizione del Vault, la cache e un'identità predefinita (`device_id`, `environment_id`). Quando più agenti dello stesso dispositivo lo condividono (Codex, Claude Code, Antigravity), ciascuno deve comunque registrare gli eventi con il proprio ambiente. Sostituire l'identità per la singola chiamata invece di creare o riscrivere configurazioni:

```text
python scripts/awa_cli.py --environment-id antigravity-desktop status
python scripts/awa_cli.py --environment-id antigravity-desktop probe
```

Precedenza, per `environment_id` e per `device_id`: l'opzione prima del comando (`--environment-id`, `--device-id`), poi la variabile d'ambiente (`AWA_ENVIRONMENT_ID`, `AWA_DEVICE_ID`), poi il file di configurazione. La sostituzione vale per tutti i comandi che scrivono o filtrano eventi, non modifica mai il file di configurazione e non può essere vuota. `status` riporta l'identità in uso e la provenienza di ciascun valore (`identity_source`: `cli`, `env` o `config`). I comandi init ignorano le sostituzioni e impostano l'identità salvata con le proprie opzioni.

Scegliere identificativi stabili e descrittivi (per esempio `antigravity-desktop`, `claude-code`, `codex-desktop`) e riutilizzarli. L'identità non viene mai ricavata automaticamente: sulla stessa macchina girano più agenti. `status` può aggiungere un suggerimento basato su variabili dell'host riconosciute (`host_hint`, per ora quelle di Antigravity IDE e CLI) e una `identity_note` quando differisce dall'identità in uso; trattarlo come un indizio da confermare, non come una prova. Le variabili dell'host non sono documentate, possono cambiare tra versioni e talvolta sono condivise da host diversi. Senza un host riconosciuto non c'è alcun suggerimento e vale l'identità configurata. Gli eventi già scritti conservano l'identità con cui sono stati scritti; un evento attribuito male può essere ritirato e registrato di nuovo.

## Sicurezza delle scritture locali

Scrivere un file `.tmp-*`, eseguire flush/fsync, quindi rinominarlo nel nome finale univoco. I lettori ignorano `.tmp-*`.

## Gli indici sono proiezioni

I file sotto `index/` sono ricostruibili e mai canonici. Viste utili:

- `pending.json`
- `recent-runs.json`
- `environments.json`
- `capability-view.json`
- `patterns.json` (osservazioni di pattern e di skill)
- `manifest.json`

I lettori cloud devono preferire indici o ricerca, poi letture mirate degli eventi.

## Cache SQLite

La cache è locale, usa WAL ed è ricostruibile dagli eventi del Vault. Non deve trovarsi nella cartella canonica condivisa o sincronizzata.

Lo stato proiettato non dipende dall'ordine di arrivo dei file di eventi: lo stato di un'esecuzione deriva da tutti i suoi eventi visti finora, prevale il profilo d'ambiente verificato più di recente e un ritiro ha lo stesso effetto sia che arrivi prima sia che arrivi dopo l'evento che ritira. Una cache costruita con una versione precedente della proiezione viene ricostruita automaticamente.

## Riservatezza

Preferire metadati e riferimenti. Non duplicare nel Vault corpora grezzi, email personali, dataset sensibili o intere cronologie di chat solo per comodità.
