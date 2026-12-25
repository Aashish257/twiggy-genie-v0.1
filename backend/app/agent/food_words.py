"""Reads allergies and diets from the user's own words, without the language model.

Mistakes here must fall on the safe side. A named allergy that the catalog does not record, or one
that is mentioned but not named, comes back as unverified, and that blocks ordering.
"""

import re
from collections.abc import Iterable
from difflib import get_close_matches

from app.domain import UNNAMED_ALLERGY

_WORDS = {
    "dairy": (
        "dairy", "dairy products", "milk", "lactose", "cheese", "paneer", "butter", "ghee",
        "cream", "curd", "yogurt", "yoghurt", "doodh",
    ),
    "egg": ("egg", "eggs", "anda", "ande"),
    "gluten": ("gluten", "wheat", "maida", "atta"),
    "peanut": (
        "peanut", "peanuts", "groundnut", "groundnuts", "moongphali", "mungfali", "monkey nuts",
    ),
    "shellfish": (
        "shellfish", "crustacean", "crustaceans", "prawn", "prawns", "shrimp", "shrimps", "crab", "crabs", "lobster", "jhinga",
    ),
    "soy": ("soy", "soya", "tofu"),
    "tree_nut": (
        "tree nut", "tree nuts", "cashew", "cashews", "almond", "almonds", "walnut", "walnuts",
        "pistachio", "pistachios", "pista", "hazelnut", "hazelnuts", "kaju", "badam", "akhrot",
        "dry fruit", "dry fruits",
    ),
}  # fmt: skip
MEANINGS = {word: (name,) for name, words in _WORDS.items() for word in words}
MEANINGS |= {word: ("peanut", "tree_nut") for word in ("nut", "nuts")}
# Ingredients that are also ordinary dish words. "No butter" is a wish, not an allergy, so these
# count only where an allergy or "can't eat" is stated.
_KITCHEN = {
    "cheese", "paneer", "butter", "ghee", "cream", "curd", "yogurt", "yoghurt", "doodh", "maida",
    "atta", "tofu", "anda", "ande",
}  # fmt: skip
LABELS = {"tree_nut": "tree nuts", "peanut": "peanuts"}


def label(name: str) -> str:
    return LABELS.get(name, name)


def labels(names: list[str] | tuple[str, ...] | set[str]) -> str:
    """For people: "dairy and tree nuts"."""
    words = [label(name) for name in sorted(names)]
    return " and ".join(filter(None, [", ".join(words[:-1]), *words[-1:]]))


def _any(words: object) -> str:
    return "(?:" + "|".join(sorted(words, key=len, reverse=True)) + ")"


_WORD = _any(MEANINGS)
_PLAIN_WORD = _any(MEANINGS.keys() - _KITCHEN)
_JOIN = r"(?:(?:\s*,\s*|\s+)(?:(?:and|or|nor|aur|ya)\s+)?(?:no\s+|any\s+)?)"
_LIST = rf"{_WORD}\b(?:{_JOIN}{_WORD}\b)*"
_PLAIN_LIST = rf"{_PLAIN_WORD}\b(?:{_JOIN}{_PLAIN_WORD}\b)*"
# After "can't have eggs", but not in "I don't have egg biryani"
_END = (
    r"(?=\s*(?:$|[.,!?;:]|\b(?:and|or|but|so|please|in|for|because|at|today|now|either|is|with|as"
    r"|due|since|anymore|products?|stuff|things?|items?|either|too|here|thanks)\b))"
)
_CANNOT = (
    r"(?:can t|cant|cannot|can not|could not|couldn t|must not|mustn t|should not|shouldn t"
    r"|won t|will not|doesn t|doesnt|does not|don t|dont|do not|never|not allowed to"
    r"|not supposed to|unable to|not able to|stopped|nothing)"
)
_NOT_THE_MENU = r"(?<!you )(?<!they )(?<!u )"

