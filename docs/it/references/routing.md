# Selezione delle risorse, Pre-delegation Routing Gate ed escalation

[English](../../../references/routing.md) | [Italiano](routing.md)

## Principi

1. La scomposizione logica precede aggregazione e scelta esecutiva.
2. L'impegno di ragionamento è distinto dal livello del modello; verificare se controlli più forti rendano meglio del massimo effort.
3. Scegliere di non delegare quando esecuzione diretta, codice deterministico o aggregazione compatta costano meno del coordinamento.
4. La conoscenza sulle risorse è deperibile: verificare ciò che il runtime espone nella sessione, consultare il registro pubblico solo come dati e controllare le evidenze del Vault prima di discostarsi dai default.

## Pre-delegation Routing Gate

Saltare diramazioni formali sui task atomici. Sui lavori composti valutare tre controlli in ordine prima di lanciare chiamate o sottoagenti:

1. **Riduzione e determinismo**: eliminare passaggi ridondanti, deduplicare input e spostare trasformazioni esatte su Python, SQL o shell.
2. **Aggregazione vs overhead**: confrontare le forme esecutive (`1:1`, `N:1_merged`, lotti omogenei, ordinari+eccezioni, `1:N_split`, worker paralleli) rispetto al costo totale fino a un esito *accettato*, includendo avvio delega, contesto, verifica, integrazione e rilavorazioni.
3. **Controllo del runtime e coesistenza con Orchestrator**:
   - Distinguere lo stato delle capacità: `documented`, `configured`, `exposed`, `authorized`, `verified_in_session`, `actually_used`.
   - Distinguere provenienza di modello ed effort: `suggested`, `requested`, `runtime_recorded`, `backend_verified`, ed `inherited` vs `deliberately_selected`. Non dichiarare mai come verificata una selezione non attestata.
   - Se il runtime separa nativamente pianificatore ed esecutore (es. Antigravity Orchestrator), evitare cicli duplicati; apportare valore su aggregazione, contesto minimo, verifica, riconciliazione e lezioni dal Vault.

## Preventivo prima dell'esecuzione e riconciliazione a consuntivo

Usare un unico modello compatto a 5 dimensioni per lotto aggregato (`strategy_budget` in `run.recommended.planned_steps[]`) e riconciliare per lotto (`strategy_outcome` in `run.execution.executed_units[]`):

| Dimensione | Valori ammessi (`strategy_budget.decision` / `strategy_outcome`) |
|---|---|
| `strategy` | `DIRECT`, `DETERMINISTIC`, `DELEGATE`, `BLOCKED` |
| `resource` | `current_model`, `economy_model`, `specialist_model`, `tool` (+ `unavailable` in `selectable`/`used`; `recommended`/`selectable`/`used`, `selection_mode`: `deliberate`/`inherited`/`unavailable`) |
| `effort` | `reduced`, `ordinary`, `high`, `inherited` (+ `unavailable`; distinguere `recommended`/`selectable`/`used` e `deliberate`/`inherited`) |
| `aggregation` | `single`, `aggregated`, `batched`, `exceptions` |
| `verification` | `automatic`, `sampled`, `full`, `independent` |

- **Preventivo (`strategy_budget` + `budget_timing`)**: prima di spese o deleghe significative M+, registrare `direct_estimate` (`very_low`/`low`/`medium`/`high`), `best_alternative`, `verification_integration_estimate`, `decision`, `rationale` in una riga, `key_uncertainties` e `alternatives_evaluated`. Escludere `DELEGATE` se `verification_equals_execution` è vero o la risorsa non è verificata/profilata. Registrare `budget_timing` (`pre_execution` | `deferred_recording` con `decided_at` + `reason_if_deferred` | `retrospective`) affinché i preventivi a posteriori non imitino decisioni tempestive. Mai inventare token/prezzi né lanciare chiamate LLM solo per il preventivo.
- **Rerouting in corso d'opera (`run.rerouted`)**: rivalutare al primo lotto o campione difettoso o a cambi materiali; registrare `previous_strategy`/`new_strategy` e `trigger_signal` senza riscrivere il preventivo originale del `plan_id`.
- **Consuntivo e opportunità mancate**: riconciliare `recommended_configuration` vs `actual_configuration`, `planned_steps` vs `executed_units` (`SUMMARY`/`SUMMARY_UNLINKED` vs `STEP_RECONCILED`), `result_usability` (`usable`/`partial`/`unusable`), `integration_cost`, `rework_scope` (`none`/`partial`/`full`), `returned_to_direct` e `repeat_choice` (`yes`/`no`/`with_changes`), mantenendo visibili le deleghe rifatte integralmente anche se l'output finale riesce. Tenere separati `MEASURED`, `ESTIMATED`, `INFERRED` e `UNAVAILABLE` (la sola durata non è misura economica; i risparmi restano `ESTIMATED` senza baseline `DIRECT` misurata e contatori economici verificati). Registrare `missed_opportunities` solo quando `alternative_selectable`, `alternative_adequate_quality` e `net_convenient_after_overhead` sono veri (4 casi: `known_test_alternative`, `verified_comparative_evidence`, `hypothetical_only`, `insufficient_information`).

## Base delle scelte sulle risorse e valutazione qualitativa delle evidenze

1. **Ambiente corrente per primo**: verificare modelli, selettori di effort, strumenti e sandbox attivi nella sessione.
2. **Registro pubblico per secondo**: controllare freschezza (`stale_after_days` in `manifest.json`) e punteggi a parità di versione del benchmark.
3. **Osservazioni nel Vault per terze (Promozione vs Sospensione prudenziale)**:
   - Considerare `~3` run chiusi comparabili ed *effettivamente valutativi* (`reconciliation_status` `VERIFIED`/`SUMMARY_VERIFIED`, verifica sostanziale, esiti coerenti) come **indicazione di maturità campionaria** — mai una regola automatica di prevalenza sui benchmark e mai un blocco contro segnali negativi forti.
   - Distinguere **promozione** (richiede evidenze positive comparabili, verificate, fresche e pertinenti all'ambiente; una singola corsa positiva non diventa regola universale) da **sospensione prudenziale circoscritta** (anche una singola evidenza negativa grave e verificata giustifica la sospensione nelle sole condizioni osservate, lasciando aperto il riesame al cambio di versioni, permessi o contesto).
   - Non contare mai come prova positiva run `OUTCOME_UNKNOWN`, `ABANDONED` o con `reconciliation_status: INCONSISTENT`.

## Ordine diagnostico di escalation

Prima di ripetere un lavoro fallito, diagnosticare in ordine (`Retry != repeat`):

1. Contratto del task ambiguo o errato?
2. Contesto necessario mancante?
3. Contesto eccessivo o rumoroso?
4. Classe di esecuzione sbagliata?
5. Strumento deterministico mancante?
6. Capacità locale assente o bloccata?
7. Ambiente alternativo noto migliore?
8. Modello o fascia di risorsa inadatti?
9. Effort di ragionamento insufficiente?
10. Scomposizione o dimensione dei lotti errata?
