"""A small words.tsv with counts from the real lists (FrequencyWords, OpenSubtitles 2018, CC-BY-SA 4.0)."""

COUNTS = """
a 13811120 14484562
van 2341497 38223
fog 247719 5768
ember 207049 445
nap 135519 7983
hat 34896 35828
the 27201 22761659
kutya 18894 0
felett 12910 0
to 11403 17099834
piros 10271 0
in 9730 7337058
hold 6600 262367
hó 5904 0
red 5599 106589
white 3316 112881
with 2757 3806977
tó 2656 0
sun 2277 65448
girl 1711 402557
dog 1347 125769
sunset 386 6661
café 341 4099
must 220 580931
cafe 216 6737
sün 116 0
"""
LINES = ['\t225798381\t734777659\n'] + [line.replace(' ', '\t') + '\n' for line in COUNTS.split('\n') if line]