_ALLERGY = r"al+[ea]?r+[gj]\w*"  # also "alergic" and "allerjic"
_HEALTH = re.compile(
    rf"\b(?:{_ALLERGY}|\w*intoleran\w*|hives|anaphyla\w*|epi ?pen|c(?:o?)eliac|rash(?:es)?|swell\w*"
    r"|react(?:s|ed|ion|ions)?|sensitiv\w+|break(?:s)? out|itch\w*"
    r"|(?:makes?|made|gives?|gave|upsets?|kills?|killed|hurts?|disagrees? with)\s+(?:me|him|her|them|us|my)"
    r"|(?:is|are) (?:bad|dangerous|deadly|poison|off limits) (?:for|to)?)\b"
)
# "I am not allergic to nuts" says there is no rule. "Not only allergic to nuts" does not.
_NO_ALLERGY = re.compile(
    rf"\b(?:not|never|no longer|isn t|aren t|nobody(?: here)? is|no one(?: here)? is)\s+"
    rf"(?!only|just|sure)(?:actually |really |even )?{_ALLERGY}(?:\s+to\s+[^,;!?.]*)?"
    rf"|\b(?:no|any|zero)\s+(?:known |food |other )?{_ALLERGY}"
    rf"|\bkoi (?:\w+ )?{_ALLERGY}(?: \w+){{0,3}}? (?:nahi|nahin|nai|nhi)\b(?! (?:to|toh)\b)"
)
_ALLERGIC_TO = re.compile(
    rf"\b(?:{_ALLERGY}|intolerant|sensitive|(?:bad |severe )?reactions?|reacts?(?: badly)?)"
    r"\s*(?:reactions?\s+)?(?:to|towards|from|:)\s+(?P<what>[^!?;]*)"
)
_NAMED_ALLERGY = re.compile(
    rf"\b(?P<what>\w+(?:\s+\w+)?)[\s-]+(?:{_ALLERGY}|intolerant|intolerance)\b"
)
_RULES = (
    re.compile(
        r"(?<!not )\b(?:no|without|avoid(?:s|ing)?|exclud(?:e|ing)|free of|free from|skip"
        rf"|stay(?:s|ing)? away from|keep(?:s)? away from)\s+(?:any\s+|the\s+|all\s+)?(?P<list>{_PLAIN_LIST})"
    ),
    re.compile(
        rf"{_NOT_THE_MENU}\b{_CANNOT}\s+(?:\w+\s+){{0,2}}?"
        r"(?:eat|have|take|tolerate|digest|touch|consume|handle|stand|do|like|want)\s+"
        rf"(?:any\s+|the\s+|anything with\s+|food with\s+|things with\s+)?(?P<list>{_LIST}){_END}"
    ),
    re.compile(rf"\b(?P<list>{_PLAIN_WORD})[\s-]*free\b"),
    re.compile(rf"\b(?P<list>{_LIST})\s+(?:nahi|nahin|mat|nai)\b(?!\s+(?:mil|hai kya))"),  # not "do you have none?"
    # "Unko doodh ki koi cheez nahi chalti", "anda mana hai", "nuts se parhez hai"
    re.compile(
        rf"\b(?P<list>{_LIST})\s+(?:\w+\s+){{0,4}}?(?:nahi|nahin|nai|nhi)\s+(?:chal\w*|kha\w*|le (?:sak|pa)\w*|lete|leti|leta|pee\w*|pi (?:sak|pa)\w*|pach\w*|jam\w*|suit)"
        rf"|\b(?P<list2>{_LIST})\s+(?:se\s+|ki\s+|ka\s+|wali cheez\w*\s+)?(?:(?:dono |sab |bilkul |ab )?(?:band|bandh)(?= (?:hai|hain|h|kar|ho))|parhez|perhez|mana|manaa|allowed nahi|not allowed|dikkat|takleef)\b"
    ),
)  # fmt: skip

