"""Explicit packaged-app smoke check; no hotkeys, network, vault or game pause."""
import json
from pathlib import Path
import tkinter as tk
from word_lookup_version import __version__


def run(path: str) -> None:
    from PIL import Image, ImageDraw, ImageFont
    from word_lookup_lexicon import lookup
    from word_lookup_ocr_budget import create_rapid_engine
    import numpy as np
    # Instantiate the real bundled backend and read text through every OCR stage.
    engine = create_rapid_engine(1, 640)
    sample = Image.new('RGB', (480, 100), 'white')
    ImageDraw.Draw(sample).text((20, 30), 'Open the northern gate', fill='black',
                                font=ImageFont.load_default(size=32))
    recognized, _elapsed = engine(np.asarray(sample), use_cls=False)
    assert 'northern' in ' '.join(line[1] for line in recognized or [])
    # The tray is optional in a Python setup, so its absence is otherwise silent.
    import pystray
    from word_lookup_theme import AUDIO_OK, TRAY_OK
    from word_lookup_window_controller import make_tray_icon
    assert TRAY_OK and AUDIO_OK
    pystray.Icon('WordLookup-self-test', make_tray_icon())
    import ctranslate2
    import sentencepiece
    assert ctranslate2.get_supported_compute_types("cpu")
    assert sentencepiece.SentencePieceProcessor
    from keyring.backends.Windows import WinVaultKeyring
    assert WinVaultKeyring
    assert lookup('kindness')
    from word_lookup_wordnet import WordNet
    assert WordNet().lookup(['wolves'])['base'] == 'wolf'
    from word_lookup_i18n import translator
    assert translator('en').gettext('Головна') == 'Home'
    from datetime import datetime, timezone
    from word_lookup_review import previews
    assert len(previews(None, datetime.now(timezone.utc))) == 4
    # Deferred imports must also work inside the frozen bundle on first use.
    from wordlookup.network.policy import LockedSession
    session = LockedSession({'User-Agent': 'WordLookup-self-test'})
    try:
        assert session.headers['User-Agent'] == 'WordLookup-self-test'
        import requests
        assert Path(requests.certs.where()).is_file()
    finally:
        session.close()
    root = tk.Tk()
    try:
        root.withdraw()
        root.update_idletasks()
        output = {'ok': True, 'version': __version__, 'tk': str(root.tk.call('info', 'patchlevel'))}
    finally:
        root.destroy()
    Path(path).write_text(json.dumps(output), encoding='utf-8')
