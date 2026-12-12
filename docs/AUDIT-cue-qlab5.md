# Audit sezione Cue contro il manuale QLab 5 (5.6, 16 giugno 2026)

Data: 2026-11-25. Test: 314 verdi. Nessuna funzione di questo documento è stata provata su hardware reale.

## Metodo e limiti dell'audit
- **Cap. 9.1 (dizionario OSC)**: verifica automatica. Ho estratto dal manuale 1047 indirizzi (modelli con `{parametri}`) e li ho inviati
  a `QLabApi` con tutti i permessi, usando un cue Audio. Un indirizzo è "gestito" se non risponde "sconosciuto".
  Lo script è riproducibile; l'elenco completo dei non riconosciuti è in `docs/osc_non_riconosciuti.txt`.
  Limite: molte proprietà sono specifiche di un tipo di cue (es. `hours` è del Timecode cue); testate su un cue Audio risultano
  "non riconosciute" anche se esistono per il tipo giusto. I numeri sono quindi un **limite inferiore** per `/cue`.
- **Altri capitoli**: NON letti riga per riga. Il giudizio si basa sui titoli di sezione del manuale e sul codice. Va considerato
  una stima, non una verifica.

## Copertura OSC (misurata: 935 su 1047, 89 per cento)
Misura automatica: ogni indirizzo del dizionario (1047 modelli) è inviato alla API con tutti i permessi, prima in lettura, poi con
argomenti finti; "gestito" = riconosciuto in almeno una delle due forme (un errore di valore conta come riconosciuto, "sconosciuta"
e "non scrivibile" no). Limite: se la forma di scrittura esiste ma la lettura no, l'indirizzo conta come gestito.
Correzione di una mia svista: durante il lavoro uno script difettoso ha mostrato 1017/1047; era un falso positivo (non contava "non scrivibile").
Partenza del giorno: 459/1047 (44 per cento).
Non riconosciuti (112, elenco in `docs/osc_non_riconosciuti.txt`): `/qlab/event` in ingresso (20, sono messaggi che QLab INVIA, non comandi),
`liveAverageLevel` e varianti (richiedono meter in tempo reale), `gang`, `doLevel/doObjectLevel`,
`parameterValue`, `useSecondColor`, `surfaceName/Size`, `/update/...` (notifiche in uscita, non comandi), `/workingDirectory`,
`/udpReplyPort`, `/overrideWindow`, `/timecodeWindow`.

## Fatto (e coperto da test)
Modello workspace/liste/cart/cue; numerazione; pre-wait/durata/post-wait; continue; armed; colori; second trigger; GO e playhead;
gruppi (Start First, Start First and Enter, Start Random, Timeline, Playlist con crossfade/loop/shuffle); cue di controllo
(Start, Stop, Pause, Load, Reset, Arm, Disarm, GoTo, Target, Devamp, Wait, Memo); Fade (assoluto/relativo, curve, revert, stop target);
Script in Python; panic; undo/redo; salvataggio; UI base (lista, Inspector, cart, impostazioni, patch, Active Cues, Avvisi);
server OSC UDP/TCP SLIP/testo con sessioni, permessi, wildcard, `/+` `/-`, `/live`, push; query nei Network cue; protocolli MIDI/MSC/SysEx/MTC/LTC/SMF;
trigger hotkey/MIDI/MSC/wall clock/timecode; audio (matrice, slice/loop, rate, envelope, EQ, delay, panic, mute/solo);
video compositor (stage/regioni/route, maschere, edge blend, warp a 4 angoli, layer, testo); ponte Cue↔Light.

## Manca
Stato verificato a mano sul capitolo 3.1 (Tools) e sul lavoro dei giorni scorsi; i capitoli 1, 2, 3.4-3.6, 5, 6, 8 e 10 sono stati
ricontrollati solo in parte (vedi "Audit non completato" in fondo).
- **Audio Map**: modello, OSC, Audio Map Editor grafico e scheda Oggetti fatti, ma con algoritmo di instradamento APPROSSIMATO (QLab non
  pubblica la formula); mancano heatmap, sfondo immagine, undo nell'editor, test object reale, fade degli oggetti con Fade cue.
- **Show control broadcast MSC (8.7)**: la parte OSC è fatta, l'invio MSC ai dispositivi MIDI no.
- **OSC non riconosciuti**: 112 su 1047 (vedi `docs/osc_non_riconosciuti.txt`): `liveAverageLevel*`, `gang`, `doLevel/doObjectLevel`,
  `parameterValue(s)`, `useSecondColor`, `surface*`, `/workingDirectory`, `/udpReplyPort`, `/overrideWindow`, `/timecodeWindow`.
- **Finestre**: Monitor (uscita video, ingresso, audition), Audition (3.6), Launcher (3.4), scheda Video Metrics, tasti rapidi completi (1.5),
  Workspace Templates (2.3), preset e disclosure di Paste Cue Properties (3.3).
- **Tools (3.1)**: "Load to Time" ha solo la finestra di dialogo (niente barra con slider), "Live fade preview" salva l'impostazione ma il
  motore non la usa ancora; "Black out desktop" non applicabile; auto-patch/unpatch delle luci non fatti (sezione Light).
- **Video**: effetti 58 su ~90 (quasi tutti quelli della tabella del manuale; resi con numpy/OpenCV, non identici ai filtri Core Image: tile, Droste, Spotlight, Keystone, Halftone e distorsioni sono le approssimazioni più lontane); plugin effetti audio (solo EQ/filtri/delay);
  uscita LTC reale su scheda audio; Spout/NDI. (Warping, Mic cue e preserve pitch: vedi sezione sotto.)
- Collaborazione multiutente (8.1).

## Fatto di recente (menu Strumenti, `ui/cue_tools_menu.py`, `cue/workflow.py`)
Carica a tempo (anche negativo), elimina numeri, vai ai target, registra sequenza di cue (Timeline o Start First), Always audition,
evidenzia cue correlati, mescola Playlist, apri/mostra file target, cerca e ricollega file mancanti (solo corrispondenze uniche per nome),
incolla livelli audio e forma del fade, imposta livelli dal target, Revert del Fade; Find con ricerca nel contenuto e Seleziona trovati.

## Impostazioni del workspace (2.2): verifica
Trovato durante l'audit: le impostazioni `start_cue_on_open`, `prompt_cue_on_close`, `copy_media`, `autosave_seconds`, `display_size` e `key_up`
si potevano modificare nella finestra ma NON avevano alcun effetto. Ora lo hanno (`cue/housekeeping.py`, `ui/cue_window.py`):
- Backup: prima del salvataggio, automatico dopo `autosave_seconds` (approssimato: conta dalla prima modifica non salvata, non dall'ultima),
  uno al minuto, rotazione 20/ora + 1 per ora + 1 per giorno. Si salvano solo dopo un primo salvataggio manuale, come in QLab.
- Copia dei media nella cartella `<progetto> media/audio|video` al salvataggio (riusa file identici, rinomina se diversi). In QLab la copia
  avviene appena si imposta il file target; qui al salvataggio.
- Cue all'apertura (all'avvio da `main`, non su "Apri") e prima della chiusura (con richiesta); dimensione delle righe (piccola/media/grande);
  "key up" per il tasto GO (Space).