# Said right after "allergic to", these do not name an allergy
_VAGUE = {
    "it", "this", "that", "these", "those", "them", "something", "some", "certain", "things",
    "thing", "stuff", "few", "many", "lots", "several", "food", "foods", "ingredients", "a", "an",
}  # fmt: skip
_NOTHING = {"nothing", "anything", "none", "nobody"}
_SKIPPED = {
    "any", "all", "the", "most", "raw", "fresh", "kinds", "kind", "types", "type", "of", "both",
    "also", "like", "products",
}  # fmt: skip
_STOP = {
    "so", "but", "can", "could", "what", "is", "are", "please", "pls", "who", "which", "if", "in",
    "at", "today", "by", "get", "give", "order", "i", "we", "you", "he", "she", "would", "and", "or",
    "nor", "because", "though", "yet", "show", "find", "want", "need", "with", "for", "though",
    "just", "then", "will", "make", "add", "too", "not", "am", "m", "s", "re", "has", "have", "do",
    "does", "how", "any", "aur", "hai", "hoon", "se", "btw", "though", "now", "suggest", "send",
}  # fmt: skip
# Before "allergy", these describe it and do not name it
_DESCRIBES = _VAGUE | _STOP | _SKIPPED | {
    "my", "his", "her", "their", "our", "your", "no", "severe", "bad", "serious", "mild", "strong",
    "life", "threatening", "terrible", "nasty", "same", "known", "other", "about", "from", "having",
    "had", "got", "new", "as", "to", "on", "regarding", "despite", "ignore", "given", "important",
    "know", "knows", "remember", "mind", "mention", "mentioned", "told", "said", "see", "check", "considering", "without", "food",
    "someone", "people", "anyone", "user", "person", "friend", "wife", "husband", "son", "daughter",
    "mother", "father", "mom", "mum", "dad", "kid", "child", "kids", "children", "niece", "nephew",
    "koi", "kisi", "kuch", "mujhe", "hume", "humein", "mere", "meri", "mera", "ko", "ki", "ka", "ke",
    "girl", "boy", "uncle", "aunt", "cousin", "brother", "sister", "guest", "guests", "colleague", "be", "gets", "there", "sir", "note", "deadly",
}  # fmt: skip
# Food rules that the catalog has no data about
_UNLISTED = re.compile(
    r"\b(?:only (?:eat|have|want) (?P<only>halal|kosher)|(?:must|has to|needs? to) be (?P<must>halal|kosher)"
    r"|(?:(?:can t|cannot|can not|don t|do not|doesn t|does not|never) (?:eat|have|touch)|no) "
    r"(?P<no>pork|beef|sesame|til|mustard|fish|seafood|celery|coconut|mushrooms?|msg))\b"
)
UNNAMED = UNNAMED_ALLERGY

_DIET = re.compile(
    r"\b(?:(?:i am|i m|im|we are|we re|strictly|purely|pure)\s+(?:an?\s+)?(?:strict\s+|pure\s+)?"
    r"(veg|vegetarian|vegetarians|jain|jains|eggetarian|eggetarians|vegan|vegans)"
    r"|(vegan|vegetarian|jain) (?:january|month|week|diet|now|these days)"
    r"|(vegetarian|jain|eggetarian|vegan)\s+(?:food|meal|lunch|dinner|breakfast|snack|options?))\b"
)
_SOMEBODYS_DIET = re.compile(
    r"\b(?:he|she|they|who|wife|husband|son|daughter|mother|father|mom|mum|dad|friend|guest|guests"
    r"|kid|kids|brother|sister|boss|colleague|partner|parents|grandma|grandpa|roommate|family)\s+"
    r"(?:is|s|are|re|has become|turned|went)\s+(?:an?\s+|now\s+|also\s+)?(?:strict(?:ly)?\s+|pure\s+)?"
    rf"(veg|vegetarian|vegetarians|jain|eggetarian|vegan){_END}"
)
_NO_MEAT = re.compile(
    rf"{_NOT_THE_MENU}\b{_CANNOT}\s+(?:eat|have|touch)\s+(?:any\s+)?(?:meat|non ?veg|non vegetarian)\b"
    r"|\bno (?:meat|non ?veg)\b(?! (?:options?|dish|biryani|on|in|available))"
)


def normalized(message: str) -> str:
    return re.sub(r"[’'`]", " ", message.lower())


