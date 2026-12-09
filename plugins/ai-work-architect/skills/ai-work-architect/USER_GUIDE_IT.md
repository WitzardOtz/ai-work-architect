# AWA: guida pratica

[English](USER_GUIDE_EN.md) | [Italiano](USER_GUIDE_IT.md)

AWA aiuta un agente AI a organizzare il lavoro: chiarire il risultato, dividerlo in task verificabili, scegliere risorse disponibili e consentite, controllare i risultati e mantenere la continuità nei file del progetto.

È una skill con istruzioni, modelli e strumenti di supporto. Il wizard è una conversazione con l'agente che usa la skill: non è un'applicazione separata con schermate proprie. Le funzioni effettivamente disponibili dipendono dall'ambiente, dagli strumenti e dai permessi.

## 1. Installare e iniziare

In Codex il modo più semplice è aggiungere questo repository come marketplace di plugin (`WitzardOtz/ai-work-architect`, riferimento `main`) e installare da lì AI Work Architect; vedi il [README](README_IT.md#ottenere-la-skill). Altrimenti scarica il pacchetto per il tuo ambiente dall'[ultima versione pubblicata](https://github.com/WitzardOtz/ai-work-architect/releases/latest): `ai-work-architect-skill.zip` per Claude, Claude Code, Antigravity e altri agenti, `ai-work-architect-codex-plugin.zip` per Codex senza marketplace. La tabella nel [README](README_IT.md#ottenere-la-skill) indica dove va ciascuno. Installa il pacchetto intero, non il solo `SKILL.md`, e dopo ogni nuova versione installa il nuovo pacchetto: una copia installata non si aggiorna da sola.

Per Claude Code, usare `claude plugin marketplace add WitzardOtz/ai-work-architect` e `claude plugin install ai-work-architect@witzardotz`. Per gli aggiornamenti consultare `claude plugin --help` e verificare la versione installata. Test nativo ancora da eseguire.

Per Antigravity Desktop, copia la cartella `plugins/ai-work-architect/` del repository nella cartella globale dei plugin di Antigravity (`%USERPROFILE%\.gemini\config\plugins\` su Windows), riavvia l'app e controlla Plugins → Installed; è verificato su Windows 11, dove la stessa installazione serve anche Antigravity IDE e CLI (nella CLI, `/ai-work-architect:ai-work-architect`). Se AWA era già installato come skill, migra prima, così è attiva una sola copia. Passaggi, aggiornamenti, CLI di Antigravity e una richiesta da dare all'agente di Antigravity perché lo faccia al posto tuo: [profilo Antigravity](docs/it/environments/antigravity.md).

Poi scrivi all'agente:

> Usa AI Work Architect e aiutami a configurarlo per il primo utilizzo.

AWA controlla la configurazione esistente. Se manca, ti accompagna nella scelta tra memoria locale e condivisa e verifica l'accesso possibile. Google Drive è opzionale. Un ambiente senza accesso alla memoria scelta deve dichiarare il limite, senza fingere di aver salvato il lavoro.

Il setup della memoria e quello aziendale sono indipendenti: avere un Vault non significa avere già configurato le policy della tua azienda.

## 2. Se sei il primo a configurare l'azienda

Scrivi:

> Configuriamo AWA per la mia azienda. Aiutami a collegare i documenti esistenti e a preparare un contesto riutilizzabile dai colleghi.

AWA ti guida attraverso questi passaggi:

1. Identificare azienda e ambito: tutta l'organizzazione, un team o un progetto specifico.
2. Scegliere una posizione privata per il profilo e indicare i documenti o collegamenti da consultare. Puoi anche partire senza documenti, lasciando esplicite le informazioni da verificare.
3. Distinguere contesto generale, procedure, policy obbligatorie e preferenze. Le regole estratte mantengono il riferimento alla fonte; le ipotesi non diventano policy approvate.
4. Riepilogare fonti consultate, accessi mancanti, regole, conflitti e informazioni ancora sconosciute.
5. Confermare il profilo da usare nell'ambito scelto e salvarne un riferimento privato per riprendere il lavoro.

Il risultato può includere un profilo compatto, un indice delle fonti e un riferimento dal progetto. I documenti originali restano nelle loro posizioni; AWA recupera solo il materiale pertinente. Per il riuso tra colleghi serve un riferimento condiviso raggiungibile dai destinatari: un percorso locale del tuo PC non basta.

### Il messaggio per i colleghi

Al termine del primo setup riutilizzabile, AWA prepara automaticamente un messaggio da copiare ai colleghi. Contiene il riferimento reale al profilo, l'ambito e la frase per collegarlo senza ricrearlo. Se il riferimento condiviso manca, il messaggio resta una bozza e AWA indica cosa completare. Il sistema non invia il messaggio e non concede accessi automaticamente.

Esempio illustrativo, da completare con i dati effettivi:

> Abbiamo configurato il contesto aziendale per AWA. Installa la skill, se non l'hai già fatto, poi chiedi: "Collega il profilo aziendale esistente a [collegamento condiviso] per [azienda e ambito]. Verifica il mio accesso e la versione corrente, mostrami le regole applicabili e chiedimi solo i dettagli mancanti sul mio ruolo e progetto. Riutilizza il contesto già configurato."

## 3. Se un collega ha già configurato l'azienda

Usa il messaggio ricevuto e il collegamento al profilo. AWA verifica il tuo accesso, l'ambiente e la versione, chiarisce il tuo ambito e completa solo i dettagli mancanti. Il profilo aziendale condiviso viene riutilizzato; il tuo ruolo, gli accessi e il collegamento al tuo progetto restano distinti da quelli del primo configuratore.

| Livello | Cosa contiene |
|---|---|
| Azienda | Fonti, policy, procedure, terminologia e preferenze comuni |
| Utente e ambiente | Ruolo, accessi effettivi e strumenti disponibili |
| Progetto | Obiettivo, vincoli applicabili, piano, checkpoint e log |

Condividere un profilo non concede gli stessi permessi a tutti. Se una fonte è irraggiungibile, AWA segnala il limite. Non copia automaticamente l'archivio completo o le autorizzazioni del collega.

## 4. Durante il lavoro

AWA usa i vincoli pertinenti prima di selezionare strumenti, ambienti e percorsi dei dati. Per esempio, se una regola confermata vieta l'invio di documenti riservati a servizi esterni, la disponibilità tecnica di uno strumento esterno non lo rende utilizzabile per quei documenti.

Per lavori su più sessioni, mantiene task brevi, piano, checkpoint e log nei file del progetto. Il checkpoint indica completato/aperto, file modificati, decisioni, controlli realmente eseguiti con risultati e prossima azione. Il modello iniziale è [project-work.md](docs/it/templates/project-work.md).

Alla ripresa verifica il riferimento al profilo e la versione. Se emergono modifiche rilevanti o fonti obsolete, chiarisce l'effetto prima dell'azione interessata. Questo controllo è eseguito dall'agente durante il lavoro: non esiste un servizio che invia notifiche automatiche a tutti gli utenti.

Puoi chiedere di aggiornare le policy, cambiare organizzazione o tornare alla modalità personale. Scollegare un profilo non cancella automaticamente i documenti aziendali o le tracce precedenti.

## 5. Dove stanno i dati e quali sono i limiti

Il repository pubblico contiene solo la skill, istruzioni e modelli generici. Profili aziendali compilati, documenti, configurazione personale, eventi e cache restano fuori dal pacchetto pubblico. Il Vault è il registro compatto delle esecuzioni, non una copia della knowledge base aziendale.

L'host AI deve essere autorizzato a trattare il materiale prima che venga aperto. Il profilo guida l'agente, ma non sostituisce permessi, controlli di rete o protezioni dell'infrastruttura e non certifica la conformità. I collegamenti ai profili sono gestiti dall'agente: il programma `awa_cli.py` gestisce il Vault, ma non carica o applica automaticamente le policy aziendali.

Struttura, riferimenti e pubblicazione sono stati verificati. Il percorso aziendale deve ancora essere validato con un onboarding reale; non è dimostrata una maggiore efficacia delle decisioni. Il [protocollo di miglioramento](docs/it/references/controlled-improvement.md) serve a confrontare varianti sulla base di prove.

## Riferimenti

- [Configurazione iniziale](docs/it/references/first-run-setup.md)
- [Wizard aziendale e istruzioni per i colleghi](docs/it/references/organization-context-setup.md)
- [Modello di profilo aziendale](docs/it/templates/organization-profile.md)
- [Indice delle fonti](docs/it/templates/organization-sources.md)
- [Cronologia degli aggiornamenti](docs/it/CHANGELOG.md)
- [Licenza Apache 2.0: spiegazione italiana](docs/it/LICENSE.md), applicata al pacchetto AWA e non ai tuoi documenti privati
