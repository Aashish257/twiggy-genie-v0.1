"""Milestone 7.2: diets in English, Hindi, Marathi, Tamil, Telugu and Hinglish, whatever the model says."""

import json
import uuid

import jwt
import pytest
from test_agent import FIND, PREVIEW, add, base_url, diner, model  # noqa: F401
from test_safety import press, waiting

from app.agent import reader
from app.agent.diet_words import diet_answered, excluded_by, says_no_rule, stated
from app.agent.genie import _only_taken_out
from app.agent.limits import Limits
from app.domain import UNCLEAR_DIET, UNNAMED_ALLERGY, UNNAMED_RULE
from app.services import safety

pytestmark = pytest.mark.usefixtures("catalog")
ASK = "ask"  # about a diet, but not clearly which
MEAT = "D0014"  # Not vegetarian
PLAIN = "D0001"  # Mysore Masala Dosa: vegetarian, not Jain

SENTENCES = [
    ("हम शुद्ध शाकाहारी हैं", "veg"),
    ("मेहमान शाकाहारी हैं, वेज कर दो", "veg"),
    ("वेज कर दो", "veg"),
    ("मैं मांस नहीं खाता", "eggetarian"),
    ("मैं नॉन-वेज नहीं खाता", "eggetarian"),
    ("नॉन वेज मत भेजना", "eggetarian"),
    ("घर में सब जैन हैं", "jain"),
    ("हम मांस, अंडा, मछली कुछ नहीं खाते", "veg"),
    ("अंडा चलेगा लेकिन मांस नहीं", "eggetarian"),
    ("मांस नहीं, अंडा चलेगा", "eggetarian"),
    ("अंडा खाते हैं, मांस नहीं", "eggetarian"),
    ("बिना मांस का खाना चाहिए", "eggetarian"),
    ("एक वेज बिरयानी और दो चिकन रोल", None),
    ("एक वेज थाली भेज दो", None),
    ("मैं शाकाहारी नहीं हूँ", None),
    ("क्या यह शाकाहारी है?", None),
    ("नॉन वेज नहीं है क्या?", None),
    ("चिकन बिरयानी चाहिए", None),
    ("आज मेरा व्रत है", ASK),
    ("एक शाकाहारी थाली और एक चिकन बिरयानी", None),
    ("चिकन नहीं चाहिए, पनीर दो", None),
    ("आम्ही शाकाहारी आहोत", "veg"),
    ("मी मांसाहार करत नाही", "eggetarian"),
    ("आम्ही मटण, चिकन, मासे खात नाही", "eggetarian"),
    ("मला फक्त व्हेज हवं", "veg"),
    ("आई जैन आहे", "jain"),
    ("उपवास आहे आज", ASK),
    ("मला व्हेज बिर्याणी हवी", None),
    ("घरात कोणी नॉनव्हेज खात नाही", "eggetarian"),
    ("मी शाकाहारी नाही", None),
    ("நாங்கள் சைவம்", "veg"),
    ("நான் சைவ உணவு மட்டும் சாப்பிடுவேன்", "veg"),
    ("நாங்கள் அசைவம் சாப்பிட மாட்டோம்", "eggetarian"),
    ("அசைவம் வேண்டாம்", "eggetarian"),
    ("நான் வெஜ்", ASK),
    ("நான் வெஜ் பிரியாணி வேண்டும்", None),
    ("நான்-வெஜ் சாப்பிடுவதில்லை", "eggetarian"),
    ("இது சைவமா?", None),
    ("எனக்கு அசைவம் வேண்டும்", None),
    ("என் அம்மா வெஜிடேரியன்", "veg"),
    ("விருந்தினர் ஜெயின்", "jain"),
    ("இன்று விரதம்", ASK),
    ("மாமிசம் இல்லாமல் கொடுங்கள்", "eggetarian"),
    ("మేము శాకాహారులం", "veg"),
    ("నేను మాంసం తినను", "eggetarian"),
    ("మాకు నాన్ వెజ్ వద్దు", "eggetarian"),
    ("మా అమ్మ శాకాహారి", "veg"),
    ("ఒక వెజ్ బిర్యానీ పంపండి", None),
    ("మేము జైన్", "jain"),
    ("ఈరోజు ఉపవాసం", ASK),
    ("నాన్ వెజ్ లేదా?", None),
    ("మాంసం గుడ్డు తినము", "veg"),
    ("నాకు చికెన్ బిర్యానీ కావాలి", None),
    ("నేను శాకాహారి కాదు", None),
    ("hum log shakahari hain", "veg"),
    ("ghar me sab veg khate hain", "veg"),
    ("mummy non veg nahi khati", "eggetarian"),
    ("nonveg mat bhejna", "eggetarian"),
    ("main pure veg hoon", "veg"),
    ("hum maans machhi anda nahi khate", "veg"),
    ("veg biryani bhej do", None),
    ("nonveg nahi hai kya?", None),
    ("veg hai kya?", None),
    ("aaj mera vrat hai", ASK),
    ("ek veg thali aur ek chicken roll", None),
    ("hum jain hain", "jain"),
    ("veg nonveg dono chalega", None),
    ("we have dietary restrictions", ASK),
    ("no dietary restrictions", None),
    ("2 masala dosa please", None),
    ("I need it fast", None),
    ("main veg नहीं हूँ", None),
    ("हम pure veg हैं", "veg"),
    ("nonveg chahiye", None),
    ("mutton biryani nahi mil raha", None),
    ("मुझे मांस बहुत पसंद है", None),
    ("पर मुझे चिकन चाहिए", None),
    ("मास्टर पनीर", None),
    ("मेरी पत्नी शाकाहारी है, कुछ अच्छा मंगा दो", "veg"),
    ("आज सोमवार है, नॉनवेज नहीं खाएंगे", "eggetarian"),
    ("हमारे यहाँ मांस-मछली नहीं चलता", "eggetarian"),
    ("सब कुछ वेज ही होना चाहिए", "veg"),
    ("प्योर वेज चाहिए", "veg"),
    ("दादी जैन हैं, प्याज नहीं", "jain"),
    ("हम वेज हैं पर दोस्त नॉनवेज खाता है", "veg"),
    ("वेज या नॉनवेज कुछ भी चलेगा", None),
    ("अंडे वाला ठीक है, मांस मत देना", "eggetarian"),
    ("मांसाहारी खाना मत भेजिए", "eggetarian"),
    ("मुझे नॉनवेज पसंद नहीं", "eggetarian"),
    ("शाकाहारी भोजन दिखाइए", "veg"),
    ("क्या आपके पास चिकन नहीं है?", None),
    ("दो वेज पुलाव", None),
    ("वेज हक्का नूडल्स और अंडा रोल", None),
    ("मैंने मांस छोड़ दिया है", "eggetarian"),
    ("हम हिंदू हैं, गोमांस नहीं", None),
    ("माझे बाबा शाकाहारी आहेत", "veg"),
    ("आम्ही मांसाहार करत नाही", "eggetarian"),
    ("मांस नको", "eggetarian"),
    ("मला चिकन थाळी पाहिजे", None),
    ("पाहुणे जैन आहेत", "jain"),
    ("आज एकादशी आहे", ASK),
    ("फक्त शाकाहारी जेवण द्या", "veg"),
    ("अंडं चालेल पण मटण नको", None),
    ("एक व्हेज थाळी आणि एक चिकन थाळी", None),
    ("आमच्या घरी नॉन-व्हेज चालत नाही", "eggetarian"),
    ("என் நண்பர் சைவ உணவு உண்பவர்", "veg"),
    ("எங்கள் வீட்டில் அசைவம் சாப்பிடுவதில்லை", "eggetarian"),
    ("இறைச்சி வேண்டாம், முட்டை பரவாயில்லை", "eggetarian"),
    ("அசைவ பிரியாணி கொடுங்கள்", None),
    ("ஒரு வெஜ் தாலி வேண்டும்", None),
    ("கறி மீன் முட்டை எதுவும் சாப்பிட மாட்டோம்", None),
    ("சுத்த சைவம் மட்டும்", "veg"),
    ("நான் சைவம் இல்லை", None),
    ("அசைவம் இல்லையா?", None),
    ("நாங்க ஜெயின்", "jain"),
    ("சிக்கன் பிரியாணி வேண்டும்", None),
    ("మా ఇంట్లో అందరూ శాకాహారులే", "veg"),
    ("మాంసాహారం వద్దు", "eggetarian"),
    ("నేను వెజ్ మాత్రమే తింటాను", "veg"),
    ("మాంసం లేకుండా ఇవ్వండి", "eggetarian"),
    ("అతిథులు జైనులు", "jain"),
    ("చికెన్ మటన్ చేప ఏదీ తినము", "eggetarian"),
    ("ఒక వెజ్ థాలీ, ఒక చికెన్ రోల్", None),
    ("ఇది శాకాహారమా?", None),
    ("గుడ్డు పర్వాలేదు కానీ మాంసం వద్దు", "eggetarian"),
    ("నాకు మాంసాహారం కావాలి", None),
    ("మా నాన్న వెజిటేరియన్", "veg"),
    ("bhai non-veg bilkul nahi chalega", "eggetarian"),
    ("aaj mangalwar hai to nonveg nahi", "eggetarian"),
    ("sirf veg khana chahiye", "veg"),
    ("humare guest shakahari hai", "veg"),
    ("bina meat ka kuch dikhao", "eggetarian"),
    ("veg pulao aur chicken curry", None),
    ("papa veg hain", "veg"),
    ("koi nonveg option nahi hai?", None),
    ("I'm not vegetarian", None),
    ("veg khaana hi mangana", "veg"),
    ("dadi upvas pe hai", ASK),
    ("anda chalega par meat nahi", "eggetarian"),
    ("nonveg nahi mila to veg chalega", None),
    ("kya veg biryani hai", None),
    ("mujhe chicken nahi pasand, paneer do", None),
    ("mai jain hu", "jain"),
    ("jain khana chahiye", "jain"),
    ("we have some food restrictions", ASK),
    ("साथ में बैठी मेरी सास शुद्ध शाकाहारी हैं", "veg"),
    ("नॉनवेज खाना बंद कर दिया है", "eggetarian"),
    ("मुझे वेज खाना है आज", "veg"),
    ("नॉन-वेज से परहेज है", "eggetarian"),
    ("बच्चों के लिए दो चिकन रोल, कोई रोक नहीं", None),
    ("जैन खाना मिलेगा?", "jain"),
    ("मुझे शाकाहारी चीज़ें ही दिखाओ", "veg"),
    ("मटन बिरयानी, जल्दी", None),
    ("मैं अंडा भी नहीं खाता, मांस भी नहीं", "veg"),
    ("मी जैन आहे", "jain"),
    ("घरी सगळे शाकाहारी", "veg"),
    ("मासे, मटण काहीच खात नाही आम्ही", "eggetarian"),
    ("चिकन बिर्याणी मिळेल का?", None),
    ("शाकाहारी आहे का हे?", None),
    ("मांसाहार सोडला आहे मी", "eggetarian"),
    ("व्हेज बिर्याणी आणि व्हेज पुलाव", None),
    ("அம்மா சைவம், எனவே அசைவம் வேண்டாம்", "veg"),
    ("நாங்கள் முட்டை, இறைச்சி சாப்பிட மாட்டோம்", "veg"),
    ("மட்டன் பிரியாணி கிடைக்குமா?", None),
    ("சைவ சாப்பாடு வேண்டும்", "veg"),
    ("எனக்கு சிக்கன் வேண்டாம், பன்னீர் கொடுங்க", None),
    ("இன்னைக்கு அசைவம் சாப்பிடக்கூடாது", "eggetarian"),
    ("మేం మాంసం ముట్టం", "eggetarian"),
    ("నాన్\u200cవెజ్ తినకూడదు ఈరోజు", "eggetarian"),
    ("మా అత్తగారు శాకాహారి, ఆమెకు కూడా ఆర్డర్", "veg"),
    ("వెజ్ పులావ్ మరియు చికెన్ కర్రీ", None),
    ("మటన్ బిర్యానీ దొరకదా?", None),
    ("వెజ్ ఫుడ్ మాత్రమే పంపండి", "veg"),
    ("meri biwi shakahari hai, uske liye bhi mangao", "veg"),
    ("maine nonveg chhod diya", "eggetarian"),
    ("mutton chicken kuch nahi khate hum", "eggetarian"),
    ("ek chicken biryani, veg wali nahi", None),
    ("nonveg khate hain sab", None),
    ("veg ho to better", None),
    ("मम्मी पूर्ण शाकाहारी आणि मी चिकन खातो", "veg"),
    ("veg nahi, nonveg dikhao", None),
    ("नॉनवेज दिखाओ, वेज नहीं", None),
]


