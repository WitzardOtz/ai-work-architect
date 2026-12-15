# Registro delle modifiche

[English](../../CHANGELOG.md) | [Italiano](CHANGELOG.md)

## 0.8.0-rc4 — 15 dicembre 2026 (pre-release; Release Candidate RC4 — Chiusura finale del Blocco B)

Pubblicata come pre-release su GitHub. Funzionalmente identica alla candidata congelata `0.8.0-rc4-block-b-final` (pacchetto skill SHA-256 `fc716e87…475740`); cambia solo la stringa di versione da `0.8.0` a `0.8.0-rc4`, così i client vedono un aggiornamento ora e di nuovo alla 0.8.0 finale.

Correzioni conclusive sopra il Blocco B.1 (`CACHE_VERSION = "0.16"`, `schema_version: "1.0"` invariato, `SKILL.md` / `docs/it/SKILL_IT.md` invariati a `+0 B`):

- **Regola unica di copertura strategica (`_summarize_units_strategy_coverage`, `_aggregate_dimension_status`, `_compute_strategy_reconciliation`)**: considera tutte le unità eseguite pertinenti prima di filtrare `strategy_outcome` e applica in modo centralizzato da esecuzione a lotto e run la regola per cui una dimensione è `VERIFIED` solo se tutte le parti pertinenti sono documentate in modo coerente (qualunque unità ignota mantiene `PARTIAL`, separando completezza quantitativa e copertura strategica).
- **Copertura parziale e sequenze incomplete**: impedisce la promozione a `final_strategy` dell'ultimo esito noto se l'ultima unità pertinente è priva di esito, distingue `MIXED_COMPLETE` da `INCOMPLETE`, conserva i tentativi di delega documentati (`ATTEMPTED_TRACE_INCOMPLETE`) escludendo la classificazione `PLANNED_NOT_ATTEMPTED` su tracce incomplete, evita doppi conteggi su `N:1_merged`/`REPLACED`/`REWORK`, mantiene `INCONSISTENT` anche con dati mancanti e aggiorna `CACHE_VERSION = "0.16"` con ricostruzione automatica tra SQLite, `ReadOnlyVaultReader`, CLI e indici compattati.

### 0.8.0 — 14 dicembre 2026 (Release Candidate RC4 — Blocco B.1: Integrità delle evidenze e validità sperimentale)

Correzioni mirate sopra il Blocco B (`CACHE_VERSION = "0.15"`, `schema_version: "1.0"` invariato, `SKILL.md` / `docs/it/SKILL_IT.md` invariati a `+0 B`):

