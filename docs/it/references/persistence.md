# Persistenza, consultazione in sola lettura e modello a eventi sicuro per la sincronizzazione

[English](../../../references/persistence.md) | [Italiano](persistence.md)

## Principio architetturale

Gli eventi sono fatti immutabili (`vault/events/YYYY/MM/<ulid>__<tipo>__...json`). SQLite locale (`cache/awa.sqlite`) e gli indici compatti (`vault/index/*.json`) sono proiezioni sostituibili derivate dagli eventi, mai condivise direttamente tra dispositivi.

## Consultazione realmente in sola lettura (`--read-only`)

Usare `--read-only` (ed eventualmente `--vault <percorso>` senza file di configurazione) per ispezionare un Vault senza alterarne lo stato:

```bash
python scripts/awa_cli.py --read-only --vault /path/to/vault query-context --query "<tema>"
```

Garanzie applicate da `ReadOnlyVaultReader`:

1. Zero creazioni di file o cartelle, zero inizializzazione di `config.json`, zero scritture su `events/`, `index/` o `meta/`.
2. Zero connessioni SQLite aperte e zero file `.sqlite` / `-wal` / `-shm` generati (`_read_meta.sqlite_touched: false`).
3. Proiezione in memoria degli eventi immutabili, applicazione delle ritrattazioni, compatibilità in avanti con `event_type` futuri non riconosciuti e stato esatto in `_read_meta`:
   - `COMPLETE` (`completeness_scope: "local_vault_events_only"`): zero anomalie di lettura, struttura o duplicati conflittuali (`retractions_verifiable: true`; non certifica comunque la sincronizzazione da altri dispositivi remoti).
   - `PARTIAL_INDEX_ONLY` / `PARTIAL_CORRUPT_INDEX`: con `--index-only`, assenza di `events/` o indici corrotti (`retractions_verifiable: false`).
   - `PARTIAL_UNREADABLE_EVENTS` / `PARTIAL_INVALID_EVENTS` / `PARTIAL_CONFLICTING_DUPLICATES` / `PARTIAL_MIXED_ANOMALIES`: gli eventi validi restano consultabili, vengono esposti conteggi compatti in `anomalies` e `suspected_retraction_files_affected`, e `retractions_verifiable: false` imposta `requires_current_verification: true` sulle lezioni senza bloccare lavori indipendenti.
4. Rilevamento del ritardo tramite `_read_meta.index_lag_events` e `_read_meta.late_events_detected` (eventi con `occurred_at <= manifest.generated_at` arrivati in ritardo rispetto agli indici).

Tutti i comandi di scrittura o inizializzazione (`init-local`, `init-shared`, `run-start`, `run-recommend`, `run-execution`, `run-reroute`, `run-close`, `record-feedback`, `close-latest`, `observe-*`, `probe`, `compact`, `rebuild-cache`, `retract`) vengono rifiutati con exit code `2` prima di qualsiasi operazione su disco o SQLite quando `--read-only` è attivo (prima o dopo il sottocomando).

## Precedenza dei percorsi, configurazione alternativa e isolamento vincolante (`--isolated-root`, `AWA_CONFIG_PATH`)

Precedenza deterministica: opzione CLI esplicita (`--config`, `--vault`, `--cache-db`, `--isolated-root`) > variabile di sessione (`AWA_CONFIG_PATH`, `AWA_ISOLATED_ROOT`) > file di configurazione > percorsi operativi ordinari (`~/.ai-work-architect/`).

- **Configurazione alternativa vs isolamento obbligatorio**: impostare solo `AWA_CONFIG_PATH` / `--config` seleziona una **configurazione alternativa** (`config_selection_mode: "ALTERNATIVE_CONFIG"`, `isolation_mode: "ORDINARY"`) che può puntare legittimamente a un Vault condiviso esterno mantenendo `cache_db` nullo o assente in `<config_dir>/.awa-cache/`. Il perimetro di isolamento vincolante si attiva quando è impostato `--isolated-root`, `AWA_ISOLATED_ROOT` o `isolated_root` (`isolation_mode: "ISOLATED"`, `perimeter_enforced: true`).
- **Perimetro di isolamento vincolante**: con isolamento attivo, configurazione, `vault_root`, `events/`, `index/`, `meta/`, `cache_db` e file SQLite `-wal`/`-shm` restano dentro `isolated_root` (`IsolationViolationError` in caso di uscita). I percorsi relativi si risolvono rispetto a `config_path.parent`; opzioni conflittuali o tentativi di allargamento/fuga falliscono (`exit 2`).
- **Nessun fallback globale silenzioso**: se una destinazione isolata manca o è invalida, AWA non legge né inizializza mai `~/.ai-work-architect/`; usare `--allow-degraded` nei comandi di lettura per ottenere una diagnostica `UNAVAILABLE` e proseguire il lavoro senza persistenza.
- **Processi figli**: `AWAConfig.child_env()` propaga `AWA_CONFIG_PATH`, `AWA_ISOLATED_ROOT` e gli override di identità ai sottoprocessi gestiti da AWA; i sottoagenti lanciati da runtime esterni vanno verificati separatamente nella sessione.

