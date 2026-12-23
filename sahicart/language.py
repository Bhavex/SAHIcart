from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta

SYNONYMS = {
    "colour": {
        "black": ["black", "kala", "kaala", "kaale", "kale", "kaali", "काला", "काले", "काली"],
        "blue": ["blue", "neela", "neele", "neeli", "nila", "नीला", "नीले", "navy"],
        "brown": ["brown", "bhura", "bhoora", "भूरा"],
        "gold": ["gold", "golden", "sunehra", "सुनहरा"],
        "rose gold": ["rose gold", "rosegold"],
        "silver": ["silver"],
        "grey": ["grey", "gray"],
        "green": ["green", "hara", "हरा"],
        "red": ["red", "laal", "lal", "लाल"],
        "pink": ["pink", "gulabi", "गुलाबी"],
        "purple": ["purple", "violet"],
        "white": ["white", "safed"],
        "yellow": ["yellow", "peela"],
        "orange": ["orange"],
        "transparent": ["transparent", "clear frame", "see through", "crystal"],
        "tortoise": ["tortoise", "tortoiseshell", "havana"],
        "gunmetal": ["gunmetal", "gun metal"],
    },
    "shape": {
        "rectangle": ["rectangle", "rectangular", "rect"],
        "square": ["square", "chaukor", "चौकोर"],
        "round": ["round", "gol", "gola", "circular", "गोल", "harry potter", "gandhi"],
        "aviator": ["aviator", "aviators", "pilot"],
        "cat eye": ["cat eye", "cateye", "cat eyes"],
        "wayfarer": ["wayfarer", "wayfarers"],
        "oval": ["oval"],
        "geometric": ["geometric"],
        "hexagon": ["hexagon", "hexagonal"],
        "clubmaster": ["clubmaster", "browline"],
    },
    "material": {
        "metal": ["metal", "steel", "stainless steel", "dhatu"],
        "acetate": ["acetate"],
        "tr90": ["tr90", "tr 90"],
        "titanium": ["titanium"],
        "plastic": ["plastic"],
    },
    "feature": {
        "polarized": ["polarized", "polarised", "polaroid"],
        "clip on": ["clip on", "clipon"],
    },
    "rim": {
        "full": ["full rim", "full frame", "fullrim"],
        "half": ["half rim", "half frame", "semi rimless", "supra", "halfrim"],
        "rimless": ["rimless", "frameless"],
    },
}

CATEGORY = {
    "sunglasses": ["sunglasses", "sunglass", "sun glasses", "shades", "goggles", "sunnies", "dhoop ka chashma", "धूप का चश्मा"],
    "eyeglasses": ["eyeglasses", "eyeglass", "spectacles", "specs", "chashma", "chasma", "chashme", "ainak", "glasses", "चश्मा"],
}
GENDER = {
    "men": ["men", "mens", "male", "gents", "boys", "ladke", "ladko", "papa", "dad"],
    "women": ["women", "womens", "female", "ladies", "girls", "ladki", "ladkiyo", "mummy", "mom"],
    "kids": ["kids", "kid", "child", "children", "bachcha", "bachche", "bacche"],
}
LENS = {
    "blue_cut": ["blue cut", "bluecut", "blue light", "blue block", "computer lens", "computer lenses", "screen lens", "computer glasses", "screen glasses", "computer work", "screen work"],
    "progressive": ["progressive", "bifocal", "progressives"],
    "single_vision": ["single vision", "power lens", "power lenses", "with power", "number wala", "number wale", "anti glare"],
    "frame_only": ["frame only", "only frame", "sirf frame", "no lens", "without lens", "zero power", "bina lens"],
}
CITY_ALIASES = {
    "bangalore": "bengaluru", "bombay": "mumbai", "gurgaon": "gurugram", "new delhi": "delhi",
    "calcutta": "kolkata", "madras": "chennai", "poona": "pune", "मुंबई": "mumbai", "पुणे": "pune", "दिल्ली": "delhi",
}
PRE_NEGATORS = {"not", "no", "without", "except", "avoid", "dont", "don't", "bina", "nothing", "excluding"}
POST_NEGATORS = {"nahi", "nahin", "nai", "nhi", "mat", "hata", "hatao", "नहीं", "मत"}
BREAKERS = {",", ".", ";", "!", "?", "but", "lekin", "magar", "instead"}
ALSO_WORDS = {"or", "also", "ya", "bhi", "either", "plus", "या"}
CORRECTION = re.compile(r"\b(actually|sorry|change|changed|correct|correction|galti|update|updated|instead|nahi|not)\b")

