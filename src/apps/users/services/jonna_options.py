# Allowed values from @dicebear/styles 11.2.0 jonna.json.
JONNA_CHOICES: dict[str, frozenset[str]] = {
    "bust": frozenset(["broad", "medium", "slim"]),
    "clothes": frozenset(
        [
            "apron",
            "blazer",
            "block",
            "bowTie",
            "cardigan",
            "crew",
            "dots",
            "dungarees",
            "grid",
            "hoodie",
            "knitVest",
            "kurta",
            "pinstripe",
            "polo",
            "ringer",
            "roundCollar",
            "scarf",
            "scoop",
            "scrubs",
            "shirt",
            "tank",
            "tie",
            "turtleneck",
            "varsity",
            "vee",
            "wideStripe",
            "workVest",
            "wrap",
            "zigzag",
        ]
    ),
    "details": frozenset(
        [
            "birthmark",
            "blush",
            "dimples",
            "fineLines",
            "freckles",
            "mole",
            "vitiligo",
            "wrinkles",
            "none",
        ]
    ),
    "earrings": frozenset(["bar", "beads", "drop", "hoop", "stud", "none"]),
    "eyebrows": frozenset(
        ["bold", "flat", "lifted", "raised", "soft", "worried", "none"]
    ),
    "eyes": frozenset(
        [
            "aside",
            "asleep",
            "downturned",
            "happy",
            "lashes",
            "round",
            "tapered",
            "upturned",
            "upward",
            "wink",
        ]
    ),
    "facialHair": frozenset(
        [
            "chinCurtain",
            "circle",
            "full",
            "goatee",
            "long",
            "mustache",
            "mustacheGoatee",
            "walrus",
            "none",
        ]
    ),
    "glasses": frozenset(
        ["browline", "catEye", "panto", "pantoShades", "shades", "square", "none"]
    ),
    "hair": frozenset(
        [
            "afro",
            "bald",
            "balding",
            "beanie",
            "beanieLong",
            "beret",
            "bob",
            "bobPart",
            "boxBraids",
            "braid",
            "bucketHat",
            "bucketHatBob",
            "buzz",
            "cap",
            "capLong",
            "coiledKnots",
            "cornrows",
            "crop",
            "curls",
            "curly",
            "curlyBob",
            "curtains",
            "fade",
            "fringe",
            "halfUp",
            "headband",
            "headscarf",
            "headwrap",
            "highTop",
            "locs",
            "long",
            "lowBun",
            "mop",
            "ponytail",
            "puffs",
            "quiff",
            "receding",
            "shag",
            "sidePart",
            "spaceBuns",
            "sunHat",
            "swoop",
            "topKnot",
            "turban",
            "twinBraids",
            "undercut",
            "wavy",
        ]
    ),
    "head": frozenset(["full", "long", "round", "slim", "square"]),
    "hearingAid": frozenset(["behindEar", "implant", "none"]),
    "mouth": frozenset(
        [
            "aside",
            "beam",
            "cheer",
            "content",
            "flat",
            "frown",
            "fullLips",
            "grin",
            "laugh",
            "lips",
            "oh",
            "open",
            "pout",
            "smile",
            "smilingFullLips",
            "smilingLips",
            "smirk",
        ]
    ),
    "nose": frozenset(
        ["broad", "button", "curved", "long", "round", "soft", "straight", "wide"]
    ),
    "backgroundColor": frozenset(
        ["#cef0e9", "#d2f0df", "#e1e9fe", "#ece6fb", "#f9e7d0", "#fde4dc", "#feeec5"]
    ),
    "accentColor": frozenset(
        ["#2b3560", "#b4ead6", "#d6c8ff", "#ffc4c9", "#ffe0a3", "#ffffff"]
    ),
    "clothesColor": frozenset(
        [
            "#1fa393",
            "#219e6e",
            "#2f67cd",
            "#7e5bd2",
            "#a4c3fb",
            "#e53a44",
            "#f6aa25",
            "#f88cb0",
            "#ffffff",
        ]
    ),
    "earringsColor": frozenset(["#2f67cd", "#e53a44", "#f6aa25", "#ffffff"]),
    "glassesColor": frozenset(
        ["#1c171d", "#2f67cd", "#7e5bd2", "#a4c3fb", "#d42f40", "#f6aa25"]
    ),
    "hairColor": frozenset(
        [
            "#241d22",
            "#2c282b",
            "#2f1f1b",
            "#3c231b",
            "#4a2c1f",
            "#553422",
            "#605a68",
            "#642025",
            "#65402a",
            "#85818f",
            "#9b3025",
            "#9c7443",
            "#aab3c7",
            "#d9ad5c",
        ]
    ),
    "headwearColor": frozenset(
        ["#156245", "#2b3560", "#2f67cd", "#7e5bd2", "#f6aa25", "#f97d62"]
    ),
    "hearingAidColor": frozenset(["#2f67cd", "#7e5bd2", "#8e97b0", "#e53a44"]),
    "inkColor": frozenset(["#1c171d"]),
    "skinColor": frozenset(
        [
            "#7d4a38",
            "#8f5740",
            "#a0643e",
            "#b5774a",
            "#cd884b",
            "#dea569",
            "#f2ba8f",
            "#fccca6",
        ]
    ),
}
