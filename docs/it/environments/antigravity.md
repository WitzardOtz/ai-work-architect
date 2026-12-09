# Profilo dell'ambiente Antigravity

[English](../../../environments/antigravity.md) | [Italiano](antigravity.md)

Ultima revisione: 2026-12-09. Evidenze: un test di installazione e di uso del Vault in Antigravity Desktop su Windows 11 (9 dicembre 2026) e la documentazione dei plugin di Google. Verificare di nuovo dopo modifiche al prodotto.

Antigravity può operare localmente oppure come agente remoto nel cloud. Stabilire quale dei due prima di scegliere le risorse: un agente remoto non dispone di filesystem locale, PowerShell o Vault sincronizzato sul dispositivo se non verificato, ed è per AWA un ambiente cloud.

## Capacità osservate (desktop Windows 11, 2026-12-09)

Provate direttamente:

- AWA 0.7.0 caricato come plugin nativo, con versione, logo e comando `/ai-work-architect` visibili nell'app;
- comandi di shell tramite PowerShell, Python 3.14 e SQLite: la CLI di AWA ha letto un Vault condiviso esistente e ha scritto un evento che ha superato `validate-event`;
- filesystem locale e una cartella di Google Drive per desktop che contiene il Vault.

Riportate nell'inventario dell'ambiente, non provate con AWA: Git, subagenti, un subagente browser, ricerca web, generazione di immagini, artifact e server MCP.

Non disponibile in quel test: la CLI di Antigravity (`agy`) non era nel PATH. L'installazione desktop qui sotto non ne ha bisogno.

## Installare come plugin nativo (Antigravity Desktop)

Verificato su Windows 11. Antigravity carica i plugin globali da `~/.gemini/config/plugins/` (su Windows `%USERPROFILE%\.gemini\config\plugins\`); la documentazione di Google indica anche una cartella di workspace, `.agents/plugins/`. Gli altri sistemi operativi sono documentati da Google ma non provati con AWA.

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

Dove `agy` è disponibile, Google documenta `agy plugin validate --strict <cartella>`, `agy plugin install <cartella>` e `agy plugin list --json`. Da una copia di questo repository:

```text
agy plugin validate --strict ./plugins/ai-work-architect
agy plugin install ./plugins/ai-work-architect
agy plugin list --json
```

Questi comandi non sono ancora stati provati con AWA.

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

Se il Vault è fuori dal workspace attivo e la modifica diretta è limitata, usare la CLI Python di AWA tramite esecuzione di comandi invece di scrivere a mano il JSON degli eventi. Se la configurazione di AWA sul dispositivo è stata creata da un altro agente, registrare gli eventi con l'identità propria di Antigravity tramite `--environment-id` invece di creare una configurazione temporanea.
