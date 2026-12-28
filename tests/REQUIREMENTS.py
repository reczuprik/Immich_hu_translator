"""Every requirement: ID -> (state, text). `built` needs at least one test marked ``@pytest.mark.req('ID')``.

check.py fails when a `built` requirement has no linked test, or a test names an unknown ID. A requirement that only the
home server can show (`gate`) is closed by the user gate in the plan, not by a test. IDs: `scripts/dev/next_id.py SQ`.
"""

STATES = ('planned', 'built', 'gate')

REQUIREMENTS = {
    # Search quality (brief goals 1-3)
    'SQ1': (
        'gate',
        'at least 8 of 10 general Hungarian queries give results as good as the same query in English (D-R1-8)',
    ),
    'SQ2': ('built', 'missing accents and typos still give the intended English text'),
    'SQ3': (
        'built',
        'English text reaches the model unchanged, whatever the app language; '
        'a single word that is also a Hungarian word counts as Hungarian (D-R1-9)',
    ),
    'SQ4': ('built', 'the language tag is forwarded as the app sent it (D-R1-5)'),
    # Resources (goals 4-5), added by this service, measured on its own processes
    'RS1': ('built', 'under 400 MB memory while searching'),
    'RS2': ('built', 'under 60 MB memory when idle'),
    'RS3': ('built', 'under 1 s added to a search'),
    'RS4': ('built', 'under 5 s added to the first search after a pause'),
    # Safety (boundaries)
    'SF1': ('built', 'any failure in text handling forwards the original request unchanged'),
    'SF2': ('built', 'image requests pass through byte for byte, response included'),
    'SF3': (
        'built',
        'own timeout on every call to the real ML service; a hang there or here ends in an error',
    ),
    'SF4': (
        'built',
        'at runtime the service connects only to the configured Immich machine learning address',
    ),
    'SF5': ('built', '/ping is answered within the 2 s Immich allows, also while busy or upstream hangs'),
    # Operation
    'OP1': ('gate', 'removed by deleting one URL in the Immich settings; Immich then works as before'),
    'OP2': ('built', 'the log says for each search whether it was translated, never its text'),
    # Privacy of this repo
    'PV1': ('built', 'no private address, e-mail or local/ file is tracked in git'),
    # Workflow tools
    'WF1': (
        'built',
        'plan_state.py names the next startable step, prints one step and counts the steps left',
    ),
    'WF2': ('built', 'a built requirement without a test, or a test with an unknown ID, fails the check'),
    'WF3': ('built', 'next_id.py never offers an ID that is already used'),
}
