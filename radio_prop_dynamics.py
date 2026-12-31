"""Resolve weight per object and effort per gesture before finding a quiet contact."""
import re

import numpy as np

from radio_score import SR

WEIGHTS = {"light": "Hafif", "medium": "Orta ağırlıkta", "heavy": "Ağır"}
FORCES = {"gentle": "Usulca", "normal": "Doğal", "firm": "Sertçe"}
_PAPER = {"letter", "sheet", "newspaper", "ticket"}
_BOOKS = {"book", "notebook"}
_SOFT = (r"usulca|usul usul|nazikce|yavasca|yavas yavas|agir agir|sessizce|hafifce|"
         r"incitmeden|dikkatle|dikkatlice|ozenle|yumusakca|parmak uclariyla|"
         r"ses cikarmadan|ses cikarmamak icin|uyandirmamak icin")
_HARD = (r"sertce|hisimla|hizla|ofkeyle|ofke ile|sinirle|hincla|hirsla|kizginlikla|"
         r"(?:var|butun|tum) gucu(?:yle|mle|nle)|kuvvetle|sert bir hareketle|"
         r"guclu bir hareketle|carpar(?:ak|casina)")
_EFFORT = re.compile(rf"\b(?:(?P<gentle>{_SOFT})|(?P<firm>{_HARD}))\b")
_MASS = re.compile(r"\b(?P<word>agir|hafif|kucuk|iri|minik|kocaman|kalin(?: ciltli)?|"
                   r"ince(?:cik)?|tek|bos|(?:ici )?dolu|bir deste|demir|buyuk)$")


def default_weight(item):
    return "light" if item in _PAPER else "medium"


def _weight(item, adjective):
    if adjective in ("agir", "iri", "kocaman", "buyuk", "demir"):
        return "heavy"
    if adjective in ("minik", "kucuk", "hafif"):
        return "light"
    if item in _BOOKS | _PAPER:
        if adjective.startswith("kalin") or adjective == "bir deste":
            return "heavy"
        if adjective.startswith("ince") or adjective == "tek":
            return "light"
    if item in ("cup", "glass"):
        if adjective.endswith("dolu"):
            return "heavy"
        if adjective == "bos":
            return "light"
    if item == "keys" and adjective == "tek":
        return "light"


def modifiers(item, noun, prefix, bridge):
    """Only consume modifiers next to this noun or between it and its verb."""
    weight = "heavy" if noun.startswith(("anahtar demet", "anahtar deste")) else None
    head = prefix.strip()
    # 'Ağır ağır' describes the movement, not the weight of the object.
    if not head.endswith("agir agir") and (match := _MASS.search(head)):
        if value := _weight(item, match["word"]):
            weight, head = value, head[:match.start()].rstrip()
    efforts = [m.lastgroup for m in _EFFORT.finditer(bridge)]
    bridge = " ".join(_EFFORT.sub(" ", bridge).split())
    last = next((m for m in _EFFORT.finditer(head) if m.end() == len(head)), None)
    if last:
        efforts.insert(0, last.lastgroup)
        head = head[:last.start()].rstrip()
    # A physical restraint ("öfkeyle ... usulca koydum") takes precedence
    # over an emotion. Never infer an impact from vocal delivery alone.
    force = "gentle" if "gentle" in efforts else "firm" if efforts else None
    return head, bridge, weight, force


def shape(sample, item, action, weight, force):
    """Keep the recorder's contact time. Vary damping, body and attack independently."""
    mass = {"light": -1, "medium": 0, "heavy": 1}
    delta = mass[weight]-mass[default_weight(item)]
    # The weight of a book does not transfer to a single page.
    if action == "turn":
        delta = 0
    if not delta and force == "normal":
        return sample
    x = sample.astype(np.float64)
    hit = int(np.argmax(np.abs(x)))
    t = (np.arange(len(x))-hit)/SR
    paper = item in _PAPER or action in ("turn", "fold")
    impact = action in ("set", "close") and not paper
    if delta:
        # Heavier covers have a longer low thud, while thin objects retain
        # more of the initial high-frequency rustle. Do not detune metal.
        body = np.convolve(x, np.hanning(31)/15, mode="same")
        amount = delta * (.20 if paper else .55 if impact else .36)
        x += amount * body
        if item in _BOOKS and impact:
            x = np.interp(hit+t*SR*(1-.095*delta), np.arange(len(x)), x, left=0., right=0.)
        x *= 10**((1.1 if paper else 1.6)*delta/20)
    if force != "normal":
        # The attack is short. A hand that holds on damps the settling tail;
        # a firm release lets metal vibrate, without replaying the impact.
        band = np.convolve(x, np.hanning(7)/3, mode="same")
        attack = np.exp(-np.abs(t)/.048)
        if force == "gentle":
            x = (.52*x+.48*band) * (.68-.10*attack)
            if impact:
                x *= .43+.57*np.exp(-np.maximum(t,0.)/.097)
        else:
            x += .16*(x-band)
            x *= (1.09+.10*attack) if paper else (1.17+.26*attack)
    # Keep headroom for the dialogue and any simultaneous room return.
    peaks = abs(x) > .23
    x[peaks] = np.sign(x[peaks]) * (.23+.09*np.tanh((abs(x[peaks])-.23)/.09))
    return x.astype(np.float32)
