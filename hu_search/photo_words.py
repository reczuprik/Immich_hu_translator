"""One-word searches where the model picks a meaning nobody searches a photo by, or none at all (D-R1-11).

Used only when the whole search is this one word; in a phrase the model sees the context. Measured over 269 single words
in S6 (tests/photo_words*.csv): everything not listed here goes to the model.
"""

PHOTO_WORDS = {  # Hungarian: English           what the model says
    'barna': 'brown',  # brunette
    'bécs': 'vienna',  # Bécs
    'dér': 'frost',  # dér
    'fa': 'tree',  # wood
    'farsang': 'carnival',  # Farsang
    'kirándulás': 'hiking',  # tour
    'lepke': 'butterfly',  # leprosy
    'levél': 'leaf',  # letter
    'lépcső': 'stairs',  # steps
    'meggy': 'sour cherries',  # meggy
    'mező': 'field',  # Field 1
    'motor': 'motorcycle',  # engine
    'nadrág': 'trousers',  # shorts
    'nap': 'sun',  # day
    'nevet': 'laughing',  # name
    'óra': 'clock',  # hours
    'park': 'park',  # Park Park
    'part': 'shore',  # Party: `párt` is far more common, so an accent seems to be missing
    'párizs': 'paris',  # Parisian
    'rom': 'ruins',  # rom
    'róma': 'rome',  # roma
    'színes': 'colorful',  # color
    'szomszéd': 'neighbor',  # neighborhood
    'tábla': 'sign',  # Table 1
    'toll': 'feather',  # pen
    'van': 'van',  # vans; the Hungarian word means "there is", which nobody searches alone
}
