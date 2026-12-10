# Tracciamento e apprendimento

[English](../../../references/logging-learning.md) | [Italiano](logging-learning.md)

## Osservabilità

Un uso sostanziale di AWA deve creare una traccia persistente compatta quando l'archivio canonico è raggiungibile.

Il Vault degli eventi è la base delle evidenze. I registri aggregati sono viste derivate.

## Raccomandazione ed esecuzione effettiva

Mantenere sempre distinti:

- ciò che AWA ha raccomandato prima dell'esecuzione;
- ciò che è stato effettivamente eseguito;
- eventuali variazioni introdotte dall'utente o dall'ambiente.

## Esiti delle esecuzioni

Gli identificatori restano invariati:

- FIRST_PASS_ACCEPTED
- MINOR_CORRECTION
- MAJOR_CORRECTION
- REROUTED
- FAILED
- ABANDONED
- OUTCOME_UNKNOWN

Un'esecuzione con `run.started` e senza `run.closed` viene rappresentata come `PENDING`.

## Classi di errore

Categorie utili: fatti, ragionamento, copertura, istruzioni, contesto, strumenti, formato, allucinazioni, stile, efficienza, architettura e scelta delle risorse.

## Registrare le osservazioni

Gli eventi delle esecuzioni non popolano da soli il registro delle risorse. Quando un'esecuzione chiusa fornisce evidenze utilizzabili su un modello, uno strumento, una skill, uno schema di esecuzione o sull'ambiente stesso, registrarle come osservazione separata e interrogarle in seguito:

```text
python scripts/awa_cli.py observe-capability --resource-id <model-or-tool> --task-family <family> --capability <capability> --assessment <STRONG|ADEQUATE|WEAK> --confidence <LOW|MEDIUM|HIGH> --evidence-type <run|comparison|documentation>
python scripts/awa_cli.py observe-skill --skill-id <skill> --version <version> --outcome <outcome>
python scripts/awa_cli.py observe-pattern --pattern-id <pattern> --version <version> --outcome <outcome>
python scripts/awa_cli.py query-context --task-family <family> --capability <capability>
```

Tutti e tre i comandi di osservazione accettano anche `--notes`, `--metrics` (JSON), `--applies-when` e `--environment-key`.

La CLI attuale salva `assessment`, `confidence`, `evidence-type` e `outcome` come testo libero; i valori mostrati sono un vocabolario suggerito, non imposto. Usare l'identificatore esatto della risorsa, preferibilmente il suo `id` nel registro pubblico delle risorse (vedere [resource-registry.md](resource-registry.md)), indicare impegno di ragionamento e strategia del contesto in `--configuration` (JSON) e mantenere le note compatte e prive di contenuti sensibili. Ogni osservazione porta con sé ambiente e data: leggerli entrambi prima di riutilizzarla.

## Consolidare le lezioni a fine esecuzione

Prima di `run-close`, porsi una domanda: questa esecuzione ha insegnato qualcosa che un'altra esecuzione, o un altro ambiente, dovrebbe sapere? Registrare ogni lezione dove un lettore successivo la cercherà:

| Lezione | Dove |
|---|---|
| una capacità o una restrizione verificata per l'ambiente | profilo d'ambiente (`probe --extra`), con `status` ed `evidence` (vedere [environment-capabilities.md](environment-capabilities.md)) |
| una restrizione incontrata solo in questa sessione | `observe-pattern` con `scope: session` nelle note |
| un tentativo fallito | `observe-pattern --outcome FAILED`, più `--failure-mode` sull'esecuzione |
| una soluzione, un aggiramento o un percorso alternativo | `observe-pattern --outcome VALIDATED`, un pattern per soluzione |
| prestazioni di modelli o strumenti | `observe-capability` |

Usare un `--pattern-id` stabile e descrittivo (per esempio `vault-outside-workspace`), così le osservazioni successive della stessa lezione si allineano. Scrivere le note in questa forma, tralasciando le chiavi che non servono:

```text
applies_when: <condizioni>; scope: session|environment|device; observed: <cosa è successo>; solution: <cosa ha funzionato>; avoid: <cosa non fare>; evidence: <id esecuzione, id evento, output, data>
```

`query-context` e gli indici restituiscono queste chiavi già separate in `lesson`, insieme alle `notes` originali. `--applies-when` salva le condizioni in un campo a parte, che prevale sulle note.

Indicare l'ambito con onestà: una restrizione vista in una sessione (una richiesta della sandbox, un'autorizzazione mancante) non è una proprietà dell'ambiente finché non viene verificata di nuovo in un'altra sessione; una proprietà del dispositivo (uno strumento installato, una cartella) non è una proprietà di ogni ambiente che ci gira.

**Attribuzione.** L'intestazione dell'evento indica sempre chi ha registrato l'osservazione. `--environment-key` indica l'ambiente a cui l'osservazione si riferisce, quando è diverso (per esempio una lezione su Codex registrata da Antigravity). Senza di esso l'osservazione riguarda l'ambiente che la registra, come prima.

**Quando non è consentito scrivere** (un prompt di test che lo vieta, un connettore in sola lettura, una sandbox senza autorizzazione): non perdere le lezioni. Chiudere il report con un elenco "Lezioni da registrare", una voce per lezione con id del pattern, esito, condizioni, ambito ed evidenza, pronta per essere registrata in seguito con il consenso dell'utente. Non registrarle mai di nascosto in un secondo momento.

## Rileggere le lezioni

`query-context --task-family <famiglia>` restituisce, oltre a esecuzioni e profili d'ambiente:

- `resource_observations`: osservazioni sulle capacità con `configuration`, `metrics`, `notes`, `applies_when`, `lesson`, `source_event_id` e `recorded_by`;
- `pattern_observations` e `skill_observations`: con `outcome`, `applies_when`, `lesson`, `notes`, `metrics`, `source_event_id` e `recorded_by`;
- le esecuzioni con `failure_mode` e `notes`.

`--environment-key <chiave>` mantiene solo le osservazioni su quell'ambiente; `--current-environment-only` quelle sull'ambiente corrente. Le osservazioni ritirate non compaiono mai. `compact` scrive le stesse lezioni in `index/patterns.json` per chi legge senza la CLI (vedere [cloud-adapters.md](cloud-adapters.md)).

## Governo dell'apprendimento

```text
osservazione → schema ripetuto → proposta di regola → aggiornamento della regola
```

Non cambiare la scelta predefinita delle risorse sulla base di una sola esecuzione. Conservare provenienza, ambiente e data delle evidenze.

## Confronti controllati

Per esperimenti richiesti o problemi ricorrenti, usare [controlled-improvement.md](controlled-improvement.md). Collegare versioni di base e candidate, evidenze comparative, ambito della decisione e riferimento per il ripristino tramite gli eventi esistenti. Le decisioni sperimentali (`ADOPT`, `REVISE`, `REJECT`, `KEEP_BASE`) sono metadati del payload, non nuovi esiti delle esecuzioni. Distinguere verifiche strutturali, evidenze comportamentali e accettazione dell'utente. Le conclusioni restano osservazioni limitate al proprio ambito finché evidenze ripetute non ne supportano un uso più ampio.

## Disciplina dei token

Anche il tracciamento deve essere deterministico e compatto. Il modello non deve rileggere tutti i log per continuare un task. Usare indici compatti e interrogazioni mirate.
