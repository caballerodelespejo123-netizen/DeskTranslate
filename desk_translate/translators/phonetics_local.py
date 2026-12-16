"""Built-in offline rule-based IPA phoneticizer for regular orthographies.

Provides instant IPA fallback when online dictionaries (Wiktionary / Youdao)
are unreachable or do not have an entry for a rare word.
Covers: Classical Latin, Modern/Ancient Greek, German, Korean Hangul,
Japanese Hiragana/Katakana, Quechua, and Classical Nahuatl.
"""

from __future__ import annotations

import unicodedata


# Korean Hangul decomposition tables
_KO_INITIALS = [
    "k", "k͈", "n", "t", "t͈", "ɾ", "m", "p", "p͈", "s", "s͈",
    "", "tɕ", "tɕ͈", "tɕʰ", "kʰ", "tʰ", "pʰ", "h",
]
_KO_MEDIALS = [
    "a", "ɛ", "ja", "jɛ", "ʌ", "e", "jʌ", "je", "o", "wa", "wɛ",
    "ø", "jo", "u", "wʌ", "we", "wi", "ju", "ɯ", "ɰi", "i",
]
_KO_FINALS = [
    "", "k̚", "k̚", "k̚", "n", "n", "n", "t̚", "l", "k̚", "m", "p̚",
    "l", "l", "p̚", "l", "m", "p̚", "p̚", "t̚", "t̚", "ŋ", "t̚",
    "t̚", "k̚", "t̚", "p̚", "t̚",
]

# Japanese Hiragana -> IPA (Katakana is shifted down to Hiragana before lookup)
_JA_DIGRAPHS = {
    "きゃ": "kʲa", "きゅ": "kʲɯ", "きょ": "kʲo",
    "しゃ": "ɕa", "しゅ": "ɕɯ", "しょ": "ɕo",
    "ちゃ": "tɕa", "ちゅ": "tɕɯ", "ちょ": "tɕo",
    "にゃ": "ɲa", "にゅ": "ɲɯ", "にょ": "ɲo",
    "ひゃ": "ça", "ひゅ": "çɯ", "ひょ": "ço",
    "みゃ": "mʲa", "みゅ": "mʲɯ", "みょ": "mʲo",
    "りゃ": "ɾʲa", "りゅ": "ɾʲɯ", "りょ": "ɾʲo",
    "ぎゃ": "ɡʲa", "ぎゅ": "ɡʲɯ", "ぎょ": "ɡʲo",
    "じゃ": "dʑa", "じゅ": "dʑɯ", "じょ": "dʑo",
    "びゃ": "bʲa", "びゅ": "bʲɯ", "びょ": "bʲo",
    "ぴゃ": "pʲa", "ぴゅ": "pʲɯ", "ぴょ": "pʲo",
}
_JA_KANA = {
    "あ": "a", "い": "i", "う": "ɯ", "え": "e", "お": "o",
    "か": "ka", "き": "ki", "く": "kɯ", "け": "ke", "こ": "ko",
    "さ": "sa", "し": "ɕi", "す": "sɯ", "せ": "se", "そ": "so",
    "た": "ta", "ち": "tɕi", "つ": "tsɯ", "て": "te", "と": "to",
    "な": "na", "に": "ɲi", "ぬ": "nɯ", "ね": "ne", "の": "no",
    "は": "ha", "ひ": "çi", "ふ": "ɸɯ", "へ": "he", "ほ": "ho",
    "ま": "ma", "み": "mi", "む": "mɯ", "め": "me", "も": "mo",
    "や": "ja", "ゆ": "jɯ", "よ": "jo",
    "ら": "ɾa", "り": "ɾi", "る": "ɾɯ", "れ": "ɾe", "ろ": "ɾo",
    "わ": "wa", "を": "o", "ん": "ɴ",
    "が": "ɡa", "ぎ": "ɡi", "ぐ": "ɡɯ", "げ": "ɡe", "ご": "ɡo",
    "ざ": "za", "じ": "dʑi", "ず": "zɯ", "ぜ": "ze", "ぞ": "zo",
    "だ": "da", "ぢ": "dʑi", "づ": "zɯ", "で": "de", "ど": "do",
    "ば": "ba", "び": "bi", "ぶ": "bɯ", "べ": "be", "ぼ": "bo",
    "ぱ": "pa", "ぴ": "pi", "ぷ": "pɯ", "ぺ": "pe", "ぽ": "po",
    "っ": "ː", "ー": "ː",
}


