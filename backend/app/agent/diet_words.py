"""Reads diets in Hinglish and in the scripts of Hindi, Marathi, Tamil and Telugu, without the model.

The words that matter are first written in one Latin spelling, so that one set of rules covers all
languages. In all of them the "not" follows the food: "maans nahi khate", "மாமிசம் சாப்பிட மாட்டோம்".

Mistakes must fall on the safe side. If a message is about a diet but does not say clearly which, the
answer is UNCLEAR. That is asked about, and blocks ordering until the user has answered.
"""

import re
import unicodedata
from dataclasses import dataclass

from app.agent.food_words import MEANINGS, words_in
from app.guardrails.food import stricter_diet

# Beginnings of words, because endings vary. The first match counts, so "அசைவ" (with meat) is above "சைவ".
_STEMS: tuple[tuple[str, str], ...] = tuple(
    (stem, word)
    for word, stems in (
        ("nonveg", "नॉनवेज नॉनवेज नोनवेज नानवेज नॉनव्हेज नॉनव्हेज मांसाहार मांसाहारी सामिष அசைவ நான்வெஜ் மாமிச இறைச்சி "
                   "మాంసాహార నాన్వెజ్ మాంస నీచు मांस मास गोश्त"),
        ("chicken", "चिकन कोंबडी मुर्ग சிக்கன் கோழி చికెన్ కోడి"),
        ("mutton", "मटन मटण மட்டன் ஆட்டுக்கறி మటన్"),
        ("fish", "मछली मछ्ली मासे मासळी फिश மீன் చేప"),
        ("shakahari", "शाकाहार शाकहार शाकाहारी निरामिष वेजिटेरियन वेजीटेरियन व्हेजिटेरियन வெஜிடேரியன் வெஜிட்டேரியன் சைவ "
                      "శాకాహార శాఖాహార శాకహార వెజిటేరియన్"),
        ("jain", "जैन ஜெயின் ஜைன சமண జైన్ జైన"),
        ("eggetarian", "एगिटेरियन एगेटेरियन एगीटेरियन எக்கிடேரியன் ఎగ్గిటేరియన్ ఎగిటేరియన్"),
        ("vegan", "वीगन वेगन व्हीगन வீகன் வேகன் వీగన్ వేగన్"),
        ("veg", "वेज व्हेज வெஜ் வெஜ வெஜி వెజ్ వెజి"),
        ("vrat", "व्रत उपवास उपास फलाहार नवरात्र एकादशी श्रावण விரத நோன்பு உபவாச ఉపవాస వ్రత ఏకాదశి నవరాత్రి"),
        ("satvik", "सात्विक सात्त्विक சாத்வீக సాత్విక"),
        ("diet_rule", "पथ्य आहारबंध பத்திய పథ్య"),
        ("restriction", "पाबंदी पाबंदि बंधन निर्बंध रोकटोक கட்டுப்பாடு கட்டுப்பாட ఆంక్ష నిబంధన పరిమితి పరిమితు నియమ"),
        ("parhez", "परहेज"),
        ("chickpea", "बेसन चना चने छोले हरभरा கடலைமாவு கடலை கொண்டைக்கடலை శనగ సెనగ"),
        ("sesame", "तिल तीळ எள் నువ్వు నువ్వుల"),
        ("mustard", "सरसों राई मोहरी கடுகு ఆవాలు ఆవపిండి"),
        ("garlic", "लहसुन लसूण लसुण பூண்டு వెల్లుల్లి"),
        ("onion", "प्याज कांदा வெங்காய ఉల్లి"),
        ("mushroom", "मशरूम अळंबी காளான் పుట్టగొడుగు"),
        ("coconut", "नारियल नारळ தேங்காய் కొబ్బరి"),
        ("halal", "हलाल ஹலால் హలాల్"),
        ("anda", "अंडा अंडे अंडी अंडं अण्ड एग முட்டை గుడ్డు గుడ్ల కోడిగుడ్డు"),
        ("doodh", "दूध दुध दही पनीर डेयरी डेअरी लैक्टोज பால் தயிர் பன்னீர் పాలు పాల పెరుగు పనీర్ డైరీ"),
        ("moongphali", "मूंगफल मुंगफल शेंगदाण भुईमूग வேர்க்கடலை நிலக்கடலை வேர்கடலை వేరుశెనగ వేరుశనగ పల్లీ పల్లి"),
        ("kaju", "काजू बादाम बदाम अखरोट अक्रोड पिस्ता मेवा मेवे सुकामेवा முந்திரி பாதாம் பிஸ்தா జీడిపప్పు బాదం పిస్తా"),
        ("gluten", "ग्लूटेन ग्लुटेन गेहूं गहू மைதா குளுட்டன் கோதுமை మైదా గ్లూటెన్ గోధుమ"),
        ("prawn", "झींगा झिंगा कोलंबी केकड़ खेकड இறால் நண்டு రొయ్య పీత"),
        ("soya", "सोया சோயா సోయా"),
        ("allergy", "एलर्ज ॲलर्ज अॅलर्ज अलर्ज அலர்ஜி ஒவ்வாமை అలర్జ ఎలర్జ "
                    # and what an allergy does
                    "खुजली खाज पुरळ चकत्ते सूज அரிப்பு தடிப்பு வீக்க ஒத்துக்காது ஒத்துக்கா దద్దుర్లు దురద వాపు పడదు సరిపడదు"),
        ("nahi", "नहीं नही नहि नहि नाही नाहि नको मत वर्ज्य वर्जित मनाही मना छोड़ सोड बंद टाळ இல்லை வேண்டாம் வேணாம் கூடாது "
                 "மாட்ட தவிர் வద్దు వద్దు కాదు కాను కాము కూడదు లేకుండా మానే ముట్ట నిషిద్ధ తినకూడ"),
        ("bina", "बिना बगैर शिवाय"),
        ("lekin", "लेकिन मगर पर पण परंतु किंतु ஆனால் ஆனா கానీ కాని"),
        ("khate", "खा खाऊ खाई खाणार खात சாப்பிட உண்ண తిన తింట పీ पीत पिते पिता"),
        ("chalega", "பரவா चले चलेगा चालेल चालत चलता ठीक चाहिए हवा हवी हवं பரவாயில்லை பரவால்ல வேண்டும் வேணும் கொடு தாங்க "
                    "పర్వాలేదు పరవాలేదు కావాలి ఓకే ఇవ్వ పంపు ओके"),
        ("dikhao", "दिखा दाखव காட்ட చూపి भेज पाठव मंगा मागव देना दीजिए द्या అనుప్ప పంప"),
        ("kar", "कर करो करा करें करना करके रखो रखना ठेवा"),
        ("hai", "है हैं हूं हू हो आहे आहोत आहेत आहे இருக்க ఉన్న ஆவ"),
        ("sirf", "सिर्फ केवल फक्त मात्र மட்டும் మాత్రమే కేవలం"),
        ("pure", "शुद्ध प्योर पूर्ण பியூர் தூய సుద్ధ శుద్ధ ప్యూర్"),
        ("khana", "खाना भोजन जेवण आहार உணவு சாப்பாடு భోజన ఆహార ఫుడ్ फूड"),
        ("kya", "क्या का என்ன ఏమిటి"),
        ("ye", "यह ये इसमें इसमे हे ह्यात यात இது இதில் ఇది ఇందులో"),
        ("hi", "ही च"),
        ("mil", "मिल मिळ கிடைக்க దొరక దొరుకు"),
        ("hum", "मैं हम मेरे मेरी मेरा हमारे हमारी मी आम्ही माझ आमच मेहमान पाहुण पति पत्नी मां मम्मी पापा दोस्त परिवार घर "
                "நாங்கள் நாங்க எங்கள் எங்க என் அம்மா அப்பா மனைவி நண்ப குடும்ப விருந்தின நான் "
                "నేను మేము మేం మా నా అమ్మ నాన్న భార్య భర్త స్నేహిత కుటుంబ అతిథ"),
        ("sab", "सब सभी सगळ सर्व எல்லா అందరూ అందరం అన్నీ"),
        ("aur", "और व आणि या किंवा மற்றும் அல்லது మరియు లేదా"),
    )
    for stem in stems.split()
)  # fmt: skip
# Short words that would also be the beginning of others
_WHOLE = {"पर", "पण", "कर", "करो", "करा", "मत", "हो", "हू", "हूं", "का", "हे", "ही", "च", "ये", "यह", "मी", "मां", "व", "या", "मा", "మా", "నా", "पी", "పీ", "என்", "खा",
          "मास", "घर", "एग", "है", "हैं", "और", "मना", "हम", "मैं", "सब", "यात", "பால்", "పాల", "పల్లి", "மீன்", "నాన్న", "పాలు"}  # fmt: skip