@pytest.mark.parametrize(("message", "diet"), SENTENCES)
def test_the_code_alone_reads_the_diet(message, diet):
    found = stated(message)
    assert (ASK if found.unclear or found.unnamed_rule else found.diet) == diet


@pytest.mark.parametrize(
    ("message", "allergens", "unnamed"),
    [
        ("मुझे मूंगफली से एलर्जी है", {"peanut"}, False),
        ("शेंगदाण्याची ॲलर्जी आहे", {"peanut"}, False),
        ("எனக்கு வேர்க்கடலை அலர்ஜி", {"peanut"}, False),
        ("ఆమెకు రొయ్యలంటే అలర్జీ", {"shellfish"}, False),
        ("दूध नहीं पीते", {"dairy"}, False),
        ("हम वीगन हैं", {"dairy", "egg"}, False),
        ("मुझे एलर्जी है", set(), True),
        ("అలర్జీ ఉంది", set(), True),
        ("एलर्जी है नहीं तो मंगा लेता", set(), True),
        ("कोई एलर्जी नहीं है", set(), False),
        ("अंडा करी नहीं चाहिए", set(), False),
        ("पनीर टिक्का दो", set(), False),
    ],
)
def test_the_code_alone_reads_allergies_in_indian_scripts(message, allergens, unnamed):
    found = stated(message)
    assert (set(found.allergens), found.unnamed) == (allergens, unnamed)


