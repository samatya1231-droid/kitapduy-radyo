"""A response belongs to a pair of spoken turns. Keep the acting cues out of the text."""
import re
import unicodedata

# Natural reply gaps in milliseconds. Explicit pauses and actual breathing take precedence.
RESPONSES = {
    "urgent": (175, "Son heceyi duyar duymaz karşılık ver. İlk sözü net, devamını tek nefeste söyle."),
    "interrupt": (190, "Yarım kalan düşünceyi yakala. İlk sözü tereddütsüz, devamını ölçülü söyle."),
    "certain": (235, "Soruyu bekliyordun. İlk cevabı hemen ver, ayrıntıya geçerken rahatla."),
    "follow_up": (305, "Son duyduğun ayrıntının peşinden git. Soruyu doğrudan ona sor."),
    "answer": (330, "Soruyu içinde tart. Cevabı bulduğun anda doğal bir nefesle başla."),
    "hesitant": (485, "Kararını orada ver. Kısa bir es bırak, sözü bulunca toparlan. Ek ses çıkarma."),
    "reluctant": (450, "Söylemekte zorlandığın ilk sözden sonra doğal bir nefes alıp devam et."),
    "reply": (365, "Karşındakinin son sözünü dinle. Kendi konuşma ritminle karşılık ver."),
}


def plain(value):
    value = unicodedata.normalize("NFD", (value or "").casefold().replace("ı", "i"))
    return " ".join(re.findall("[a-z0-9]+", "".join(c for c in value if not unicodedata.combining(c))))


def classify(previous, line):
    last = previous["text"].rstrip(' ”»"\t\n')
    text = plain(line["text"])
    cue = plain(line.get("direction", ""))
    if re.search(r"\b(?:duraksay\w*|karar verem\w*|tereddut\w*|kararsiz\w*|dusunerek|cekine\w*|"
                 r"cevap vermeden once|bir an bekle|sozu ara)\b", cue) or re.match(
                     r"(?:bilmem|belki|sanirim|galiba|emin degilim|yani|sey)\b", text):
        return "hesitant"
    if re.search(r"\b(?:mahcup|itiraf et|utanarak|guclukle|istemeyerek)\b", cue):
        return "reluctant"
    if re.match(r"(?:cabuk|kos|dur|dikkat|hemen|yapma|acele et|bekle|sus|cekil)\b", text):
        return "urgent"
    if last.endswith(("…", "...", "—")):
        return "interrupt"
    if last.endswith("?"):
        if re.match(r"(?:evet|hayir|elbette|kesinlikle|aynen|tabii|dogru|hic|asla)\b", text):
            return "certain"
        return "answer"
    if line["text"].rstrip(' ”»"\t\n').endswith("?"):
        return "follow_up"
    return "reply"


def may_pause(line):
    return (line["text"].rstrip().endswith(("…", "...")) or
            re.search(r"\b(?:soluklan|nefes\w*|durak\w*|tereddut\w*|suskun\w*|bekle|kararsiz\w*|"
                      r"uzun es|kisa bir es)\b", plain(line.get("direction", ""))) is not None)