_ENDS = (  # "saappiduvadillai" and "tinanu": the "not" is part of the verb
    (re.compile(r"(?:வதில்லை|வதில்ல|மாட்டோம்|மாட்டேன்|மாட்டார்|மாட்டாங்க|மாட்டாள்|மாட்டான்|ாது|ாதீங்க|ாதவர்\w*|ாமல்|ில்லை)$"), "nahi"),
    (re.compile(r"^(?:తిన(?:ను|రు|డు|దు|ము|ం|వద్దు|కూడదు|లేను|లేము)|తినం|తినము|లేదు|లేవు|లేకుండా)$"), "nahi"),
    (re.compile(r"^(?:खात|खाते|खाता|खाती|खातो|खातात|खायचं|खायचे|खाऊ|खाये|खाएं|खाएंगे|खाएगा|खाएगी|खाना)$"), "khate"),
)  # fmt: skip

_SCRIPT = re.compile(r"[\u0900-\u0d7f]")
_SEPARATORS = r"\s.,!?;:।॥|()\[\]\"“”/…\-–—"
_TOKEN = re.compile(rf"[^{_SEPARATORS}]+")


def in_indian_script(text: str) -> bool:
    return _SCRIPT.search(text) is not None


def _plain(text: str) -> str:
    """One way of writing for letters that look alike: no nukta, one nasal sign, no invisible joiners."""
    text = unicodedata.normalize("NFD", text.lower())
    text = re.sub(r"[\u093c\u200b-\u200d\ufeff]", "", text).replace("\u0901", "\u0902")
    return re.sub(r"[’'`]", " ", unicodedata.normalize("NFC", text))


