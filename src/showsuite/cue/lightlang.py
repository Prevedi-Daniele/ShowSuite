"""Linguaggio comandi del Light cue (stile QLab 5, 7.4), senza dipendenze dal motore.

Una riga di comando ha la forma `strumenti [. parametro] = valore` e puo' essere espansa in piu' comandi:
    10 = 53                 strumento 10, parametro predefinito (intensita'), 53 per cento
    Par 1.Red = 100         parametro Red di "Par 1"
    1 - 3 = 50              intervallo di strumenti (1, 2, 3)
    10, 12, 14 = 75         elenco di strumenti
    [1 - 3] = 50            gruppo ad hoc: come l'intervallo
    Fronte.Dimmer = 80      un gruppo (o "all") agisce su tutti i suoi strumenti che hanno il parametro
    10 = pass               non toccare lo strumento     10 = home    valore di riposo del parametro
    10 = cue A              prende il valore di 10 dal Light cue numero A   (cue A * .5: proporzionale)
Restano valide le forme del dialetto precedente: `cue <nome>` / `release <nome>` (avvia/rilascia un cue Live di Light),
`master|bpm|blackout|freeze|blind <0-100>`, `osc /indirizzo ...` e `strumento.canale valore`.
Nomi di strumento con punti non sono supportati (il punto separa il parametro)."""
from __future__ import annotations

import re
import shlex

from .osc import parse_plain_text

PLAIN_ACTIONS = ("master", "bpm", "blackout", "freeze", "blind")


def _number(text: str) -> float:
    return float(text.strip().rstrip("%").replace(",", ".")) / 100.0


def _expand_names(left: str) -> tuple:
    """(elenco nomi, True se espanso da intervallo/elenco/gruppo ad hoc)."""
    left = left.strip()
    if left.startswith("[") and left.endswith("]"):
        left = left[1:-1]
        explicit = True
    else:
        explicit = False
    names = []
    parts = [part.strip() for part in left.split(",")]
    for part in parts:
        found = re.fullmatch(r"(\d+)\s*-\s*(\d+)", part)
        if found is not None:
            low, high = int(found.group(1)), int(found.group(2))
            if high < low or high - low > 4096:
                raise ValueError("intervallo non valido: " + part)
            names.extend(str(number) for number in range(low, high + 1))
            explicit = True
        elif part != "":
            if part.startswith("-") or part.endswith("-"):
                raise ValueError("intervallo non valido: " + part)
            names.append(part)
    if len(names) == 0:
        raise ValueError("nessuno strumento")
    return names, explicit or len(parts) > 1


def parse_commands(line: str) -> list:
    """Interpreta una riga e ritorna una lista di comandi (dizionari). Solleva ValueError con un messaggio leggibile."""
    text = line.strip()
    if text == "":
        raise ValueError("comando vuoto")
    if "=" in text:
        left, _equal, right = text.partition("=")
        right = right.strip()
        parameter = ""
        head, dot, tail = left.strip().rpartition(".")
        if dot != "" and re.fullmatch(r"\d+", tail.strip()) is None and head.strip() != "":
            left, parameter = head, tail.strip()
        names, lenient = _expand_names(left)
        lowered = right.lower()
        if lowered == "pass":
            mode, value, source, factor = "pass", None, "", 1.0
        elif lowered == "home":
            mode, value, source, factor = "home", None, "", 1.0
        elif lowered.startswith("cue "):
            pulled = right[4:].strip()
            factor = 1.0
            if "*" in pulled:
                pulled, _star, multiplier = pulled.partition("*")
                try:
                    factor = float(multiplier.strip().replace(",", "."))
                except ValueError:
                    raise ValueError("moltiplicatore non valido: " + multiplier)
            source = pulled.strip()
            if source == "":
                raise ValueError("manca il numero del cue")
            mode, value = "pull", None
        else:
            try:
                value = _number(right)
            except ValueError:
                raise ValueError("valore non valido: " + right)
            mode, source, factor = "value", "", 1.0
        return [{"kind": "fixture", "fixture": name, "channel": parameter, "value": value, "mode": mode,
                 "source_cue": source, "factor": factor, "lenient": lenient} for name in names]
    try:
        tokens = shlex.split(text)
    except ValueError:
        raise ValueError("virgolette non chiuse")
    head = tokens[0].lower()
    if head in ("cue", "go", "release") and len(tokens) >= 2:
        return [{"kind": "cue", "name": " ".join(tokens[1:]), "on": head != "release"}]
    if head in PLAIN_ACTIONS and len(tokens) == 2:
        try:
            return [{"kind": "plain", "action": head, "value": _number(tokens[1])}]
        except ValueError:
            raise ValueError("valore non valido: " + tokens[1])
    if head == "osc" and len(tokens) >= 2:
        address, arguments = parse_plain_text(" ".join(tokens[1:]))
        return [{"kind": "osc", "address": address, "arguments": arguments}]
    if len(tokens) >= 2:
        target = " ".join(tokens[:-1])
        try:
            value = _number(tokens[-1])
        except ValueError:
            raise ValueError("comando non valido (manca '='?): " + text)
        fixture, dot, channel = target.rpartition(".")
        if dot == "":
            fixture, channel = target, ""
        return [{"kind": "fixture", "fixture": fixture, "channel": channel, "value": value, "mode": "value",
                 "source_cue": "", "factor": 1.0, "lenient": False}]
    raise ValueError("comando non valido: " + text)


def parse_all(lines: list) -> list:
    commands = []
    for line in lines:
        commands.extend(parse_commands(line))
    return commands


def problems(lines: list) -> list:
    """Messaggi di errore (uno per riga non valida), per segnalare il cue Light come rotto."""
    found = []
    for line in lines:
        try:
            parse_commands(line)
        except ValueError as error:
            found.append("%s: %s" % (line.strip(), error))
    return found
