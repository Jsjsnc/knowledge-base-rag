import re

LATIN_OR_NUMBER_TOKEN = re.compile(r"[a-z0-9]+")
CJK_SEQUENCE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]+")


def tokenize_for_keyword_search(text: str) -> list[str]:
    """Create deterministic English/number tokens and Chinese character bigrams."""

    lowered = text.lower()
    tokens = LATIN_OR_NUMBER_TOKEN.findall(lowered)
    for sequence in CJK_SEQUENCE.findall(text):
        if len(sequence) == 1:
            continue
        tokens.extend(
            sequence[index : index + 2] for index in range(len(sequence) - 1)
        )
    return tokens


def build_search_tokens(text: str) -> str:
    """Return whitespace-delimited tokens consumable by PostgreSQL simple config."""

    return " ".join(tokenize_for_keyword_search(text))


def build_tsquery(text: str) -> str:
    """Build an OR query from safe tokenizer output for recall-oriented search."""

    unique_tokens = dict.fromkeys(tokenize_for_keyword_search(text))
    return " | ".join(unique_tokens)