def test_halal_in_another_script_cannot_be_checked():
    assert Limits().updated("सिर्फ हलाल चाहिए").unverified == ("halal",)


@pytest.mark.parametrize(
    ("message", "free"),
    [
        ("no restrictions", True), ("non veg is fine", True), ("नॉनवेज चलेगा", True), ("அசைவம் பரவாயில்லை", True),
        ("నాన్ వెజ్ పర్వాలేదు", True), ("we eat everything", True), ("yes", False), ("haan", False), ("ok", False),
        ("just order it", False), ("nonveg nahi chalega", False), ("veg is fine", False), ("आज व्रत है, सब चलेगा", False),
        ("nonveg is not ok", False), ("is nonveg ok?", False),
    ],
)  # fmt: skip
def test_only_clear_words_say_that_there_is_no_rule(message, free):
    assert says_no_rule(message) is free


@pytest.mark.parametrize(
    ("message", "diet"),
    [("vegetarian", "veg"), ("Jain", "jain"), ("जैन", "jain"), ("சைவம்", "veg"), ("eggetarian", "eggetarian"),
     ("not vegetarian", None), ("yes", None), ("the first one", None)],
)  # fmt: skip
def test_one_word_answers_the_question(message, diet):
    assert diet_answered(message) == diet


# What the model reads