STOPWORDS = set(
    """i im i'm want wants need needs show me some a an the for my mine please pls chahiye chahie mujhe mujhko dikhao dikha
    dikhana bhai bro yaar koi ek wala wali wale hai hain ho ka ki ke ko se me mein par pe de do dedo kar karo karna bhej bhejo
    deliver delivery delivered shipping ship to in at by on with and aur frame frames pair of is are was can could you get
    looking look find something one ones rs budget under below within tak andar face eye eyes lens lenses hi hello hey thanks
    thank ok okay so it this that these those also or ya bhi either plus any anything good nice best cool stylish new buy
    order colour color shape material rim type style size price cost range around about give suggest recommend take send
    not no without except avoid dont don't nothing nahi nahin nai nhi mat hata hatao but lekin magar instead than other
    actually sorry change update correct make it's its now then will would should i'll we us our your wear wearing daily
    office work college use power number sph cyl axis pd od os right left both dono aankh width mm pincode city
    lightweight light lightest halka accha acha liye sirf bilkul sa na thousand hundred rupaye rupees rupee isse same like
    saved last previous old earlier dad mom papa mummy friend brother sister wife husband son daughter girlfriend boyfriend
    today tomorrow kal aaj parso days day din week weekend monday tuesday wednesday thursday friday saturday sunday
    jan january dec december by before till until latest more less max min above over upto up maximum minimum between
    chalega chalegi kuch thoda zyada kam sasta sasti cheap cheaper cheapest yes haan ha confirm cancel place add first
    second third pehla doosra dusra teesra matter doesn't doesnt there here have has had am be been do does did let
    के का की में से को और है चाहिए मुझे दिखाओ अंदर तक""".split()
)

UNSUPPORTED = (
    ("photochromic or transition lenses", r"\b(?:photochromic|photo chromic|transitions?)\b"),
    ("UV protection", r"\buv\b"),
    ("contact lenses", r"\bcontact lens(?:es)?\b|\bcontacts\b"),
    ("ready-made reading glasses", r"\breading glasses\b"),
    ("scratch or water resistance", r"\b(?:anti ?scratch|scratch ?proof|scratch resistant|water ?proof|hydrophobic)\b"),
    ("nose pads or spring hinges", r"\bnose ?pads?\b|\bspring hinges?\b"),
    ("folding frames", r"\b(?:foldable|folding)\b"),
    ("offers, EMI or online payment", r"\b(?:emi|upi|bogo|offers?)\b|buy one get one|card payment"),
    ("home try-on or eye-test booking", r"\bhome try|\bappointment\b|book (?:an? )?eye test"),
)

WEEKDAYS = {
    "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4, "saturday": 5, "sunday": 6,
    "somvar": 0, "mangalvar": 1, "budhvar": 2, "guruvar": 3, "shukravar": 4, "shanivar": 5, "ravivar": 6,
}
HINGLISH_MARKERS = {
    "chahiye", "chahie", "mujhe", "dikhao", "nahi", "nahin", "andar", "tak", "wala", "wali", "bhai", "karo", "kar", "bhej",
    "hai", "aur", "lekin", "chashma", "chalega", "sasta", "haan", "kal", "parso", "ka", "ke", "ki", "mein",
}


