# Verifica e test di AI Work Architect

[English](../../../references/testing.md) | [Italiano](testing.md)

Tutti i test Python devono girare in Vault temporanei isolati lasciando completamente intatti la configurazione utente (`~/.ai-work-architect/config.json`) ed eventuali Vault operativi.

## Suite deterministiche locali

Eseguire dalla radice del repository:

```bash
python tests/smoke_test.py
python tests/l4a_test.py
python tests/reconciliation_test.py
python tests/regression_test.py
python tests/package_check.py
```

Cosa verifica ciascuna suite:

- **`smoke_test.py`**: ciclo completo degli eventi (`run.started`, `run.recommended`, `run.execution`, `run.rerouted`, `run.closed`), proiezione, compattazione, ritrattazioni e protezione della configurazione condivisa.
- **`l4a_test.py`**: riuso della conoscenza tra ambienti (`query-context`, `index/patterns.json`, lettore cloud simulato, ritrattazioni e lookup Fast-Path su strategie ricorrenti).
- **`reconciliation_test.py`**: semantica `SUMMARY` (`SUMMARY_UNLINKED`) vs `STEP_RECONCILED`, `N:1_merged`, `1:N_split`, `REPLACED`, `REWORK`, `ADDED_UNPLANNED`, `removed_step_ids`, casi negativi e retrocompatibilità con eventi `0.7.1`.
- **`regression_test.py`**: probe reale via sottoprocesso sulla shell, garanzie zero-scritture e zero-SQLite di `--read-only --vault`, rilevamento eventi sincronizzati in ritardo, raggruppamento `(pattern_id, environment_key)` con esiti contrastanti, conteggio dei run valutativi e separazione tra `run.execution` e `run.rerouted`.
- **`package_check.py`**: limiti frontmatter (`<= 500` caratteri) e corpo (`<= 360` righe) di `SKILL.md`, parità EN/IT di titoli e blocchi di codice, comandi CLI documentati, coerenza manifest/versioni e igiene della privacy.

## Validazione comportamentale e connettori L4b (separata / manuale)

Le suite deterministiche provano il codice locale e il packaging statico, ma **non** dimostrano attivazione spontanea reale dei modelli, risparmi economici effettivi in subdelega o comportamento su connettori reali (es. OpenAI Dots su Google Drive). Eseguire prove comportamentali solo in ambienti di test isolati e autorizzati.