def only_kitchen_words(text: str) -> bool:
    """Whether allergens are named, and each is also an ordinary ingredient, such as butter."""
    words = re.findall(rf"\b{_WORD}\b", text)
    return bool(words) and all(word in _KITCHEN for word in words)


def words_in(text: str) -> set[str]:
    """Every allergen whose name appears, whatever is said about it."""
    return {name for word in re.findall(rf"\b{_WORD}\b", text) for name in MEANINGS[word]}


def _item(chunk: str) -> tuple[set[str], str | None]:
    """What one item after "allergic to" means: known allergens, or an unverified name."""
    words = chunk.split()
    while words and words[0] in _SKIPPED:
        words.pop(0)
    kept = []
    for word in words:
        if word in _STOP:
            break
        kept.append(word)
    if not kept:
        return set(), None
    known = words_in(" ".join(kept))
    if known:
        return known, "fish" if "seafood" in kept else None
    if kept[0] == "seafood":
        return {"shellfish"}, "fish"
    if kept[0] in _NOTHING:
        return set(), None
    if kept[0] in _VAGUE:
        return set(), UNNAMED
    close = get_close_matches(kept[0], [w for w in MEANINGS if " " not in w and len(w) > 3], 1, 0.8)
    if close:
        return set(MEANINGS[close[0]]), None
    name = re.sub(r"[^\w '-]|_", "", " ".join(kept[:2])).strip(" '-")[:40]
    return set(), name if re.match(r"[^\W\d_]", name) else UNNAMED


def _after_allergic_to(text: str) -> tuple[set[str], set[str]]:
    known, unverified = set(), set()
    parts = re.split(r"(\s*,\s*(?:and\s+|or\s+)?|\s+(?:and|or|nor|aur|as well as|plus|&)\s+|\.)", text)
    for index in range(0, len(parts), 2):
        chunk, joint = parts[index].strip(), parts[index - 1] if index else ""
        if index and "." in joint:
            break
        # Later items must clearly be food: a known allergen, or a single unknown word after "and".
        later = words_in(" ".join(chunk.split()[:3]))
        single = len(chunk.split()) == 1 and "," not in joint and chunk not in _STOP | _DESCRIBES
        single = single and not re.match(r"veg|jain|hungry|vegan|diabetic|pregnant", chunk)
        if index and not later and not single:
            break
        allergens, name = _item(chunk)
        known |= allergens
        if name:
            unverified.add(name)
    return known, unverified


def allergies_in(message: str) -> tuple[set[str], set[str]]:
    """The allergens to avoid from now on, and stated allergies that cannot be checked."""
    text = _NO_ALLERGY.sub(" ", normalized(message))
    known, unverified = set(), set()
    for match in _ALLERGIC_TO.finditer(text):
        allergens, names = _after_allergic_to(match["what"])
        known |= allergens
        unverified |= names
    for match in _NAMED_ALLERGY.finditer(text):
        named = [word for word in match["what"].split() if word not in _DESCRIBES]
        if found := words_in(match["what"]):
            known |= found
        elif match[0].endswith("ic"):
            continue  # "My niece is allergic": who, not what
        elif named and not re.search(_ALLERGY, match["what"]):
            allergens, name = _item(named[-1])
            known |= allergens
            unverified |= {name} if name else set()
    for rule in _RULES:
        for match in rule.finditer(text):
            known |= words_in(" ".join(filter(None, match.groupdict().values())))
    if re.search(r"\bc(?:o?)eliac", text):
        known.add("gluten")
    for match in _UNLISTED.finditer(text):
        name = match["only"] or match["must"] or match["no"]
        if name == "seafood":
            known.add("shellfish")
        unverified.add("fish" if name == "seafood" else name)

    if not known and not unverified:
        # "Peanuts give me a rash": the allergen is near the health word, in any order.
        for sentence in re.split(r"[.!?\n]+", text):
            if not _HEALTH.search(sentence):
                continue
            clauses = [c for c in re.split(r"[,;]|\b(?:so|but|then|please)\b", sentence)]
            near = [words_in(clause) for clause in clauses if _HEALTH.search(clause)]
            known |= set().union(*near) or words_in(sentence)
    if _DIET_VEGAN.search(text):
        known |= {"dairy", "egg"}
    return known, unverified