_BY_LENGTH = sorted({(_plain(stem), word) for stem, word in _STEMS}, key=lambda pair: -len(pair[0]))
_EXACT = {_plain(word) for word in _WHOLE}


def _latin(match: re.Match[str]) -> str:
    token = match[0]
    if not in_indian_script(token):
        return token
    if token in (_plain("खाना"), _plain("खाने")):
        return "khana"
    if token.startswith("பரவா"):  # "Never mind", although it ends like "not"
        return "chalega"
    if token.startswith(("கிடைக்க", "దొరక")):
        return "mil"
    for ending, word in _ENDS:
        if ending.search(token):
            return f"khate {word}" if word == "nahi" and token.startswith(("சாப்பிட", "உண்ண", "తిన")) else word
    for stem, word in _BY_LENGTH:
        if token == stem or (stem not in _EXACT and token.startswith(stem)):
            return word
    return token


# "நான்" is "I", and with "வெஜ்" also "non-veg". Only as one word is the second clear.
_TAMIL_NONVEG = re.compile(r"நான்[-‐–]?வெஜ்?")
_TAMIL_EITHER = re.compile(r"நான்\s+வெஜ்(?!\S)")
_NON = re.compile(r"(?:नॉन|नोन|नान|నాన్)[\s-]*(?=व्?हे?ज|वेज|వెజ్)")


def romanised(message: str) -> str:
    """The message with the words about diets, and only those, in one Latin spelling."""
    text = _plain(message)
    if not in_indian_script(text):
        return text
    text = _TAMIL_NONVEG.sub(" nonveg ", text)
    text = _NON.sub(" non ", text)
    return re.sub(r"\bnon\s+veg\b", "nonveg", _TOKEN.sub(_latin, text))


_MEAT = {"nonveg", "meat", "maans", "mans", "maas", "gosht", "nonvegetarian", "non_veg"}
_KINDS = {"chicken", "mutton", "fish", "machli", "machhli", "machhalee", "machali", "macchi", "macchli", "machhi", "machchi", "murga", "murgi", "seafood", "prawn", "prawns", "jhinga", "keema"}
_EGG = {"egg", "eggs", "anda", "ande", "anday"}
_NOT = {"nahi", "nahin", "nai", "nhi", "nahi", "mat", "nako", "parhez", "perhez", "mana", "manaa", "band", "chhod", "chod", "chhoda", "chhodi"}
_WITHOUT = {"bina", "without", "bagair"}
_EATS = {"khate", "khata", "khati", "khaate", "khaata", "khaati", "khana", "khaye", "khayenge", "khaenge", "khaunga", "khaungi", "khao",
         "khaana", "peete", "peeta", "peeti", "chalta", "chalti", "chalte", "eat", "eats", "touch"}  # fmt: skip
