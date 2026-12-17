# AWA: guida pratica

[English](USER_GUIDE_EN.md) | [Italiano](USER_GUIDE_IT.md)

AWA aiuta un agente AI a organizzare il lavoro: chiarire il risultato, dividerlo in task verificabili, scegliere risorse disponibili e consentite, controllare i risultati e mantenere la continuità nei file del progetto.

È una skill con istruzioni, modelli e strumenti di supporto. Il wizard è una conversazione con l'agente che usa la skill: non è un'applicazione separata con schermate proprie. Le funzioni effettivamente disponibili dipendono dall'ambiente, dagli strumenti e dai permessi.

## 1. Installare e iniziare

Scegli una sola riga e una sola versione. **Stabile** per l'uso ordinario, **In prova** se hai ricevuto un invito a testare la RC4. I link qui sotto puntano esattamente alle versioni indicate.

| Dove usi AWA? | Stabile | In prova |
|---|---|---|
| ChatGPT / Dot · Claude | [Scarica 0.7.1](https://github.com/WitzardOtz/ai-work-architect/releases/download/v0.7.1/ai-work-architect-skill.zip) | [Scarica 0.8.0-rc4](https://github.com/WitzardOtz/ai-work-architect/releases/download/v0.8.0-rc4/ai-work-architect-skill.zip) |
| Codex | [Scarica 0.7.1](https://github.com/WitzardOtz/ai-work-architect/releases/download/v0.7.1/ai-work-architect-codex-plugin.zip) | [Scarica 0.8.0-rc4](https://github.com/WitzardOtz/ai-work-architect/releases/download/v0.8.0-rc4/ai-work-architect-codex-plugin.zip) |
| Antigravity · Windows | Cartella plugin · [0.7.1](https://github.com/WitzardOtz/ai-work-architect/archive/refs/tags/v0.7.1.zip) | Cartella plugin · [0.8.0-rc4](https://github.com/WitzardOtz/ai-work-architect/archive/refs/tags/v0.8.0-rc4.zip) |

### ChatGPT e Dot

1. Scarica `ai-work-architect-skill.zip` e lascialo compresso.
2. In ChatGPT apri **Plugins → Skills → Add → Upload from your computer**, seleziona lo ZIP e attendi il controllo. Conferma l'installazione se richiesto.
3. Cerca **AI Work Architect** o `ai-work-architect` fra le skill installate. Se usi Dot, verifica che sia disponibile anche lì. La disponibilità può variare in base al prodotto, al piano e alle autorizzazioni dell'area di lavoro.
4. Se manca la voce **Skills** o il caricamento è disabilitato, verifica l'account e le autorizzazioni con l'amministratore. Allegare il file a una chat non installa la skill. [Guida di OpenAI](https://help.openai.com/en/articles/20001066-skills-in-chatgpt)

### Claude

Apri **Plugins → Add → Upload plugin** e carica `ai-work-architect-skill.zip` ancora compresso. Se la tua interfaccia mostra **Customize**, scegli **Skills → + → Create skill → Upload a skill**. Controlla che AWA compaia fra i plugin o le skill attive. [Guida di Claude](https://support.claude.com/en/articles/12512180-use-skills-in-claude)

### Codex

Per installare la versione scelta usa `ai-work-architect-codex-plugin.zip`. In **Personalizza → Plugin → Aggiungi** seleziona il caricamento dello ZIP. Controlla la versione nel dettaglio del plugin.

In alternativa, scegli **Aggiungi marketplace di plugin**, indica `WitzardOtz/ai-work-architect` e installa **AI Work Architect**. Il riferimento Git `main` segue lo sviluppo e può includere una candidata. Per una versione precisa preferisci lo ZIP della tabella.

### Antigravity su Windows

1. Se hai già una copia come skill o plugin, segui prima la [guida alla migrazione](docs/it/environments/antigravity.md). Mantieni una sola copia attiva.
2. Estrai l'archivio della tabella. Apri la cartella estratta, poi `plugins`. Copia la cartella `ai-work-architect` in `%USERPROFILE%\.gemini\config\plugins\`.
3. Controlla che esista `%USERPROFILE%\.gemini\config\plugins\ai-work-architect\.antigravity-plugin\plugin.json`. Riavvia l'app e apri **Plugins → Installed** o **Customizations → Installed**. Controlla che AWA sia abilitato. L'installazione globale può essere condivisa con IDE e CLI.

### Claude Code e altri agenti

Per Claude Code esegui `claude plugin marketplace add WitzardOtz/ai-work-architect`, poi `claude plugin install ai-work-architect@witzardotz`. La verifica nativa è ancora da completare. Consulta `claude plugin --help` per gli aggiornamenti. Se il tuo agente legge cartelle di skill, estrai lo ZIP della skill nella sua cartella dedicata. Verifica che il percorso finale sia `.../skills/ai-work-architect/SKILL.md` e conserva le sottocartelle.

### Prima prova

Seleziona AWA nell'app, se possibile, e invia questo messaggio.

> Usa AI Work Architect. Leggi la versione in SKILL.md e indicamela. Se non puoi verificarla, dimmelo. Aiutami a organizzare una riunione di 30 minuti per decidere il budget del prossimo evento. Per ora non configurare la memoria.

Confronta la versione del file o del manifest con la colonna scelta. Una risposta ben organizzata, da sola, non dimostra l'attivazione. Se vedi la versione precedente, verifica che non ci siano due copie attive. Per aggiornare un'installazione manuale usa lo ZIP della versione desiderata e il percorso di aggiornamento dell'app. Se appare solo il nome della skill e il file non è accessibile, la versione resta da verificare.

### Memoria facoltativa

Per iniziare basta la skill. Se vuoi riutilizzare lezioni fra incarichi, chiedi all'agente di guidarti nella configurazione della memoria locale o condivisa. Google Drive è facoltativo. L'agente deve segnalare eventuali limiti di accesso. Il profilo aziendale si configura separatamente.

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