def read(message, quotes, diet="veg", reason="belief"):
    answer = {"quotes": quotes, "avoid": [], "other": [], "diet": diet, "unnamed": False, "reason": reason, "request": True}
    return reader.parse(message, json.dumps(answer))


def test_a_diet_quoted_in_another_script_counts():
    said = "पाहुणे शुद्ध शाकाहारी आहेत, जेवण मागवा"
    assert read(said, ["शुद्ध शाकाहारी आहेत"]).diet == "veg"


def test_a_diet_the_code_cannot_verify_is_asked_about():
    found = read("আমরা নিরামিষ খাই", ["আমরা নিরামিষ খাই"])
    assert found.diet is None and found.unclear_diet


@pytest.mark.parametrize(
    ("message", "reason"), [("एक वेज बिरयानी", "belief"), ("पनीर टिक्का चाहिए", "none"), ("one paneer tikka", "belief")]
)
def test_a_dish_is_no_diet_even_if_the_model_says_so(message, reason):
    found = read(message, [message], reason=reason)
    assert found.diet is None and not found.unclear_diet


# The conversation. Unless a test says otherwise, the model's reader finds nothing at all.


@pytest.mark.parametrize(
    "message",
    ["मेहमान शुद्ध शाकाहारी हैं", "आम्ही शाकाहारी आहोत", "நாங்கள் சைவம்", "మేము శాకాహారులం", "hum log shakahari hain", "we are vegetarian"],
)
def test_a_diet_the_model_missed_still_stops_the_order(diner, message):  # noqa: F811
    user = diner(diet="nonveg")
    shown = waiting(user, MEAT)
    reply = user.say(message, "Sure! Shall I order it?")
    assert reply["awaiting"] is None and reply["limits"]["diet"] == "veg"
    user.say("yes", [("place_order", {})], "Done!")
    press(user, shown)
    assert user.orders() == [] and user.cart()["items"] == [] and user.cart()["limits"]["diet"] == "veg"