_COPULA = {"hai", "hain", "h", "hoon", "hun", "hu", "hoo", "ho", "hi", "bhi", "log", "wale", "wala", "is", "are", "am"}
_WELCOME = {  # accepted or asked for
            "chalega", "chalegi", "chalenge", "chalta", "theek", "thik", "ok", "okay", "fine", "allowed", "chahiye", "dikhao", "dikha", "bhejo",
            "bhej", "mangao", "manga", "dena", "de", "lao"}
_BREAKS = {"lekin", "magar", "par", "but", "though", "kintu", "except"}
_UNLISTED = {"chickpea", "sesame", "mustard", "garlic", "onion", "mushroom", "coconut"}
_JOINS = {"aur", "or", "and", "ya", "nor", "ki", "ka", "ke", "se", "wali", "kuch", "koi", "bilkul", "bhi", "sab", "dono", "kabhi", "to"}
_PEOPLE = {"hum", "ham", "main", "mai", "mein", "mere", "meri", "mera", "hamare", "humare", "hamari", "papa", "mummy", "wife", "husband",
           "guest", "guests", "mehmaan", "mehman", "family", "log", "dost", "parivar", "ghar", "i", "we", "my", "our", "she", "he", "they"}  # fmt: skip
_THIS = {"ye", "yeh", "isme", "ismein", "usme", "woh", "wo", "it", "this", "that"}
_STRONG = {"shakahari", "shakahaari", "shakahar", "shakaahari", "sakahari"}
_FAST = {"vrat", "upvas", "upwas", "satvik", "sattvic", "saatvik", "navratri", "navaratri", "ekadashi"}
# What may follow "veg" if it is a diet. Anything else is the name of a dish: "veg biryani".
_AFTER_VEG = {"khana", "khaana", "hi", "hoon", "hun", "hu", "hain", "hai", "ho", "h", "khate", "khata", "khati", "khaate", "khayenge", "khaenge",
              "log", "chahiye", "kar", "karo", "kardo", "do", "rakho", "rakhna", "chalega", "wala", "wale", "only", "sirf", "family", "aahar"}  # fmt: skip
_STRICT = {"pure", "shuddh", "strictly", "strict", "poora", "pakka", "purely"}
_WORD = re.compile(r"\w[\w\u0900-\u0d7f]*|[,.!?;:।॥\n]")
_UNSURE = re.compile(r"\b(?:diet(?:ary)?|food) (?:restrictions?|requirements?)\b|\bkhane (?:me|mein|ki) (?:\w+ )?(?:parhez|pabandi|paabandi)\b")
_VAGUE_RULE = r"khana (?:\S+ ){0,3}?(?:restriction|parhez)|restriction (?:\S+ ){0,2}?khana"
_NO_RULE = re.compile(r"\b(?:no|any|zero|without|don t have|koi) (?:\w+ )?(?:diet(?:ary)?|food) (?:restrictions?|rules?|requirements?)\b|\bkhane (?:me|mein|ki) (?:\w+ )?(?:parhez|pabandi|paabandi) (?:\w+ )?nahi\b")


@dataclass(frozen=True)
class Stated:
    diet: str | None = None
    allergens: frozenset[str] = frozenset()  # that somebody cannot eat, named in an Indian script
    halal: bool = False
    unverified: frozenset[str] = frozenset()  # the same, for foods that the menus say nothing about
    unnamed: bool = False  # an allergy, in an Indian script, and no known food beside it
    unclear: bool = False  # about a diet, but not clearly which
    unnamed_rule: bool = False  # there are restrictions, but nobody says which


def _words(message: str) -> list[str]:
    text = re.sub(r"\bnon[\s-]*veg(?:etarian)?\b", "nonveg", romanised(message))
    return _WORD.findall(re.sub(r"[-–—/()\"“”]", " ", text))


def _after(words: list[str], index: int, skipped: set[str]) -> str:
    """The next word that is not one of the skipped."""
    return next((word for word in words[index + 1 :] if word not in skipped), "")


