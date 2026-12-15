# Registrazione delle esecuzioni, riconciliazione e apprendimento

[English](../../../references/logging-learning.md) | [Italiano](logging-learning.md)

## Che cosa registra ogni uso sostanziale

Sequenza compatta minima (mai segreti o testo grezzo sensibile):

1. `run.started` (o `plan_id` / `planned_steps` in `run.recommended`)
2. `run.recommended` (forma consigliata, `reconciliation_level`, `budget_timing`, `prior_lessons_consulted` e `strategy_budget` per lotto)
3. `run.execution` (risorsa/configurazione realmente eseguita, `strategy_outcome` per unità, `economic_comparison` e `missed_opportunities`; distinta dal rerouting)
4. `run.rerouted` (cambio di strategia o risorsa con `reroute_reason`, `previous_strategy`/`new_strategy` e `trigger_signal` quando necessario)
5. `run.closed` (esito, configurazione effettiva, verifiche e riconciliazione rispetto al piano)

Usare la politica di persistenza (`FULL` | `EXCEPTION_OR_MILESTONE` | `NONE_OBSERVED`) in modo proporzionato: traccia completa sui lavori sostanziali, traccia su eccezioni o traguardi nei Fast-Path ricorrenti validati, e segnalazione esplicita `DEGRADED` quando le scritture autorizzate non riescono.

## Convenzioni di riconciliazione (`SUMMARY` vs `STEP_RECONCILED`)

Preservare intatti i dati del preventivo iniziale. Alla chiusura:

- **`SUMMARY` (`relation_to_plan: "SUMMARY_UNLINKED"`)**: usare per task diretti o esecuzioni prive di un piano strutturato a passaggi; evitare collegamenti `1:1` artificiali verso passaggi inesistenti.
- **`STEP_RECONCILED`**: collegare `reconciles_plan_id` a `plan_id` ed `executed_units[].exec_id` a `planned_steps[].step_id` tramite `linked_step_ids[]`, esplicitando `relation_to_plan`:
  - `1:1`, `1:N_split`, `N:1_merged`, `N:M_restructured`, `ADDED_UNPLANNED`, `REPLACED`, `REWORK`.
- Registrare passaggi rimossi in `removed_step_ids[]` e qualificare sempre la telemetria (`MEASURED`, `ESTIMATED`, `INFERRED`, `UNAVAILABLE`) senza sommare due volte aggregati o tentativi né convertire token in valuta senza tariffa verificata.

## Estrazione e recupero trasversale delle lezioni

Prima di chiudere un run, cercare lezioni riutilizzabili (solo quando giustificato, mai obbligatorio per ogni incarico): deleghe convenienti, deleghe fallite, mancate deleghe giustificate (`DIRECT`), aggregazioni efficaci, verifiche efficienti, limiti osservati di risorse o ambienti, o strategie deterministiche riutilizzabili.

Scrivere note strutturate (`pattern.observed`, `skill.observed`, `capability.observed`):

```text
applies_when: <condizioni o contesto task/runtime>; scope: session|environment|device; observed: <che cosa è successo>; solution: <che cosa ha funzionato>; avoid: <che cosa ha sprecato risorse o fallito>; evidence: <artefatto, verifica o comando>
```

Mantenere distinta l'attribuzione: `(device_id, environment_id)` nell'intestazione indica chi registra l'osservazione; `--environment-key` indica dove si applica. Non promuovere mai una singola osservazione di sessione a regola assoluta.

### Salvaguardie di recupero (`query-context`)

Interrogare prima di leggere eventi grezzi del Vault:

- `--query "<testo>"` cerca su `pattern_id`, `summary`, `notes`, `applies_when` ed `environment_key` oltre i filtri esatti per famiglia di task, evitando di perdere lezioni trasversali.
- `environment_lessons` raggruppa per `(kind, pattern_id/skill_id, environment_key)` e segnala `distinct_conditions_or_conflicts` / `has_conflicting_outcomes` invece di sovrascrivere un fallimento storico con un successo ottenuto in condizioni diverse. Le lezioni marcate `SUPERSEDED`, `OBSOLETE`, `STALE` o `REVOKED` (o `metrics.superseded=true` / `superseded_by`) sono escluse da `environment_lessons` attivo (riportate in `excluded_superseded_lessons`) salvo `--include-superseded`, e i riferimenti attivi in `prior_lessons_consulted` verso lezioni ritrattate o superate invalidano la riconciliazione.
- `evaluative_run_counts` distingue `verified_positive_outcomes` (solo `VERIFIED` e `SUMMARY_VERIFIED`), `historical_unverified_positive_outcomes` (i run storici privi di dati di verifica mantengono il proprio valore positivo senza acquisire verifica retroattiva), `partial_positive_outcomes`, `telemetry_verified_positive_outcomes` (telemetria economica separata dalla verifica esecutiva), `inconsistent_reconciliation_outcomes` (esclusi dalle prove positive), `negative_or_rework_outcomes` (`FAILED`, `MAJOR_CORRECTION`, `REROUTED`) e `non_evaluative_closed` (`OUTCOME_UNKNOWN`, `ABANDONED`). `indicative_sample_maturity` e `economic_evidence_maturity` sono indicazioni campionarie — mai prevalenze automatiche — mentre `has_precautionary_negative_signal` segnala fallimenti verificati o incoerenze per una sospensione prudenziale circoscritta.