Ancora mancanti in 2.2: importa/esporta impostazioni, ordinamento di Active Cues, dimensione dei pulsanti Cart, scorciatoie modificabili
da interfaccia (esistono nei dati ma non c'è l'editor), "Reveal Backups Folder", e il tasto ⌃⌥ per saltare il cue di apertura.

## Approssimato
- Warp video prospettico a 4 angoli, non mesh.
- Testo con font OpenCV semplice, senza font reali né formattazione per range.
- Script Python con builtins ristretti: non è una sandbox di sicurezza.
- Fade MIDI/Network a fps fissi con interpolazione lineare.

## Solo macOS: equivalente proposto
| Funzione QLab | Stato | Equivalente |
|---|---|---|
| Syphon (video) | non implementato | `FrameSink` (memoria/PNG) già presente; proposto Spout su Windows, NDI su entrambe |
| NDI (6.6) | non implementato | libreria NDI SDK via binding Python |
| AppleScript Dictionary (9.4) | non implementato | equivalenti già disponibili: API Python dei Script cue + OSC |
| Core Audio / Audio Units | non applicabile | `sounddevice` (PortAudio: WASAPI/ASIO/ALSA/JACK); plugin VST3 non fatti |
| Bonjour/mDNS | non implementato | `zeroconf` |
| Licenze (1.6, 1.7) | non applicabile | tutte le funzioni sono sempre attive |

## Non provato su hardware
`MidoBackend` e ingresso MIDI, `sounddevice`, Camera (`cv2.VideoCapture`), LTC su scheda audio, server OSC da client reali (QLab Remote, TouchOSC),
Arturia MiniLab 3, cavo DSD TECH SH-RS09B, proiettori e uscite video multiple.

## Audit non completato
Il confronto capitolo per capitolo con il manuale è stato fatto con prove nel codice solo per il capitolo 3.1; per gli altri capitoli
vale ancora l'elenco sopra, costruito durante il lavoro e quindi non garantito completo. I sotto-agenti incaricati degli altri capitoli
si sono fermati per il limite di utilizzo e non hanno consegnato risultati.

## Tasti di controllo del workspace (2.2) — corretto
Difetto trovato nell'audit: i tasti di `settings["keyboard_controls"]` (GO, Preview, Load, Panic, Pause, Pause All, Resume All, Panic All, tasti di modifica, Flag) erano solo salvati: Space ed Escape erano fissi nelle QAction, quindi anche "key up" non agiva. Ora `ui/cue_keys.py` li smista (con `ShortcutOverride`), ignorandoli se si sta scrivendo in un campo e ignorando i tasti di modifica/flag in Show Mode. Test: `tests/test_cue_keys.py`. Non provato con tastiera reale.

## Capitoli 2.7 (liste) e 2.8 (cart) — verifica
- Timecode lista: modi "On Start" e "On Stop" con freewheel già presenti. Mancava: i cue il cui trigger precede il lookback ma la cui durata li fa ancora suonare devono partire dal punto giusto (manuale 2.7). Corretto (`_fire_running_late`); "Load to time" ora vale anche per i cue senza media (Wait, Fade…). Test aggiunto.
- Cart: griglia 1–15, niente Group, nessun auto-continue, Preview al posto di GO: già a posto. Resta da verificare a occhio: dimensione celle del Cart (Display Size) non implementata.
- Non fatto: sidebar liste/cart con "Open in New Window" per ogni lista (da controllare), scheda Timecode della lista con pulsante View verso Timecode Status.

## Capitoli 2.9 (Group) e 2.10 (sequenze) — verifica
Trovato e corretto:
- Un Group con un figlio rotto ora risulta rotto (prima no); il Group però continua a far partire i figli sani.
- La lista cue riespandeva tutti i Group a ogni aggiornamento: ora ricorda i Group compressi; aggiunti Vista → Comprimi/Espandi tutti i Group (`<` / `>`).
- Timeline: aggiunta selezione dei figli (Ctrl per più) e nudge ⌥←/⌥→ (0,1 s) e ⇧⌥ (0,01 s) sul pre-wait.
Già a posto: modi Group, Playlist (shuffle, loop, crossfade, second trigger), Start Random round robin, auto-continue/follow, trigger che non spostano il playhead, cue disarmati nelle sequenze.
Mancano nella Timeline: trim, slip, scala per cue, pin, snap alle guide, zoom con scorciatoie, slice/curve disegnate, shuffle in corsivo nella lista.

