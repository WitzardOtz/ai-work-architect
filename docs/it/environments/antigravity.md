# Profilo dell'ambiente Antigravity

[English](../../../environments/antigravity.md) | [Italiano](antigravity.md)

Ultima revisione: 2026-12-09. Evidenze: test di installazione e di uso del Vault in Antigravity Desktop e Antigravity IDE su Windows 11 (9 dicembre 2026) e la documentazione dei plugin di Google. Verificare di nuovo dopo modifiche al prodotto.

Antigravity esiste come app desktop (Antigravity Desktop), come editor (Antigravity IDE) e come strumento a riga di comando (Antigravity CLI, `agy`); i suoi agenti possono anche lavorare in remoto nel cloud. Trattare ciascuno come un ambiente distinto con il proprio `environment_id`, per esempio `antigravity-desktop`, `antigravity-ide`, `antigravity-cli`. Stabilire quale dei due prima di scegliere le risorse: un agente remoto non dispone di filesystem locale, PowerShell o Vault sincronizzato sul dispositivo se non verificato, ed è per AWA un ambiente cloud.

## Capacità osservate (Windows 11, 2026-12-09)

Antigravity Desktop, provate con AWA:

- AWA 0.7.0 caricato come plugin nativo, con versione, logo e comando `/ai-work-architect` visibili nell'app;
- comandi di shell tramite PowerShell, Python 3.14 e SQLite: la CLI di AWA ha letto un Vault condiviso esistente e ha scritto un evento che ha superato `validate-event`;
- filesystem locale e una cartella di Google Drive per desktop che contiene il Vault.

Antigravity IDE, provate con AWA:

- la stessa installazione globale del plugin di Desktop: entrambi hanno caricato lo stesso `SKILL.md`, versione 0.7.0, senza una seconda installazione;
- la CLI Python di AWA ha funzionato e ha letto il Vault condiviso; in quella verifica non è stato scritto alcun evento.

Riportate nell'inventario dell'ambiente, non provate con AWA: Git, subagenti, un subagente browser, ricerca web, generazione di immagini, artifact e server MCP.

Antigravity CLI 1.5.27, provata con AWA da un Prompt dei comandi di Windows:

- l'eseguibile era nella cartella di Antigravity (`%USERPROFILE%\.gemini\bin\agy.exe`) e non nel PATH, quindi è stato eseguito con il percorso completo;
- `agy plugin list --json` ha elencato `ai-work-architect` abilitato, versione 0.7.0, con la sua skill, dalla stessa cartella globale dei plugin usata da Desktop e IDE;
- in una sessione interattiva, `/ai-work-architect:ai-work-architect` ha invocato AWA, che ha riportato versione 0.7.0, persistenza condivisa su Google Drive funzionante, accesso a Python e al filesystem e le esecuzioni esistenti. L'identità predefinita era ancora quella configurata per un altro agente;
- con un'eccezione alla sandbox autorizzata dall'utente, AWA ha letto il Vault condiviso, ha pubblicato per la CLI un evento `environment.profile_published` che ha superato `validate-event`, ha eseguito `compact` e il nuovo profilo è comparso in `env-list`; la configurazione personale e il repository sorgente sono rimasti invariati.

Limiti della sandbox verificati nella sessione CLI (modalità standard): nessun accesso al filesystem fuori dal workspace e dalla sua cartella temporanea, alla configurazione personale di AWA o al Vault su Google Drive, e nessun accesso alla rete dalla shell. L'accesso al Vault ha funzionato solo tramite un'eccezione puntuale alla sandbox approvata dall'utente. Per AWA significa: nella CLI l'accesso al Vault è `NOT_YET_GRANTED` finché l'utente non lo approva, e un'autorizzazione vale solo per quella sessione (vedere [environment-capabilities.md](../references/environment-capabilities.md)).

Riportati nell'inventario della CLI: Python, SQLite, Git, PowerShell, Node.js, npm, subagenti, ricerca web, artifact Markdown e server MCP; nessun subagente browser. Python, SQLite e la shell sono stati provati con AWA; il resto è solo riportato, e gli strumenti installati possono comunque essere bloccati dalla sandbox.

Quindi, sul sistema Windows provato, una sola installazione globale serve Antigravity Desktop, IDE e CLI. Non ancora verificati: l'installazione di AWA da zero con la CLI e l'aggiornamento da una fonte remota.

## Installare come plugin nativo (Antigravity Desktop, IDE e CLI)