### Inizializzazione e verifica di un ambiente sperimentale isolato

Inizializzare e verificare un perimetro sperimentale isolato in due passaggi CLI prima di avviare il lavoro:

```bash
python scripts/awa_cli.py --isolated-root <box> --config <box>/cfg.json init-local --device-id EXP --environment-id exp-env
python scripts/awa_cli.py --isolated-root <box> --config <box>/cfg.json --read-only status
```

Verificare nel JSON di `status` che `isolation_mode == "ISOLATED"`, `perimeter_enforced == true`, `read_only == true` e che `config_path`, `isolated_root`, `vault_root`, `index_root` e `cache_db` (in lettura/scrittura) ricadano dentro `<box>`, tenendo conto dei limiti su `child_process_propagation` per worker esterni.

## Sicurezza su configurazione condivisa e identità dell'agente

Più agenti sullo stesso dispositivo possono condividere in sicurezza `config.json` e un Vault sincronizzato:

- Eseguire sempre prima `python scripts/awa_cli.py --read-only status` (o `status` in lettura/scrittura) controllando `host_hint` e `identity_note`.
- Se la configurazione appartiene a un altro agente, passare `--environment-id <id-agente>` prima del sottocomando oppure impostare `AWA_ENVIRONMENT_ID` per la sessione senza sovrascrivere il file di configurazione.

## Convenzioni di schema e payload (`0.8.0`)

`schemas/event.schema.json` mantiene `schema_version: "1.0"`. I nuovi campi di riconciliazione 0.8.0 sono additivi e retrocompatibili con gli eventi `0.7.1`:

- **`plan_id` e `planned_steps[]`**: `step_id`, stima unità logiche, risorsa/aggregazione candidata e verifica prevista.
- **`reconciliation_level`**: `SUMMARY` (`relation_to_plan: "SUMMARY_UNLINKED"` se manca un piano dettagliato) oppure `STEP_RECONCILED`.
- **`STEP_RECONCILED`**: `reconciles_plan_id` richiama `plan_id`, collegando `executed_units[].exec_id` a `planned_steps[].step_id` tramite `linked_step_ids[]`, con `relation_to_plan` (`1:1`, `1:N_split`, `N:1_merged`, `N:M_restructured`, `ADDED_UNPLANNED`, `REPLACED`, `REWORK`, `SUMMARY_UNLINKED`), `removed_step_ids[]`, `attempt` e provenienza telemetrica distinta (`MEASURED`, `ESTIMATED`, `INFERRED`, `UNAVAILABLE`).
- **`persistence_policy`**: `FULL`, `EXCEPTION_OR_MILESTONE` o `NONE_OBSERVED`.
- **Integrazione nel ciclo di vita**: `run.execution` registra l'esecuzione effettiva (`recommended_configuration` resta distinta da `actual_configuration`), `run.rerouted` traccia le revisioni (`previous_plan_id` → `new_plan_id`, `affected_step_ids`, preservando il preventivo iniziale) e le proiezioni operative (`AWAVault._reproject_run` e `ReadOnlyVaultReader`) calcolano automaticamente `reconciliation_status` (`VERIFIED`, `SUMMARY_VERIFIED`, `PARTIAL`, `HISTORICAL_UNVERIFIED`, `INCONSISTENT`) su consegna quantitativa effettiva (senza disattivare i controlli con `deduplication_applied` o `reused_results_count: 0`) e perimetro telemetrico. `ReadOnlyVaultReader` riutilizza la validazione canonica sui tipi noti (tracciando revoche non valide in `invalid_retraction`) preservando revoche arrivate prima del destinatario e tipi futuri sconosciuti.

## Salvaguardie semantiche

- Rifiutare `verification_results.execution_status: "COMPLETED"` quando `completeness_ratio` è `"0/N"` oppure `process_executed` / `output_produced` è `false`; non dedurre mai consegna da `output_produced: true` né esito tecnico `PASSED` senza controllo identificabile ed evidenze a supporto (`REPORTED_UNVERIFIABLE` altrimenti). Mantenere la provenienza dichiarata distinta dall'accettazione umana attestata esternamente (`CONFIRMED_HUMAN_ACCEPTED` vs `UNVERIFIED_ATTESTATION_CLAIM` / `MODEL_REPORTED_UNVERIFIED` / `SOURCE_REFERENCED_UNVERIFIED` / `NO_HUMAN_FEEDBACK`).
- Rifiutare contatori token/durate negativi e `cached_input_tokens > input_tokens` sotto `codex_cached_included_in_input`.
- Non convertire mai token in valuta senza una tariffa applicabile e verificata.
- Ritrattare eventi di prova o errati solo con il consenso dell'utente via `python scripts/awa_cli.py retract --event-id <ulid> --reason "<motivo>"`.