- **B1-A / B1-B — Contabilità delle strategie effettive e distinzione rifacimenti vs ritorno al diretto (`_compute_strategy_reconciliation`)**: non usa mai `planned_strategy` come fallback di `final_strategy` (`final_strategy=None` / `actual_strategy_status="UNKNOWN"` se manca `strategy_outcome`, con `missing_strategy_outcome_for_executed_lot` e `strategy_verification_status="PARTIAL"` separati dalla completezza quantitativa); distingue `planned_strategy_counts`, `executed_strategy_counts` e `final_strategy_counts` su tutte le strategie evitando che deleghe solo previste o abbandonate incrementino `delegated_lots_count`; separa `FULL_REWORK`, `COMPLETED_PARTIAL_REWORK`, `SWITCHED_FOR_REMAINING` e segnala segnali incompatibili come `INCONSISTENT` anziché promuovere automaticamente a rifacimento integrale.
- **B1-C — Coerenza temporale congiunta e completezza del preventivo (`_validate_budget_timing`, `_compute_strategy_reconciliation`)**: confronta congiuntamente `occurred_at`, `decided_at`, `recorded_at` e `first_exec_occurred_at` (rifiutando date posteriori a `occurred_at` e marcando `INCONSISTENT` con `probative_pre_execution=false` i `pre_execution` successivi all'esecuzione), traccia `budget_completeness` (`COMPLETE`/`PARTIAL`/`MISSING`) e concede `probative_pre_execution=true` solo con preventivo completo e anteriorità temporale verificabile.
- **B1-D — Validazione relazionale e deduplica delle opportunità mancate**: verifica esistenza dello `step_id` e coerenza di `chosen_strategy` con il lotto riconciliato, deduplica voci identiche preservando alternative o rivalutazioni distinte sullo stesso lotto ed esclude riferimenti irrisolti o incoerenti dai conteggi.
- **B1-E — Attendibilità dei risparmi economici (`_validate_economic_comparison`, `_compute_strategy_reconciliation`)**: conserva `declared_savings_claim_status` declassando a `DECLARED_UNVERIFIED` il solo booleano `has_direct_measured_baseline=true` quando mancano valore baseline, valore osservato, unità non di sola durata, fonte, perimetro, comparabilità, equivalenza qualitativa o costi accessori; mantiene separati durata, token, spesa monetaria verificata, tempo umano, quota e integrazione.

### 0.8.0 — 14 dicembre 2026 (Release Candidate RC4 — Blocco B: Decisione autonoma sulla strategia di esecuzione)

Implementato sopra la chiusura tecnica del Blocco A (`CACHE_VERSION = "0.14"`, `schema_version: "1.0"` invariato, nessun nuovo tipo di evento, garanzie R1/R2/R8 preservate):

- **B1–B5 Preventivo comparativo e modello a 5 dimensioni (`_validate_strategy_budget`, `_validate_budget_timing`, `_validate_resource_or_effort_spec`)**: valida `strategy_budget` opzionale per lotto (5 dimensioni: `strategy` `DIRECT`/`DETERMINISTIC`/`DELEGATE`/`BLOCKED`, `resource`, `effort`, `aggregation`, `verification`; 3 stati `recommended`/`selectable`/`used` + `deliberate`/`inherited`), esclude `DELEGATE` se `verification_equals_execution` è vero o la risorsa non è verificata/profilata, valida `budget_timing` (`pre_execution`/`deferred_recording`/`retrospective`) e distingue `DIRECT_MOTIVATED` da `DIRECT_ALTERNATIVES_NOT_EVALUATED`.
- **B6, B9, B10 Consuntivo, qualificazione telemetria, rivalutazione e opportunità mancate (`_compute_strategy_reconciliation`, `_check_telemetry_coherence`, `_validate_strategy_outcome`, `_validate_missed_opportunities`)**: riconcilia `planned_steps` ed `executed_units` per lotto con `result_usability`, `integration_cost`, `rework_scope`, `returned_to_direct`, `repeat_choice` (`yes`/`no`/`with_changes`) e riconoscimento esplicito di `full_rework_delegation` anche su esito finale riuscito; rifiuta `monetary_cost` positivo senza `tariff_verified=true` e qualifica la telemetria di sola durata come `PARTIAL` (`duration_only_not_economic_measurement`); conserva `first_recommended` accanto a `run.rerouted` e rileva riscritture retroattive dello stesso `plan_id`; valida i 4 regimi di `missed_opportunities`.
- **B7–B8 Portabilità ed esclusione lezioni superate (`_is_lesson_superseded`, `_group_environment_lessons`, `awa_cli.py --include-superseded`)**: esclude lezioni `SUPERSEDED`/`OBSOLETE`/`STALE`/`REVOKED` da `environment_lessons` attivo (riportandole in `excluded_superseded_lessons`) e segnala citazioni attive di lezioni ritrattate o superate in `prior_lessons_consulted`, con piena parità tra SQLite, `ReadOnlyVaultReader`, `compact()` e `rebuild_cache()`.

### 0.8.0 — 14 dicembre 2026 (Release Candidate RC4 — Chiusura tecnica del Blocco A)

Implementato nella chiusura tecnica del Blocco A sopra il Blocco A.2 (`CACHE_VERSION = "0.13"`, `schema_version: "1.0"`, `SKILL.md` / `SKILL_IT.md` / `references/*.md` invariati, R3–R7 ancora rinviati):

- **Intervento A — Coerenza delle evidenze tecniche composte e intra-voce (`_inspect_technical_evidence`, `_evaluate_technical_verification`, `CACHE_VERSION = "0.13"`)**: esamina tutti i campi riconosciuti all'interno di ogni voce di `results` senza cortocircuiti così da classificare come `CONTRADICTORY_EVIDENCE_FAILED` (`verified=false`) le contraddizioni intra-voce (`passed=true` con `status="FAILED"` o `failed_checks=1`); la presenza di voci `PARTIAL` impedisce la promozione dell'intera verifica a `PASSED` restituendo `PARTIAL` (`verified=false`) anche con `exit_code=0`; insiemi di sole voci `NOT_TESTED`/`NOT_PERFORMED`/`UNKNOWN` producono `NOT_PERFORMED` (`verified=false`); restano compatibili le verifiche basate sul solo `exit_code=0` e i metadati informativi innocui; le qualificazioni negative, parziali o non eseguite si propagano in modo coerente su SQLite, `ReadOnlyVaultReader`, `compact()`, `rebuild_cache()`, contatori e lezioni (`fast_path_eligible=false`, `requires_current_verification=true`, con ricostruzione automatica delle cache `0.12`).
- **Intervento B — Conservazione dell'isolamento durante `init-local` e `init-shared` (`_inspect_existing_config_isolation`, `AWAConfig.load`, `AWAConfig.save`, `awa_cli.py`)**: prima di risolvere Vault/cache o creare directory, ispeziona l'eventuale file di configurazione selezionato (`--config`, `AWA_CONFIG_PATH` o predefinito), risolve `isolated_root` relativo rispetto a `config_path.parent`, rifiuta destinazioni esterne, allargamenti di perimetro e file esistenti malformati/illeggibili con `IsolationViolationError` (file precedente invariato byte per byte, zero accessi o scritture su destinazioni esterne e HOME), preservando `isolated_root` nelle reinizializzazioni interne e lasciando invariati i flussi ordinari con Vault condivisi esterni e le prime inizializzazioni.

### 0.8.0 — 14 dicembre 2026 (Release Candidate RC4 — Blocco A.2: Stabilizzazione R1 e R2)

Implementato nel Blocco A.2 sopra il Blocco A.1 (`CACHE_VERSION = "0.12"`, `schema_version: "1.0"`, R3–R7 ancora rinviati):

- **Anomalia A — Verifica tecnica verificata nei contenuti e sul confine di fiducia (`_inspect_technical_evidence`, `_evaluate_technical_verification`, `verification_verifier`)**: `externally_verified=true` dichiarato dal chiamante non produce più `independent=true` né `verification_trust_boundary="externally_attested"` (resta tracciato come `claimed_externally_verified` in assenza di un callback `verification_verifier` esterno), mentre i controlli deterministici corroborati mantengono valore tecnico (`PASSED` / `verified=true` / `evidence_supported=true`). Gli `exit_code` booleani vengono rifiutati (`invalid_boolean_exit_code`), gli `exit_code` diversi da zero e i `results` negativi declassano eventuali `PASSED` contraddittori (`FAILED`, o `PARTIAL` con `failed_count` esposto se misti), i `results` non interpretabili restano `REPORTED_UNVERIFIABLE` e le verifiche contraddittorie o miste non promuovono contatori né Fast-Path.
- **Anomalia B — Tracciamento distinto di `artifact_version` e `delivery_id` (`_fold_run_r1_dimensions`)**: variazioni di `artifact_version` a parità di `delivery_id`, variazioni di `delivery_id`, `new_delivery=true` o nuove esecuzioni post-correzione incrementano `delivery_version`, azzerano `execution_status`, `output_status` e `delivery_status` a `UNKNOWN` (`NOT_PRODUCED` se `output_produced=false`), invalidano le verifiche precedenti come `STALE_PRIOR_DELIVERY`, isolano le accettazioni precedenti in `prior_version_acceptances`, mantengono `version_history` e gestiscono feedback tardivi su versioni precedenti senza alterare la versione corrente.
- **Anomalia C — Conservazione cronologica per versione dell'accettazione confermata (`_eval_single_acceptance_event`, `_evaluate_acceptance_state`)**: un'accettazione umana confermata resta integra (`accepted_by_event_id`, `provenance`, `attested_by`, `confirmed_first_pass`) dopo feedback comportamentali o neutri (`used_as_base`, `reused_solution`, `kept_agent_choice`, `scope_extension=true`, note), viene superata solo da rifiuto/correzione/nuova versione, resta coerente dopo `retract()` ed è identica fra SQLite, `ReadOnlyVaultReader`, `compact` e `rebuild_cache`.
- **Anomalia D — Perimetro `isolated_root` da configurazione rispettato su `--read-only --vault` (`awa_cli.py`, `resolve_isolated_root`)**: quando `--config` (o un `AWA_CONFIG_PATH` esistente) è combinato con `--read-only --vault`, la configurazione e il relativo `isolated_root` vengono caricati e applicati prima di aprire il Vault o l'indice esterno (senza letture sul perimetro esterno o sul globale verificate via `sys.addaudithook`), mantenendo compatibilità con configurazioni condivise ordinarie, `--read-only --vault` puro senza config e restringimento compatibile di perimetri annidati.

### 0.8.0 — 14 dicembre 2026 (Release Candidate RC4 — Blocco A.1: Rafforzamento R1 e R2)

Implementato nel Blocco A.1 sopra il Blocco A (`CACHE_VERSION = "0.11"`, `schema_version: "1.0"`, R3–R7 ancora rinviati):

- **Anomalia A — Confine di fiducia reale per l'accettazione umana (`_evaluate_acceptance_state`, `acceptance_verifier`)**: stringhe `runtime_attested` / `dedicated_human_mechanism` o booleani compilati dal chiamante non producono più `CONFIRMED_HUMAN_ACCEPTED` da soli; senza verificatore esterno indipendente e precondizioni valide (`DELIVERED`, `confirmed_after_delivery=True`, `pertinent_to_result=True`, `attested_by` non vuoto, run/consegna coerenti, `actor_type != "model"`), le dichiarazioni restano `UNVERIFIED_ATTESTATION_CLAIM`, `MODEL_REPORTED_UNVERIFIED`, `SOURCE_REFERENCED_UNVERIFIED`, `ACCEPTANCE_CONTRADICTS_DELIVERY`, `ACCEPTANCE_BEFORE_DELIVERY` o `ACCEPTANCE_TARGET_MISMATCH` su run, osservazioni, contatori e Fast-Path.
- **Anomalia B — Separazione stretta fra esecuzione, produzione output, consegna e verifica (`_evaluate_technical_verification`)**: mai dedotti `COMPLETED` da strumento/unità, `DELIVERED` da `output_produced: true` né `PASSED` dal solo completamento; una verifica positiva richiede controllo identificabile ed evidenze (`REPORTED_UNVERIFIABLE` altrimenti), mantenendo `reconciliation_verified_outcomes` distinto dalla verifica qualitativa.
- **Anomalia C — Ricostruzione cronologica R1 multi-evento (`_fold_run_r1_dimensions`)**: `record-feedback` conserva stati tecnici/consegna precedenti validi tra SQLite, `compact`, `rebuild-cache` e `ReadOnlyVaultReader`, invalida le verifiche su nuove consegne modificate (`STALE_PRIOR_DELIVERY`), supporta rettifiche esplicite (`--rectify-reason`) e supera feedback positivi obsoleti dopo feedback negativi successivi.
- **Anomalia D — Controllo `--read-only` centralizzato e distinzione config alternativa vs isolamento**: `READ_ONLY_ALLOWED_COMMANDS` blocca `init-local`, `init-shared` e tutti i comandi modificativi prima di qualsiasi scrittura/SQLite indipendentemente dall'ordine delle opzioni; `_merge_cli_flags` impedisce indebolimenti o allargamenti di perimetro; codice e documentazione distinguono configurazione alternativa (`AWA_CONFIG_PATH`) e isolamento vincolante (`AWA_ISOLATED_ROOT` / `--isolated-root`) con procedura in 2 passi.

### 0.8.0 — 14 dicembre 2026 (Release Candidate RC4 — Blocco A: R1, R2, R8)

Implementato nel Blocco A (R3–R7 rinviati ai blocchi successivi):

- **R1 — Separazione fra esecuzione, consegna, verifica tecnica, segnali comportamentali e accettazione umana (`CACHE_VERSION = "0.10"`, `schema_version: "1.0"`)**: `_evaluate_acceptance_state` ed `_extract_execution_delivery_verification` separano le 5 dimensioni fra `run.execution`, `run.closed`, `pattern.observed` e `skill.observed`; `FIRST_PASS_ACCEPTED` autodichiarato o `model_reported` non incrementa mai `confirmed_human_accepted_outcomes`, `verified_positive_outcomes`, `indicative_sample_maturity` né `fast_path_eligible`; una correzione precedente esclude `FIRST_PASS_ACCEPTED` sulla consegna originaria; `record_feedback` (`record-feedback`) appende feedback successivi immutabili conservando `initial_outcome` e `outcome_history[]`; i run storici `0.7.1` conservano valore storico senza attribuzione retroattiva.
- **R2 — Risoluzione deterministica dei percorsi e isolamento stretto (`--isolated-root`, `AWA_ISOLATED_ROOT`, `AWA_CONFIG_PATH`)**: applica controllo di perimetro su config, Vault, eventi, indici, cache SQLite (`-wal`/`-shm`) e `AWAConfig.child_env()`; àncora `cache_db` nullo o assente in config non globali sotto `<isolated_root>/.awa-cache/` o `<config_dir>/.awa-cache/` (evitando fughe verso `~/.ai-work-architect/cache/`); àncora i percorsi relativi a `config_path.parent`; supporta `--read-only`, `--vault` e flag comuni in qualsiasi ordine; aggiunge `--allow-degraded` senza fallback silenziosi al Vault globale.
- **R8 — Proporzionalità, portabilità e leggerezza**: mantiene `SKILL.md` compatta chiarendo il percorso diretto leggero sui lavori semplici indipendentemente dalla brevità del prompt, l'indipendenza tra complessità e valore della lezione, output utente pulito senza gergo interno e degradazione controllata senza shell/CLI/Vault/sottoagenti/telemetria.

### 0.8.0 — 13 dicembre 2026 (Release Candidate RC3)

Implementato (runtime e test deterministici + istruzioni/documentazione aggiornate):

- **Riconciliazione operativa Preventivo ↔ Consuntivo e integrità quantitativa (`CACHE_VERSION = "0.9"`, `schema_version: "1.0"`)**: `_check_quantitative_coherence` verifica l'effettiva copertura consegnata/riutilizzata rispetto al completamento dichiarato (senza bypass tramite `deduplication_applied` o `reused_results_count: 0`, distinguendo pipeline sequenziali multifase e `REWORK` dagli output consegnati, e restituendo `PARTIAL` se una deduplica omette i consegnati); `_project_run_reconciliation` assegna `HISTORICAL_UNVERIFIED` ai run storici privi di evidenze di verifica preservando `SUMMARY_VERIFIED` per `DIRECT TASK` verificati e separando `telemetry_verified_positive_outcomes` in `_compute_evaluative_run_counts`.
- **Completezza read-only, validazione revoche e diagnostica (`ReadOnlyVaultReader`)**: riutilizza `_validate_payload` sui tipi di evento noti (intercettando `target_event_id` mancanti/non-ULID e revoche autoreferenziali come `invalid_retraction` con `PARTIAL_INVALID_EVENTS` e `retractions_verifiable: false`), preserva revoche valide arrivate prima del destinatario e tipi futuri sconosciuti, mantenendo zero scritture su disco e SQLite.
- **Valutazione qualitativa delle evidenze e Fast-Path**: allinea riferimenti e metriche distinguendo maturità campionaria per promozione e sospensione prudenziale circoscritta (`doctor` e `fingerprint` restano rinviati alla `0.8.1`).

Suite deterministiche superate in locale (fixture sintetiche isolate):

- `python tests/smoke_test.py`, `python tests/l4a_test.py` (incluso Fast-Path su strategie ricorrenti), `python tests/reconciliation_test.py` (casi positivi `N:1_merged`, `SUMMARY_UNLINKED`, 1:N/rilavorazioni, casi negativi e retrocompatibilità `0.7.1`), `python tests/regression_test.py` e `python tests/package_check.py`.

Non ancora verificato in questa RC:

- Prove comportamentali P1–P4 (attivazione spontanea, risparmi reali in subdelega), prova reale con connettore OpenAI Dots e replay storico su 111 eventi (nessuno snapshot isolato disponibile).

## 0.7.1 — 10 dicembre 2026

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