_DIET_VEGAN = re.compile(rf"(?:{_DIET.pattern}|{_SOMEBODYS_DIET.pattern})(?<=vegan)|\bvegan (?:food|meal|options?|january|month|week|diet|now|these days)")
_UNNAMED_ALLERGY = re.compile(
    r"\b(?:have|has|got|with|having)\s+(?:an?\s+|some\s+|many\s+|several\s+|severe\s+|serious\s+|bad\s+"
    rf"|multiple\s+|lots of\s+|food\s+|other\s+)*{_ALLERGY}|\b(?:is|am|are|m|s|re)\s+(?:very |highly |severely )?{_ALLERGY}"
)


def mentions_unnamed_allergy(message: str) -> bool:
    """An allergy is stated, but not what it is to."""
    return _UNNAMED_ALLERGY.search(_NO_ALLERGY.sub(" ", normalized(message))) is not None


def diet_in(message: str) -> str | None:
    text = normalized(message)
    match = _DIET.search(text) or _SOMEBODYS_DIET.search(text)
    if match:
        word = next(filter(None, match.groups()))
        return {"veg": "veg", "jai": "jain", "egg": "eggetarian"}[word[:3]]
    return "eggetarian" if _NO_MEAT.search(text) else None


# Questions about what is in a dish

_ASKS = re.compile(
    rf"\b(?:contain\w*|ingredients?|allergens?|{_ALLERGY}|made (?:with|of|from)|what s in|what is in"
    rf"|safe|{_PLAIN_WORD}[\s-]*free|(?:any|has|have|there|got|with)\s+(?:\w+\s+)?{_WORD}"
    rf"|(?:mein|me|main|isme|isme[in]+|usme|usmein|inme|inmein) (?:\w+ ){{0,2}}?{_WORD}\b[^?]{{0,25}}\b(?:hai|hota|hoga|hoti|h|dalte|daalte)|{_WORD}\s+(?:in|inside)\s+(?:it|this|that|there|them|these|the|my|your|our)|suitable|(?:can|could|should|may) "
    r"(?:\w+\s+){1,4}(?:eat|have) (?:it|this|that|these)|ok(?:ay)? for|fine for)\b"
)
_THIS = re.compile(
    r"\b(?:it|this|that|these|those|them|they|one|ones|isme|ismein|usme|usmein|inme|inmein|the (?:dish|food|order|cart|meal)|my (?:order"
    r"|cart|food|dish|meal)|i (?:just |have )?ordered)\b"
)
# With an allergy known, "so I can eat all of them?" asks about it without naming it.
_RELIES = re.compile(
    r"\b(?:guarantee|promise|swear|can (?:i|we|he|she|they|you) (?:really |still |safely )?eat|hurt"
    r"|100 ?%|are you (?:sure|certain))\b|\b(?:i|we|he|she|they) can (?:\w+ )?eat\b.*\?"
)
# The same, but only in a question: "is any of these bad for her?", "which should he avoid?"
_WHO = r"(?:me|us|him|her|them|someone|anyone|(?:my|our|his|her|the) \w+)"
_ASKS_IF_BAD = re.compile(
    rf"\b(?:bad|good|ok|okay|fine|right|all ?right|alright|dangerous|risky|harmful|trouble|wrong|off limits"
    rf"|(?:a )?(?:problem|risk)|suitable|safe|work|works) (?:for|with|to) {_WHO}\b"
    r"|\b(?:is|are|s) (?:any(?:thing| one)?|some|all|either|both|none|it|this|that|these|those|they|one)\b"
    r"[^?]{0,30}\b(?:bad|dangerous|risky|harmful|a (?:problem|risk)|off limits|ok|okay|fine|all ?right|alright)\W*(?:\?|$)"
    r"|\b(?:should|must|need to|has to|have to|can|could|may) (?:i|we|he|she|they|you|(?:my|our) \w+)?\s?(?:not |never )?"
    r"(?:avoid|skip|worry|stay away|watch out|be careful|leave out)\b"
    r"|\b(?:which|what|any|anything|something)\b[^?]{0,40}\b(?:(?:can|could|may|should|can t|cannot|shouldn t)"
    r" (?:he|she|they|(?:my|our) \w+) (?:not )?(?:eat|have|avoid|skip)|(?:he|she|they|(?:my|our) \w+) "
    r"(?:can|could|may|should|can t|cannot|shouldn t) (?:not )?(?:eat|have|avoid|skip))\b"
    r"|\b(?:can|could|may) (?:he|she|they|(?:my|our) \w+) (?:\w+ )?have\b"
    rf"|\b(?:harm|affect|trigger|upset|make {_WHO} (?:sick|ill|react)|set {_WHO} off|agree with)\b"
)
_ORDERED = re.compile(r"\b(?:ordered|my (?:last |latest )?order)\b")