def _strip_combining(ch: str) -> str:
    decomposed = unicodedata.normalize("NFD", ch)
    return "".join(c for c in decomposed if unicodedata.category(c) != "Mn")


def _korean_to_ipa(text: str) -> str:
    out: list[str] = []
    has_hangul = False
    for ch in text:
        code = ord(ch)
        if 0xAC00 <= code <= 0xD7A3:
            has_hangul = True
            s_idx = code - 0xAC00
            ini = s_idx // 588
            med = (s_idx % 588) // 28
            fin = s_idx % 28
            out.append(_KO_INITIALS[ini] + _KO_MEDIALS[med] + _KO_FINALS[fin])
        elif ch.isspace():
            out.append(" ")
    return f"/{''.join(out)}/" if has_hangul else ""


def _japanese_kana_to_ipa(text: str) -> str:
    # Convert Katakana to Hiragana
    hira_chars: list[str] = []
    has_kana = False
    for ch in text:
        cp = ord(ch)
        if 0x30A1 <= cp <= 0x30F6:
            hira_chars.append(chr(cp - 0x60))
            has_kana = True
        elif 0x3041 <= cp <= 0x3096 or ch == "ー":
            hira_chars.append(ch)
            has_kana = True
        elif ch.isspace():
            hira_chars.append(" ")
        else:
            # Contains Kanji; cannot reliably phoneticize offline without dictionary
            return ""
    if not has_kana:
        return ""

    s = "".join(hira_chars)
    out: list[str] = []
    i = 0
    while i < len(s):
        if i + 1 < len(s) and s[i : i + 2] in _JA_DIGRAPHS:
            out.append(_JA_DIGRAPHS[s[i : i + 2]])
            i += 2
        elif s[i] in _JA_KANA:
            out.append(_JA_KANA[s[i]])
            i += 1
        elif s[i] == " ":
            out.append(" ")
            i += 1
        else:
            i += 1
    return f"/{''.join(out)}/" if out else ""


def _rules_replace(text: str, rules: list[tuple[str, str]]) -> str:
    s = text.lower()
    out: list[str] = []
    i = 0
    while i < len(s):
        if s[i].isspace():
            out.append(" ")
            i += 1
            continue
        matched = False
        for src, dst in rules:
            if s.startswith(src, i):
                out.append(dst)
                i += len(src)
                matched = True
                break
        if not matched:
            ch = s[i]
            if ch.isalpha():
                out.append(ch)
            i += 1
    res = "".join(out).strip()
    return f"/{res}/" if res else ""


def _latin_to_ipa(text: str) -> str:
    rules = [
        ("ae", "ae̯"), ("oe", "oe̯"), ("au", "au̯"), ("qu", "kʷ"), ("ph", "pʰ"),
        ("th", "tʰ"), ("ch", "kʰ"), ("gn", "ŋn"),
        ("ā", "aː"), ("ē", "eː"), ("ī", "iː"), ("ō", "oː"), ("ū", "uː"),
        ("c", "k"), ("v", "w"), ("j", "j"), ("x", "ks"), ("y", "y"),
    ]
    return _rules_replace(text, rules)


def _greek_to_ipa(text: str, ancient: bool = False) -> str:
    # Normalize polytonic accents for rule lookup
    base = "".join(_strip_combining(ch) for ch in text.lower())
    if ancient:
        rules = [
            ("αι", "ai̯"), ("ει", "eː"), ("οι", "oi̯"), ("ου", "uː"), ("αυ", "au̯"), ("ευ", "eu̯"),
            ("γγ", "ŋɡ"), ("γκ", "ŋk"), ("γξ", "ŋks"), ("γχ", "ŋkʰ"),
            ("α", "a"), ("β", "b"), ("γ", "ɡ"), ("δ", "d"), ("ε", "e"),
            ("ζ", "zd"), ("η", "ɛː"), ("θ", "tʰ"), ("ι", "i"), ("κ", "k"),
            ("λ", "l"), ("μ", "m"), ("ν", "n"), ("ξ", "ks"), ("ο", "o"),
            ("π", "p"), ("ρ", "r"), ("σ", "s"), ("ς", "s"), ("τ", "t"),
            ("υ", "y"), ("φ", "pʰ"), ("χ", "kʰ"), ("ψ", "ps"), ("ω", "ɔː"),
        ]
    else:
        rules = [
            ("αι", "e"), ("ει", "i"), ("οι", "i"), ("ου", "u"), ("μπ", "b"), ("ντ", "d"),
            ("γκ", "ɡ"), ("γγ", "ɡ"), ("τσ", "t͡s"), ("τζ", "d͡z"),
            ("α", "a"), ("β", "v"), ("γ", "ɣ"), ("δ", "ð"), ("ε", "e"),
            ("ζ", "z"), ("η", "i"), ("θ", "θ"), ("ι", "i"), ("κ", "k"),
            ("λ", "l"), ("μ", "m"), ("ν", "n"), ("ξ", "ks"), ("ο", "o"),
            ("π", "p"), ("ρ", "r"), ("σ", "s"), ("ς", "s"), ("τ", "t"),
            ("υ", "i"), ("φ", "f"), ("χ", "x"), ("ψ", "ps"), ("ω", "o"),
        ]
    return _rules_replace(base, rules)