Verificato su Windows 11 copiando la cartella. Desktop, IDE e CLI leggono la stessa cartella globale dei plugin, quindi una sola installazione serve tutti e tre. Antigravity carica i plugin globali da `~/.gemini/config/plugins/` (su Windows `%USERPROFILE%\.gemini\config\plugins\`); la documentazione di Google indica anche una cartella di workspace, `.agents/plugins/`. Gli altri sistemi operativi sono documentati da Google ma non provati con AWA.

1. Procurarsi la cartella del plugin `plugins/ai-work-architect/` da questo repository (clonandolo, oppure scaricando ed estraendo il repository).
2. Se è installato un AWA precedente come skill, migrare prima (sezione successiva), così due copie non sono mai attive insieme.
3. Copiare l'intera cartella, non il solo `SKILL.md`, in `%USERPROFILE%\.gemini\config\plugins\ai-work-architect\`. Deve contenere `.antigravity-plugin/plugin.json`, `assets/` e `skills/ai-work-architect/`.
4. Riavviare Antigravity e aprire Plugins → Installed: AI Work Architect deve comparire con la versione attesa.
5. Verificare che sia proposto il comando `/ai-work-architect`.
6. In una nuova conversazione, invocare la skill e chiederle di controllare il Vault: `status` deve mostrare il Vault atteso e `environment_id` deve indicare questo ambiente. Se la configurazione condivisa appartiene a un altro agente, usare `--environment-id` (vedere [persistence.md](../references/persistence.md)).

Per far eseguire l'installazione all'agente di Antigravity, dargli una richiesta come:

> Installa AI Work Architect come plugin nativo di Antigravity da `<percorso del repository>\plugins\ai-work-architect`. Prima elenca ogni installazione di AWA esistente (cartelle skills e plugins) e dimmi per ciascuna se è una cartella normale, un collegamento simbolico o una junction, e la sua destinazione. Segui la procedura di migrazione in `environments/antigravity.md`; non cancellare la destinazione di nessun collegamento, il Vault né `~/.ai-work-architect`. Chiedimi conferma prima di rimuovere o spostare qualsiasi cosa. Poi verifica il plugin, la versione e il comando, ed esegui `status` con la CLI.

## Migrare da un'installazione come skill

Le versioni precedenti di AWA erano installate come skill, per esempio in `%USERPROFILE%\.gemini\config\skills\ai-work-architect\`, a volte come collegamento a una cartella di Google Drive. Basta una procedura guidata: si esegue una volta sola e ogni rimozione richiede la conferma di una persona. Il Vault e la configurazione in `~/.ai-work-architect` non stanno mai in queste cartelle e non vengono toccati.

1. Trovare ogni copia e annotare di che tipo è:

   ```text
   Get-ChildItem "$env:USERPROFILE\.gemini\config\skills", "$env:USERPROFILE\.gemini\config\plugins" -ErrorAction SilentlyContinue | Where-Object Name -like "*work-architect*" | Select-Object FullName, LinkType, Target
   ```

   `LinkType` `SymbolicLink` o `Junction` indica un collegamento: annotarne il `Target`, che va conservato. Un `LinkType` vuoto indica una cartella normale. Controllare anche la cartella `.agents` dei workspace in uso e l'elenco delle skill nell'app.
2. Togliere dall'uso la vecchia copia senza distruggere nulla:
   - un collegamento: rimuovere solo il collegamento con `cmd /c rmdir "<percorso del collegamento>"`. Non usare mai `Remove-Item -Recurse` o `rmdir /s` su un collegamento: possono cancellare i file della destinazione;
   - una cartella normale: spostarla fuori da ogni cartella di skill, per esempio `Move-Item "<cartella>" "$env:USERPROFILE\awa-skill-backup"`.
3. Installare il plugin (sezione precedente) e verificarlo.
4. Solo dopo che il plugin funziona, cancellare la cartella di backup se non serve più. Un collegamento rimosso non richiede altro: la sua destinazione è ancora lì.

Ripristino: rimuovere la cartella del plugin (verificando prima che sia una cartella normale), poi ripristinare la vecchia copia: rimettere a posto il backup, oppure ricreare il collegamento con `cmd /c mklink /J "<percorso del collegamento>" "<destinazione>"` (una junction) o `New-Item -ItemType SymbolicLink -Path "<percorso del collegamento>" -Target "<destinazione>"`, che può richiedere diritti di amministratore o la modalità sviluppatore.

## Aggiornare

Google documenta aggiornamenti automatici solo per i plugin installati dal Marketplace di Antigravity, che non elenca AWA. Per una cartella copiata l'aggiornamento è manuale e ripetibile:

1. procurarsi la nuova versione di questo repository (`git pull` nella propria copia, oppure un nuovo download);
2. sostituire il contenuto di `%USERPROFILE%\.gemini\config\plugins\ai-work-architect\` con il nuovo `plugins/ai-work-architect/`;
3. riavviare Antigravity e controllare la versione in Plugins → Installed.

Non verificato con AWA: installare o aggiornare da GitHub con `agy plugin install https://github.com/<owner>/<repo>`. La documentazione di Google mostra questa forma ma non una sottocartella, un ramo o un tag, e il plugin di AWA sta in una sottocartella di questo repository. Non è documentato un comando `agy plugin update`, e la documentazione non cita marketplace di terze parti.

## CLI di Antigravity

Su Windows, distinguere una CLI assente da una che manca soltanto dal PATH:

```text
where.exe agy
Test-Path "$env:USERPROFILE\.gemini\bin\agy.exe"
& "$env:USERPROFILE\.gemini\bin\agy.exe" plugin list --json
```

Sono comandi PowerShell; in un Prompt dei comandi usare `where agy` e `"%USERPROFILE%\.gemini\bin\agy.exe" plugin list --json`. Se `where` non trova nulla ma il file esiste, la CLI è installata e si può eseguire con il percorso completo (dentro Antigravity IDE è stata vista anche la variabile `ANTIGRAVITY_AGENTAPI_EXE` che vi punta), oppure se ne può aggiungere la cartella al PATH. Se il file non esiste, la CLI non è installata. Questi percorsi vengono da un'installazione Windows e possono essere diversi altrove.

Dove `agy` è disponibile, Google documenta `agy plugin validate --strict <cartella>`, `agy plugin install <cartella>` e `agy plugin list --json`. Da una copia di questo repository:

```text
agy plugin validate --strict ./plugins/ai-work-architect
agy plugin install ./plugins/ai-work-architect
agy plugin list --json
```

`agy plugin list --json` è verificato con AWA; `validate` e `install` non sono ancora provati.

In una sessione interattiva di `agy`, invocare la skill con il nome qualificato, prima il plugin poi la skill: `/ai-work-architect:ai-work-architect`. Desktop e IDE hanno mostrato il comando `/ai-work-architect`. Se AWA deve raggiungere il Vault fuori dal workspace, la sandbox della CLI può bloccarlo: chiedere all'utente prima di approvare un'eccezione, e registrare gli eventi con l'identità propria della CLI, per esempio `--environment-id antigravity-cli`.

## Lavorare con AWA

Adattatore preferito, con Python e accesso alla cartella del Vault verificati:

```text
python scripts/awa_cli.py ...
```

Corrispondenze consigliate, se verificate:

- filesystem locale / PowerShell -> esecuzione locale e accesso al Vault;
- Python -> calcolo deterministico e CLI/cache di AWA;
- Google Drive per desktop -> adattatore filesystem del Vault condiviso;
- subagenti -> esecuzione `PARALLEL` o `ISOLATE`;
- artifact Markdown -> presentazione di Project Brief / Handoff Pack.

Se il Vault è fuori dal workspace attivo e la modifica diretta è limitata, usare la CLI Python di AWA tramite esecuzione di comandi invece di scrivere a mano il JSON degli eventi. Se la configurazione di AWA sul dispositivo è stata creata da un altro agente, registrare gli eventi con l'identità propria di Antigravity tramite `--environment-id` invece di creare una configurazione temporanea. In Antigravity IDE e CLI, `status` può suggerire `antigravity-ide` o `antigravity-cli` in base alle variabili dell'host (`host_hint`); confermarlo prima di usarlo.

## 0.8.0 Coesistenza con Orchestrator nativo e note sulle capacità

- **Separazione pianificatore / esecutore**: Quando Antigravity Orchestrator gestisce nativamente il passaggio tra pianificazione ed esecuzione e i sottoagenti, evitare cicli orchestrativi o checklist duplicate dentro AWA. Usare AWA per scomposizione logica, aggregazione dei microtask prima delle deleghe, contratti a contesto minimo, criteri di verifica, riconciliazione `STEP_RECONCILED` e lezioni dal Vault.
- **Controllo su modello ed effort**: Dichiarare selezione differenziata di modello o effort solo quando il runtime la espone e la verifica esplicitamente; altrimenti registrare `INHERITED` o `UNAVAILABLE`.
- **Consultazioni read-only e sandbox**: Eseguire `python scripts/awa_cli.py --read-only --vault <path> query-context` in sola lettura senza creare SQLite. Le eccezioni di sandbox restano `AVAILABLE_WITH_APPROVAL` finché non autorizzate dall'utente.