## Capitolo 5.3 (Audio cue) — verifica
Trovato e corretto nel tab Levels/Trim:
- Mancavano "Set Default Levels", "Set all silent" e i **Gang**: aggiunti (`workflow.set_default_levels/set_all_silent/gang_move`, pulsanti nell'editor). APPROSSIMATO: quando un livello ganged arriva al limite, gli altri non si "riallineano" come nel manuale, restano al limite.
- Il Trim era un solo valore: ora c'è anche un trim per ogni uscita cue (`trim_outputs`), applicato dopo i fade e non toccabile da Fade cue. Il trim dei singoli oggetti audio non c'è ancora.
Già a posto: start/end, play count, slice, rate 0,03–33, integrated fade, matrice, oggetti.
Mancano: Preserve pitch, Audio FX come plugin reali, ⇧I/⇧O per start/end da waveform, nudge dei punti d'envelope con le frecce, indicatore "dog-ear" sulle tab, nomi degli ingressi, Mic cue (5.4).

## Capitoli 5.5–5.7 (patch audio, Audio Map Editor, fade) — verifica
Corretto: le patch audio non generavano avvisi. Ora un Audio cue è rotto se la sua patch non esiste o non ha dispositivo, e le patch compaiono tra gli Avvisi (solo se esistono patch definite; senza patch vale l'uscita predefinita). "Dispositivo mancante/senza uscite" non è verificabile senza scheda audio reale. Aggiunta la **heatmap** nell'Audio Map Editor (23 gradini come da manuale, colori approssimati, verificata con screenshot).
Già a posto: marks (gravity 0,1–5, shadow 0–90°), filtri con passthrough, oggetti con spread, reset alle posizioni home.
Mancano: oggetto di test con file audio, option-hover, immagine di sfondo (con invert), "Show outputs for patch", Monitor della mappa, inserimento AudioUnit su uscite, Fade verso patch/mappe via UI (via OSC sì).

## Capitolo 6.2 (Video cue) — verifica
Trovato: i parametri geometrici del Video/Camera/Text cue si potevano modificare solo dalla scheda generica "Parametri" (liste come JSON) e lo stile **Fill** (copre lo stage ritagliando) non esisteva, solo Fit e Stretch. Corretto: scheda **Geometry** (`VideoGeometryEditor`: Fill Stage/Custom, Fit/Fill/Stretch, opacità, smooth, layer bottom/1–999/top, fusione, stage con "unpatched", posizione, scala, crop, rotazione 3D in angoli di Eulero) + stile `fill` nel compositor. Verificata con screenshot.
Approssimato: la rotazione 3D è mostrata come angoli X/Y/Z convertiti da/verso quaternione (ordine Z·Y·X); non provato che coincida con la convenzione di QLab.
Mancano: scheda I/O (clock video/audio, formato, traccia audio), compatibilità codec (Hap/ProRes dipende da OpenCV/FFmpeg, non provata), uscita Syphon/NDI (Spout/NDI su Windows/Linux non implementati), Blackmagic. Restano da verificare 6.3 Camera, 6.4 Text, 6.5 Video Output.

## Capitoli 6.4 (Text) e 6.5 (Video Output) — verifica
Trovato e corretto:
- **Text cue**: il rendering usava il font Hershey di OpenCV e ignorava famiglia, interlinea, larghezza fissa, sfondo e allineamento destra/giustificato. Ora usa Pillow (nuova dipendenza opzionale nel gruppo `video`) con carattere di sistema via fontconfig, grassetto/corsivo, colore, sfondo, larghezza fissa con a capo, interlinea, allineamento sinistra/centro/destra/giustificato. Verificato con immagine. Non supportati: stili diversi nello stesso cue, editor di testo ricco.
- **Stage**: maschera dello stage (immagine in scala di grigi, ricaricata se il file cambia) e "Keep rendering between cues" (senza cue lo stage è trasparente; con l'opzione resta nero fino a Panic All) non esistevano. Aggiunti nel compositor (`stage["mask"]`, `stage["keep_rendering"]`).
Mancano: UI per modificare questi due campi e gli altri dello stage (Video Stage Editor grafico con Layout/Warping, Draw/Move regions, snap magnetico, resize stage, gamma edge blend), layer dello stage per sovrapporre più stage sullo stesso dispositivo, avvisi "Incomplete video output"/"License required", Monitor dello stage, uscite NDI/Syphon, scheda I/O delle Text cue, "Stage with new output" e Multi-Output Stage.

## Video Stage Editor (6.5) — aggiunto
Prima le regioni degli stage si potevano modificare solo come testo JSON nella finestra Patch. Ora File → **Video Stage Editor…** (`ui/cue_video_stage_editor.py`): stage (nuovo/elimina, nome, dimensioni con Resize che mantiene proporzioni e/o scala le regioni, layer, keep rendering, maschera), canvas con regioni da spostare/ridimensionare/disegnare con aggancio magnetico ai bordi dello stage, al centro e alle altre regioni (Ctrl lo disattiva), parametri della regione (posizione, dimensioni, edge blend per lato, gamma di tutto lo stage, coordinate dal centro) e assegnazione della route. Verificato con screenshot e 4 test.
Ancora mancanti: scheda Warping a griglia, griglia di allineamento per regione, miniature, menu "Stage with output/partial output/Multi-Output", Monitor dello stage, layer fra stage sullo stesso dispositivo (il campo `layer` è salvato ma il compositor non lo usa), uscite NDI/Syphon.

## Capitolo 8.8 (Network cue) — verifica
Trovato e corretto:
- I token del manuale `#v#` (fade 1D) e `#x#`/`#y#` (fade 2D) **non funzionavano**: il motore sostituiva solo `$1`/`$2` (e il parser delle query `#...#` li consumava). Ora funzionano entrambi.
- Mancava la modalità **Resend** (stesso messaggio ripetuto a N fps per tutta la durata): aggiunta (`fade_type` 3).
- Il fade 2D non aveva un editor del percorso: aggiunto canvas (clic = punto, trascina = sposta, clic destro = elimina) con Inverti, Specchio orizz./vert., Ruota 90°, Cancella. Mancano ancora strumento cerchio, selezione a riquadro, menu di allineamento degli assi, aiuto con le scorciatoie.
Già a posto: OSC/UDP/TCP, formattazione OSC con virgolette e interi/float, query, fps, curve.
Non fatto: le ~70 descrizioni di dispositivi di rete (Eos, grandMA3, X32, PJLink, ecc.) con menu di comandi dedicati; \T \F \I \N come argomenti OSC da verificare.

## Capitoli 8.9–8.11 (MIDI, MIDI File, Timecode cue) — verifica
Corretto: i cue Network/MIDI/MIDI File/Timecode non risultavano mai rotti per i motivi del manuale. Ora lo sono per: patch non assegnata ("unpatched") o inesistente, SysEx con caratteri non validi o lunghezza non valida, file MIDI non valido (tipo 2, danneggiato), Timecode LTC senza patch audio o con canale di uscita 0. Il tipo di messaggio, comandi voce con fade, MSC, SysEx, tempo map dei MIDI File, MTC con tutti i frame rate erano già presenti.
Non fatto/approssimato: "Incomplete MIDI patch" (patch con avvisi propri) non verificabile senza porte reali; LTC reale su scheda audio non provato (il motore produce i frame, l'audio LTC non è generato); MIDI File SMPTE division non supportata; la finestra Timecode mostra solo l'ultimo cue avviato (come il manuale) ma non il timecode in ingresso.

## Capitolo 3.6 (Audition) — verifica
Difetto trovato: le impostazioni Audition (7 categorie) esistevano nel modello ma **nessuna uscita le usava**: Audition/Audition Preview suonavano sulle uscite normali. Corretto:
- `Runtime.audition_setting` / `routed_patch`; MIDI, MTC, LTC, Network, Audio (anche muto) e Luci rispettano "Nessuna uscita" e "Patch alternativa"; Video: nessuna uscita, stage alternativo o **finestra Audition** (`render_audition_windows`).
- Un cue avviato normalmente mentre è in audition si ferma e riparte dalle uscite normali.
- Nuova scheda **Audition** nelle impostazioni del workspace.
Non fatto: la finestra Audition video non è ancora una finestra Qt (il motore produce l'immagine); la scheda Audition del Light Dashboard non esiste (per le luci "scheda" equivale a nessun DMX); l'audio con patch alternativa è provato solo sul calcolo del canale iniziale.
Capitolo 3.4 (Launcher): non esiste (nessuna finestra iniziale con recenti/template/Connect). Capitolo 3.5 (Monitor): manca per stage, ingressi video e mappe. 3.7 (Override) già presente.

## 8.4 Using OSC / 8.5 Using MIDI & MSC

**Fatto**: indirizzi `/cue/{x}`, `/cue/selected`, `/cue/playhead`, `/cue_id/{id}`; wildcard `? * [ ] [a-z] [!..] {a,b}`; MSC con device ID 0–126 e 127 (all-call), categorie Lighting/Sound/Video/All, comandi ALL_OFF, STANDBY±, SEQUENCE±, RESET (con/senza numero), GO, STOP (= pausa), RESUME, LOAD.

**Difetti trovati e corretti**:
- I controlli di workspace MIDI "musicali" (Note On/Off, Program Change, Control Change con byte `>N`, `<N`, `any`, canale) e i controlli OSC di Workspace Settings → Controls esistevano solo come chiavi di impostazione, mai usate: ora funzionano (`TriggerManager.run_control/_musical_control/osc_control`) e hanno un tab "Controlli" nelle impostazioni.
- MSC STOP e LOAD senza numero agivano su tutte le cue / sul playhead: ora agiscono sulle cue selezionate, come da manuale.

**Non fatto / approssimato**: pulsante "Capture" per catturare il messaggio MIDI/OSC (si digitano i valori a mano); controlli OSC solo a indirizzo esatto, senza argomenti; Note On velocity 0 con byte2 `any` fa doppio trigger (come QLab, voluto). Mai provato con hardware MIDI reale o MiniLab 3.

## 8.6 Using Timecode / 8.7 Show Control Broadcast

**Già presente**: sync per lista/cart, formato SMPTE, On Start (incluso lookback), On Stop, freewheel; broadcast OSC completo (`/listen`, `/ignore` con forme estese, `/eventFormat`, keep-alive, eventi go/auditionGo/start/stop/playhead e senza argomenti).

**Difetti corretti**:
- Broadcast MSC mancante: ora, con "MSC Broadcast" abilitato e destinazioni (patch MIDI, formato comando, device ID), vengono inviati GO col numero cue, ALL_OFF (Panic/Stop/HardStop All) e RESET (Reset All). Tab "MSC Broadcast" nelle impostazioni. Il GO in audition non viene trasmesso (scelta mia, il manuale non lo dice).
- Trigger timecode "Real Time" (`h:m:s:millisecondi`) non supportato: aggiunto (`real_time` nel trigger, `trigger_moment`). Nell'editor dei trigger non c'è ancora il menu a tendina Timecode/Real Time: la chiave si imposta solo da file.
- Freewheel ora limitato a 0–2 s.

**Non fatto**: sorgente e canale di sync timecode scelti da UI (sorgente LTC reale da scheda audio non provata); nessuna prova su MTC/LTC hardware.

## 8.1 Collaboration / 8.2 QLab Remote / 8.3 Stream Deck

- **Collaboration (8.1)**: implementata in forma ridotta, vedi la sezione "Collaborazione" in fondo.
- **QLab Remote (8.2)**: è un'app iOS di terzi; lato server serve l'API OSC (già coperta al 89%, vedi sezione OSC). Non verificato con l'app reale. Funzioni che la app usa e che non ho provato: connessione UDP/TCP con crittografia, Edit Stages.
- **Stream Deck (8.3)**: il plugin usa OSC senza passcode; la nostra API accetta connessioni senza passcode se i permessi "No Passcode" sono attivi. Non provato con hardware né con il plugin Elgato.

## Capitolo 10 — cue di controllo

**Fatto e verificato nel codice**: Start/Stop/Pause/Load/Reset (Load con tempo negativo dalla fine, estensione alla sequenza), Reset che annulla target temporanei, colori before/after action, fade e stato di caricamento; Devamp (slice corrente / cue intero, start next, stop target con passaggio al cue successivo); GoTo (anche su gruppi); Target (target temporaneo, rifiuta Fade, richiede numero cue valido); Arm/Disarm; Wait; Memo; broken reasons per target mancante.

**Corretto**: Devamp con target non Audio/Video ora risulta broken.

**Non fatto / approssimato**: Reset non annulla i parametri cambiati via OSC con "temp" nell'indirizzo (`tempDuration` è tra gli indirizzi non implementati); un nuovo Load cue non eredita il tempo di caricamento della cue selezionata (comportamento UI del manuale, non implementato); requisito di licenza (Pause/Devamp/Target/Arm) non applicato — ShowSuite non ha licenze, scelta voluta.

## 6.6 Using NDI / 6.7 Fading Video & Video Effects

- **NDI (6.6): non implementato** (richiede NDI SDK proprietario e rete NDI; non verificabile qui). Equivalente: `FrameSink` su memoria/PNG; Spout/NDI restano da fare.
- **Corretto**: Fade relativo sull'opacità ora è moltiplicativo (prima sommava), come da manuale ("riduce del 10% dell'opacità corrente").
- **Aggiunto**: Fade con **percorso 2D** (Curva/Percorso): punti, assi personalizzabili (translation/scale X-Y, rotation X/Y/Z), merge %, percorso morbido (Catmull-Rom), loop (durata infinita, periodo = durata del cue). Broken se il percorso ha meno di 2 punti. Editor nella scheda Fade con canvas.
- **Approssimazioni**: i valori del percorso sono i valori reali del parametro (la scala del canvas è -100…100, non il rettangolo dello stage); la rotazione è assoluta sull'asse scelto (non parte dall'orientamento attuale); l'anteprima del canvas disegna segmenti dritti anche con "morbido"; i fade a percorso non partecipano al Revert Fade Action; solo Video/Camera/Text come da manuale ma senza controllo sul tipo.
- **Già presenti**: assoluto che prevale sul relativo, Stop Target When Done, rate 0.03–33, Revert Fade Action, broken reasons (target, nessun parametro).
- **Non fatto**: effetti audio mancanti come causa di broken, requisito di licenza.

## Capitoli 2 e 3 — lavoro di chiusura

**Aggiunto in questa fase**
- **Workspace Templates (2.3)**: `cue/templates.py` — salva come template (con sostituzione), nuovo da template, rinomina, elimina, predefinito, esporta/importa; "Nuovo" usa il template predefinito. Menu File: Nuovo da template, Salva come template, Gestisci template.
- **Cue Templates (2.2, Templates)**: "Usa come template per questo tipo" copia le impostazioni di un cue come default dei nuovi cue dello stesso tipo, salvato nel workspace.
- **Launcher (3.4)**: finestra con Apri/Nuovo, tab Workspace recenti e Template (+ Gestisci); menu "Apri recente" con "Cancella menu". Connetti e Licenze sono presenti ma disattivati (collaborazione e licenze non esistono).
- **Monitor Windows (3.5)**: uscita video per stage, ingresso video (webcam via OpenCV), audition (si apre da sola quando un cue in audition va alla finestra audition), mappa audio con gli oggetti dei cue in riproduzione; float e clone. Menu Vista → Monitor.
- **Importa/Esporta impostazioni (2.2)**: per sezione (General, Controls, Network, MIDI, Audio, Video, Light, Audition, Templates, Overrides), da file o dalle impostazioni predefinite.
- **Video Metrics (2.2)**: nuova scheda in Workspace Status con fps, obiettivo e tempo di render per stage; arancione sotto il 90%, rosso sotto l'80%.
- **Active Cues (2.2)**: ordinati per avvio (prima per numero, contro il manuale); impostazione "il più recente in fondo/in cima".
- **Cart (2.8)**: dimensione massima 15×15 (era 10); cart troppo piccolo per i suoi cue → warning.
- **Scorciatoie da tastiera (2.2)**: scheda Tastiera con editor, rilevamento dei conflitti; corretto il confronto dei tasti ("Esc"/"Escape").

**Non fatto / approssimato**
- Importa impostazioni solo da file o predefinite (non da un altro workspace aperto: la finestra gestisce un solo workspace); niente drag-and-drop di sezioni o di patch.
- Il template conserva gli ID dei cue del modello (cambia solo l'ID del workspace).
- Monitor: l'ingresso video non è provato con webcam reale; la finestra audition non è una finestra a schermo intero su un secondo monitor; il monitor mappa non mostra le heatmap.
- Video Metrics: gli fps sono quelli del rendering richiesto dall'interfaccia/routes, non di un vero ciclo di refresh del display; `target_fps` dello stage non ha ancora un campo nello Stage Editor (default 60).
- Il dialogo di Importa/Esporta impostazioni non ha test automatici (usa finestre modali); la logica sotto sì.


## Ultima fase — Capture, mDNS, Timeline, Warping, effetti, Mic, preserve pitch

**Fatto (con test automatici)**
- **Capture MIDI/OSC** nelle impostazioni (colonne Capture) e `midi_capture`/`osc_capture` nel TriggerManager.
- **mDNS** (`cue/discovery.py`): annuncio `_qlab._tcp` e `_osc._udp` con zeroconf (extra `network`). Non provato su una rete reale né con QLab Remote.
- **Timeline**: trim inizio/fine, slip, snap, pin, zoom, guide.
- **Warping** (`cue/warp.py`, `ui/cue_warp_editor.py`): perspective, linear, bezier, suddivisioni 1–32, punti trascinabili, frecce 1/10 px, WASD, reset. Approssimazioni: la superficie Bézier è tassellata (8 passi per patch) e resa come mesh lineare; "perspective" è una omografia per cella (non una superficie continua); NON fatti: punti collegati tra regioni, Alt-trascina per spostare tutta la regione, trascinamento dei bordi, "Size on Stage". Il vecchio formato `corners` resta supportato. Non provato su proiettori.
- **Effetti video**: +11 (Pinch/Bump, Twirl/Circular Wrap/Vortex, Circle Splash/Hole, Kaleidoscope, Edge Work, Dither, Noise Reduction, False Color, Thermal/X-Ray, Median/Comic, Drop Shadow). Sono approssimazioni numpy/OpenCV dei filtri Core Image: parametri con i nomi del manuale ma risultato visivo diverso (Circular Wrap, Crystallize non fatti; Bump Linear è approssimato).
- **Preserve pitch**: sintesi granulare overlap-add con allineamento WSOLA (`audio.py`). Qualità da granulatore semplice: possibili artefatti metallici su rate estremi; verificato solo con onde sinusoidali.
- **Mic cue**: l'ingresso viene letto da `feed_input` / `open_input_stream` (sounddevice) con scelta di primo canale e numero di canali, passa per matrice e livelli come un cue audio. NON provato con un microfono reale; niente monitoraggio con latenza minima, niente patch di ingresso dedicate nell'interfaccia.

**Restano non fatti**: Collaborazione (8.1), NDI/Spout/Syphon, script (cap. 9, scelta dell'utente), LTC reale su scheda audio, plugin effetti audio, 112 indirizzi OSC, descrizioni dei dispositivi di rete.

**Effetti video, seconda tornata (30 nuovi, totale 58)**: White Point, Highlights/Shadows, Temperature/Tint, Tone Curve, Spot Color, Linear Key, Bokeh/Zoom Blur, Morphology (gradient, min/max), Screen, Bloom/Gloom, Photo Effects, Crystallize/Pointillize, Line Overlay, Light Tunnel, Op/Quad/Reflected/Rotated/Perspective Tile, Nine-Part Stretched/Tiled, Keystone, Glass Lozenge, Droste, Gabor Gradients, Spotlight, Depth of Field, CMYK Halftone. **Onestà**: i test verificano forma, tipo, neutralità dei default dove ha senso e che i parametri cambino l'immagine; NON ho confrontato il risultato visivo con QLab (non disponibile). Tile/Droste/Spotlight/Keystone/Halftone/Photo Effects sono interpretazioni libere, non copie dei filtri Core Image. Mancano: "Circular Wrap" come effetto separato (è la modalità 1 di Twirl), Bump Linear esatto, Nine-Part "flip Y".

**OSC, proprietà /cue mancanti (cue/osc_extras.py)**: circa 60 proprietà aggiunte (hours/minutes/seconds/frames/subframes/framerate/timecodeString, patch ID/Name per MIDI/Network/Video input/Audio input, stage*/surface*, doLevel/doObjectLevel/gang, expand/collapse, fillStyle, parameterValue(s)/parameterFadeEnabled, setLight/replaceLightCommand/removeLightCommandsMatching, mute/solo semplici, ecc.). **Onestà**: parecchie sono solo memorizzate e rilette senza effetto sul motore (useSecondColor, secondColorName, skipIfDisarmed, targetMode, outputType, ltcChannel, collapse/expand non collegato alla UI); liveAverage* restituisce sempre -200 dB (nessun metering reale via OSC); isChildAuditioning/isNextInPlaylist sempre false. Restano assenti: audioMapTargetID, audioTrackFormats, byteCombo, canHaveAudioMapTargets, currentCueTargetID/Number, audioInputPatchNumber, videoInputPatchNumber, gli eventi `/qlab/event/workspace/...` nelle forme non gestite e `/udpReplyPort`, `/overrideWindow`, `/timecodeWindow`, `/update/workspace/...`. Verificato solo con test sulle nostre risposte, non con QLab Remote.

## LTC reale e NDI (fatti per l'uso con più macchine)

- **LTC su scheda audio**: i cue Timecode di tipo LTC ora generano davvero il segnale (biphase-mark SMPTE) sul canale scelto del cue, dentro la patch audio (`AudioMixer.attach_ltc`). **Bug trovato e corretto**: il vecchio percorso LTC andava in errore (`self.runtime` inesistente) ogni volta che un cue LTC partiva, quindi prima non funzionava affatto. Test: round-trip generato → decodificato con `LtcDecoder`, canale e patch corretti. NON provato con un'altra macchina o un lettore LTC hardware; livello fisso a 0,5 (senza regolazione), nessuna compensazione della latenza della scheda audio, il pacing dipende dal ciclo di rendering del mixer.
- **NDI** (`cue/ndi.py`, extra `ndi` = cyndilib): uscita per le route con campo "Uscita = ndi" (nome NDI = nome route), ingresso come sorgente dei cue Camera con una patch "Ingressi video" di tipo ndi, elenco delle sorgenti. **Non provato con NDI reale**: il codice che parla con cyndilib è scritto dalla documentazione e può richiedere correzioni (nomi dei metodi, formato dei frame); tutto il resto è testato con un backend finto. Richiede il runtime NDI sulle macchine. Latenza e frame rate (30 fps fisso in uscita) da verificare.


## Collaborazione (8.1) — `cue/collab.py`, `ui/cue_remote.py`

**Fatto (test con primary e remote su socket locali nello stesso processo)**: primary che ospita il workspace e fa girare i cue; remote con replica; permessi Connect&View / Edit / Control; approvazione dei nuovi collaboratori (finestra con 4 scelte, risposta dal thread di rete al thread UI), elenco collaboratori con permessi modificabili e rimovibili nelle Impostazioni (scheda Collaborazione, porta, permessi predefiniti); messaggi "Access Denied / Change Rejected / Action Rejected"; modifiche sincronizzate per singolo cue (ultima modifica vince), applicate sul posto così i cue in esecuzione non si rompono; comandi di controllo (GO, Stop, Pause, Resume, Panic, Load) via API OSC con i permessi del collaboratore; playhead e cue attivi mostrati ai remote; colonna dei collaboratori con la selezione di ciascuno; passcode e lista collaboratori mai sincronizzati; finestra "Connetti a workspace…" (Maiusc+Ctrl+K) e finestra Remote con bordo viola.

**NON fatto / differenze dal manuale**: nessuna scoperta Bonjour (si inserisce indirizzo e porta); la finestra Remote NON è l'editor completo (solo numero, nome e controllo; niente Inspector, Timeline, patch, impostazioni, Cart); nessun browser dei file del primary; undo non coordinato e nessun blocco dell'undo su crea/elimina/sposta; nessun blocco del playhead sulla selezione; nessuna crittografia né autenticazione oltre al consenso del primary (solo rete fidata o VPN); l'ID macchina è scelto dal client (chi lo conosce può presentarsi come un collaboratore già approvato); sincronizzazione a polling ogni 0,2 s sul primary (nessuna notifica a evento); i dati dei Light e delle impostazioni sono sincronizzati come parte del workspace, ma non i file (audio/video) che i remote non vedono. **Non provato su due macchine reali**.


**Aggiornamento collaborazione (Bonjour + editor completo da remoto)**
- **Bonjour**: il primary annuncia `_showsuite-collab._tcp` (solo se l'annuncio è attivo); "Connetti a workspace…" ha il pulsante "Cerca in rete" (`discovery.browse_primaries`, richiede `zeroconf`). Testato con motori finti; NON provato su una rete reale (il multicast spesso è bloccato su Wi-Fi ospiti/VLAN: in quel caso si usa indirizzo e porta). Non è lo stesso servizio che usa QLab, quindi QLab non vede questi primary (e viceversa).
- **Editor completo** (`ui/cue_remote.py::RemoteEditor`, `cue/remote_runtime.py`): la vera finestra Cue (Inspector, Timeline, patch, ecc.) sulla replica, con un runtime che inoltra a primary GO, start, stop, hard stop, playhead e reset, e legge playhead e cue attivi. Le modifiche locali partono ogni 300 ms (solo con il permesso Modifica; altrimenti la replica viene ripristinata). **Limiti dichiarati**: lo stato dettagliato dei cue (tempo trascorso, avanzamento, barre) non è replicato, solo "attivo" e playhead; l'albero si ricostruisce a ogni modifica in arrivo (può far perdere il focus mentre scrivi); i servizi locali (audio, video, MIDI, OSC) NON girano sul remote, quindi Preview/Audition e i test di suoni o luci da remoto non funzionano; "Panic" nella barra usa l'hard stop; File → Salva salva la replica sul computer remoto, non sul primary; le modifiche concorrenti allo stesso cue sono "vince l'ultima". Non provato su due macchine.

## Plugin audio e dispositivi di rete (ultima fase)

- **Effetti audio**: scheda "Effetti audio" per i cue audio (`ui/cue_audio_effects.py`): filtri (peak, shelf, passa-alto/basso), delay, effetti integrati e plugin VST3 tramite Pedalboard (`cue/audioplugins.py`, extra `plugins`).
  **NON provato**: `pip install pedalboard` non e' stato possibile in questo ambiente, quindi l'hosting dei plugin e' codificato sull'API documentata e testato solo con un backend finto. Nessun VST3 e' mai stato caricato davvero.
  Mancano: accesso OSC a `audio_fx`, editor grafico dei plugin (i parametri sono JSON), elenco dei plugin installati.
- **Dispositivi di rete**: `cue/netdevices.py` con 8 dispositivi (QLab, ETC Eos, X32/M32, Reaper, Resolume, Millumin, PJLink, HyperDeck) e relativi comandi; nell'editor Network si sceglie dispositivo e comando e si compilano protocollo e messaggio.
  **Dati scritti a memoria, non verificati su dispositivi reali**: porte e comandi vanno controllati sui manuali. QLab ne descrive circa 70, qui ce ne sono 8. Non c'e' ancora il precompilato di host/porta nel dialogo delle patch (`device_defaults` esiste ma non e' collegato).
- **Fix**: race nel collab (il collaboratore veniva iscritto dopo lo snapshot e poteva perdere una modifica).
- **Ancora assenti**: ~8 proprieta' OSC dei cue (audioMapTargetID, audioTrackFormats, byteCombo, canHaveAudioMapTargets, currentCueTarget*, audioInputPatchNumber, videoInputPatchNumber) e alcuni eventi/comandi di workspace.

## SELF-AUDIT COMPLETO (2026-12-10): cosa manca davvero
Metodo: tre revisioni indipendenti in sola lettura, lette righe del manuale e confrontate col codice (con prove eseguite dove indicato):
cap. 1, 2.1, 2.3-2.6 e 4 (letti per intero); cap. 5 e 6 (letti per intero, dei nomi effetti solo i nomi); cap. 7, 9.2, 9.5, 9.6 (7.6 letto solo a campione).
NON riletti in questo giro (gia' verificati prima): 2.2, 2.7-2.10, 3.x, 8.x, 10. Esclusi per scelta: script/AppleScript (9.3, 9.4). Le voci FATTE sono ~110 su ~280 controllate; molte poggiano su lettura del codice e test, non su hardware.
Questo documento sopra ha sovrastimato: la finestra principale e l'Inspector sono molto piu' incompleti di quanto scritto ("UI base" non basta).

### Corretti subito (2026-12-10)
- **Durata del file mai letta**: un Audio/Video/MIDI File cue con un file reale risultava di durata `None` e non partiva; i test passavano solo perche' iniettavano `media_duration`. Ora la durata si legge dal file (`cue/media.py`: soundfile, OpenCV, mido; con cache), la durata manuale ha la precedenza. Provato con un WAV vero. Restano non letti da file: canali e frequenza nella scheda Livelli.
- **Numeri dei comandi MSC sbagliati** (STANDBY+ era 13 invece di 17 ecc., GO/JAM_CLOCK mancava): ora secondo la specifica MSC (1-11 e 16-30). Prima messaggi MSC inviati/ricevuti con questi comandi non sarebbero stati compatibili con dispositivi reali.

### Priorita' ALTA (usabilita' reale da interfaccia)
1. **Nessun selettore del file target ne' drag&drop** (si digita il percorso come testo). Sia nella lista sia nell'Inspector.
2. **Formati**: `soundfile` non legge mp4/m4a/aac/mov: niente AAC/M4A come Audio cue e niente audio dentro ai file video (il Video cue e' muto). Serve ffmpeg/PyAV.
3. **Uscita video a schermo intero su un monitor/proiettore non esiste** (solo finestra Monitor, PNG, NDI). Nessun `QScreen`/`showFullScreen`.
4. **Ingresso microfono reale non collegato**: `open_input_stream` esiste ma nessuno lo chiama (Mic cue funziona solo nei test con `feed_input`). Idem un solo stream audio per tutte le patch: il campo `device` di una patch non apre un altro dispositivo.
5. **Inspector incompleto**: le schede audio compaiono solo per i cue Audio; Mic, Video e Camera hanno solo Geometry/Effetti video e il pannello JSON generico. Manca una scheda I/O (patch, formato, clock, audio track). Nessuna modifica batch con piu' cue selezionati.
6. **Forma d'onda assente**: start/end/slice/envelope sono tabelle numeriche, niente waveform, niente import dei marker dai WAV.
7. **Lista senza modifica in linea** (il doppio clic avvia il cue), **nessun taglia/copia/incolla di cue interi**, **Salva/Apri/Annulla senza scorciatoia**, **la chiusura non chiede di salvare** (si perde il lavoro). Manca il masthead con pulsante GO grande e display Standby, il titolo finestra con indicatore di modifiche, menu contestuale, riordino/creazione/eliminazione delle liste da UI.
8. **Avvisi (Warnings)**: i cue flaggati non compaiono, nessun "Hide", nessun pulsante azione; molte cause di cue rotto mancano (Mic senza patch d'ingresso, effetto o font mancante, stage non assegnato, codec non compatibile).
9. **Light cue: il linguaggio comandi di QLab non esiste.** Il bridge usa un dialetto proprio ("Fixture.Canale 100"): `10=53`, `1 - 3 = 50`, `10, 12 = 75`, `pass`, `home`, gruppi e `cue A` non vengono accettati (parser provato). Nessun editor Levels nel Cue, nessun Record/Update (si scrive tutto a mano), nessun avviso di comando non valido. Il Fade cue con `targets_light` chiama un metodo inesistente (`fade_light`), errore latente.
10. **Preferenze applicative assenti** (azione all'avvio, log CSV dei media riprodotti per la SIAE, blocco sospensione in Show mode, buffer audio, intervallo autosave globale, filtro OSC duplicati).

### Priorita' MEDIA
- **Output Patch Editor audio**: nessun routing uscite-cue → uscite-device, nessun elenco dispositivi, nessun effetto sulle uscite; i livelli matrice `i/0` e `0/j` (ingresso/uscita) sono salvati ma ignorati dal mixer.
- **Fade**: nessun target Patch o Map, nessun fade di oggetti audio; l'interfaccia del Fade non ha Audio Domain, Audio FX, Video FX, Translation/Scale/3D.
- **Slice**: bug UI, digitare play count 0 lo trasforma in "infinito" (il motore tratta 0 come salto): non si puo' creare una slice saltata.
- **Envelope**: `curve` e `lock_to_cue` salvati ma ignorati (sempre lineare in dB).
- **Route video**: dimensione, rotazione 90°, retroproiezione, scaling Center/Fit/Stretch/Fill sono memorizzati (anche via OSC) ma non applicati al rendering. Stage editor: auto edge blend, guide, griglia, export PNG, collegamento dei punti fra regioni mancano.
- **Text cue**: editor ricco, stili per intervallo, font con avviso se manca, giustificato; ora un solo dizionario JSON e font OpenCV semplice.
- **Audio Map Editor**: dimensioni mappa, immagine di sfondo, Test Object, undo, editor dei passthrough dei filtri; Objects: nessuna matrice canali×oggetti ne' canvas.
- **Skip if disarmed**, **Second Color**, **Collate effects of previous light cues**: salvati via OSC ma senza effetto.
- **Trigger**: nessuna validazione, niente casella di attivazione ne' pulsante Capture nell'Inspector.
- **Timecode Status**: manca la sezione Outgoing, il monitor grande e i dischi freewheel.
- **Salvataggio**: niente cartella progetto con sottocartelle audio/video/midi ne' dialogo Salva con le 3 opzioni (la copia dei media c'e' ma solo al salvataggio).
- **OSC**: una query con riscalatura (`#/cue/10/liveAverageLevel/1 0 100#`) esegue una scrittura invece di riscalare; `/move/<id> indice gruppo` e `/armed/F` non funzionano come nel manuale; `liveAverageLevel` restituisce sempre -200 dB.
- **Dashboard Light**: un solo slider Intensita' per fixture (non tutti i parametri), nessun Over Time, parking, subcontroller, Audition, Revert.
- **Auto-patch/unpatch luci**, definizioni con valore Home/default e parametri virtuali (RGB/CMY/HSI/pan-tilt) nella sezione Light.

### Priorita' BASSA / decorative
Effetti video mancanti per nome: Shape, TorusLensDistortion, TriangleKaleidoscope (e Window senza `inputRectangle`); 20 colori cue invece di 5; 24 modi di fusione (ne sono implementati 4: normal/add/multiply/screen); icone di stato nella lista (loaded, tail-out, warning); Inspector secondari; toolbox riordinabile; note formattate; footer con contatori; indicatori sulle schede; tasti Time&Loops e canvas 2D; formati MSC (~45 tipi: ricevuti solo 0x01, 0x10, 0x30, 0x7F); messaggi hex via UDP e piu' destinazioni per patch di rete; meter audio; audio NDI nei Camera cue; Camera con Mic incorporato; "Network Port In Use" con Retry; scheda Art-Net e Info in Workspace Status; libreria fixture di centinaia di profili (solo generic_dimmer/generic_rgb + import OFL); nomi dei canali d'ingresso.

### Non applicabile (non va fatto)
Core Audio/Audio Units (sostituiti da sounddevice/VST3), Syphon, Blackmagic, permessi macOS, Cestino, App Nap, QLab Remote iOS, licenze, QCart/QLab 4 import.

### Non letto o non verificato in questo giro
Intervalli numerici dei parametri degli effetti video, elenco fixture 7.6, parti di 1.2/1.3/1.4/1.6, editor curve per il Light cue, comportamento reale su hardware di tutto quanto sopra.

## I 10 punti ad alta priorita' (2026-12-11): stato dopo il lavoro
Tutti e 10 affrontati, 635 test. Cio' che e' provato e cio' che no, punto per punto.

1. **Selettore file e drag&drop** (`ui/cue_files.py`): pulsante "Scegli file" nell'Inspector (con durata, canali e frequenza letti dal file), doppio clic sulla colonna Target, drop di file e cartelle sulla lista (un cue per file, tipo scelto dall'estensione) o su un cue (ne cambia il file). Non fatto: trascinare un tipo di cue dalla toolbar, trascinare sul campo target dell'Inspector, Alt+trascina per copiare.
2. **Formati** (`cue/decode.py`): m4a, aac, mp3, mp4, mov e altri passano da ffmpeg (nel PATH o via extra `media` = imageio-ffmpeg); l'audio dei Video cue ora suona; video senza audio e immagini restano muti senza errori; file illegibile = evento `audio_unreadable` e avviso rotto. Provato con ffmpeg vero (m4a, mp4 con e senza audio). NON provato: sincronia audio/video su video lunghi; la scelta della traccia audio (`audio_track`) non e' applicata.
3. **Uscita a schermo intero** (`ui/cue_video_output.py`): route con output `screen:N` apre una finestra senza bordi sul monitor N; il rendering applica rotazione, retroproiezione, dimensione e scala (Center/Fit/Stretch/Fill) della route; a fine video le uscite tornano nere. NON provato con proiettori o piu' monitor reali (solo offscreen). Mancano guide di allineamento, "Set from Device", uscite parziali.
4. **Ingresso microfono**: i servizi aprono l'ingresso della prima patch d'ingresso se esiste un Mic cue (con offset del primo canale). Provato solo con un finto stream; NON provato su un microfono vero. Solo la prima patch d'ingresso, nessun audio per Camera, nessuna sincronia fra dispositivi diversi.
5. **Inspector**: scheda I/O (patch audio, ingresso, canali, stage, clock, hold) e schede audio per Video e Mic, I/O per Camera; modifica multipla (colore, continue, armato, flag, pre/post-wait) con pannello dedicato. Non fatto: livelli/slice in batch, nomi dei canali d'ingresso, patch editor audio con routing (resta sul modello "primo canale + canali").
6. **Forma d'onda** nella scheda Slice: picchi da file, marker di inizio/fine/slice trascinabili, doppio clic aggiunge una slice, tasto destro la toglie. Corretto anche il play count (0 = salta, ∞ = infinito, prima 0 diventava infinito). Non fatto: zoom, Shift+I/O, import dei marker dai WAV, scelta del canale, anteprima di ascolto.
7. **Lista e finestra**: modifica in linea (numero, nome, pre-wait, durata, post-wait), clic sulla colonna stato sposta il playhead, taglia/copia/incolla di cue (anche fra istanze), seleziona tutto, rinomina/elimina lista da menu e dalle schede, menu contestuale, Ctrl+S/O/Shift+S/Z/Shift+Z/D/,, titolo "workspace — lista •", GO grande e display Standby, richiesta di salvataggio alla chiusura, Rinumera con incremento/prefisso/suffisso. Non fatto: toolbox riordinabile, finestre secondarie, scrub sulle Active Cues, icone di stato, footer, Ctrl+0..9, selezione/spostamento playhead da menu.
8. **Avvisi**: oltre ai cue rotti, ora flaggati, avvisi non bloccanti (plugin audio mancante, stage non definito, ingresso non definito), Mic senza patch o con canali insufficienti, audio illeggibile; finestra con colonna Tipo, Nascondi/Mostra (salvato nel workspace) e "Mostra il cue". Non fatto: font mancante, codec dei video, file nel Cestino, "Open Help".
9. **Linguaggio comandi Light** (`cue/lightlang.py`): sintassi QLab `10 = 53`, `Par 1.Red = 100`, intervalli, elenchi, `[gruppi]`, gruppi del progetto Light e `all`, `pass`, `home` (valore predefinito del canale), `cue A` e `cue A * .5`; righe non valide rendono il cue rotto; scheda "Comandi" con controllo in tempo reale; il Fade con `targets_light` ora funziona (parametro `light_commands`, senza UI). Il vecchio dialetto resta valido. Non fatto: Record/Update dal Dashboard, picker virtuali (RGB/HSI/pan-tilt), tracking, parking, subcontroller, gruppi con il bridge remoto (OSC), editor del Fade per i comandi luce.
10. **Preferenze** (`cue/preferences.py`, `ui/cue_preferences.py`): nome collaboratore, azione all'avvio, autosave globale, registro CSV dei media riprodotti (provato), blocco sospensione in Show mode (Windows `SetThreadExecutionState`, Linux `systemd-inhibit`: NON provati), filtro OSC duplicati (provato), buffer audio (non verificato su dispositivo), livello debug (salvato ma non ancora usato). Non fatto: interfaccia Art-Net e broadcast, prompt prima del cue di apertura con Ctrl+Alt.

## Voci medie, blocco A (2026-12-11)
Fatti (647 test): modi di fusione video da 4 a 24 (alcuni approssimati: hue/saturation/color/luminosity usano una formula semplificata, non HSL esatta); envelope audio con curva (linear, s_curve, ease_in, ease_out) e "lock to cue" (tempi riscalati sulla durata del file); "Skip if disarmed" applicato al playhead (GO e "avanti"); OSC `/move/<id> indice [gruppo]` secondo il manuale; validazione trigger (MIDI, wall clock, timecode) come avvisi non bloccanti; `liveAverageLevel` ora riporta il livello RMS reale per canale di uscita (misurato solo in test con valori iniettati, non con audio vero).
Ancora aperti: `/armed/F`, query OSC con riscalatura, matrice `i/0` e `0/j`, Fade su Patch/Map/oggetti, Text cue ricco, Audio Map Editor extra, Second Color, Collate, Timecode Status outgoing, cartella progetto, Dashboard Light completa, auto-patch luci.

## Voci medie, blocco B (2026-12-12)
Fatti: livelli matrice `i/0` (riga/ingresso) e `0/j` (colonna/uscita) applicati dal mixer; "Collate" del Light cue (applica prima gli stati finali dei Light cue precedenti nella lista; non riproduce effetti in corso ne' tracking di QLab, solo i valori).
NON fatti, perche' non ho la sintassi esatta del manuale e non voglio indovinarla: `/armed/F` e la riscalatura nelle query OSC (`#...#`): servono i passaggi del manuale.
Non fatto: Second Color (e' solo una striscia colore nella lista, nessun effetto funzionale).
