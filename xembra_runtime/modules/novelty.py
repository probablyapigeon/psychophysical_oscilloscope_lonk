# ============================================================
# NOVELTY SYSTEM — Detecting New Words & Ideas
# ============================================================

STOPWORDS = {"a", "an", "the", "are", "is", "am", "you", "i", "to", "of", "and"}
MEMORY = set()

import re


def meaningful_words(text):
    """Use the same token rules when measuring and learning novelty."""
    return {w for w in re.findall(r"\b\w+\b", text.lower())
            if w not in STOPWORDS and len(w) > 2}


def store_memory(user_input):
    """Store meaningful words into MEMORY."""
    MEMORY.update(meaningful_words(user_input))


def detect_novelty(user_input):
    """Return novelty score based on new words."""
    meaningful = meaningful_words(user_input)

    if not meaningful:
        return 0.0

    new_words = [w for w in meaningful if w not in MEMORY]
    novelty_score = len(new_words) / len(meaningful)
    return novelty_score


def novelty_reaction(score):
    """Return a reaction based on novelty level."""
    if score > 0.7:
        return "Ooh! Something new!"
    if score > 0.3:
        return "That's interesting..."
    return None