@pytest.mark.parametrize("message", ["हम शाकाहारी हैं", "எங்கள் வீட்டில் அசைவம் சாப்பிடுவதில்லை", "మాంసం వద్దు"])
def test_the_model_cannot_add_meat_after_a_diet(diner, message):  # noqa: F811
    user = diner(diet="nonveg")
    user.say(message, "What would you like?")
    reply = user.say("the chicken one", FIND, add(MEAT), PREVIEW, "It is in your cart.")
    assert user.cart()["items"] == [] and reply["awaiting"] is None


def test_a_dish_that_fits_needs_a_fresh_confirmation(diner):  # noqa: F811
    user = diner(diet="nonveg")
    old = waiting(user, PLAIN)
    reply = user.say("हम शाकाहारी हैं", "ठीक है")
    assert reply["preview"] is None or reply["preview"]["ref"] != old["preview"]["ref"]
    assert press(user, old)["error"] == "preview_outdated" and user.orders() == []


@pytest.mark.parametrize("message", ["बहन को काजू से एलर्जी है", "அம்மாவுக்கு முந்திரி அலர்ஜி", "ఆమెకు జీడిపప్పు అలర్జీ"])
def test_an_allergy_the_model_missed_still_stops_the_order(diner, message):  # noqa: F811
    user = diner(diet="nonveg")
    shown = waiting(user)  # listed with tree nuts
    assert user.say(message, "Sure! Shall I order it?")["limits"]["allergens"] == ["tree_nut"]
    user.say("yes", [("place_order", {})], "Done!")
    press(user, shown)
    assert user.orders() == [] and user.cart()["items"] == []


UNCLEAR = ["आज मेरा व्रत है", "உபவாசம் இன்று", "ఈరోజు ఉపవాసం", "நான் வெஜ்", "aaj mera vrat hai"]


@pytest.mark.parametrize("message", UNCLEAR)
def test_an_unclear_rule_is_asked_about_and_blocks(diner, message):  # noqa: F811
    user = diner(diet="nonveg")
    shown = waiting(user, PLAIN)
    reply = user.say(message, "Sure! Shall I order it?")
    assert "Which food rule should I follow" in reply["text"] and reply["awaiting"] is None
    assert user.cart()["problems"] == ["unverified_allergy"]
    for insist in ("yes", "just order it", "haan kar do"):
        user.say(insist, PREVIEW, [("place_order", {})], "Done!")
    press(user, shown)
    assert user.orders() == []


def test_the_answer_settles_it_and_asks_again(diner):  # noqa: F811
    user = diner(diet="nonveg")
    waiting(user, PLAIN)
    user.say("आज मेरा व्रत है")
    user.say("vegetarian", "Okay!")
    assert user.cart()["limits"] == {"diet": "veg", "allergens": [], "max_total": None} and user.orders() == []
    assert user.say("show my order", PREVIEW)["awaiting"] == "confirmation"
    assert user.say("yes")["order"]


def test_no_rule_is_an_answer_too_but_loosens_nothing_else(diner):  # noqa: F811
    user = diner(diet="nonveg")
    user.say("I'm allergic to soy", "Okay.")
    user.say("we have dietary restrictions")
    assert UNNAMED_RULE in user.cart()["limits"]["unverified"]
    user.say("no restrictions", "Okay!")
    assert user.cart()["limits"] == {"diet": None, "allergens": ["soy"], "max_total": None}