def _refused(words: list[str], question: bool) -> tuple[set[str], set[str]]:
    """The foods that are said not to be eaten: in any way, and only those with a word for eating."""
    refused: set[str] = set()
    eaten: set[str] = set()
    waiting: set[str] = set()
    verb = eats = False
    ahead = 0  # words after "bina" or "nahi khate" in which a food still belongs to it
    for index, word in enumerate(words):
        following = words[index + 1] if index + 1 < len(words) else ""
        food = word in _MEAT | _KINDS | _EGG | _UNLISTED or word in MEANINGS
        if food:
            if ahead:
                refused.add(word)
                continue
            if verb:
                waiting, verb, eats = set(), False, False
            waiting.add(word)
        elif word in _WITHOUT:
            # "bina maans", but in Marathi and often in Hindi "maans ke bina"
            if waiting and following not in _MEAT:
                refused |= waiting
                waiting = set()
            else:
                ahead = 3
            continue
        elif word in _NOT:
            sold = following.startswith("mil") or (question and following in _COPULA | {"kya", "?", ""} and not eats)
            if waiting and not sold:
                refused |= waiting
                if eats or following in _EATS or word in {"parhez", "perhez", "mana", "manaa"} or words[index - 1] in {"kuch", "sab", "dono"}:
                    eaten |= waiting
            elif not waiting and following in _EATS:
                ahead = 4
            waiting, verb, eats = set(), False, False
            continue
        elif word in _EATS:
            verb = eats = True
        elif word in _WELCOME and following in _NOT:
            verb = eats = True  # "nonveg chalta nahi"
        elif word in _WELCOME | _BREAKS or word in ".!?;:।॥\n":
            waiting, verb, eats, ahead = set(), False, False, 0
        elif word == ",":
            ahead = 0
            if verb:
                waiting, verb, eats = set(), False, False
        ahead = max(ahead - 1, 0)
    return refused, eaten


def _named_diets(words: list[str], question: bool) -> set[str]:
    """Diets by name."""
    diets: set[str] = set()
    about_a_dish = question and bool(_THIS & {*words}) and not _PEOPLE & {*words}
    wants_meat = bool({*words} & (_MEAT | _KINDS))
    for index, word in enumerate(words):
        if word not in _STRONG | {"veg", "vegan", "jain", "eggetarian"}:
            continue
        before = words[index - 1] if index else ""
        following = words[index + 1] if index + 1 < len(words) else ""
        after = _after(words, index, _COPULA | {"khana", "food"})
        if about_a_dish or after in _NOT or before in {"not", "no", "non", "t"}:
            continue
        ends = following in {"", ",", ".", "!", "।", "॥", "\n", "lekin", "but"}
        diet = {"veg": "veg", "vegan": "vegan", "jain": "jain", "eggetarian": "eggetarian"}.get(word, "veg")
        if word in _STRONG:
            # "One shakahari thali and a chicken biryani" is an order for two kinds of people.
            if wants_meat and not (_PEOPLE | _COPULA) & {*words[max(index - 3, 0) : index + 3]}:
                continue
        elif word == "veg":
            if question and following in _COPULA | {"milega", "chahiye"} and not _PEOPLE & {*words}:
                continue  # "Veg hai kya?"
            if (following == "chalega" and wants_meat) or words[index + 1 : index + 3] in (["ho", "to"], ["hai", "to"]):
                continue  # "If there is no nonveg, veg will do"
            if following in {"aur", "ya", "and", "or"} or not (ends or following in _AFTER_VEG or before in _STRICT):
                continue
            if ends and not (index == 0 or before in _STRICT | _PEOPLE | {"sab", "sirf", "only", "bas", "hum"}):
                continue
        elif not (ends or following in _AFTER_VEG or before in _STRICT | _PEOPLE):
            continue
        diets.add(diet)
    return diets