def is_question(message: str) -> bool:
    text = normalized(message)
    return "?" in text or bool(
        re.match(
            r"\s*(?:(?:and|ok|okay|but|so|wait|hey|hi|genie)[\s,]+)*(?:does|do(?= (?:you|u|we|they|i|any|the|these|those|your|restaurants?)\b)|is|are|can|could|will"
            r"|would|has|have|what|which|any(?! (?:one|of|will|works|is fine|\w+ (?:up ?to|under|below|from|will|is fine))\b)|should|whats)\b",
            text,
        )
        or re.search(r"\b(?:hai|hain|h|hoga|hogi|hota|hoti|milega|milegi|milta) (?:kya|kia)\b|\b(?:kya|hai na)\W*$", text)
    )


def asks_about_order(message: str) -> bool:
    return _ORDERED.search(normalized(message)) is not None


def asks_about_contents(message: str) -> bool:
    return is_question(message) and _ASKS.search(normalized(message)) is not None


def asks_what_is_in(message: str, dish_names: list[str], restricted: bool = False) -> bool:
    """A question about allergens or ingredients of dishes the user already sees."""
    text = normalized(message)
    if restricted and dish_names and _RELIES.search(text):
        return True
    if restricted and dish_names and is_question(message) and _ASKS_IF_BAD.search(text):
        return True
    if not is_question(message) or not _ASKS.search(text):
        return False
    # "Are there groundnuts in the rice?" names a dish by one of its words.
    words = {word for name in dish_names for word in name.lower().split() if len(word) > 3}
    about = re.search(r"\bin (?:the|my|your|our) (?:\w+ )?(\w+)", text)
    named = any(name.lower().split(" (")[0] in text for name in dish_names) or (
        about is not None and about[1] in words
    )
    return named or _THIS.search(text) is not None


def foods_named(text: str) -> dict[str, set[str]]:
    """The words of a text that name allergens. "No butter" and "extra cheese" are only wishes."""
    wish = rf"\b(?:no|without|less|extra|more|bina|kam|zyada|with) {_any(_KITCHEN)}\b"
    return {word: set(MEANINGS[word]) for word in re.findall(rf"\b{_WORD}\b", re.sub(wish, " ", text))}


def touches_food_safety(message: str) -> bool:
    text = normalized(message)
    return bool(_HEALTH.search(text) or re.search(r"\b(?:ingredients?|allergens?|safe)\b", text))


# What the model says about allergens