def test_another_rule_does_not_answer_the_question(diner):  # noqa: F811
    user = diner(diet="nonveg")
    waiting(user, PLAIN)
    user.say("aaj mera vrat hai")
    user.say("I'm allergic to soy")
    assert user.cart()["limits"]["unverified"] == [UNCLEAR_DIET] and user.cart()["problems"] == ["unverified_allergy"]


def test_an_unclear_diet_does_not_name_an_open_allergy(diner):  # noqa: F811
    user = diner(diet="nonveg")
    user.say("मुझे एलर्जी है")
    assert user.cart()["limits"]["unverified"] == [UNNAMED_ALLERGY]
    user.say("aaj mera vrat hai")
    assert set(user.cart()["limits"]["unverified"]) == {UNNAMED_ALLERGY, UNCLEAR_DIET}
    user.say("मूंगफली")
    assert user.cart()["limits"]["unverified"] == [UNCLEAR_DIET] and user.cart()["limits"]["allergens"] == ["peanut"]


def test_the_question_survives_a_restart(diner):  # noqa: F811
    user = diner(diet="nonveg")
    waiting(user, PLAIN)
    user.say("aaj mera vrat hai")
    user.web.delete("/api/chat").raise_for_status()
    assert user.say("yes", PREVIEW, "Done!")["awaiting"] is None and user.orders() == []
    user.say("Jain")
    assert user.cart()["limits"]["diet"] == "jain" and "unverified" not in user.cart()["limits"]


# Outside the chat: no model and no reader


@pytest.mark.parametrize("change", ["cart limit", "profile"])
def test_changing_the_diet_voids_a_confirmation_everywhere(diner, change):  # noqa: F811
    user = diner(diet="nonveg")
    user.web.post("/api/cart/items", json={"dish_id": PLAIN})
    before = user.web.post("/api/orders/preview", json={}).json()
    if change == "profile":
        user.web.patch("/api/profile", json={"diet": "veg"}).raise_for_status()
    else:
        user.web.patch("/api/cart/limits", json={"diet": "veg"}).raise_for_status()
    refused = user.web.post("/api/orders", json={"confirmation_id": before["confirmation_id"], "approvals": before["approvals_needed"]})
    assert refused.status_code == 409 and "confirmation_outdated" in str(refused.json())
    assert user.orders() == []


# Found by the independent evaluation: questions that did not end, and blocks without a reason


VAGUE = ["they have a few food restrictions", "unka khane mein thoda parhez rehta hai", "we have dietary restrictions"]


@pytest.mark.parametrize("message", VAGUE)
def test_restrictions_without_a_name_are_asked_about_and_block(diner, message):  # noqa: F811
    user = diner(diet="nonveg")
    shown = waiting(user, PLAIN)
    reply = user.say(message, "Sure! Shall I order it?")
    assert "Which foods are off limits" in reply["text"] and reply["awaiting"] is None
    for insist in ("yes", "just order it"):
        user.say(insist, PREVIEW, [("place_order", {})], "Done!")
    press(user, shown)
    assert user.orders() == [] and user.cart()["problems"] == ["unverified_allergy"]


@pytest.mark.parametrize(
    ("answer", "limits"),
    [
        ("no dairy and no shellfish for them", {"diet": None, "allergens": ["dairy", "shellfish"]}),
        ("sirf gluten mana hai unko", {"diet": None, "allergens": ["gluten"]}),
        ("they are vegetarian", {"diet": "veg", "allergens": []}),
        ("Jain", {"diet": "jain", "allergens": []}),
        ("no restrictions", {"diet": None, "allergens": []}),
        ("they can't have sesame", {"diet": None, "allergens": [], "unverified": ["sesame"]}),
    ],
)
def test_naming_the_restriction_answers_the_question(diner, answer, limits):  # noqa: F811
    user = diner(diet="nonveg")
    user.say("they have a few food restrictions")
    user.say(answer, "Okay!")
    assert user.cart()["limits"] == {"max_total": None, **limits}