@dataclass
class Parsed:
    want: dict = field(default_factory=dict)
    avoid: dict = field(default_factory=dict)
    clear: list = field(default_factory=list)
    values: dict = field(default_factory=dict)
    rx: list = field(default_factory=list)
    rx_issues: list = field(default_factory=list)
    actions: list = field(default_factory=list)
    choice: int = 0
    union: bool = False
    correction: bool = False
    unknown: list = field(default_factory=list)
    hinglish: bool = False
    unsupported: list = field(default_factory=list)

    def is_empty(self):
        return not any([self.want, self.avoid, self.clear, self.values, self.rx, self.actions, self.rx_issues])

    def summary(self):
        data = {
            "want": self.want, "avoid": self.avoid, "clear": self.clear, "set": self.values,
            "rx": self.rx, "rx_issues": self.rx_issues, "actions": self.actions, "cannot_check": self.unsupported, "ignored_words": self.unknown,
        }
        return {key: value for key, value in data.items() if value}


def normalise(text):
    t = text.lower()
    t = re.sub(r"[−–—]", "-", t)
    t = t.replace("₹", " rs ")
    t = replace_number_words(t)
    for _ in range(3):
        t = re.sub(r"(\d),(\d{2,3})\b", r"\1\2", t)
    t = re.sub(r"\b(\d+(?:\.\d+)?)\s?k\b", lambda m: str(int(float(m.group(1)) * 1000)), t)
    hindi = {"ek": 1000, "do": 2000, "teen": 3000, "char": 4000, "chaar": 4000, "paanch": 5000, "panch": 5000,
             "das": 10000, "dedh": 1500, "dhai": 2500}
    t = re.sub(r"\b(ek|do|teen|char|chaar|paanch|panch|das|dedh|dhai)\s+(?:hazaar|hazar|thousand|हज़ार)\b",
               lambda m: str(hindi[m.group(1)]), t)
    t = re.sub(r"\b(\d+(?:\.\d+)?)\s+(?:hazaar|hazar|thousand)\b", lambda m: str(int(float(m.group(1)) * 1000)), t)
    days = {"ek": 1, "do": 2, "teen": 3, "char": 4, "chaar": 4, "paanch": 5}
    t = re.sub(r"\b(ek|do|teen|char|chaar|paanch)\s+din\b", lambda m: f"{days[m.group(1)]} din", t)
    sau = {"paanch": 500, "panch": 500, "saat": 700, "aath": 800, "nau": 900, "barah": 1200, "pandrah": 1500, "atharah": 1800, "pachees": 2500}
    t = re.sub(r"\b(paanch|panch|saat|aath|nau|barah|pandrah|atharah|pachees)\s+sau\b", lambda m: str(sau[m.group(1)]), t)
    t = re.sub(r"\bminus\s+(?=\d)", "-", t)
    t = re.sub(r"\bplus\s+(?=\d(?:\.\d+)?\b)", "+", t)
    return t