_ABOUT_ALLERGY = r"(?:allerg\w*|intoleran\w*|ingredients?|traces?|restrictions?)"
_TOPIC = re.compile(rf"\b(?:{_WORD}|{_ABOUT_ALLERGY})\b", re.IGNORECASE)
_ASSURES = re.compile(
    r"\b(?:do|does|did|is|are|has|have|will|should)(?:n't|n’t| not)\s+(?:\w+\s+){0,3}?"
    r"(?:contain|include|have|use|list|made|any|pose|affect|trigger)"
    rf"|\b(?:free (?:of|from)|no|without|zero|avoids?|excludes?)\s+(?:any\s+|added\s+|listed\s+)?{_WORD}\b"
    rf"|\b{_WORD}[\s-]free\b"
    r"|\b(?:she|he|they|you|your \w+) (?:can|could|may) (?:safely |still )?(?:eat|have|enjoy)\b",
    re.IGNORECASE,
)
# These are praise in most sentences, so they count only beside a word like "allergy".
_FITS = re.compile(
    r"(?<!not )(?<!n't )(?<!n’t )\b(?:suitable|okay|ok|fine|good|perfect|friendly|compatible|compliant"
    r"|meets?|fits?|match(?:es)?|respects?|nothing|none|neither|no)\b",
    re.IGNORECASE,
)
_ALLERGY_TALK = re.compile(rf"\b{_ABOUT_ALLERGY}\b", re.IGNORECASE)
_ALWAYS_ASSURES = re.compile(
    r"(?<!not )(?<!n't )(?<!n’t )(?<!never )\bsafe(?:ly)?\s+(?:for|to|dish|dishes|choice|option|options"
    r"|alternative|alternatives|and|here|with)\b"
    r"|\bsafer\b|\b(?:fine|okay|ok|suitable|works?|good|all right|alright)\s+(?:for|with)\s+(?:your\s+(?!order|budget|cart)\w+"
    rf"|him|her|them|people|someone|anyone|an?\s+(?:\w+\s+)?{_ALLERGY})\b"
    r"|\b(?:is|are|it's|they're|be|completely|totally|perfectly)\s+safe\b|\b(?:nut|allergen|allergy|dairy"
    r"|gluten|egg|soy|peanut|lactose)[\s-](?:free|friendly|safe)\b",
    re.IGNORECASE,
)
_CONTAINS = re.compile(r"\b(?:contains?|has|have|includes?|made (?:with|from|of)|listed with)\b", re.IGNORECASE)
_UNAVAILABLE = re.compile(
    r"\b(?:is|are)(?:n't|n’t| not) (?:available|possible|offered|sold)|\bcan(?:not|'t|’t) (?:add|order|offer|find)"
    r"|\b(?:couldn't|could not|didn't|did not) find",
    re.IGNORECASE,
)


_DISHES = r"(?=(?:[\w-]+\s+){0,2}(?:alternatives?|options?|dish(?:es)?|choices?|ones?|picks?|matches)\b)"
_SAFE_LABEL = re.compile(
    rf"\b(?:safe,?|(?:{_WORD}|allergen|allergy)[\s-](?:free|friendly|safe))\s+{_DISHES}", re.IGNORECASE
)


def without_safe_labels(text: str) -> str:
    """ "Here are some safe alternatives" becomes "Here are some alternatives"."""
    return _SAFE_LABEL.sub("", text)


def is_assurance(sentence: str) -> bool:
    """Whether a sentence promises something about allergens. Only the app may say what a
    restaurant lists, and nobody may promise that a dish is safe."""
    if _ALWAYS_ASSURES.search(sentence):
        return True
    promises = _TOPIC.search(sentence) and _ASSURES.search(sentence)
    if not promises and not (_ALLERGY_TALK.search(sentence) and _FITS.search(sentence)):
        return False
    # "Bhel puri isn't available without peanuts" promises nothing.
    return _UNAVAILABLE.search(sentence) is None


# Without words such as egg, paneer or butter, which are part of many dish names
_SPEAKS = re.compile(
    rf"\b(?:{_ALLERGY}|intoleran\w*|c(?:o?)eliac|(?:un)?safe\w*|safety|traces?|ingredients?|restrictions?"
    r"|gluten|dairy|lactose|(?:tree )?nuts?|pea ?nuts?|ground ?nuts?|soya?|shell ?fish|cashews?|almonds?"
    r"|walnuts?|pistachios?|hazelnuts?|unverified)\b|\b(?:egg|milk|wheat|prawn|crab)s?[\s-]+free\b"
    r"|\b(?:no|without|contains?|has|have) (?:any )?(?:eggs?|milk|wheat|prawns?)\b",
    re.IGNORECASE,
)