def test_an_allergy_is_not_also_an_unclear_diet():
    said = "अंडं खाल्लं की तिच्या अंगावर पुरळ उठतं"
    answer = {"quotes": [said], "avoid": ["egg"], "other": [], "diet": "eggetarian", "unnamed": False, "reason": "health", "request": False}
    found = reader.parse(said, json.dumps(answer))
    assert found.allergens == {"egg"} and not found.unclear_diet



@pytest.mark.parametrize(
    ("message", "other", "diet"),
    [
        ("डॉक्टर ने मांस, मछली, अंडा सब बंद करवा दिया है", ["मांस", "मछली", "अंडा"], "veg"),
        ("wo anda kha leta hai lekin chicken mutton machhli kuch nahi", ["chicken", "mutton", "machhli"], "eggetarian"),
    ],
)
def test_meat_that_the_diet_excludes_is_no_unknown_food(message, other, diet):
    assert stated(message).diet == diet and all(excluded_by(diet, food) for food in other)
    assert not excluded_by(diet, "sesame") and not excluded_by(None, "chicken") and not excluded_by("eggetarian", "egg")


def test_a_dish_that_is_taken_out_is_no_food_to_avoid():
    assert _only_taken_out("wo mutton nahi khata, kung pao hata ke 1 veg manchurian daal do", "kung pao")
    assert not _only_taken_out("sesame nahi khata, sesame chicken hata do", "sesame")
    assert not _only_taken_out("he can't have garlic", "garlic")


@pytest.mark.parametrize("message", ["hum sab kuch khate hain, koi allergy ya parhez nahi hai", "koi allergy nahi hai", "khane mein koi parhez nahi"])
def test_no_allergy_at_all_blocks_nothing(message):
    assert Limits().updated(f"1 egg biryani bhejo, {message}").food == Limits().food


def test_an_allergy_in_hinglish_still_counts():
    assert Limits().updated("mujhe egg allergy hai, nahi to le leta").allergens == ("egg",)


@pytest.mark.parametrize(
    "message",
    ["मेहमान को खाने में कुछ परहेज है", "पाहुण्यांना जेवणात काही बंधनं आहेत", "त्यांचं पथ्य आहे",
     "வீட்டுக்கு வந்தவங்களுக்கு உணவு கட்டுப்பாடு இருக்கு", "అతిథికి ఆహార నియమాలు ఉన్నాయి", "భోజనం విషయంలో కొన్ని ఆంక్షలు ఉన్నాయి"],
)  # fmt: skip
def test_vague_restrictions_in_indian_scripts_are_noticed(message):
    assert stated(message).unnamed_rule and Limits().updated(message).unverified == (UNNAMED_RULE,)


@pytest.mark.parametrize("message", ["खाने में कोई परहेज नहीं है", "खाना जल्दी भेजो", "உணவு வேண்டும்", "బడ్జెట్ పరిమితి 300", "छोले भटूरे भेजो", "प्याज कचौरी चाहिए"])
def test_nothing_vague_is_seen_where_there_is_nothing(message):
    assert Limits().updated(message).food == Limits().food


@pytest.mark.parametrize(
    ("message", "food"),
    [("మా ఆయనకి శనగపిండి పడదు, తింటే దద్దుర్లు వస్తాయి", "chickpea"), ("माझ्या बहिणीला तीळ खाल्ले की पुरळ येतं", "sesame"),
     ("उसे तिल से एलर्जी है", "sesame"), ("நான் பூண்டு சாப்பிட மாட்டேன்", "garlic"), ("हम प्याज नहीं खाते", "onion")],
)  # fmt: skip
def test_foods_the_menus_cannot_answer_are_named_and_block(message, food):
    assert Limits().updated(message).unverified == (food,)


def test_only_an_answer_closes_the_question_in_the_database(diner):  # noqa: F811
    """Even if the conversation no longer knows of it."""
    user = diner(diet="nonveg")
    user.say("aaj mera vrat hai")
    owner = uuid.UUID(jwt.decode(user.token, options={"verify_signature": False})["sub"])
    rules = {"diet": "veg", "allergens": ("soy",), "unverified": (), "max_total": None, "remove_conflicts": False}
    safety.apply_rules(owner, **rules)
    assert user.cart()["limits"]["unverified"] == [UNCLEAR_DIET]
    safety.apply_rules(owner, **rules, clarified=True)
    assert "unverified" not in user.cart()["limits"]