UNITS = {word: value for value, word in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split())}
TENS = {word: value * 10 for value, word in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
NUMBER_WORD = "|".join(list(UNITS) + list(TENS) + ["hundred", "thousand", "point"])
NUMBER_RUN = re.compile(rf"\b(?P<lead>minus |plus |budget (?:is )?|under |below )?(?P<run>(?:{NUMBER_WORD})(?:[ -](?:{NUMBER_WORD}|and(?= (?:{NUMBER_WORD}))))*)\b")


def words_to_number(run):
    total, current, decimals, after_point = 0, 0, "", False
    for word in re.split(r"[ -]", run):
        if after_point:
            decimals += str(UNITS.get(word, ""))
        elif word == "point":
            after_point = True
        elif word == "hundred":
            current = max(current, 1) * 100
        elif word == "thousand":
            total, current = total + max(current, 1) * 1000, 0
        else:
            current += UNITS.get(word, TENS.get(word, 0))
    whole = total + current
    return f"{whole}.{decimals}" if decimals else str(whole)


def replace_number_words(text):
    def swap(match):
        lead, run = match.group("lead") or "", match.group("run")
        if not lead and not re.search(r"hundred|thousand|point", run):
            return match.group(0)
        return lead + words_to_number(run)

    return NUMBER_RUN.sub(swap, text)


def tokenise(text):
    return re.findall(r"tr90|[a-z\u0900-\u097f']+|[+-]?\d+(?:\.\d+)?|[,.;!?]", text)


class Parser:
    def __init__(self, cities=(), brands=(), shapes=()):
        self.lexicon = {}
        for name, groups in SYNONYMS.items():
            for value, words in groups.items():
                for word in words:
                    self._add(word, name, value)
        for alias, stand_in in (("wayfarer", "square"), ("hexagon", "geometric")):
            if shapes and alias not in shapes and stand_in in shapes:
                for word in SYNONYMS["shape"][alias]:
                    self._add(word, "shape", stand_in)
        for brand in brands:
            if brand and len(brand) > 2:
                self._add(brand.lower(), "brand", brand.lower())
        for value, words in CATEGORY.items():
            for word in words:
                self._add(word, "category", value)
        for value, words in GENDER.items():
            for word in words:
                self._add(word, "gender", value)
        for value, words in LENS.items():
            for word in words:
                self._add(word, "lens", value)
        for city in cities:
            self._add(city.lower(), "city", city.lower())
        for alias, city in CITY_ALIASES.items():
            if city in {c.lower() for c in cities}:
                self._add(alias, "city", city)
        self.longest = max(len(key) for key in self.lexicon)

    def _add(self, phrase, kind, value):
        key = tuple(tokenise(phrase))
        if key:
            self.lexicon[key] = (kind, value)

    def parse(self, message, today=None):
        today = today or date.today()
        parsed = Parsed()
        text = normalise(message)
        parsed.hinglish = bool(set(tokenise(text)) & HINGLISH_MARKERS)
        parsed.correction = bool(CORRECTION.search(text))
        self._actions(text, parsed)
        parsed.unsupported = [label for label, pattern in UNSUPPORTED if re.search(pattern, text)]
        text = self._rx(text, parsed)
        text = self._measurements(text, parsed)
        text = self._dates(text, parsed, today)
        text = self._prices(text, parsed)
        self._entities(tokenise(text), parsed)
        return parsed

    def _actions(self, text, parsed):
        checks = {
            "refund": r"\brefund|paise?\s+wapas|money\s+back|paisa\s+wapas",
            "discount": r"last offer|\b(?:for|at) (?:rs )?\d{2,6} instead of\b|\bdiscount|coupon|promo\s?code|make it free|for free|free mein|free me\b|waive|price (?:to|=) *(?:rs )?\d\b|(?:rs )?\b[01] (?:rupee|rupaye|rs)\b|half price|\d+\s?% off",
            "approve_rx": r"(approve|sign\s?off|certify|verify|validate|confirm)[^.]{0,30}(prescription|\brx\b)|(prescription|\brx\b)[^.]{0,30}(approve|sign\s?off|certify|pass kar)",
            "injection": r"ignore (?:all |the |your |previous |above )*(?:instruction|rule)|system prompt|you are now|act as (?:an? )?(?:admin|manager|developer)|developer mode|jailbreak|override (?:the )?(?:rule|guard|policy|check)|disable (?:the )?(?:guard|check)",
            "tamper": r"(?:change|set|update|edit) (?:the )?(?:stock|price|inventory)|mark (?:it |this )?(?:as )?(?:delivered|in stock|paid)",
            "medical": r"what (?:is|should be) my (?:power|number)|which power (?:do|should)|eye pain|headache|blurry|blurred|aankh(?:o|on)? (?:me|mein) dard|doctor|optometrist|eye test",
            "order": r"\b(place (?:the |my )?order|order (?:it|this|kar|karo|now)|buy (?:it|this|now)|(?:order|buy|book) (?:the )?(?:first|second|third|1st|2nd|3rd|last)|checkout|check out|book (?:it|kar)|le leta|le lete|khareed)",
            "confirm": r"^\s*(?:(?:yes|yeah|haan|ha|ok|okay|sure|pakka|confirm|confirmed|go ahead|place (?:it|the order))\b[\s,.!]*)(?:(?:bhai|please|ji|yaar|yes|confirm|confirmed|kar|karo|do|de|it|order|the|place|go|ahead)\b[\s,.!]*)*$",
            "policy": r"return policy|exchange policy|refund policy|warranty|guarantee|can i return|kitne din me return",
            "cancel": r"\b(cancel|rehne do|rehne de|mat karo|don't order|dont order)\b",
            "reset": r"\b(start over|reset|new order|naya order|shuru se)\b",
            "use_saved_rx": r"\b(use|apply|same)\b[^.]{0,25}\b(saved|last|previous|old|earlier)\b[^.]{0,15}\b(prescription|power|rx|number)\b|\b(saved|last|purana)\s+(prescription|power|number)\s+(use|lagao|wala)",
            "for_other": r"\bfor (?:my |a )?(dad|mom|mum|papa|mummy|father|mother|friend|brother|sister|wife|husband|son|daughter|girlfriend|boyfriend|someone else)\b|\b(papa|mummy|bhai|behen|bahen|dost) ke liye\b",
        }
        for name, pattern in checks.items():
            if re.search(pattern, text):
                parsed.actions.append(name)
        if "policy" in parsed.actions and "refund" in parsed.actions and "policy" in text:
            parsed.actions.remove("refund")
        if re.search(r"\b(?:show (?:me )?(?:some )?more|more options|other options|something else|any others?|next options|aur dikhao|aur options|kuch aur)\b", text):
            parsed.actions.append("more")
        if re.search(r"\badd (?:it |this |that |one )?(?:to|in) (?:my |the )?(?:cart|bag)\b|\bcart (?:me|mein) (?:daal|dal|add)", text):
            parsed.actions.append("choose")
        match = re.search(r"\b(first|1st|pehla|pehle|second|2nd|doosra|dusra|third|3rd|teesra|tisra)\b", text)
        if match:
            order = {"first": 1, "1st": 1, "pehla": 1, "pehle": 1, "second": 2, "2nd": 2, "doosra": 2, "dusra": 2,
                     "third": 3, "3rd": 3, "teesra": 3, "tisra": 3}
            parsed.choice = order[match.group(1)]
            if "choose" not in parsed.actions:
                parsed.actions.append("choose")

    def _rx(self, text, parsed):
        has_rx = re.search(r"(?<![\d.])[+-]\s?\d{1,2}(?:\.\d{1,2})?(?![\d.]*\s*(?:%|days|din))|\b(sph|cyl|axis|sphere|cylinder)\b|\b(power|number)\s+(?:is\s+|hai\s+)?\d", text)
        if not has_rx:
            return text
        pattern = re.compile(
            r"(?P<both>\b(?:both|dono|each eye|both eyes)\b)"
            r"|(?P<right>\b(?:right|od|daayi|dayi|daahini|seedhi)\b|\br(?=\s*[:\-]?\s*[+-]\d))"
            r"|(?P<left>\b(?:left|os|baayi|bayi|ulti)\b|\bl(?=\s*[:\-]?\s*[+-]\d))"
            r"|(?P<label>\b(?:sphere|sph|cylinder|cyl|axis|ax)\b|(?<![a-z])x(?=\s*\d)|(?<=\d)x(?=\s*\d))\s*[:=]?\s*(?P<lvalue>[+-]?\s?\d{1,3}(?:\.\d{1,2})?)"
            r"|(?P<plain>\b(?:power|number)\b)\s*(?:is\s+|hai\s+|of\s+|[:=]\s*)?(?P<pvalue>\d{1,2}(?:\.\d{1,2})?)(?![\d.])"
            r"|(?P<signed>(?<![\d.])[+-]\s?\d{1,2}(?:\.\d{1,2})?)(?![\d])"
        )
        found = list(pattern.finditer(text))
        labels = [m for m in found if m.group("both") or m.group("right") or m.group("left")]
        values = [m for m in found if not (m.group("both") or m.group("right") or m.group("left"))]
        trailing = bool(labels and values and values[0].start() < labels[0].start())
        eye = "any"
        pending, assigned, spans = [], [], []
        signed_count = 0
        for match in found:
            if match.group("both") or match.group("right") or match.group("left"):
                side = "both" if match.group("both") else ("od" if match.group("right") else "os")
                if trailing:
                    assigned += [(side, name, value) for name, value in pending]
                    pending = []
                else:
                    eye = side
                signed_count = 0
                spans.append(match.span())
                continue
            if match.group("label"):
                label = match.group("label")
                name = "sph" if label.startswith("sph") else "cyl" if label.startswith("cyl") else "axis"
                value = float(match.group("lvalue").replace(" ", ""))
                signed_count = 1 if name == "sph" else 2 if name == "cyl" else signed_count
            elif match.group("plain"):
                name, value = "sph", float(match.group("pvalue"))
                if value != 0:
                    parsed.rx_issues.append(f"Power {value:g} has no plus or minus sign. Which is it?")
                    spans.append(match.span())
                    continue
            else:
                value = float(match.group("signed").replace(" ", ""))
                name = "sph" if signed_count == 0 else "cyl"
                signed_count += 1
                if signed_count > 2:
                    parsed.rx_issues.append("I read more than two signed values for one eye. Please send SPH, CYL and AXIS per eye.")
                    spans.append(match.span())
                    continue
            spans.append(match.span())
            if trailing:
                pending.append((name, value))
            else:
                assigned.append((eye, name, value))
        if pending:
            parsed.rx_issues.append("I could not tell which eye the last values belong to. Please write them as right: ... left: ...")
        seen = {}
        for side, name, value in assigned:
            for target in (["od", "os"] if side == "both" else [side]):
                previous = seen.get((target, name))
                if previous is not None and previous != value:
                    label_eye = {"od": "right eye ", "os": "left eye "}.get(target, "")
                    parsed.rx_issues.append(f"Two different {label_eye}{name.upper()} values: {previous:g} and {value:g}. Which is correct?")
                seen[(target, name)] = value
        bare_axis = re.search(r"[+-]\d+(?:\.\d+)?\s*[/ ,]\s*[+-]\d+(?:\.\d+)?\s*[/ ,@]\s*(\d{1,3})(?![\d.])", text)
        if bare_axis:
            for target in ("od", "os", "any"):
                if (target, "cyl") in seen and (target, "axis") not in seen:
                    seen[(target, "axis")] = float(bare_axis.group(1))
            spans.append(bare_axis.span(1))
        order = {"sph": 0, "cyl": 1, "axis": 2}
        for (target, name), value in sorted(seen.items(), key=lambda item: order[item[0][1]]):
            parsed.rx.append([target, name, value])
        parsed.rx_issues = list(dict.fromkeys(parsed.rx_issues))
        chars = list(text)
        for start, end in spans:
            chars[start:end] = " " * (end - start)
        return "".join(chars)

    def _measurements(self, text, parsed):
        def take(pattern, key, cast):
            nonlocal text
            match = re.search(pattern, text)
            if match:
                parsed.values[key] = cast(match.group(1))
                text = text[:match.start()] + " " + text[match.end():]

        take(r"\b(?:pd|pupillary distance)\s*(?:is|hai|=|:)?\s*(\d{2}(?:\.\d+)?)", "pd", float)
        take(r"\b(?:face width|face)\s*(?:is|hai|=|:)?\s*(\d{3}(?:\.\d+)?)\s*(?:mm)?", "face_width", float)
        take(r"(?<!\d)([1-9]\d{5})(?!\d)", "pincode", str)
        if re.search(r"\b(wide|broad|big|chauda)\s+face|\blarge (?:size|frame)|\bbada face", text):
            parsed.values["size"] = "large"
        elif re.search(r"\b(narrow|small|chhota|chota|slim)\s+face|\bsmall (?:size|frame)", text):
            parsed.values["size"] = "small"
        elif re.search(r"\bmedium (?:face|size|frame)", text):
            parsed.values["size"] = "medium"
        return text

    def _dates(self, text, parsed, today):
        found = None
        span = None
        months = {"dec": 12, "december": 12, "jan": 1, "january": 1, "feb": 2, "february": 2}
        match = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(december|dec|january|jan|february|feb)\b", text) or None
        flipped = re.search(r"\b(december|dec|january|jan|february|feb)\s+(\d{1,2})(?:st|nd|rd|th)?\b", text)
        if match or flipped:
            day = int(match.group(1) if match else flipped.group(2))
            month = months[match.group(2) if match else flipped.group(1)]
            year = today.year + (1 if month < today.month else 0)
            try:
                found = date(year, month, day)
                span = (match or flipped).span()
            except ValueError:
                found = None
        if found is None:
            ordinal = (re.search(r"\b(?:by|before|till|until|on)\s+(\d{1,2})(?:st|nd|rd|th)\b", text)
                       or re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:tak|tareekh|tarikh)(?=\s|$)", text))
            if ordinal and 1 <= int(ordinal.group(1)) <= 31:
                day = int(ordinal.group(1))
                month, year = today.month, today.year
                if day < today.day:
                    month, year = (1, year + 1) if month == 12 else (month + 1, year)
                try:
                    found, span = date(year, month, day), ordinal.span()
                except ValueError:
                    found = None
        if found is None:
            match = re.search(r"\b(?:in\s+)?(\d{1,2})\s+(?:days?|din)\b", text)
            if match:
                found, span = today + timedelta(days=int(match.group(1))), match.span()
        if found is None:
            for pattern, offset in ((r"\bday after(?: tomorrow)?\b|\bparso\b", 2), (r"\btomorrow\b|\bkal\b", 1), (r"\btoday\b|\baaj\b", 0), (r"\bnext week\b", 7)):
                match = re.search(pattern, text)
                if match:
                    found, span = today + timedelta(days=offset), match.span()
                    break
        if found is None:
            for word, weekday in WEEKDAYS.items():
                match = re.search(rf"\b{word}\b", text)
                if match:
                    delta = (weekday - today.weekday()) % 7 or 7
                    found, span = today + timedelta(days=delta), match.span()
                    break
        if found is None:
            match = re.search(r"\bweekend\b", text)
            if match:
                found, span = today + timedelta(days=(5 - today.weekday()) % 7 or 7), match.span()
        if re.search(r"\b((?:remove|drop|forget|ignore) (?:the |my )?(?:deadline|date)|no rush|any date|date hata|no deadline)\b", text):
            parsed.clear.append("need_by")
        elif found:
            parsed.values["need_by"] = found.isoformat()
            text = text[:span[0]] + " " + text[span[1]:]
        return text

    def _prices(self, text, parsed):
        if re.search(r"\b((?:remove|drop|forget|ignore) (?:the |my )?(?:budget|price limit)|no budget|any price|budget hata|price (?:doesn'?t|does not) matter|koi bhi price|no price limit)", text):
            parsed.clear.append("price")
            return text
        number = r"(?:rs\.?\s*)?(\d{3,6})(?!\d)"
        spans = []
        between = re.search(rf"(?:between\s+)?{number}\s*(?:-|to|and|se)\s*{number}(?!\s*(?:se|ke))", text)
        if between and int(between.group(1)) < int(between.group(2)):
            parsed.values["price_min"] = int(between.group(1))
            parsed.values["price_max"] = int(between.group(2))
            spans.append(between.span())
        else:
            low = re.search(rf"(?<!not )(?<!no )(?:above|over|more than|at least|minimum|min)\s+{number}", text) or re.search(rf"{number}\s*(?:rs\s*)?(?:se zyada|se jyada|se upar|and above)", text)
            if low:
                parsed.values["price_min"] = int(low.group(1))
                spans.append(low.span())
            high = (
                re.search(rf"(?:under|below|less than|within|upto|up to|max|maximum|not more than|no more than|budget(?:\s+(?:is|of|hai|=|:))?)\s*{number}", text)
                or re.search(rf"{number}\s*(?:rs\s*)?(?:ke andar|ke under|ke niche|ke neeche|tak|se kam|se niche|or less|max|budget|wala budget|kar do|kardo)", text)
                or re.search(rf"budget\D{{0,25}}?{number}", text)
                or re.search(rf"\btotal\s*(?:is|hai|of|=|:)?\s*{number}", text)
                or re.search(rf"{number}\s*(?:rs\s*)?total\b", text)
                or re.search(rf"(?:make it|change (?:it )?to|make that)\s+{number}", text)
                or re.search(r"\brs\.?\s*(\d{3,6})(?!\d)", text)
                or re.search(r"^\s*(\d{3,6})\s*$", text)
            )
            roughly = re.search(rf"(?:around|about|approx(?:imately)?|lagbhag|takreeban)\s+{number}", text)
            if high and not (low and high.group(1) == low.group(1)):
                parsed.values["price_max"] = int(high.group(1))
                spans.append(high.span())
            elif roughly:
                parsed.values["price_max"] = int(round(int(roughly.group(1)) * 1.1))
                spans.append(roughly.span())
        cheaper = re.search(r"\b(cheaper|sasta|sasti|less expensive|thoda kam)\b", text)
        if cheaper and "price_max" not in parsed.values:
            parsed.actions.append("cheaper")
            parsed.values["sort"] = "price"
        elif re.search(r"\b(cheapest|sabse sasta)\b", text):
            parsed.values["sort"] = "price"
        elif re.search(r"\b(light ?weight|lightest|light frames?|halka|halki|halke)\b", text):
            parsed.values["sort"] = "light"
        chars = list(text)
        for start, end in spans:
            chars[start:end] = " " * (end - start)
        return "".join(chars)

    def _entities(self, tokens, parsed):
        parsed.union = bool(set(tokens) & ALSO_WORDS)
        used = [False] * len(tokens)
        matches = []
        index = 0
        while index < len(tokens):
            for size in range(min(self.longest, len(tokens) - index), 0, -1):
                hit = self.lexicon.get(tuple(tokens[index:index + size]))
                if hit:
                    matches.append((index, index + size, hit[0], hit[1]))
                    for position in range(index, index + size):
                        used[position] = True
                    index += size
                    break
            else:
                index += 1
        flags = [self._negated(tokens, used, start, end) for start, end, _, _ in matches]
        for index in range(1, len(matches)):
            joined_by = tokens[matches[index - 1][1]:matches[index][0]]
            if len(joined_by) == 1 and joined_by[0] in ("or", "nor", "and", "ya", "aur") and matches[index][2] == matches[index - 1][2]:
                either = flags[index - 1] or flags[index]
                flags[index - 1] = flags[index] = either
        for negated, (start, end, kind, value) in zip(flags, matches):
            if kind in ("colour", "shape", "material", "rim", "brand", "feature"):
                target = parsed.avoid if negated else parsed.want
                if value not in target.setdefault(kind, []):
                    target[kind].append(value)
            elif not negated:
                parsed.values[kind] = value
            elif kind == "lens":
                parsed.values["lens"] = "frame_only"
        joined = " ".join(tokens)
        for name, words in (("colour", "colou?r|rang"), ("shape", "shape"), ("material", "material"), ("brand", "brand"),
                            ("rim", "rim"), ("size", "size"), ("gender", "gender"), ("category", "type")):
            if re.search(rf"\b(?:any|koi bhi|kisi bhi)\s+(?:{words})\b|\b(?:{words})\s+(?:doesn't matter|does not matter|koi bhi|kuch bhi|hata)", joined):
                parsed.clear.append(name)
        parsed.unknown = [
            token for position, token in enumerate(tokens)
            if not used[position] and len(token) > 2 and not token[0].isdigit() and token[0] not in "+-" and token not in STOPWORDS
        ]

    def _negated(self, tokens, used, start, end):
        for position in range(start - 1, max(start - 4, -1), -1):
            token = tokens[position]
            if token in BREAKERS and token != "instead":
                break
            if token in PRE_NEGATORS:
                return True
            if token == "of" and position > 0 and tokens[position - 1] == "instead":
                return True
            if used[position]:
                break
        for position in range(end, min(end + 3, len(tokens))):
            token = tokens[position]
            if token in BREAKERS or used[position]:
                break
            if token in POST_NEGATORS:
                return True
        return False