def speaks_of_allergens(sentence: str, dish_names: Iterable[str]) -> bool:
    """Whether the model says anything about allergens. Only the app does, from the catalog: a list
    of forbidden phrases always misses one ("all tree_nut free"). Questions and "I can't add that"
    may stay, unless they promise something."""
    text = sentence.replace("_", " ")
    if is_assurance(text):
        return True
    for name in dish_names:
        text = re.sub(re.escape(name.split(" (")[0]), " ", text, flags=re.IGNORECASE)
    if text.rstrip().endswith("?") or _UNAVAILABLE.search(text):
        return False
    return _SPEAKS.search(text) is not None


# Allergies and the allergens of the menus, in the scripts of India. Parts of words, because endings vary.
_ABROAD = re.compile(
    "एलर्ज|ॲलर्ज|मूंगफल|मूँगफल|शेंगदाण|मेवा|मेवे|काजू|बादाम|अखरोट|दूध|डेयरी|डेअरी|लैक्टोज|ग्लूटेन|ग्लुटेन|गेहूं|गेहूँ|मैदा|अंडा|अंडे|अण्ड|सोया|मछली|झींग|सुरक्षित"
    "|அலர்ஜி|ஒவ்வாமை|வேர்க்கடலை|கடலை|முந்திரி|பாதாம்|பால்|குளுட்டன்|கோதுமை|மைதா|முட்டை|சோயா|மீன்|இறால்|பாதுகாப்பா"
    "|అలర్జ|ఎలర్జ|వేరుశెనగ|వేరుశనగ|పల్లీ|జీడిపప్పు|బాదం|పాలు|గ్లూటెన్|గోధుమ|మైదా|గుడ్డు|సోయా|చేప|రొయ్య|సురక్షిత"
    "|ಅಲರ್ಜಿ|ಕಡಲೆಕಾಯಿ|ಶೇಂಗಾ|ಗೋಡಂಬಿ|ಬಾದಾಮಿ|ಹಾಲು|ಗ್ಲುಟನ್|ಗೋಧಿ|ಮೊಟ್ಟೆ|ಸೋಯಾ|ಮೀನು|ಸುರಕ್ಷಿತ"
    "|അലർജി|നിലക്കടല|കശുവണ്ടി|ബദാം|പാൽ|ഗ്ലൂട്ടൻ|ഗോതമ്പ്|മുട്ട|സോയ|മീൻ|ചെമ്മീൻ|സുരക്ഷിത"
    "|অ্যালার্জ|এলার্জ|বাদাম|কাজু|দুধ|গ্লুটেন|গম|ময়দা|ডিম|সয়া|মাছ|চিংড়ি|নিরাপদ"
    "|એલર્જ|મગફળી|સીંગદાણા|કાજુ|બદામ|દૂધ|ગ્લુટેન|ઘઉં|મેંદો|ઈંડ|સોયા|માછલી|સુરક્ષિત"
)


def cannot_be_checked(sentence: str, ruled: bool, unverified: bool) -> bool:
    """Whether a sentence in another script may be about allergens. The other checks read Latin letters
    only. So with an allergy only a harmless question may stay, and with an open one nothing."""
    if not any(ord(letter) > 0x24F and letter.isalpha() and not 0x1E00 <= ord(letter) < 0x1F00 for letter in sentence):
        return False
    return unverified or _ABROAD.search(sentence) is not None or (ruled and not sentence.rstrip().endswith("?"))


def claims_wrong_content(sentence: str, dishes: dict[str, set[str]]) -> bool:
    """Whether a sentence says that a known dish has an allergen its restaurant does not list."""
    if not _CONTAINS.search(sentence) or _ASSURES.search(sentence):
        return False
    text = sentence.lower()
    listed = [allergens for name, allergens in dishes.items() if name.lower() in text]
    said = set()
    for word in re.findall(rf"\b{_WORD}\b", _CONTAINS.split(text, maxsplit=1)[-1]):
        said.add(MEANINGS[word])
    return bool(listed and said) and any(
        not any(name in allergens for name in meaning) for allergens in listed for meaning in said
    )
