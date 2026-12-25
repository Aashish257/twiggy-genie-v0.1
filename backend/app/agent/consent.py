"""Decides, without the language model, whether the user's own message is a yes or a no.

Only a message that says yes and nothing else counts. "Yes, but make it two" is a
change, and "ok" or "sure" alone is too vague to spend money on. "Ok yes" is a yes.
"""

import re

_YES = r"(?:yes|yeah|yep|yup|yess+|haan|haa|han|haanji|hanji|confirm|confirmed|i confirm|i approve|approved?)"
_DO_IT = r"(?:go ahead|do it|place it|order it|send it|book it|go for it|(?:place|confirm) (?:the|my|this) order|order now|order please)"
_KAR_DO = (
    r"(?:(?:order|confirm|place|book) (?:kar (?:do|dijiye|de|dena)|kardo|krdo|karo)|(?:kar do|kardo|krdo)(?: order)?"
    r"|(?:order )?(?:bhej|mangwa|manga|laga) (?:do|dijiye|de|dena)|(?:order )?bhejo)"
)
# These count only next to a real yes.
_POLITE = (
    r"(?:please|pls|thanks|thank you|ji|genie|ok|okay|sure|fine|great|perfect|cool|done|then|chalo|acha|accha|bas|bhai|yaar"
    r"|(?:theek|thik|sahi) hai|(?:that s|thats) (?:fine|ok|okay|right|correct|good|great)|it s (?:fine|ok|okay)|looks good|no problem)"
)
# "Yes, I know it's over budget" repeats what the app has just said. It asks for nothing else.
_I_KNOW = (
    r"(?:i (?:know|understand|am aware|m aware)(?: (?:that )?(?:it s|its|it is|this is|that s|the total is|it goes|we are|i m)"
    r" (?:a (?:bit|little) )?(?:over|above|more than|beyond|higher than)(?: (?:the|my|our))?(?: usual)?"
    r"(?: (?:budget|limit|2000|2 000))?)?)"
)
_REAL = rf"(?:{_YES}|{_DO_IT}|{_KAR_DO})"
# "Yes, ok with the amount", "haan pakka": after a real yes, words that ask for nothing and change
# nothing. Every word has to be one of these, so a dish, a number or a "but" is never a yes.
_HARMLESS = (
    r"(?:(?:it|that|this|total|amount|price|bill|all|everything|i|we) (?:is|s|am|m|are|re)"  # not "is it ..."
    r"|the|that|this|it|its|i|we|with|about|for|of|all|my|to|and"
    r"|amount|total|price|bill|cost|budget|order|pakka|bilkul|zaroor|ekdum|sahi|hai|h|hu|hoon|mujhe|mera|manzoor|chalega"
    r"|sure|absolutely|definitely|certainly|of course|totally|final|happy|good|correct|right|agreed|agree|accept|aware|understood|again|really|very|so|much|go|then|now)"
)
_CONSENT = re.compile(rf"(?:{_POLITE} )*{_REAL}(?: (?:{_REAL}|{_POLITE}|{_I_KNOW}|{_HARMLESS}))*")
_NO = r"(?:no|nope|nah|nahi|cancel|cancel it|stop|not now|don t|do not|don t order(?: it)?|do not order(?: it)?)"
_LEAVE_IT = (
    r"(?:(?:leave|forget|drop) (?:it|that|this)|never ?mind|rehne do|nahi chahiye|mat karo|i don t want (?:it|that|this)"
    r"|(?:it s |that s |its |thats )?(?:too|very|bahut) (?:costly|expensive|much|mehnga|mahanga))"
)
_REFUSAL = re.compile(
    rf"(?:{_NO}|{_LEAVE_IT})(?: (?:{_NO}|{_LEAVE_IT}|thanks|thank you|please|yaar|bhai|then|ok|sorry))*"
)


def _normalized(message: str) -> str:
    return " ".join(re.sub(r"[^\w?]+", " ", message.lower()).split())


def is_yes(message: str) -> bool:
    return _CONSENT.fullmatch(_normalized(message)) is not None


def is_no(message: str) -> bool:
    return _REFUSAL.fullmatch(_normalized(message)) is not None
