# Adattatori cloud

[English](../../../references/cloud-adapters.md) | [Italiano](cloud-adapters.md)

Un client cloud può non avere shell o filesystem locali. La persistenza condivisa dipende quindi da un **connettore cloud verificato** verso lo stesso Vault Google Drive.

## Lettura

1. Cercare o consultare prima `AWA/index/`.
2. Selezionare solo i record pertinenti di esecuzioni, progetti, ambienti e capacità.
3. Leggere pochi file di eventi immutabili mirati se servono dettagli.
4. Non enumerare o leggere nel contesto l'intero Vault.

### Leggere le lezioni

Le lezioni (osservazioni di pattern e di skill) sono in `index/patterns.json`, una voce per osservazione con `source_event_id`, `outcome`, `applies_when`, `notes`, `lesson`, `environment_key` (l'ambiente a cui la lezione si riferisce) e `recorded_by` (chi l'ha registrata).

1. Leggere `index/patterns.json` e `index/manifest.json`.
2. Applicare i ritiri: elencare gli eventi `event.retracted` (il nome del file contiene `__event.retracted__`) ed escludere ogni voce il cui `source_event_id` è un `target_event_id` ritirato. L'indice può essere precedente a un ritiro.
3. L'indice può anche essere precedente a lezioni nuove: se la risposta richiede le più recenti, leggere anche gli eventi `pattern.observed` e `skill.observed` avvenuti dopo `generated_at` nel manifest (i nomi dei file iniziano con l'ULID dell'evento, che è ordinato nel tempo).
4. Se `patterns.json` manca, leggere direttamente gli eventi `pattern.observed` e `skill.observed`, poi applicare il passo 2.
5. Filtrare per famiglia di task (salvata in minuscolo, con spazi e trattini come `_`) e per `environment_key`; riportare sempre la provenienza quando si cita una lezione.

## Scrittura

Quando il connettore permette di creare file:

1. Costruire l'evento seguendo `schemas/event.schema.json` e, dove Python è disponibile, controllarlo con `python scripts/awa_cli.py validate-event <file>` prima del caricamento.
2. Creare un nuovo file JSON immutabile sotto `events/YYYY/MM/` per ogni evento, con nome `<event_id>__<event_type>__<run_id o no-run>__<progetto o no-project>__<ambiente>.json`.
3. Usare un `event_id`/ULID univoco appena generato.
4. Non modificare o aggiungere contenuto a un file di evento esistente; per annullare una prova o un errore, scrivere un evento `event.retracted` (vedere [persistence.md](persistence.md)).
5. Dopo il caricamento, rileggere il file e confrontarne dimensione e SHA-256 con quanto scritto; se l'esito del caricamento non è chiaro, cercare l'`event_id` prima di scrivere di nuovo, così un nuovo tentativo non crea un secondo evento.
6. Creare una cartella mensile mancante solo se l'utente l'ha autorizzato.
7. Non aggiornare gli indici condivisi dal cloud se l'ambiente non può farlo in sicurezza; gli indici possono essere in ritardo e restano ricostruibili.

Se il connettore non può creare il file di evento, la persistenza è `DEGRADED`. Non dichiarare che l'esecuzione è stata registrata tra sessioni.

## Differenze tra connettori

Le capacità dei connettori variano per prodotto e possono cambiare. Verificare durante l'uso il supporto effettivo a creazione, ricerca e lettura, senza presumerlo da regole fisse.

Nel riferire cosa funziona, tenere distinti: lettura dei metadati di un file, download del contenuto, creazione di una cartella, caricamento di un file, sua rilettura e arrivo del file sugli altri dispositivi tramite sincronizzazione. Una ricerca senza risultati non prova che il Vault sia vuoto: alcuni connettori non indicizzano i file JSON, quindi elencare direttamente la cartella prima di concludere.
