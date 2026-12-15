# Adattatori per archiviazione cloud e connettori (Sola lettura e Fast-Path ricorrente)

[English](../../../references/cloud-adapters.md) | [Italiano](cloud-adapters.md)

## Protocollo Cloud Vault

Gli ambienti cloud privi di SQLite locale adottano il principio di Progressive Enhancement:

1. Individuare la radice del Vault (`meta/`, `events/`, `index/`).
2. Leggere gli indici compatti (`index/manifest.json`, `index/patterns.json`, `index/environments.json`, `index/recent-runs.json`) evitando scansioni indiscriminate di tutti gli eventi.
3. Controllare la freschezza di `manifest.json` (`generated_at`); se esistono file recenti in `events/YYYY/MM/` oltre la data dell'indice o se l'indice manca, leggere selettivamente solo i file canonici pertinenti senza presumere completezza.
4. Applicare sempre i ritiri: prima di usare un run, una lezione o una strategia dall'indice, escludere qualsiasi voce colpita da un `event.retracted` recente sul relativo `source_event_id`. Se eventi/indici illeggibili o anomali rendono i ritiri non verificabili (`retractions_verifiable: false` o stato `PARTIAL_*`), mantenere gli eventi validi, segnalare il limite e verificare la strategia prima del riuso Fast-Path senza bloccare attività indipendenti.
5. Se mancano i permessi di scrittura o il connettore è di sola lettura, dichiarare `DEGRADED` (`persistence_policy: "NONE_OBSERVED"`) ed elencare le lezioni candidate nel report senza fingere scritture riuscite.

## Fast-Path per strategie ricorrenti (obiettivo di efficienza, mai salto cieco)

I flussi ricorrenti (`strategy.<slug>`, es. rassegne quotidiane o pipeline pianificate) usano una strategia validata per ridurre i round-trip sul Vault nelle esecuzioni ordinarie:

- **Controllo mirato (1–2 letture leggere con indici aggiornati):** recuperare l'ultima voce valida per lo slug (e verificare eventuali ritiri o errori recenti) evitando discovery completa, chiamate al registro pubblico e preventivi estesi ad ogni esecuzione.
- **Persistenza nel Fast-Path:** usare `persistence_policy: "EXCEPTION_OR_MILESTONE"` dove supportato e autorizzato, registrando eccezioni, errori o traguardi periodici invece di saturare Drive con eventi ridondanti quando nulla è cambiato. Nota: senza permessi di scrittura (`NONE_OBSERVED`), il deterioramento progressivo non viene persistito automaticamente e va segnalato in output.
- **Condizioni obbligatorie di rivalutazione:** uscire subito dal Fast-Path e ripianificare quando cambia una condizione materiale:
  1. Cambiano obiettivi, output attesi o requisiti di qualità.
  2. Il volume degli input varia sensibilmente o fonti critiche risultano assenti.
  3. Cambiano modello esposto, capacità dell'ambiente o permessi dei connettori.
  4. La strategia è stata revocata/ritrattata, compaiono errori ripetuti o anomalie recenti negli indici.
  5. Le evidenze sono obsolete o prive di verifica sufficiente.

## Creazione di eventi canonici senza la CLI

Seguire `schemas/event.schema.json`: `schema_version: "1.0"`, nome file ULID `<ulid>__<event_type>__<run_slug>__<project_slug>__<env_slug>.json`, scrivere una sola volta e non modificare mai gli eventi storici.