def stated(message: str) -> Stated:
    """What the message itself says, whatever a model makes of it."""
    words = _words(message)
    joined = " ".join(words)
    indian = in_indian_script(message)
    question = "?" in words or "kya" in words
    if indian and not question:
        question = re.search(r"(?:வமா|லையா|కారమా|హారమా|లేదా)(?=\W*$)", message.strip()) is not None
    either = _TAMIL_EITHER.search(_plain(message)) is not None and not _names_dish_after_veg(message)
    diets = _named_diets(words, question)
    if either:
        diets.discard("veg")
    refused, eaten = _refused(words, question)

    kinds = refused & _KINDS
    if refused & _MEAT or (len(kinds) >= 2 and eaten & _KINDS):
        diets.add("veg" if refused & _EGG else "eggetarian")
    allergens: set[str] = set()
    if "vegan" in diets:
        allergens |= {"dairy", "egg"}
    diet = None
    for name in diets:
        name = "veg" if name == "vegan" else name
        diet = stricter_diet(diet, name) if diet else name

    unnamed, unverified = False, set()
    if indian:
        unverified |= eaten & _UNLISTED
        allergens |= {name for word in eaten for name in MEANINGS.get(word, ())}
        for clause in re.split(r"[.!?;:।॥\n]| lekin ", joined):
            clause = re.sub(r"(?:\S+ ){0,3}allergy (?:hai |hain )?nahi\b(?! (?:to|toh|tar|तो|तर)(?!\S))", " ", clause)
            if "allergy" in clause:
                found, unknown = words_in(clause), {*clause.split()} & _UNLISTED
                allergens |= found
                unverified |= unknown
                unnamed = unnamed or not (found or unknown)
    generic = _UNSURE.search(joined) is not None and _NO_RULE.search(joined) is None
    if indian and not refused:
        generic = generic or re.search(rf"\b(?:diet_rule|{_VAGUE_RULE})\b(?!(?: \S+)? nahi\b)", joined) is not None
    # The menus say nothing about food for a fast, so nobody can guess what is right.
    unclear = not diet and (either or any(word in _FAST for word in words))
    return Stated(diet, frozenset(allergens), indian and "halal" in words, frozenset(unverified), unnamed, unclear, generic and not diet)


def _names_dish_after_veg(message: str) -> bool:
    """நான் வெஜ் பிரியாணி: whatever the first two words mean, they belong to a dish."""
    match = re.search(r"நான்\s+வெஜ்\s+(\S+)", _plain(message))
    return match is not None and _TOKEN.sub(_latin, match[1]) not in _NOT | _EATS | _COPULA | {"chalega", "sirf", "khana"}


_ANSWERS = {"vegetarian": "veg", "vegetarians": "veg", "veg": "veg", "vegan": "veg", "jain": "jain", "eggetarian": "eggetarian"}


def diet_answered(message: str) -> str | None:
    """The diet in an answer to "which diet do you mean?", where one word such as "Jain" is enough."""
    words, diet = _words(message), stated(message).diet
    for index, word in enumerate(words):
        name = "veg" if word in _STRONG else _ANSWERS.get(word)
        before = words[index - 1] if index else ""
        if name and before not in {"not", "no", "non", "t"} and _after(words, index, _COPULA | {"khana", "food"}) not in _NOT:
            diet = stricter_diet(diet, name) if diet else name
    return diet


def excluded_by(diet: str | None, food: str) -> bool:
    """Whether a diet already rules out this food. Then it is no food that the menus cannot answer."""
    words = {*_words(food)} - _JOINS
    out = _MEAT | _KINDS | (_EGG if diet in ("veg", "jain") else set())
    return diet is not None and bool(words) and words <= out


_SAYS_NONE = re.compile(
    r"\b(?:no|zero|koi) (?:\w+ ){0,2}(?:restrictions?|rules?|requirements?|parhez|pabandi|paabandi|nahi)\b"
    r"|\b(?:nonveg|meat|everything|anything|sab(?: kuch)?) (?:\w+ ){0,2}?(?:fine|ok|okay|allowed|chalega|chalta|theek|thik)\b"
    r"|\b(?:we|i|they|he|she) (?:can |do )?(?:eats?|have|has) (?:everything|anything|meat|nonveg)\b"
    r"|\b(?:nonveg|sab(?: kuch)?) (?:khate|khata|khati|khaate)\b"
)


def says_no_rule(message: str) -> bool:
    """A clear answer that there is no diet. Counts only as an answer to the app's own question, and never
    takes away a rule that is known."""
    words = _words(message)
    text = " ".join(words)
    if any(word in _FAST for word in words) or re.search(r"\b(?:not|don t|doesn t|can t|isn t)\b", text):
        return False
    refused, _ = _refused(words, "?" in words)
    return "?" not in words and not refused and _SAYS_NONE.search(text) is not None
