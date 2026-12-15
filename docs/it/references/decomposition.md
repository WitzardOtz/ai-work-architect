# Regole di scomposizione e aggregazione del lavoro

[English](../../../references/decomposition.md) | [Italiano](decomposition.md)

## Scomposizione logica vs raggruppamento esecutivo

Scomporre per comprendere; aggregare per eseguire efficientemente.

1. Individuare prima il deliverable finale e i criteri essenziali di accettazione.
2. Articolare l'obiettivo in passaggi logici (`step_id` dentro `plan_id`) quando dipendenze, verifiche o trasformazioni realmente diverse richiedono chiarezza.
3. **Non** moltiplicare chiamate al modello o deleghe a sottoagenti soltanto perché gli elementi logici sono enumerabili.

## Regola sulla granularità dei task

Un task è l'unità minima che conserva stabilmente:

- un obiettivo chiaro;
- input identificabili;
- una trasformazione dominante;
- un output valutabile;
- criteri espliciti di verifica.

**Non** creare task separati soltanto perché:

- cambiano gli strumenti all'interno dello stesso deliverable;
- i dati sono composti da molti elementi omogenei;
- due trasformazioni consecutive possono girare in un unico script deterministico.

## Criteri di aggregazione prima dell'esecuzione

Prima di avviare chiamate al modello o worker su più elementi:

- **Eliminare**: rimuovere passaggi o record che non modificano il risultato atteso.
- **Deduplicare**: unificare elementi identici o equivalenti prima dell'inferenza LLM; propagare poi con controllo i risultati verificati.
- **Sostituzione deterministica**: usare Python, SQL, regex o CLI quando regole esatte risolvono il passaggio.
- **Fusione (`N:1_merged`)**: unire microtask omogenei con regole e contesto condivisi in un lotto o singola esecuzione quando l'overhead di coordinamento supera l'ambiguità dei singoli elementi.
- **Separazione delle eccezioni**: affidare i casi ordinari a codice deterministico o lotti economici, isolare le ambiguità per un modello capace o il coordinatore, e controllare a campione i lotti contro errori sistematici.
- **Suddivisione (`1:N_split`)**: separare l'esecuzione solo quando scala del contesto, parallelismo, indipendenza di giudizio o isolamento del rischio lo giustificano davvero.

## Dipendenze e cancelli di controllo

Indicare esplicitamente i collegamenti:

- `requires`
- `feeds`
- `validates`
- `revises`

Collocare verifiche deterministiche o revisioni prima che errori iniziali o errori sistematici di lotto si propaghino a valle.

## Test di estrazione della skill

Decidere (`NO` / `MAYBE` / `YES`) considerando:

- ripetizione tra esecuzioni;
- requisiti stringenti di coerenza;
- riuso durevole tra sessioni o ambienti;
- conseguenze dell'errore;

e non soltanto la difficoltà tecnica.
