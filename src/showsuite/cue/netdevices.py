"""Catalogo di dispositivi di rete con protocollo, porta predefinita e comandi pronti per il cue Network.

ATTENZIONE: i dati sono scritti dalla memoria della documentazione pubblica di ciascun produttore e NON sono stati
provati su nessun dispositivo reale. Porte e indirizzi dipendono da modello, firmware e impostazioni (molti dispositivi
hanno la porta configurabile): vanno verificati sul manuale prima dell'uso. E' solo un sottoinsieme dei dispositivi che
QLab descrive. Il testo dei comandi usa le stesse convenzioni del campo Messaggio del cue (#v# per il valore del fade,
\\r\\n per i terminatori)."""
from __future__ import annotations

# nome -> {"kind": osc|udp|tcp, "port": int, "note": str, "commands": [(titolo, messaggio)]}
DEVICES = {
    "QLab": {"kind": "osc", "port": 53000, "note": "Un altro QLab (o ShowSuite) sulla rete; la porta TCP/UDP OSC predefinita e' 53000.",
             "commands": [("Go", "/go"), ("Stop", "/stop"), ("Pausa", "/pause"), ("Riprendi", "/resume"),
                          ("Reset", "/reset"), ("Hard stop", "/hardStop"), ("Cue successivo", "/playhead/next"),
                          ("Cue precedente", "/playhead/previous")]},
    "ETC Eos": {"kind": "osc", "port": 8000, "note": "Eos riceve OSC sulla porta impostata in Setup > System > Show Control.",
                "commands": [("Go (lista 1)", "/eos/key/go_0"), ("Back", "/eos/key/back"),
                             ("Lancia cue 1", "/eos/cue/1/fire"), ("Lancia cue 1 della lista 1", "/eos/cue/1/1/fire"),
                             ("Master di gruppo (fader)", "/eos/fader/1/1 #v#")]},
    "Behringer X32 / Midas M32": {"kind": "osc", "port": 10023, "note": "UDP; per ricevere risposte serve rinnovare /xremote.",
                                  "commands": [("Fader canale 1 (0-1)", "/ch/01/mix/fader #v#"), ("Mute canale 1 (0 = muto)", "/ch/01/mix/on 0"),
                                               ("Unmute canale 1", "/ch/01/mix/on 1"), ("Fader main LR (0-1)", "/main/st/mix/fader #v#"),
                                               ("Mantieni sessione", "/xremote")]},
    "Reaper": {"kind": "osc", "port": 8000, "note": "Va attivato in Preferenze > Control/OSC/web (porta configurabile).",
               "commands": [("Play", "/play"), ("Stop", "/stop"), ("Pausa", "/pause"), ("Registra", "/record"),
                            ("Torna all'inizio", "/rewind")]},
    "Resolume Arena": {"kind": "osc", "port": 7000, "note": "OSC input attivabile nelle preferenze di Resolume.",
                       "commands": [("Lancia clip 1 del layer 1", "/composition/layers/1/clips/1/connect 1"),
                                    ("Opacita' master (0-1)", "/composition/master #v#"),
                                    ("Colonna 1", "/composition/columns/1/connect 1")]},
    "Millumin": {"kind": "osc", "port": 5000, "note": "OSC attivo di default su 5000.",
                 "commands": [("Lancia colonna 1", "/millumin/action/launchColumn 1"), ("Colonna successiva", "/millumin/action/launchNextColumn"),
                              ("Stop", "/millumin/action/stop")]},
    "Proiettore PJLink": {"kind": "tcp", "port": 4352, "note": "Classe 1. Alcuni proiettori richiedono autenticazione (non gestita) o non accettano comandi senza la stretta di mano iniziale.",
                          "commands": [("Accendi", "%1POWR 1\\r"), ("Spegni", "%1POWR 0\\r"), ("Ingresso HDMI 1", "%1INPT 31\\r"),
                                       ("Muto audio/video", "%1AVMT 31\\r"), ("Riattiva audio/video", "%1AVMT 30\\r")]},
    "Blackmagic HyperDeck": {"kind": "tcp", "port": 9993, "note": "Protocollo Ethernet di HyperDeck, comandi terminati da \\r\\n.",
                             "commands": [("Play", "play\\r\\n"), ("Stop", "stop\\r\\n"), ("Registra", "record\\r\\n"),
                                          ("Clip successiva", "goto: clip id: +1\\r\\n")]},
}


def device_names() -> list:
    return list(DEVICES)


def device_defaults(name: str) -> dict:
    """Parametri di patch consigliati ({kind, port}) per un dispositivo; vuoto se sconosciuto. OSC viaggia su UDP."""
    device = DEVICES.get(name)
    if device is None:
        return {}
    return {"kind": "udp" if device["kind"] == "osc" else device["kind"], "port": device["port"]}


def device_commands(name: str) -> list:
    device = DEVICES.get(name)
    return list(device["commands"]) if device is not None else []


def command_message(name: str, title: str) -> dict:
    """Campi del cue Network per un comando del catalogo: {message_kind, message}. Vuoto se non trovato."""
    device = DEVICES.get(name)
    if device is None:
        return {}
    for command_title, text in device["commands"]:
        if command_title == title:
            return {"message_kind": device["kind"], "message": text}
    return {}
