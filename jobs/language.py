import re

# Службові слова, характерні саме для цієї мови (спільні на кшталт "in", "de", "a" прибрані)
STOPWORDS = {
    "en": {"the", "and", "you", "with", "our", "are", "will", "your", "this", "that", "have", "from", "we", "of", "for"},
    "de": {"und", "die", "der", "das", "mit", "für", "sie", "wir", "ist", "ein", "eine", "zu", "auf", "bei", "von", "dich", "deine", "ihre"},
    "fr": {"le", "la", "les", "et", "des", "une", "vous", "nous", "pour", "avec", "est", "dans", "du"},
    "es": {"el", "los", "las", "y", "una", "para", "con", "por", "que", "nuestro", "del"},
    "it": {"il", "gli", "della", "per", "con", "una", "che", "sono", "nel", "siamo"},
    "nl": {"het", "een", "van", "voor", "wij", "jij", "je", "zijn", "bij", "ons", "onze"},
    "pl": {"się", "jest", "oraz", "dla", "jak", "nasz", "który", "które", "będziesz", "w", "z"},
    "cs": {"pro", "jsme", "nebo", "také", "při", "který", "naše", "budeš", "jsou"},
    "sk": {"pre", "sme", "alebo", "tiež", "pri", "ktorý", "naša", "budeš", "sú", "sa"},
}

LANGUAGE_CHOICES = [
    ("en", "English"), ("de", "German"), ("fr", "French"), ("es", "Spanish"), ("it", "Italian"),
    ("nl", "Dutch"), ("pl", "Polish"), ("cs", "Czech"), ("sk", "Slovak"),
]

WORD = re.compile(r"[^\W\d_]+")
MIN_HITS = 3


def detect_language(text, max_words=300):
    words = WORD.findall((text or "").lower())[:max_words]
    if not words:
        return ""

    scores = {code: sum(word in vocab for word in words) for code, vocab in STOPWORDS.items()}
    best = max(scores, key=scores.get)
    return best if scores[best] >= MIN_HITS else ""