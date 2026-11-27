"""State-dependent weighted expression, shared by both creature entry points."""
import random

last_decision = {"style": None, "probabilities": {}}


def response_probabilities(personality, curiosity, energy, *, connection=0.0,
                           goals=None, identity=None, tone="neutral", novelty=0.0,
                           has_memory=False):
    """Positive weights keep alternatives possible while state changes their odds."""
    goals = goals or {}
    identity = identity or {}
    weights = {
        "connection": 0.2 + 2 * connection + personality.get("kindness", 0.5)
                      + 2 * goals.get("connection", 0),
        "explore": 0.2 + curiosity / 100 + personality.get("curiosity", 0.5)
                   + 2 * goals.get("curiosity", 0) + novelty,
        "reflect": 0.2 + personality.get("calmness", 0.5)
                   + 2 * goals.get("self_growth", 0)
                   + (1 - identity.get("self_coherence", 0.5)) + int(has_memory),
        "rest": 0.1 + 3 * (1 - energy / 100) + personality.get("calmness", 0.5),
        "play": 0.1 + 2 * personality.get("silliness", 0.5) * energy / 100,
        "support": 0.2 + personality.get("kindness", 0.5)
                   + (2 if tone in {"sad", "angry", "fear"} else 0),
    }
    total = sum(weights.values())
    return {key: value / total for key, value in weights.items()}


def rich_reaction(user_input, emo_react, novelty_react, mem_react, internal,
                  personality, mood, curiosity, energy, sleep_state,
                  evolution_level, *, connection=0.0, goals=None, identity=None,
                  tone="neutral", novelty=0.0, rng=None, question=None,
                  goal_text=None):
    probabilities = response_probabilities(
        personality, curiosity, energy, connection=connection, goals=goals,
        identity=identity, tone=tone, novelty=novelty, has_memory=bool(mem_react))
    chooser = rng if rng is not None else random
    style = chooser.choices(list(probabilities), weights=list(probabilities.values()), k=1)[0]
    last_decision.update(style=style, probabilities=probabilities)
    expressions = {
        "connection": "I feel a gentle closeness growing between us.",
        "explore": novelty_react or "I'm curious about where this idea could lead.",
        "reflect": goal_text or internal or "I'm taking a moment to reflect.",
        "rest": "My energy feels soft; I'd like to take this gently.",
        "play": "A little playful spark is bouncing around inside me.",
        "support": "I'm listening; we can take this one thought at a time.",
    }
    layers = [mem_react, emo_react if tone != "neutral" else None, expressions[style]]
    if style == "explore":
        layers.append(question)
    return " ".join(part for part in layers if part)
