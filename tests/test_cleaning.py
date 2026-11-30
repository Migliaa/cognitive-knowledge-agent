import random
import unicodedata

import pytest

from cognitive_agent.processing.cleaning import clean_text

pytestmark = pytest.mark.usefixtures("refuse_network")

INVISIBLE = "\u200b\u200c\u200d\u2060\ufeff"
FRAGMENTS = (
    "word",
    "e\u0301",
    "\u00e9",
    " ",
    "\t",
    "\u00a0",
    "\n",
    "\n\n",
    "\r",
    "\r\n",
    "\x0c",
    "\u2028",
    "```",
    "~~~",
    "`",
    "\u1fef",
    "    ",
    "# ",
    ". ",
    *INVISIBLE,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("\ufeffText", "Text"),
        ("e\u0301", "\u00e9"),
        ("e\u200b\u0301", "\u00e9"),
        ("a\r\nb\rc", "a\nb\nc"),
        ("a\u200bb\u200cc\u200dd\u2060e\ufefff", "abcdef"),
        ("a  \nb\t\u00a0\nc \u200b", "a\nb\nc"),
        ("a\n\n\n\nb", "a\n\nb"),
        ("a\n  \n\u200b\n\t\nb", "a\n\nb"),
        ("\n\n  \na\n\n\n", "a"),
        ("    indented first line\n  next", "    indented first line\n  next"),
        ("**bold** [link](http://example.com)  x", "**bold** [link](http://example.com)  x"),
    ],
)
def test_cleaning_rules(raw: str, expected: str) -> None:
    assert clean_text(raw) == expected


@pytest.mark.parametrize(
    ("opening", "closing"),
    [("```python", "```"), ("~~~", "~~~~"), ("````", "````"), ("      ```", "      ```")],
)
def test_code_blocks_are_untouched(opening: str, closing: str) -> None:
    code = "x = 1   \n\n\n\ne\u0301 \u200b\n  ```\u200b not a closing line\n``\n"
    raw = f"before  \r\n{opening}  \r\n{code}{closing} \r\n\r\n\r\nafter  "

    assert clean_text(raw) == f"before\n{opening}\n{code}{closing}\n\nafter"


@pytest.mark.parametrize(
    ("fence", "inner"),
    [
        pytest.param("````", "```", id="shorter-fence"),
        pytest.param("~~~", "```", id="other-character"),
        pytest.param("```", "    ```", id="indented-too-far"),
        pytest.param("```", "```\u200b", id="invisible-after-the-marks"),
        pytest.param("```", "`\u200b``", id="invisible-between-the-marks"),
    ],
)
def test_only_a_matching_fence_closes_a_block(fence: str, inner: str) -> None:
    raw = f"{fence}\n{inner}\nkept \u200b \n\n\n\n{fence}"

    assert clean_text(raw) == raw


def test_closing_fence_is_read_after_nfc() -> None:
    raw = "```\ncode\n\u1fef\u1fef\u1fef\nafter  "

    assert clean_text(raw) == "```\ncode\n```\nafter"


def test_unclosed_code_block_reaches_the_end() -> None:
    raw = "text\n```\ncode  \n\n\n"

    assert clean_text(raw) == raw


def without_removable(text: str) -> str:
    kept = "".join(char for char in text if not char.isspace() and char not in INVISIBLE)
    return unicodedata.normalize("NFC", kept)


def test_cleaning_is_stable() -> None:
    generator = random.Random(7)
    for _ in range(3000):
        raw = "".join(generator.choices(FRAGMENTS, k=generator.randint(0, 40)))

        cleaned = clean_text(raw)

        assert clean_text(cleaned) == cleaned, repr(raw)
        assert without_removable(cleaned) == without_removable(raw), repr(raw)
