# Word Lookup 8.14.0

[Українською](README.md)

A dictionary over your game: it reads the English word under the cursor (OCR) and shows the translation,
definitions and examples on top of the game. Words can be saved, reviewed and sent to Anki.
Translation goes from English to Ukrainian, Polish, German, French, Spanish, Italian, Czech or Turkish.

## Start on Windows

- **EXE:** extract the whole `WordLookup` folder and run `WordLookup.exe`. Python is not needed.
- **Source code:** install Python 3.11–3.13 x64, then run `install.bat` and `start.bat`.

The interface starts in Ukrainian. Choose **English** in “Мова інтерфейсу / Interface language”: it is on the first
step of the setup guide and on the home tab. The language changes at once.

Use the **Borderless window** mode in the game; the card may not appear over a fullscreen picture.

## Main actions

| Action | Default |
|---|---|
| Look up the word under the cursor | Middle mouse button or Ctrl+Alt+D |
| Choose a word on a frozen frame | Ctrl+Alt+R |
| Translate the line under the cursor | Ctrl+Alt+L |
| Translate the selected text | Ctrl+Alt+T |
| Controlled cursor for games that capture the mouse | Ctrl+Alt+G |
| Save the word from the card | Ctrl+Enter |

All shortcuts can be changed on the “Keys and mouse” tab.

**Gamepad** (Xbox and compatible): L3 + R3 freezes the frame, the D-pad chooses a word, the left stick moves a free
sight, A opens the card, B closes it. LB (L1) translates the whole line. While RB (R1) is held, the D-pad adds words and the stick
stretches a frame from the sight; release it to translate. The buttons can be changed on the same tab. DualSense and DualShock 4 work
directly, by cable or Bluetooth: ✕ opens the card, ○ closes it. The game receives the same presses, so a gamepad is
more convenient with the game pause on.

**Reviews:** “Review words” takes the words that are due. Answer 1 again, 2 hard, 3 good or 4 easy; each button shows
when the word returns.

**Without the internet:** definitions come from the bundled Open English WordNet. Translation needs a local Argos
model, see “Dictionary” → local models.

## Privacy

Online lookup sends the word and, for context, its sentence to the sources allowed on the “Dictionary” tab.
Screenshots stay on your computer. The log contains the words you looked up; review it before sharing. It is in Ukrainian.

The detailed documentation is in Ukrainian. Code: all rights reserved, see [LICENSE](LICENSE).
Libraries and data have their own licenses, see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