## Stati degli esiti

- `FIRST_PASS_ACCEPTED`, `MINOR_CORRECTION`, `MAJOR_CORRECTION`, `REROUTED`, `FAILED`, `ABANDONED`, `OUTCOME_UNKNOWN`, `PENDING`.

## Dimensioni separate, conservazione multi-evento e accettazione esplicita (`R1`)

Mantenere distinti esecuzione, produzione dell'output, consegna, verifica tecnica, segnali comportamentali e accettazione umana tra `run.execution`, `run.closed`, `pattern.observed`, `skill.observed` e `capability.observed`:

1. **Esecuzione del processo** (`execution_status`: `COMPLETED` | `PARTIAL` | `FAILED` | `NOT_EXECUTED`, mai dedotta dal solo uso di uno strumento o da unità eseguite).
2. **Produzione dell'output** (`output_status`: `PRODUCED` | `PARTIAL` | `NOT_PRODUCED` | `UNKNOWN`).
3. **Consegna** (`delivery_status`: `DELIVERED` | `PRODUCED_NOT_DELIVERED` | `NOT_PRODUCED` | `CONTRADICTORY`, mai dedotta da `output_produced: true`).
4. **Verifica tecnica** (`technical_verification`: `PASSED` richiede un controllo identificabile ed evidenze a supporto; distingue verifiche supportate da `MODEL_SELF_CHECK`, `REPORTED_UNVERIFIABLE`, `STALE_PRIOR_DELIVERY` e `UNAVAILABLE`, esplicitando il confine di fiducia del chiamante).
5. **Segnali comportamentali** (`behavioral_signals`: `used_as_base`, `scope_extension_requested`, `reused_solution`, `kept_agent_choice`, `edited_part`, `correction_requested`, `explicitly_abandoned`, `explicit_rejection`). Silenzio, chiusura sessione o tempo trascorso non equivalgono ad accettazione.
6. **Livelli di affidabilità dell'accettazione**: distinguere (a) autodichiarata (`UNSUBSTANTIATED_SELF_DECLARED`), (b) comportamentale (`BEHAVIORAL_SIGNAL_ONLY` / `BEHAVIORAL_EXTENSION_ONLY`), (c) riportata dal modello o attestazione non verificata (`MODEL_REPORTED_UNVERIFIED` / `UNVERIFIED_ATTESTATION_CLAIM` — predefinito senza verificatore esterno), (d) supportata da riferimento fonte (`SOURCE_REFERENCED_UNVERIFIED` con `source_ref`), e (e) attestata esternamente (`CONFIRMED_HUMAN_ACCEPTED` / `CONFIRMED_AFTER_CORRECTION` solo post-consegna con verificatore indipendente attivo). Consegne mancanti/contraddittorie o tempi antecedenti producono `ACCEPTANCE_CONTRADICTS_DELIVERY` / `ACCEPTANCE_BEFORE_DELIVERY`. I run storici `0.7.x` conservano `HISTORICAL_UNVERIFIED_ACCEPTANCE`.

Registrare conferme, correzioni, rettifiche (`--rectify-reason`) o nuove consegne in modo immutabile con `record-feedback <run_id>`. La ricostruzione cronologica conserva gli stati tecnici/consegna validi quando un feedback successivo li omette, mentre una nuova consegna (`new_delivery` / `delivery_id` aggiornato) invalida le verifiche precedenti (`STALE_PRIOR_DELIVERY`) finché non vengono rieseguite. Non chiedere mai conferme all'utente solo per popolare le metriche.

## Salvaguardie contro auto-rinforzo e falsi completamenti

- Non segnare mai `verification_results.execution_status: "COMPLETED"` quando `completeness_ratio` è `"0/N"` oppure `process_executed` / `output_produced` è `false`, e non chiudere `run.closed` o osservazioni come `FIRST_PASS_ACCEPTED` senza conferma umana verificata. Separare il valore delle lezioni trasferibili (possibili anche su lavori semplici o tecnicamente verificati senza feedback) dai dati contingenti del singolo progetto.
- Ritrattare eventi errati o di prova solo tramite `event.retracted` (`retract`) con il consenso dell'utente; non modificare né cancellare mai i JSON storici.
