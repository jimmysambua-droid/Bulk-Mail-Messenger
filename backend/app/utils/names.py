"""Finds the name to greet someone by in a full name, such as "Juan Carlos" in "Juan Carlos Medina Ríos".

General name parsers keep only the first word and call the rest a middle name. Here, common Spanish
and Portuguese double names stay together. When the first name can't be told, the result is empty,
so a template can fall back to other words instead of greeting someone by a wrong name.
"""

import re
import unicodedata

_TITLES = set("dr dra ing lic licda sr sra srta mr mrs ms miss prof profa arq mtro mtra abg eng engr".split())
_CREDENTIALS = set("jr sr ii iii iv phd msc mba bsc ba bs ms md pe pmp cpa esq ing lic".split())

# The second names that commonly follow each first name, without accents.
_DOUBLE_NAMES = {
    first: set(seconds.split())
    for first, seconds in {
        "ana": "beatriz belen carolina clara cristina gabriela isabel julia karen laura lucia luisa luiza maria milena paola patricia paula rosa sofia teresa victoria",
        "angel": "david eduardo gabriel luis manuel",
        "blanca": "estela rosa",
        "carlos": "alberto alfonso andres antonio arturo augusto daniel david eduardo enrique felipe fernando henrique humberto ivan javier jose julio luis manuel mario miguel roberto",
        "cesar": "augusto",
        "claudia": "marcela patricia",
        "diana": "carolina marcela paola",
        "diego": "alejandro andres armando fernando",
        "edgar": "eduardo",
        "eduardo": "antonio jose luis",
        "francisco": "antonio javier jose",
        "hector": "manuel",
        "hugo": "alberto",
        "jesus": "alberto antonio david eduardo manuel maria",
        "joao": "batista carlos gabriel guilherme henrique lucas marcos miguel paulo pedro victor vitor",
        "jorge": "alberto andres antonio armando eduardo enrique ivan luis mario",
        "jose": "alberto alejandro alfredo andres angel antonio armando arturo augusto carlos daniel david eduardo enrique ernesto felipe fernando francisco gabriel gregorio guadalupe ignacio javier joaquin juan julian leonardo luis luiz manuel maria mario miguel pablo pedro rafael ramon raul ricardo roberto tomas vicente",
        "juan": "alberto alejandro andres angel antonio bautista camilo carlos cruz daniel david diego esteban felipe fernando francisco gabriel guillermo ignacio javier jose luis manuel maria martin mateo miguel nicolas pablo pedro ramon sebastian vicente",
        "julio": "alberto cesar enrique",
        "laura": "camila cristina daniela isabel marcela sofia valentina",
        "luis": "alberto alejandro alfonso alfredo andres angel antonio armando arturo carlos daniel david eduardo enrique ernesto felipe fernando francisco gabriel gerardo guillermo gustavo javier jose manuel mario miguel pablo rafael ricardo roberto",
        "luiz": "antonio carlos eduardo felipe fernando gustavo henrique otavio paulo",
        "luz": "adriana elena maria marina",
        "marco": "antonio aurelio tulio",
        "marcos": "antonio paulo vinicius",
        "maria": "alejandra angelica antonia beatriz belen camila carolina cecilia celeste clara cristina daniela dolores eduarda elena elisa esther eugenia fernanda florencia gabriela guadalupe helena ines isabel jose julia laura lucia luisa luiza magdalena mercedes paula paz pia pilar rosa soledad sofia susana teresa valentina veronica victoria virginia",
        "mario": "alberto andres",
        "martha": "cecilia lucia",
        "miguel": "angel antonio",
        "nestor": "fabian",
        "oscar": "alberto andres eduardo mauricio",
        "paula": "andrea",
        "paulo": "cesar henrique roberto sergio",
        "pedro": "antonio henrique jose lucas luis pablo paulo",
        "rosa": "elena isabel maria",
        "sandra": "milena patricia",
        "santiago": "andres",
        "sergio": "andres",
        "victor": "alfonso hugo manuel",
    }.items()
}
_DOUBLE_NAMES["ma"] = _DOUBLE_NAMES["maria"]
_LONG_NAMES = [
    tuple(name.split())
    for name in (
        "maria de los angeles", "maria de la luz", "maria de la paz", "maria de lourdes", "maria de jesus", "maria de guadalupe",
        "maria del carmen", "maria del mar", "maria del pilar", "maria del rosario", "maria del rocio", "maria del socorro",
        "juan de dios", "jose de jesus", "luz del carmen", "flor de maria",
    )
]
# Second names that are also common surnames. "Juan Martín" alone is a first name and a surname.
_ALSO_SURNAMES = set("bautista cruz martin mateo miguel nicolas pablo ramon tomas vicente gregorio julian joaquin paz".split())
_PARTICLES = {"de", "del", "la", "los"}
_KNOWN = set(_DOUBLE_NAMES).union(*_DOUBLE_NAMES.values()) - {"ma"}


def _key(word: str) -> str:
    """Lower case, without accents or punctuation."""
    return "".join(char for char in unicodedata.normalize("NFD", word.casefold()) if char.isalpha())


def _clean(word: str) -> str:
    """Drops emoji, digits and stray symbols around or inside a word."""
    return "".join(char for char in word if char.isalpha() or unicodedata.category(char).startswith("M") or char in ".'’-").strip("'’-")


def _is_initial(word: str) -> bool:
    return len(_key(word)) == 1 or re.fullmatch(r"(?:\w\.)+\w?", word) is not None


def _capitalize(word: str) -> str:
    if _key(word) in _PARTICLES:
        return word.lower()
    return re.sub(r"[^\W\d_]+", lambda part: part[0].capitalize(), word)


def _given_part(text: str) -> str:
    """Handles "Medina Ríos, Juan Carlos" and "Juan Medina, PhD"."""
    before, _, after = text.partition(",")
    if not after.strip():
        return before
    first, second = before.split(), after.split()
    if not first:
        return after
    if _key(second[0]) in _CREDENTIALS:
        return before
    if len(first) == 1 or _key(second[0]) in _KNOWN:
        return after
    return before if _key(first[0]) in _KNOWN else ""


def first_name(full_name: str) -> str:
    text = unicodedata.normalize("NFC", full_name)
    if "@" in text:
        return ""
    # Nicknames in brackets or quotes, and job titles after a separator, aren't part of the name.
    text = re.sub(r"\([^)]*\)|\[[^\]]*\]|[\"“”][^\"“”]*[\"“”]", " ", text)
    text = re.split(r"[|/•·]|\s[-–—]\s", text.strip())[0]
    words = [word for word in map(_clean, _given_part(text).split()) if _key(word)]
    while len(words) > 1 and _key(words[0]) in _TITLES:
        words.pop(0)
    if not words:
        return ""
    if len("".join(words)) > 3 and all(word.isupper() or word.islower() for word in words):
        words = [_capitalize(word) for word in words]

    keys = tuple(map(_key, words))
    for name in _LONG_NAMES:
        if keys[: len(name)] == name:
            return " ".join(words[: len(name)])
    if len(words) > 1 and keys[1] in _DOUBLE_NAMES.get(keys[0], ()) and (len(words) > 2 or keys[1] not in _ALSO_SURNAMES):
        return " ".join(words[:2])
    if _is_initial(words[0]) or words[0].casefold() == "ma.":
        # "J. Carlos Medina" goes by Carlos, but "J. Medina" doesn't say.
        return words[1] if len(words) > 2 and keys[1] in _KNOWN else ""
    return words[0].rstrip(".")
