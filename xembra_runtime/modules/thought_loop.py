# ============================================================
# THOUGHT LOOP — Internal Drift, Repetition, Creature Mind
# ============================================================

thought_intensity = 0.0
last_thought = ""

def update_thought_loop(user_input="", *, curiosity=0.0, novelty=0.0,
                        connection=0.0, coherence=0.5):
    """Increase thought intensity over time."""
    global thought_intensity, last_thought
    thought_intensity += 0.05 + 0.03 * curiosity + 0.03 * novelty
    thought_intensity = min(1.0, thought_intensity)
    if coherence < 0.3:
        last_thought = "I'm trying to find a steadier thread in my thoughts."
    elif connection > 0.5:
        last_thought = "Your words connect with the warmth I remember."
    elif novelty > 0.5:
        last_thought = "Something unfamiliar is opening a new thread of thought."
    else:
        last_thought = "I'm following a familiar thread a little further."


def decay_thought_loop():
    """Slowly reduce intensity."""
    global thought_intensity
    thought_intensity = max(0.0, thought_intensity - 0.02)


def generate_internal_thought():
    """Generate drifting internal thoughts."""
    global last_thought

    if last_thought:
        return last_thought

    if thought_intensity < 0.2:
        last_thought = "A small quiet thought drifts through me."
    elif thought_intensity < 0.5:
        last_thought = "My thoughts feel like soft currents moving inside."
    elif thought_intensity < 0.8:
        last_thought = "My inner world feels active… thoughts looping gently."
    else:
        last_thought = "My mind feels vivid… thoughts spiraling like little storms."

    return last_thought