def _german_to_ipa(text: str) -> str:
    rules = [
        ("tsch", "t͡ʃ"), ("sch", "ʃ"), ("ch", "ç"), ("ck", "k"), ("pf", "p͡f"),
        ("ei", "aɪ̯"), ("ai", "aɪ̯"), ("eu", "ɔʏ̯"), ("äu", "ɔʏ̯"), ("ie", "iː"), ("au", "aʊ̯"),
        ("ng", "ŋ"), ("qu", "kv"), ("ß", "s"),
        ("ä", "ɛ"), ("ö", "ø"), ("ü", "y"), ("j", "j"), ("v", "f"), ("w", "v"),
        ("z", "t͡s"), ("r", "ʁ"),
    ]
    return _rules_replace(text, rules)


def _quechua_to_ipa(text: str) -> str:
    rules = [
        ("ch'", "t͡ʃʼ"), ("chh", "t͡ʃʰ"), ("ch", "t͡ʃ"),
        ("k'", "kʼ"), ("kh", "kʰ"), ("p'", "pʼ"), ("ph", "pʰ"),
        ("q'", "qʼ"), ("qh", "qʰ"), ("t'", "tʼ"), ("th", "tʰ"),
        ("ll", "ʎ"), ("sh", "ʃ"), ("ñ", "ɲ"), ("r", "ɾ"),
    ]
    return _rules_replace(text, rules)


def _nahuatl_to_ipa(text: str) -> str:
    rules = [
        ("tl", "t͡ɬ"), ("tz", "t͡s"), ("ch", "t͡ʃ"), ("cu", "kʷ"), ("uc", "kʷ"),
        ("hu", "w"), ("uh", "w"), ("qu", "k"), ("ll", "lː"),
        ("ā", "aː"), ("ē", "eː"), ("ī", "iː"), ("ō", "oː"),
        ("x", "ʃ"), ("z", "s"), ("c", "k"), ("h", "ʔ"),
    ]
    return _rules_replace(text, rules)


def estimate_offline_ipa(text: str, lang_code: str) -> tuple[str, str] | None:
    """Return (label, ipa) if an offline rule-based transcription is available."""
    cleaned = text.strip()
    if not cleaned or len(cleaned) > 60:
        return None

    code = (lang_code or "").lower()
    if code == "ko":
        ipa = _korean_to_ipa(cleaned)
        return ("韩语估算 IPA", ipa) if ipa else None
    if code == "ja":
        ipa = _japanese_kana_to_ipa(cleaned)
        return ("日语假名 IPA", ipa) if ipa else None
    if code == "la":
        ipa = _latin_to_ipa(cleaned)
        return ("古典拉丁音 IPA", ipa) if ipa else None
    if code == "grc":
        ipa = _greek_to_ipa(cleaned, ancient=True)
        return ("古希腊音 IPA", ipa) if ipa else None
    if code == "el":
        ipa = _greek_to_ipa(cleaned, ancient=False)
        return ("现代希腊音 IPA", ipa) if ipa else None
    if code == "de":
        ipa = _german_to_ipa(cleaned)
        return ("德语估算 IPA", ipa) if ipa else None
    if code == "qu":
        ipa = _quechua_to_ipa(cleaned)
        return ("克丘亚语 IPA", ipa) if ipa else None
    if code == "nah":
        ipa = _nahuatl_to_ipa(cleaned)
        return ("纳瓦特尔语 IPA", ipa) if ipa else None
    return None
