# ============================================================
# MEMORY SYSTEM — Episodic Storage & Recall
# ============================================================

memory_log = []

from .novelty import meaningful_words

def store_memory(user_input):
    """Store user input as a memory."""
    if len(memory_log) >= 200:
        memory_log.pop(0)  # prevent infinite growth
    memory_log.append(user_input)


def memory_based_dialogue(user_input):
    """Respond using memory if something matches."""
    words = meaningful_words(user_input)

    # Look for repeated themes
    for mem in reversed(memory_log):
        if words & meaningful_words(mem):
            return f"I remember when you said: '{mem}'. It echoes a little now."

    # No memory match
    return None
