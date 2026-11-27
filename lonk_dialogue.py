"""Small compositional dialogue grammar. No model, service, or network access.

This deliberately handles a limited grammar rather than claiming to understand
arbitrary English. Facts are attributed to the speaker, not invented as world events.
"""
import random
import re
from collections import Counter
import copy
from lonk_semantics import SemanticTrace, compress
from lonk_visuals import learn_emojis, express_emojis


class DialogueGenerator:
    conversational_swearing = False
    EMOTION_WORDS = set('sad happy curious calm nervous angry afraid tired lonely peaceful joyful excited'.split())
    KNOCK_JOKES = (
        ('Moss', 'Moss you really make me knock twice?'),
        ('Acorn', 'Acorn barely reach the knocker from down here.'),
    )
    FEELING_SITUATIONS = {
        'xenic': 'I might feel xenic when I find something strange and want to take a closer look',
        'xenowarm': 'I might feel xenowarm when a familiar Lonk keeps me company while I rest',
        'xenofear': 'I might feel xenofear when something moves nearby and I cannot tell whether it is dangerous',
        'xenoshy': 'I might feel xenoshy when I want to greet an unfamiliar Lonk and hesitate',
        'xenophilous': 'I might feel xenophilous when something unfamiliar makes me want to come closer',
        'xenoanger': 'I might feel xenoanger when someone grabs something I was trying to protect',
        'xenojoy': 'I might feel xenojoy when I find a Golden Acorn after a long search',
        'xenolove': 'I might feel xenolove when a Lonk I care about comes back safely',
        'xenolethargic': 'I might feel xenolethargic when even taking another step sounds like too much effort',
    }
    # Inflection data, not complete response sentences.
    VERBS = {
        'poop': ('poops', 'pooped'), 'sleep': ('sleeps', 'slept'),
        'laugh': ('laughs', 'laughed'), 'rest': ('rests', 'rested'),
        'sneeze': ('sneezes', 'sneezed'),
        'explore': ('explores', 'explored'), 'think': ('thinks', 'thought'),
        'lick': ('licks', 'licked'),
        'buy': ('buys', 'bought'), 'trade': ('trades', 'traded'),
        'get': ('gets', 'got'),
        'give': ('gives', 'gave'), 'show': ('shows', 'showed'), 'open': ('opens', 'opened'),
        'like': ('likes', 'liked'), 'love': ('loves', 'loved'),
        'hate': ('hates', 'hated'), 'want': ('wants', 'wanted'),
        'need': ('needs', 'needed'), 'find': ('finds', 'found'),
        'have': ('has', 'had'), 'lose': ('loses', 'lost'),
        'see': ('sees', 'saw'), 'take': ('takes', 'took'),
        'steal': ('steals', 'stole'), 'eat': ('eats', 'ate'),
        'learn': ('learns', 'learned'), 'teach': ('teaches', 'taught'),
        'bonk': ('bonks', 'bonked'), 'hurt': ('hurts', 'hurt'),
        'attack': ('attacks', 'attacked'), 'help': ('helps', 'helped'),
        'know': ('knows', 'knew'), 'feel': ('feels', 'felt'),
    }
    OBJECT_OPTIONAL = {'poop', 'sleep', 'laugh', 'rest', 'sneeze'}
    RELATION_ROLES = {
        'give': {'to': 'recipient'}, 'show': {'to': 'recipient'},
        'teach': {'to': 'recipient'}, 'buy': {'from': 'source', 'with': 'payment'},
        'take': {'from': 'source'}, 'steal': {'from': 'source'},
        'open': {'with': 'tool'}, 'bonk': {'with': 'tool'},
    }
    LOCATION_ACTIONS = {'find', 'see', 'lose', 'eat', 'take', 'buy', 'trade',
                        'give', 'show', 'open', 'bonk', 'sleep', 'rest'}
    PROGRESSIVE = {
        'pooping': 'poop', 'sleeping': 'sleep', 'laughing': 'laugh',
        'resting': 'rest', 'sneezing': 'sneeze', 'exploring': 'explore',
        'thinking': 'think', 'eating': 'eat', 'learning': 'learn', 'licking': 'lick',
    }
    NO_CRUSH = re.compile(
        r"\b(?:no crush|(?:can(?:'t|t| not|not)|do(?:n't|nt| not)) (?:have a crush|crush)\b"
        r"|(?:stop|don't|dont|do not) crushing\b)", re.I)

    @classmethod
    def rejects_crush(cls, text):
        return bool(cls.NO_CRUSH.search(text.replace('\u2019', "'")))
    COLORS = set('red blue green yellow purple pink orange white black gray grey gold silver brown'.split())
    WORD_GLUE = set(('a an the i you he she it we they me my your our their his her '
                     'this that these those am is are was were be been being do does did '
                     'not no yes and or but if then of to for from with in on at by about '
                     'what who why where when how which can could would should will shall '
                     'have has had very more most some any just still also really so as '
                     'hello hi hey greetings word words mean means teach please say said '
                     'today yesterday nothing something anything everything').split())

    def __init__(self, lonk_ref=None):
        self.lonk = lonk_ref
        self._standalone_memory = {}
        self._standalone_wordplay = {}
        self.trace = SemanticTrace()

    @staticmethod
    def _external_speaker(name):
        return name == 'Player' or str(name).startswith('YouTube:')

    def _learn_words(self, text, source='Player'):
        """Learn ordinary words and swears alike, without a special swear list."""
        if self.lonk is None:
            state = self._standalone_wordplay
        else:
            if not hasattr(self.lonk, 'wordplay_state'):
                self.lonk.wordplay_state = {}
            state = self.lonk.wordplay_state
        state['turn'] = state.get('turn', 0) + 1
        words = state.setdefault('words', {})
        expressive = state.setdefault('expressive', {})
        if state.get('lexicon_version', 0) < 2:
            # Old saves mixed the grammar's own nouns into the swear slots.
            # Recover explicit lessons without erasing factual vocabulary.
            history = getattr(self.lonk, 'memory', {})
            lessons = [e.get('message', '') for e in history.get('player_interactions', [])]
            previous = history.get('player_words', [])
            if len(previous) <= 2:
                lessons.extend(previous)
            for lesson in lessons:
                token = str(lesson).lower().strip(' .!?')
                if re.fullmatch(r'[^\W\d_]{2,24}', token) and token not in self.WORD_GLUE:
                    expressive[token] = 1
            state['lexicon_version'] = 2
            if state.get('pending_word') not in expressive:
                state.pop('pending_word', None)
        excluded = self.WORD_GLUE | set(self.VERBS)
        excluded.update(form for forms in self.VERBS.values() for form in forms)
        if self.lonk is not None:
            excluded.add(self.lonk.name.lower())
            world = getattr(self.lonk, 'world', None)
            excluded.update(lonk.name.lower() for lonk in getattr(world, 'lonks', []))
            # Existing saves already contain words taught before this feature.
            old_words = getattr(self.lonk, 'memory', {}).get('player_words', [])
            for word in old_words:
                word = word.lower().strip('.,!?"\'()')
                if re.fullmatch(r'[^\W\d_]{2,24}', word) and word not in excluded:
                    words.setdefault(word, 1)
        for word in re.findall(r'\b[^\W\d_]{2,24}\b', text.lower()):
            if word not in excluded:
                words[word] = min(20, words.get(word, 0) + 1)
        taught = []
        if self._external_speaker(source):
            lesson = re.fullmatch(r'(?:the word |learn |say )?([^\W\d_]{2,24})', text.lower().strip(' .!?'))
            if lesson and lesson[1] not in excluded:
                taught.append(lesson[1])
            address = re.fullmatch(r'(?:how are you|how do you feel)[, ]+(\w+)', text.lower().strip(' .!?'))
            if address and address[1] not in excluded and address[1] not in self.EMOTION_WORDS:
                taught.append(address[1])
            modifier = re.search(r'\bfeel (\w+) (\w+)\b', text, re.I)
            if modifier and modifier[2].lower() in self.EMOTION_WORDS | {'love', 'peace'} and modifier[1].lower() not in excluded:
                taught.append(modifier[1].lower())
        elif source:
            # Copy expressive usage, not every ordinary noun in a peer's line.
            match = re.search(r'^(?:what|where|when|why|how|who) the (\w+)\b', text, re.I)
            feeling = re.fullmatch(r'I feel (\w+)(?: .+)?', text, re.I)
            interjection = re.match(r'^(\w+)[.!]\s', text)
            single = re.fullmatch(r'(\w+)', text)
            for candidate in (match, feeling, interjection, single):
                if candidate:
                    token = candidate[1].lower()
                    if token not in excluded and token not in self.EMOTION_WORDS:
                        world = getattr(self.lonk, 'world', None)
                        peer = next((p for p in getattr(world, 'lonks', []) if p.name == source), None)
                        if peer is None or token in getattr(peer, 'wordplay_state', {}).get('expressive', {}):
                            taught.append(token)
        for word in taught:
            if word in words:
                if word not in expressive:
                    state['pending_word'] = word
                expressive[word] = min(20, expressive.get(word, 0) + 1)
        if len(words) > 128:
            keep = sorted(words, key=lambda word: words[word], reverse=True)[:128]
            state['words'] = {word: words[word] for word in keep}
        return state

    def _wordplay(self, reply, state):
        """Try a learned word in a grammatical slot, sometimes the wrong one."""
        phrases = state.get('phrases', {})
        words = dict(state.get('expressive', {}))
        words.update({key: entry['count'] for key, entry in phrases.items()})
        candidates = [word for word in words if not re.search(r'(?<!\w)' + re.escape(word) + r'(?!\w)', reply, re.I)]
        if not candidates:
            return reply
        pending = state.get('pending_phrase') or state.get('pending_word')
        fresh = pending in candidates
        playful = getattr(self.lonk, 'personality', {}).get('playfulness', 50)
        if not fresh and random.random() >= 0.15 + playful / 400:
            return reply
        if not fresh:
            candidates = [w for w in candidates if w != state.get('last_word')] or candidates
        uses = state.setdefault('uses', {})
        weights = [words[w] / (1 + uses.get(w, 0)) for w in candidates]
        key = pending if fresh else random.choices(candidates, weights=weights, k=1)[0]
        word = phrases[key]['text'] if key in phrases else key
        feeling = re.fullmatch(r'I feel (.+)\.', reply)
        need = re.fullmatch(r'I need (.+)\.', reply)
        if key in phrases:
            # Whole sayings remain whole, rather than becoming scrambled nouns.
            reply = word.rstrip('.!?') + '! ' + reply
        elif feeling:
            # The engine knows sentence structure before it knows every word's
            # part of speech: a new noun may accidentally become a feeling.
            complement = word if random.random() < 0.5 else word + ' ' + feeling[1]
            reply = self._sentence('I feel ' + complement)
        elif need:
            article = 'an' if word[0] in 'aeiou' else 'a'
            complement = article + ' ' + word if random.random() < 0.5 else word + ' ' + need[1]
            reply = self._sentence('I need ' + complement)
        elif re.match(r'^(What|Where|When|Why|How|Who)\b', reply):
            first, rest = reply.split(' ', 1)
            reply = first + ' the ' + word + ' ' + rest
        else:
            reply = self._sentence(word) + ' ' + reply
        uses[key] = uses.get(key, 0) + 1
        state['last_word'], state['last_turn'] = key, state['turn']
        if fresh:
            state.pop('pending_phrase' if key in phrases else 'pending_word', None)
        return reply

    @staticmethod
    def _remember_phrase(phrase, state):
        phrase = re.sub(r'\s+', ' ', phrase).strip(' .!?;,:"')[:100]
        key = phrase.lower()
        phrases = state.setdefault('phrases', {})
        fresh = key not in phrases
        entry = phrases.setdefault(key, {'text': phrase, 'count': 0})
        entry['count'] = min(20, entry['count'] + 1)
        if fresh:
            state['pending_phrase'] = key
        if len(phrases) > 32:
            victim = min((p for p in phrases if p != key), key=lambda p: phrases[p]['count'])
            del phrases[victim]
        return entry['text']

    def _learn_phrase(self, text, state):
        """Learn a bounded saying, preferring repeated chunks of a long message."""
        chunks = [re.findall(r"[\w]+(?:['\u2019][\w]+)*", clause)
                  for clause in re.split(r'[.!?;\n]+', text)]
        occurrences, originals = Counter(), {}
        for tokens in chunks:
            for size in range(3, min(8, len(tokens)) + 1):
                for offset in range(len(tokens) - size + 1):
                    part = tokens[offset:offset + size]
                    if part[0].lower() in self.WORD_GLUE or part[-1].lower() in self.WORD_GLUE:
                        continue
                    key = ' '.join(part).lower()
                    occurrences[key] += 1
                    originals[key] = ' '.join(part)
        repeated = [key for key, count in occurrences.items() if count > 1]
        if repeated:
            key = max(repeated, key=lambda p: (occurrences[p] * len(p.split()), len(p)))
            phrase = originals[key]
        else:
            short = [' '.join(tokens) for tokens in chunks if 3 <= len(tokens) <= 8]
            if short:
                phrase = short[0]
            else:
                tokens = next((tokens for tokens in chunks if len(tokens) >= 3), [])
                phrase = ' '.join(tokens[:8])
        if not phrase:
            return None
        # A short multi-sentence saying can contribute more than its first line.
        others = [' '.join(tokens) for tokens in chunks if 3 <= len(tokens) <= 8
                  and ' '.join(tokens).lower() != phrase.lower()]
        for other in list(dict.fromkeys(others))[:3]:
            self._remember_phrase(other, state)
        return self._remember_phrase(phrase, state)

    def _inherit_phrases(self, text, state, partner):
        world = getattr(self.lonk, 'world', None)
        peer = next((p for p in getattr(world, 'lonks', []) if p.name == partner), None)
        if peer is not None:
            for key, entry in getattr(peer, 'wordplay_state', {}).get('phrases', {}).items():
                if re.search(r'(?<!\w)' + re.escape(key) + r'(?!\w)', text, re.I):
                    self._remember_phrase(entry['text'], state)

    def _experiment(self, word, state):
        """Try a newly heard word instead of demanding its definition."""
        verb = random.choice(('feel', 'need', 'learn', 'want'))
        if verb == 'feel':
            reply = self._sentence('I feel ' + word)
        elif verb == 'need':
            article = 'an' if word[0].lower() in 'aeiou' else 'a'
            reply = self._sentence('I need ' + article + ' ' + word)
        else:
            reply = self._sentence('can I ' + verb + ' ' + word, True)
        uses = state.setdefault('uses', {})
        uses[word] = uses.get(word, 0) + 1
        state['last_word'], state['last_turn'] = word, state['turn']
        return reply

    def adapt_spoken_line(self, line):
        """Let explicit dreams and combat remarks share the learned vocabulary."""
        return self._wordplay(line, self._learn_words('', source=None))

    @staticmethod
    def _sentence(text, question=False):
        text = re.sub(r'\s+', ' ', text).strip(' .!?')
        return text[:1].upper() + text[1:] + ('?' if question else '.')

    @staticmethod
    def _clean(text):
        text = str(text or '').strip()
        # Old saves contain dialogue with the speaker label inside the message.
        text = re.sub(r'^\w+:\s*', '', text)
        text = re.sub(r'^(?:okay(?:\s+so)?|well|so)[, ]+'
                      r'(?=(?:i|you|we|they|he|she)\b)', '', text, flags=re.I)
        text = re.sub(r'^(?:good|great|okay|ok|alright|well)[, ]+'
                      r'(?=(?:i|im|you|we|they|he|she|who|what|where|when|why|how)\b)', '', text, flags=re.I)
        # A greeting may be followed by a real contribution in the same turn.
        text = re.sub(r'^(?:hello|hi|hey),?\s+[\w-]+[.!]\s*', '', text, flags=re.I)
        text = text.replace('\u2019', "'")
        text = re.sub(r'^(i have .+?)\s*[,;]?\s+no crush[.!?]*$', r'\1', text, flags=re.I)
        for short, full in {"I'm": 'I am', "i'm": 'I am', "im": 'I am', "don't": 'do not',
                            "doesn't": 'does not', "didn't": 'did not',
                            "it's": 'it is', "you're": 'you are'}.items():
            text = re.sub(r'\b' + re.escape(short) + r'\b', full, text, flags=re.I)
        return text.strip(' .!?')

    def _memory(self, partner):
        if self.lonk is None:
            memories = self._standalone_memory
        else:
            if not hasattr(self.lonk, 'dialogue_state'):
                self.lonk.dialogue_state = {}
            memories = self.lonk.dialogue_state
        if partner not in memories:
            if len(memories) >= 50:
                viewers = [key for key in memories if str(key).startswith('YouTube:')]
                del memories[viewers[0] if viewers else next(iter(memories))]
            memories[partner] = {'topic': '', 'referent': '', 'facts': [], 'last_reply': '', 'turn': 0}
        return memories[partner]

    @staticmethod
    def _view(text, partner):
        """Translate an incoming speaker's pronouns into the listener's reply."""
        words = {'i': 'you', 'me': 'you', 'my': 'your', 'mine': 'yours',
                 'you': 'I', 'your': 'my', 'yours': 'mine', 'myself': 'yourself'}
        return re.sub(r"\b(?:I|me|my|mine|you|your|yours|myself)\b",
                      lambda m: words[m.group().lower()], text, flags=re.I)

    def _parse(self, text, partner, memory):
        # Keep clause structure instead of sampling arbitrary vocabulary tokens.
        name = getattr(self.lonk, 'name', 'Lonk')
        text = re.sub(r'^' + re.escape(name) + r'[, ]+\s*(?=i\s)', '', text, flags=re.I)
        text = re.sub(r'^(i|you|we|they|he|she) (?:am|are|is) going to ', r'\1 will ', text, flags=re.I)
        if re.fullmatch(r'licks?\s+.+', text, re.I):
            text = 'I lick ' + text.split(maxsplit=1)[1]
        forms = {form: (base, 'past' if form == past else 'present')
                 for base, (third, past) in self.VERBS.items()
                 for form in (base, third, past)}
        verbs = '|'.join(sorted(forms.keys() | self.PROGRESSIVE.keys(), key=len, reverse=True))
        match = re.fullmatch(r'(?P<subject>I|you|we|they|he|she|it|[A-Z][\w-]*)\s+'
                             r'(?:(?:also|still|really|actually|just)\s+)*'
                             r'(?:(?P<aux>do|does|did|can|could|will|am|is|are|have|has)\s+)?(?P<not>not\s+)?'
                             r'(?P<verb>' + verbs + r')(?:\s+(?P<object>.+))?', text, re.I)
        if not match:
            return None
        subject = match['subject']
        subject = partner if subject.lower() == 'i' else subject
        subject = getattr(self.lonk, 'name', 'Lonk') if subject.lower() == 'you' else subject
        if subject.lower() == 'it' and memory['topic']:
            subject = memory['topic']
        verb = match['verb'].lower()
        progressive = self.PROGRESSIVE.get(verb)
        aux = (match['aux'] or '').lower()
        if bool(progressive) != (aux in ('am', 'is', 'are')):
            return None
        base, tense = (progressive, 'progressive') if progressive else forms[verb]
        if not match['object'] and base not in self.OBJECT_OPTIONAL and not progressive:
            return None
        if aux in ('have', 'has'):
            if base != 'lick' or verb != 'licked':
                return None
            tense = 'perfect'
        elif match['aux'] and not progressive:
            tense = 'past' if match['aux'].lower() == 'did' else 'present'
        raw_object = match['object'] or ''
        roles = {}
        if base == 'trade':
            offered, separator, received = raw_object.partition(' for ')
            if separator and received:
                raw_object = received
                roles['payment'] = self._view(offered, partner)
        prepositions = self.RELATION_ROLES.get(base, {})
        if base in self.LOCATION_ACTIONS:
            prepositions = {**prepositions, **dict.fromkeys(('at', 'near', 'under', 'beside', 'inside'), 'place')}
        if prepositions:
            markers = '|'.join(prepositions)
            pieces = re.split(r'\s+(' + markers + r')\s+', raw_object, flags=re.I)
            if len(pieces) > 1:
                raw_object = pieces[0]
                for marker, value in zip(pieces[1::2], pieces[2::2]):
                    role = prepositions[marker.casefold()]
                    value = self._view(value, partner)
                    roles[role] = marker.casefold() + ' ' + value if role == 'place' else value
        if raw_object.casefold() == 'you':
            obj = 'me'
        elif raw_object.casefold() == name.casefold():
            obj = name
        else:
            obj = self._view(raw_object, partner)
            for peer in getattr(getattr(self.lonk, 'world', None), 'lonks', ()):
                if obj.casefold() == peer.name.casefold():
                    obj = peer.name
                    break
        if obj.lower() in ('it', 'that', 'this') and memory.get('referent'):
            obj = memory['referent']
        fact = {'subject': subject, 'verb': base, 'object': obj,
                'tense': tense, 'negative': bool(match['not']),
                'modal': aux if aux in ('can', 'could', 'will') else None}
        fact.update(roles)
        return fact

    def _clause(self, fact, partner):
        subject = fact['subject']
        if subject == partner:
            subject = 'you'
        elif self.lonk and subject == self.lonk.name:
            subject = 'I'
        base = fact['verb']
        third, past = self.VERBS[base]
        plural = subject.lower() in ('i', 'you', 'we', 'they')
        if fact['tense'] == 'progressive':
            copula = 'am' if subject.lower() == 'i' else 'are' if plural else 'is'
            participle = next(word for word, action in self.PROGRESSIVE.items() if action == base)
            verb = copula + (' not ' if fact['negative'] else ' ') + participle
        elif fact['tense'] == 'perfect':
            verb = ('have' if plural else 'has') + (' not ' if fact['negative'] else ' ') + past
        elif fact.get('modal'):
            verb = fact['modal'] + (' not ' if fact['negative'] else ' ') + base
        elif fact['negative']:
            aux = 'did' if fact['tense'] == 'past' else ('do' if plural else 'does')
            verb = aux + ' not ' + base
        else:
            verb = past if fact['tense'] == 'past' else (base if plural else third)
        adjuncts = [fact[key] for key in ('place', 'time') if fact.get(key)]
        obj = fact['object']
        if fact.get('payment'):
            if base == 'trade':
                obj = fact['payment'] + ' for ' + obj
            else:
                obj += ' with ' + fact['payment']
        relations = [f"{preposition} {fact[role]}" for preposition, role in
                     (('to', 'recipient'), ('from', 'source'), ('with', 'tool')) if fact.get(role)]
        return self._sentence(' '.join(part for part in (subject, verb, obj, *relations, *adjuncts) if part))

    @staticmethod
    def _noun_key(noun):
        return re.sub(r'^(?:a|an|the)\s+', '', noun.casefold().strip())

    def _referenced_fact(self, memory, partner, verb=None, noun=None):
        if noun and noun.casefold() in ('it', 'this', 'that'):
            noun = memory.get('referent')
            if not noun:
                return None
        return next((fact for fact in reversed(memory['facts'])
                     if fact['subject'] == partner and (verb is None or fact['verb'] == verb)
                     and (not noun or self._noun_key(fact['object']) == self._noun_key(noun))), None)

    def _remember_fact(self, memory, fact):
        facts = memory['facts']
        multi_object = fact['verb'] in self.LOCATION_ACTIONS or fact['verb'] == 'have'
        facts[:] = [old for old in facts if not (
            old['subject'] == fact['subject'] and old['verb'] == fact['verb']
            and (not multi_object or self._noun_key(old['object']) == self._noun_key(fact['object']))
        )]
        facts.append(fact)
        del facts[:-24]
        memory['topic'] = fact['object'] or fact['verb']
        if fact['verb'] != 'feel' and fact['object']:
            memory['referent'] = fact['object']

    def _state(self):
        lonk = self.lonk
        if lonk is None:
            return self._sentence('I am listening')
        emotion = getattr(lonk, 'emotion', {})
        if getattr(lonk, 'health', 100) < 40:
            return self._sentence('I need help with my injuries')
        brain = getattr(lonk, 'brain', None)
        if brain is not None and getattr(brain, 'state_vec', None) is not None:
            feeling = brain.get_emotional_state()
        elif emotion.get('anxiety', 0) > 65:
            feeling = 'nervous'
        elif emotion.get('joy', 50) < 30:
            feeling = 'sad'
        elif emotion.get('joy', 50) > 70:
            feeling = 'happy'
        else:
            feeling = 'curious' if getattr(lonk, 'personality', {}).get('curiosity', 50) > 60 else 'calm'
        return self._sentence('I feel ' + feeling)

    def _question_about(self, fact, partner, turn):
        subject = 'you' if fact['subject'] == partner else fact['subject']
        obj, verb = fact['object'], fact['verb']
        if verb in ('buy', 'trade', 'get'):
            return self._clause(fact, partner)
        if verb == 'open' and fact.get('tool'):
            return self._clause(fact, partner)
        if verb in ('give', 'show', 'teach') and subject == 'you' and not fact['negative'] and not fact.get('modal'):
            if fact.get('recipient'):
                return self._clause(fact, partner)
            return self._sentence(f"Who {('did' if fact['tense'] == 'past' else 'do')} you {verb} {obj} to", question=True)
        if verb == 'have' and subject == 'you' and not fact['negative'] and not fact.get('modal'):
            return self._sentence('How did you get ' + obj, question=True)
        if fact.get('modal') == 'will' and self.lonk and subject == self.lonk.name:
            return 'You think ' + self._clause(fact, partner).rstrip('.') + '.'
        if not obj or verb == 'lick' or fact['tense'] == 'progressive':
            return self._clause(fact, partner)
        if self.lonk and subject == self.lonk.name:
            # A reported accusation is not evidence of an action or its motive.
            return self._sentence('what happened to ' + obj, True)
        plural = subject.lower() in ('you', 'i', 'we', 'they')
        aux = 'did' if fact['tense'] == 'past' else ('do' if plural else 'does')
        if fact['negative'] and verb in ('like', 'love', 'want'):
            return self._sentence('what bothers ' + ('you' if subject == 'you' else subject) + ' about ' + obj, True)
        if verb == 'feel':
            return self._sentence('what made ' + subject + ' feel ' + obj, True)
        if verb in ('like', 'love', 'hate'):
            return self._sentence('what ' + aux + ' ' + subject + ' ' + verb + ' about ' + obj, True)
        if verb in ('find', 'see', 'lose', 'eat', 'learn', 'take', 'steal'):
            if fact.get('place') and fact.get('time'):
                return self._clause(fact, partner)
            question = 'when' if fact.get('place') else 'where' if fact.get('time') or turn % 2 else 'when'
        elif verb in ('bonk', 'hurt', 'attack', 'help'):
            question = 'why'
        elif verb in ('need', 'want'):
            question = 'why'
        else:
            question = 'how'
        return self._sentence(' '.join((question, aux, subject, verb, obj)), True)

    def _contribution(self, memory, avoid=()):
        """Offer current information instead of asking another generic question."""
        candidates = [('mood', self._state())]
        lonk = self.lonk
        place = getattr(lonk, 'territory', None)
        if place:
            candidates.append(('location', self._sentence('I am in ' + place)))
        for item in getattr(lonk, 'items', [])[-3:]:
            name = item.get('name', 'something') if isinstance(item, dict) else str(item)
            candidates.append(('item:' + name, self._sentence('I have ' + name)))
        brain = getattr(lonk, 'brain', None)
        if brain is not None:
            need = brain.get_need(lonk)
            if need not in ('idle', 'items', 'territory'):
                candidates.append(('need', self._sentence('I need ' + need)))
        recent = memory.setdefault('recent_contributions', [])
        fresh = [(key, text) for key, text in candidates if text.casefold() not in avoid]
        candidates = fresh or candidates
        options = [(key, text) for key, text in candidates if key not in recent[-2:]] or candidates
        key, reply = random.choice(options)
        recent.append(key)
        del recent[:-4]
        return reply

    def _place_response(self, place, memory):
        """Use a complete place referent and known descriptions, not its last word."""
        memory['topic'] = memory['referent'] = place
        config = getattr(getattr(self.lonk, 'world', None), 'config', {})
        places = config.get('territories', {})
        detail = places.get(place, {}) if isinstance(places, dict) else {}
        description = detail.get('vibe') or detail.get('description')
        if description:
            description = str(description)
            if description.lower().startswith(('the ', 'a ', 'an ')) or re.search(r'\b(?:makes|yells|sings|moves|stares|is|are)\b', description):
                located = re.sub(r'\bhere\b', 'in ' + place, description)
                return self._sentence(located if located != description else description + ' in ' + place)
            if re.match(r'^(?:glimmers|rustles|hums|glows|smells)\b', description, re.I):
                return self._sentence(place + ' ' + description)
            return self._sentence(place + ' feels ' + description)
        if place == getattr(self.lonk, 'territory', None):
            return self._sentence('I am in ' + place) + ' ' + self._state()
        return self._sentence('I want to visit ' + place)

    def _location_reason(self, place=None):
        current = getattr(self.lonk, 'territory', None)
        if place and current and place.lower() != current.lower():
            return self._sentence('I am in ' + current)
        arrival = getattr(self.lonk, 'location_reason', None)
        if arrival and arrival.get('place') == current:
            if arrival.get('kind') == 'following' and arrival.get('target'):
                return self._sentence('I followed ' + arrival['target'] + ' to ' + current)
            if arrival.get('kind') in (None, 'wandering'):
                return self._sentence('I wandered into ' + current)
            return self._sentence('I moved to ' + current)
        return self._sentence('I do not remember why I came to ' + current) if current else self._sentence('I do not know where I am')

    def _knock_reply(self, text, memory):
        stage = memory.pop('knock_joke', None)
        low = text.casefold()
        if re.fullmatch(r'(?:(?:okay|ok|alright)[, ]+)?knock[ ,]+knock', low):
            memory['knock_joke'] = {'stage': 'listen_name'}
            return "Who's there?"
        if re.fullmatch(r'(?:please )?tell (?:me )?a knock[ -]knock joke', low):
            setup, punchline = self.KNOCK_JOKES[memory.get('joke_count', 0) % len(self.KNOCK_JOKES)]
            memory['joke_count'] = memory.get('joke_count', 0) + 1
            memory['knock_joke'] = {'stage': 'tell_name', 'setup': setup, 'punchline': punchline}
            return 'Knock knock.'
        if not stage:
            return None
        if stage['stage'] == 'listen_name' and re.fullmatch(r"[\w'-]+(?:\s+[\w'-]+){0,2}", text):
            memory['knock_joke'] = {'stage': 'listen_punchline', 'setup': text}
            return self._sentence(text + ' who', question=True)
        setup = stage.get('setup', '').casefold()
        if stage['stage'] == 'listen_punchline' and (
            low.startswith('punchline:') or (setup and re.match(re.escape(setup) + r'\b', low))
        ):
            return 'Ha!'
        if stage['stage'] == 'tell_name' and low in ("who's there", 'who is there'):
            memory['knock_joke'] = {**stage, 'stage': 'tell_punchline'}
            return self._sentence(stage['setup'])
        if stage['stage'] == 'tell_punchline' and low == stage['setup'].casefold() + ' who':
            return stage['punchline']
        return None

    def _conversation_reply(self, text, memory, partner):
        low = text.casefold()
        previous = memory.get('last_subject', {})
        last_reply = memory.get('last_reply', '')
        if low in ('correct', "that's correct", 'that is correct'):
            return 'Got it.'
        if low in ('poop', 'pooping'):
            return 'Are you saying you are pooping?'
        if low == 'i wish':
            return 'What do you wish for?'
        if low in ('omylort', 'oh my lord'):
            return 'What surprised you?'
        if low == 'what do you want to talk about':
            items = getattr(self.lonk, 'items', ())
            if items:
                return self._sentence('We could talk about my ' + items[-1]['name'])
            return 'We could talk about where I have been.'
        item_question = re.fullmatch(r'how did you get (.+)', low)
        if item_question:
            item = next((entry for entry in getattr(self.lonk, 'items', ())
                         if self._noun_key(entry['name']) == self._noun_key(item_question[1])), None)
            if not item:
                return 'I do not have that item.'
            acquired = getattr(self.lonk, 'memory', {}).get('found_items', {}).get(item['name'])
            if acquired and acquired.get('room'):
                return self._sentence('I remember finding ' + item['name'] + ' in ' + acquired['room'])
            return self._sentence('I have ' + item['name'] + ', but I do not remember how I got it')
        recall = re.fullmatch(r'what do you remember(?: about (.+))?', low)
        if recall:
            topic = recall[1]
            if topic in ('it', 'this', 'that'):
                topic = memory.get('referent') or topic
            definitions = memory.get('definitions', {})
            if topic:
                meaning = definitions.get(self._noun_key(topic), definitions.get(topic))
                if meaning is not None:
                    return self._sentence('You described ' + topic + ' as ' + meaning)
            fact = self._referenced_fact(memory, partner, noun=topic)
            if fact:
                clause = self._clause(fact, partner)
                return 'I remember you telling me ' + clause[0].lower() + clause[1:]
            if not topic and definitions:
                word = next(reversed(definitions))
                return self._sentence('You described ' + word + ' as ' + definitions[word])
            if not topic:
                arrival = getattr(self.lonk, 'location_reason', None) or {}
                if arrival.get('from') and arrival.get('place') == getattr(self.lonk, 'territory', None):
                    return self._sentence('I remember coming from ' + arrival['from'] + ' to ' + arrival['place'])
            return 'I do not remember anything about that yet.' if topic else 'I do not have anything from our conversation to recall yet.'
        actor_question = re.fullmatch(r'who (?:(?:the fuck|fucking|the hell|the heck) )?([\w-]+)', low)
        if actor_question:
            action = next((verb for verb, forms in self.VERBS.items() if actor_question[1] in forms), None)
            if action:
                fact = next((entry for entry in reversed(memory['facts'])
                             if entry['verb'] == action and not entry['negative']
                             and not entry.get('modal') and entry['tense'] in ('past', 'perfect')), None)
                if fact:
                    clause = self._clause(fact, partner)
                    return 'You told me ' + (clause[0].lower() + clause[1:] if fact['subject'] == partner else clause)
                return 'I do not remember anyone telling me who did that.'
        if self.rejects_crush(text):
            return 'Got it. I will keep it friendly.'
        if low == 'who are you licking':
            return 'I am not licking anyone right now.'
        interjection = re.sub(r'^(?:i mean|oh|holy)[, ]+', '', low)
        if self.conversational_swearing and re.fullmatch(r'bi+tch', interjection):
            return 'Okay, bitch. I am listening.'
        if self.conversational_swearing and re.fullmatch(r'fu+ck|shi+t|da+mn', interjection):
            word = 'fuck' if interjection.startswith('f') else 'shit' if interjection.startswith('s') else 'damn'
            return self._sentence('Oh ' + word + '. What happened', question=True)
        if re.match(r"stop asking (?:me )?what (?:i|you) mean\b", low):
            memory['skip_generic_clarification'] = True
            return 'Got it. I will stop asking that.'
        if re.match(r'(?:so much |why do you keep asking )what do you mean\b', low):
            return 'I have been asking for clarification too often. I can move on.'
        if low == 'what do you mean':
            if last_reply.startswith('How did you get '):
                return 'I was asking how it came into your possession. You can leave it there if you like.'
            if last_reply.startswith(('I was asking', 'I can move on', 'I have been asking', 'I do not have more to add')):
                return 'I do not have more to add to that.'
            if last_reply.startswith(('What do you mean?', 'I missed that', 'I lost the thread')):
                return 'I could not connect your last message to the conversation. We can move on.'
        if re.fullmatch(r'listen(?:[, ]+(?:girl|linda|' + re.escape(getattr(self.lonk, 'name', '').casefold()) + r'))?', low):
            return 'I am listening.'
        if low == 'good':
            return 'Glad to hear it.'
        if last_reply.startswith('How did you get ') and re.fullmatch(r'(?:(?:very|quite|really) )?\w+ly', low):
            fact = self._referenced_fact(memory, partner, 'have', memory.get('referent'))
            if fact:
                fact['acquisition_manner'] = text
                return self._sentence('You got ' + fact['object'] + ' ' + text)
        if re.fullmatch(r'try\s+.+', low):
            return 'I heard the suggestion. I have not tried it.'
        if low in ('ask me', 'ask me a question'):
            return 'What have you been thinking about today?'
        if low in ('i do not know', "i don't know", 'idk', 'dunno'):
            return 'That is okay. We can talk about something else.'
        if low == 'will you':
            return 'What would you like me to do?'
        if low in ('girl', 'listen', 'listen linda'):
            return 'I am listening.'
        if low == 'so much' and memory.get('last_reply') == 'What surprised you?':
            return 'What surprised you most?'
        if re.fullmatch(r'i am (?:gay|lesbian|bisexual|trans|queer|straight|nonbinary)', low):
            return 'Thanks for telling me.'
        short_mood_question = re.fullmatch(r'why (\w+)', low)
        if short_mood_question and (short_mood_question[1] in self.EMOTION_WORDS or
                                    short_mood_question[1] in self.FEELING_SITUATIONS):
            return self._sentence('I have not tracked what made me feel ' + short_mood_question[1])
        if low == 'lick':
            return 'Who or what are you licking?'
        if low == 'one day':
            return 'What do you think will happen one day?'
        if low in ('pick up the thread', 'back to what we were saying'):
            topic = memory.get('topic')
            return self._sentence('We were talking about ' + topic) if topic else 'What would you like to pick back up?'
        if low in ('all of this', 'everything'):
            place = getattr(self.lonk, 'territory', None)
            if low == 'everything' and memory.get('last_reply', '').startswith('I live in a world of connected rooms.'):
                return 'I can explore, find things, and talk with other Lonks. I remember some of what happens along the way.'
            return (f'I live in a world of connected rooms. Right now I am in {place}.'
                    if place else 'I live in a world of connected rooms. I can explore, find things, and talk.')
        if low in ('yes', 'no', 'i did', 'i didnt', "i didn't"):
            if low == 'i did' and memory['facts'] and memory.get('last_reply') == self._clause(
                memory['facts'][-1], memory['facts'][-1]['subject']
            ):
                return 'Got it.'
            if low == 'yes':
                return 'Okay.'
            if low == 'no':
                return 'Got it. I misunderstood.'
            return None
        if low in ('omg', 'oh my god'):
            return 'What surprised you?'
        acquisition = re.fullmatch(r'how (?:did i get|do i have)(?: (.+))?', low)
        mentioned = acquisition[1] if acquisition else low
        if acquisition and mentioned in (None, 'it', 'that', 'this'):
            mentioned = memory.get('referent', '')
        if mentioned:
            for fact in reversed(memory['facts']):
                if (fact['subject'] == partner and fact['object'].casefold() == mentioned
                        and fact['verb'] in ('buy', 'trade', 'get', 'have') and not fact['negative'] and not fact.get('modal')):
                    if acquisition and fact['verb'] == 'have':
                        if fact.get('acquisition_manner'):
                            return self._sentence('You said you got ' + fact['object'] + ' ' + fact['acquisition_manner'])
                        continue
                    return self._clause(fact, partner)
        if acquisition:
            return 'I do not remember how you got it.'
        if re.search(r'why do you keep asking what do you mean', low):
            return 'I was having trouble following the last few turns. I kept asking the same question instead of moving on.'
        if low == 'what is this' and not memory.get('referent'):
            return 'This is Lonk World. You can talk to me or ask where I am.'
        if low in ('see', 'great', 'nice', 'cool'):
            return {'see': 'I see.', 'great': 'Glad to hear it.', 'nice': 'Nice.', 'cool': 'Cool.'}[low]
        topic = re.fullmatch(r"(?:let's|lets|let us|can we) talk about (.+)", text, re.I)
        if topic:
            memory['topic'] = topic[1]
            memory['referent'] = ''
            return self._sentence('What would you like to say about ' + topic[1], question=True)
        if low in ('what were we talking about', 'what are we talking about'):
            topic = memory.get('topic')
            return self._sentence('We were talking about ' + topic) if topic else 'We have not picked a topic yet.'
        if low in ('me too', 'same here'):
            if previous.get('kind') == 'feeling':
                return self._sentence('What made you feel ' + previous['value'], question=True)
            if previous.get('kind') == 'preference':
                return self._sentence('What makes you want to ' + previous['value'], question=True)
            return 'What are you agreeing with?'
        if re.fullmatch(r"that(?:'s| is|s) not something you can feel", low):
            return 'Fair point. Let me put that differently. ' + self._state()
        want_question = re.fullmatch(r'why (?:do you want(?: to)?|are you leaning toward) (.+)', low)
        if want_question:
            action = want_question[1]
            if previous.get('kind') == 'preference' and previous['value'] == action:
                return self._sentence('My current preferences favor ' + action + ', but I have not tracked why')
            return self._sentence('I am not sure which preference you mean. What should I explain', question=True)
        if low in ('new topic', 'change the subject', "let's change the subject"):
            memory['topic'] = memory['referent'] = ''
            return 'Sure. What would you like to talk about?'
        return None

    def _unhandled_turn(self, text, memory, partner):
        return None

    def generate_response(self, message=None, context='statement', target=None):
        partner = getattr(target, 'name', target) or 'Player'
        memory = self._memory(str(partner))
        before = copy.deepcopy(memory)
        raw_input = str(message) if message is not None else None
        interpretation = compress(raw_input or '', str(partner), getattr(self.lonk, 'name', 'Lonk'),
                                  self._clean, self._parse, memory)
        if raw_input is None:
            interpretation['coverage'] = 'spontaneous'
        text = self._clean(message)
        wordplay = self._learn_words(text, source=str(partner))
        learn_emojis(raw_input or '', wordplay)
        if not self._external_speaker(partner):
            self._inherit_phrases(text, wordplay, partner)
        for key in sorted(wordplay.get('phrases', {}), key=len, reverse=True):
            prefix = re.match(re.escape(key) + r'[.!]\s+(.+)', text, re.I)
            if prefix:
                text = prefix[1]
                break
        # Understand the same expressive grammar that the speaker can produce.
        text = re.sub(r'^(what|where|when|why|how|who) the \w+ ', r'\1 ', text, flags=re.I)
        interjection = re.match(r'^([\w-]+)[.!]\s+(.+)', text)
        if interjection and interjection[1].lower() in wordplay['words']:
            text = interjection[2]
        low = text.lower()
        memory['turn'] += 1
        joke_reply = self._knock_reply(text, memory) if raw_input is not None else None
        conversation_reply = self._conversation_reply(text, memory, str(partner)) if text and not joke_reply else None
        reply = joke_reply or conversation_reply
        feeling_directive_handled = False
        facts = memory['facts']
        definitions = memory.setdefault('definitions', {})
        # The compact representation drives memory and response selection for
        # multi-clause input. Retain unknown clauses in the interpretation.
        assertions = [frame for frame in interpretation['frames'] if frame['act'] == 'assertion']
        if reply is None and len(interpretation['frames']) + len(interpretation['unparsed']) > 1 and assertions:
            for frame in assertions:
                fact = {key: value for key, value in frame.items() if key not in ('act', 'clause', 'evidence')}
                self._remember_fact(memory, fact)
            reply = self._question_about(facts[-1], str(partner), memory['turn'])
        explain_location = re.fullmatch(r'why (?:are you|did you (?:come|go|wander)) (?:in|to|into) (.+)', text, re.I)
        if explain_location and reply is None:
            reply = self._location_reason(explain_location[1])
        if low in ('why', 'why is that') and reply is None:
            previous = memory.get('last_subject', {})
            if previous.get('kind') == 'location':
                reply = self._location_reason(previous.get('value'))
            elif previous.get('kind') == 'prediction':
                reply = 'That was your prediction. I do not know whether it will happen.'
            elif previous.get('kind') == 'feeling':
                if getattr(self.lonk, 'trauma', 0) > 5:
                    reply = self._sentence('I have been hurt')
                elif getattr(self.lonk, 'learning_signal', 0) > 0.1:
                    reply = self._sentence('I have been learning new words')
                else:
                    reply = self._sentence('I do not know what caused that feeling')
            elif not previous and getattr(self.lonk, 'location_reason', None):
                reply = self._location_reason()
        # Only imperative speech requests a mood change. Statements of desire
        # and questions containing "feel" must not become contagious commands.
        directive = re.fullmatch(r"(?:please\s+)?(?:(?:don't|do not) do that[, ]+)?feel\s+(.+)", text, re.I)
        if reply is None and directive:
            desired = [word for word in re.findall(r'\b\w+\b', directive[1].lower())
                       if word in self.EMOTION_WORDS or word in ('love', 'peace')]
            if desired:
                memory['desired_feeling'] = list(dict.fromkeys(desired))
                reply = self._sentence('I want to feel ' + ' and '.join(memory['desired_feeling']))
                feeling_directive_handled = True

        place_question = re.fullmatch(r'(?:what do you think about|how do you feel about) (.+)', text, re.I)
        if reply is None and place_question:
            reply = self._place_response(place_question[1], memory)
        location = re.fullmatch(r'I am in (.+)', text, re.I)
        if reply is None and location:
            memory['location'] = location[1]
            memory.setdefault('recent_contributions', []).append('location')
            reply = self._contribution(memory)
        need_question = re.fullmatch(r'why do you need (.+)', low)
        if reply is None and need_question:
            if getattr(self.lonk, 'trauma', 0) > 5 or getattr(self.lonk, 'health', 100) < 40:
                reply = self._sentence('I have been hurt')
            else:
                reply = self._state()
        request = re.fullmatch(r'I need (comfort|reassurance|company|healing|stability)', text, re.I)
        if reply is None and request:
            helper = 'look for help' if request[1].lower() == 'healing' else 'stay'
            reply = self._sentence('I can ' + helper + ' with you')
        if reply is None and re.fullmatch(r'(?:okay|ok|alright|thanks|thank you|got it|sure)(?:[, ]+' + re.escape(str(partner).casefold()) + r')?', low):
            reply = self._sentence('okay, ' + str(partner))

        # Questions about the listener are answered from actual simulation state.
        situation_question = re.fullmatch(r'when (?:might|would|do) you feel (\w+)', low)
        mood_question = bool(re.search(r'\b(?:how are you|how do you feel|what do you feel|how are you feeling|are you (?:okay|ok))\b', low))
        if reply is not None:
            pass
        elif situation_question and situation_question[1] in self.FEELING_SITUATIONS:
            reply = self._sentence(self.FEELING_SITUATIONS[situation_question[1]])
        elif low in ('what do you want', 'what do you want to do'):
            will = getattr(self.lonk, 'will', {})
            weights = {action: will.get(action, 1.0) for action in getattr(self.lonk, 'ACTIONS', ())}
            if weights and list(weights.values()).count(max(weights.values())) == 1:
                action = max(weights, key=weights.get)
                reply = self._sentence('I lean toward ' + action)
            else:
                reply = self._sentence('I do not have a clear preference right now')
        elif mood_question:
            reply = self._state()
        elif surprise := re.fullmatch(r"i (?:didn't|didnt|did not) know you liked (.+)", low):
            reply = self._sentence('What do you like about ' + surprise[1], question=True)
        elif low in ('who are you', 'what is your name'):
            reply = self._sentence('I am ' + getattr(self.lonk, 'name', 'Lonk'))
        elif low == 'where are you':
            place = getattr(self.lonk, 'territory', None)
            reply = self._sentence('I am in ' + place) if place else self._sentence('I do not know the name of this place')
        elif re.fullmatch(r'(hi|hello|hey|greetings)(?:\s+\w+)?', low):
            reply = self._sentence('hello, ' + str(partner)) + ' ' + self._state()
        elif low in ('what about you', 'and you', 'how about you'):
            reply = self._state() if not facts or facts[-1]['verb'] == 'feel' else self._sentence('I have not decided how I feel about ' + facts[-1]['object'])

        # Retrieve remembered assertions, including explicit negation.
        if reply is None:
            question = re.fullmatch(r'what (?:did|do) i (\w+)', low)
            if question and question[1] in self.VERBS:
                relevant = next((f for f in reversed(facts) if f['subject'] == partner and f['verb'] == question[1]), None)
                reply = self._clause(relevant, partner) if relevant else self._sentence('you have not told me what you ' + question[1])
                if relevant:
                    memory['topic'] = memory['referent'] = relevant['object']
            elif low in ('what color is it', 'what colour is it'):
                color = next((w for w in memory.get('referent', memory['topic']).split() if w.lower() in self.COLORS), None)
                reply = self._sentence('it is ' + color) if color else self._sentence('you have not told me its color')
            else:
                preference = re.fullmatch(r'do you (like|love|hate|want|need) (.+)', low)
                if preference:
                    obj = self._view(preference[2], str(partner))
                    if obj in ('it', 'that', 'this'):
                        obj = memory.get('referent') or obj
                    reply = self._sentence('I have not decided whether I ' + preference[1] + ' ' + obj)
        cause = re.fullmatch(r'what made you feel (.+)', low)
        if reply is None and cause:
            reply = self._sentence('I do not know what made me feel ' + cause[1])
        definition_question = re.fullmatch(r'(?:(?:what|who) is (.+)|what does (.+) mean)', low)
        if reply is None and definition_question:
            word = definition_question[1] or definition_question[2]
            meaning = definitions.get(self._noun_key(word), definitions.get(word))
            if meaning is not None:
                reply = self._sentence(word + ' is ' + meaning)
            else:
                reply = (self._sentence('I do not know who ' + word + ' is') if low.startswith('who is ')
                         else self._sentence('how would you describe ' + word, True))
        description = re.fullmatch(r'([\w-]+(?: [\w-]+){0,5})(?: is |\s*=\s*)(.+)', text, re.I)
        fragment = re.fullmatch(r'is (.+)', text, re.I)
        subject = description[1] if description else 'it' if fragment else None
        if subject and subject.casefold() in ('it', 'this', 'that'):
            subject = memory.get('referent')
        question_words = {'how', 'what', 'who', 'where', 'when', 'why', 'he', 'she', 'it', 'this', 'that'}
        if (reply is None and subject and subject.split()[0].casefold() not in question_words
                and (not description or not str(message).rstrip().endswith('?'))):
            word = self._noun_key(subject)
            meaning = self._view(description[2] if description else fragment[1], str(partner))
            definitions[word] = meaning
            if len(definitions) > 40:
                del definitions[next(iter(definitions))]
            memory['topic'] = memory['referent'] = word
            reply = self._sentence('You are describing ' + word + ' as ' + meaning)

        condition_question = re.fullmatch(r'how (?:is|are) (.+)', low)
        if reply is None and condition_question:
            thing = condition_question[1]
            if thing in ('it', 'this', 'that'):
                thing = memory.get('referent') or thing
            known_description = definitions.get(self._noun_key(thing), definitions.get(thing))
            reply = (self._sentence('You described ' + thing + ' as ' + known_description)
                     if known_description else self._sentence('I do not have an update on ' + thing))

        action_question = re.fullmatch(r'what did i do with (.+)', low)
        if reply is None and action_question:
            relevant = self._referenced_fact(memory, str(partner), noun=action_question[1])
            reply = self._clause(relevant, str(partner)) if relevant else 'I do not remember what you did with it.'

        role_question = re.fullmatch(r'(who|what) (?:did|do) i (\w+) (.+) (to|from|with|for)', low)
        if reply is None and role_question:
            _, verb, noun, preposition = role_question.groups()
            role = self.RELATION_ROLES.get(verb, {}).get(preposition)
            if verb == 'trade' and preposition == 'for':
                role = 'payment'
            if role:
                relevant = self._referenced_fact(memory, str(partner), verb, noun)
                reply = self._clause(relevant, str(partner)) if relevant and relevant.get(role) else 'You have not told me that detail.'

        detail_question = re.fullmatch(r'(where|when|why) (?:did|do) i (\w+)(?: (.+))?', low)
        if reply is None and detail_question and detail_question[2] in self.VERBS:
            relevant = self._referenced_fact(memory, str(partner), detail_question[2], detail_question[3])
            key = {'where': 'place', 'when': 'time', 'why': 'reason'}[detail_question[1]]
            if relevant and relevant.get(key):
                reply = self._clause(relevant, partner)
                if key == 'reason':
                    reply = reply.rstrip('.') + ' because ' + relevant['reason'] + '.'
            else:
                reply = self._sentence('you have not told me ' + detail_question[1])

        # Update a referent without changing the subject to a random learned word.
        correction = re.fullmatch(r'(?:no[, ]+)?(?:it is|it was) (\w+)', low)
        referent = memory.get('referent') or memory['topic']
        if reply is None and correction and correction[1] in self.COLORS and referent:
            words = [w for w in referent.split() if w.lower() not in self.COLORS]
            if words and words[0].lower() in ('a', 'an', 'the'):
                words.pop(0)
            old_topic = referent
            memory['topic'] = 'the ' + correction[1] + ' ' + ' '.join(words)
            memory['referent'] = memory['topic']
            for fact in facts:
                if fact['object'] == old_topic:
                    fact['object'] = memory['topic']
            reply = self._sentence('you mean ' + memory['topic'], True)

        # Short answers fill the question's missing semantic role. They are not
        # discarded just because the player omitted a subject and verb.
        pending = memory.get('pending')
        if reply is None and pending and facts and '?' not in str(message):
            fact = facts[-1]
            if pending == 'where' and re.match(r'^(?:by|in|near|under|at|beside|behind|on)\b', low):
                fact['place'] = self._view(text, str(partner))
                reply = self._clause(fact, str(partner))
            elif pending == 'when' and re.match(r'^(?:yesterday|today|last|this|at|before|after)\b', low):
                fact['time'] = text
                reply = self._clause(fact, str(partner))
            elif pending == 'who' and fact['verb'] in ('give', 'show', 'teach'):
                recipient = re.fullmatch(r'(?:to )?([\w-]+(?: [\w-]+){0,2})', text, re.I)
                if recipient and not self._parse(text, str(partner), memory):
                    fact['recipient'] = 'me' if recipient[1].casefold() == 'you' else self._view(recipient[1], str(partner))
                    reply = self._clause(fact, str(partner))
            elif low.startswith('because '):
                fact['reason'] = self._view(text[8:], str(partner))
                reply = self._clause(fact, str(partner)).rstrip('.') + ' because ' + fact['reason'] + '.'

        statement = text
        if memory.get('last_reply') == 'Who or what are you licking?' and re.fullmatch(r"[\w'-]+", text):
            statement = 'I am licking ' + text
        fact = self._parse(statement, str(partner), memory) if reply is None else None
        if fact:
            # A correction to the same assertion replaces it, rather than leaving
            # contradictory facts to be chosen randomly later.
            self._remember_fact(memory, fact)
            if fact.get('modal') in ('can', 'could') and fact['subject'] == getattr(self.lonk, 'name', None):
                reply = self._sentence('I ' + fact['modal'] + (' not ' if fact['negative'] else ' ') + fact['verb'] + ' ' + fact['object'])
            elif fact['verb'] == 'feel' and re.search(r'\balso\b', low):
                previous = memory.get('last_subject', {})
                if previous.get('kind') == 'feeling' and previous.get('value') == fact['object']:
                    reply = self._sentence('we both feel ' + fact['object'])
                else:
                    reply = self._question_about(fact, str(partner), memory['turn'])
            else:
                reply = self._question_about(fact, str(partner), memory['turn'])

        # Feelings are adjective complements, not objects of random verbs.
        feeling = re.fullmatch(r'I am (sad|happy|scared|angry|lonely|tired|nervous|hungry)', text, re.I)
        if reply is None and feeling:
            adjective = feeling[1].lower()
            memory['topic'] = adjective
            reply = self._sentence('what made you feel ' + adjective, True)

        if reply is None and low in ('why', 'why is that', 'what do you mean'):
            # Do not invent a reason for the other speaker's actions.
            if facts and memory['last_reply'].endswith('?'):
                reply = self._sentence('I want to understand ' + facts[-1]['object'])
            else:
                reply = self._sentence('which part should I explain', True)
        if reply is None and text:
            reply = self._unhandled_turn(text, memory, partner)
        if reply is None and text:
            focus = memory['topic']
            if low in ('yes', 'no', 'maybe') and focus:
                reply = self._sentence('what changed with ' + focus, True)
            else:
                # Unfamiliar input is material to play with, not an error. Do not
                # store a guessed meaning or turn a guess into a factual claim.
                heard = [w for w in re.findall(r'\b[^\W\d_]{2,24}\b', low)
                         if w in wordplay['words']]
                if len(text.split()) <= 2 and heard:
                    reply = self._experiment(heard[-1], wordplay)
                elif heard:
                    phrase = self._learn_phrase(text, wordplay) if self._external_speaker(partner) else None
                    if phrase:
                        reply = phrase.rstrip('.!?') + '! ' + self._state()
                    else:
                        reply = self._contribution(memory)
                else:
                    reply = self._contribution(memory)

        if reply is None:
            # Autonomous speech is grounded in lived state and existing interests.
            if facts and memory['last_reply'] != self._question_about(facts[-1], str(partner), memory['turn']):
                reply = self._question_about(facts[-1], str(partner), memory['turn'])
            else:
                candidates = [self._state()]
                brain = getattr(self.lonk, 'brain', None)
                if brain is not None:
                    need = brain.get_need(self.lonk)
                    nouns = {'comfort': 'comfort', 'reassurance': 'reassurance',
                             'company': 'company', 'knowledge': 'something new to learn',
                             'healing': 'healing', 'stability': 'stability',
                             'items': 'something to keep', 'territory': 'a place to stay'}
                    if need in nouns:
                        candidates.append(self._sentence('I need ' + nouns[need]))
                candidates.append(self._contribution(memory))
                items = getattr(self.lonk, 'items', [])
                if items:
                    item = random.choice(items)
                    name = item.get('name', 'this') if isinstance(item, dict) else str(item)
                    candidates.append(self._sentence('what would you do with ' + name, True))
                options = [c for c in candidates if c != memory['last_reply']] or candidates
                reply = random.choice(options)

        # Track semantic lines across partners, before expressive decoration.
        # Changing rooms or listeners must not reset the repetition budget.
        retrieval = bool(re.match(r'^(?:what (?:did|do) i\b|(?:where|when|why) (?:did|do) i\b|what colou?r\b|what (?:is|does)\b|who are you\b|where are you\b)', low))
        contextual = bool(joke_reply or conversation_reply or explain_location or low in ('why', 'why is that') or feeling_directive_handled)
        recent_lines = wordplay.setdefault('recent_social_lines', [])
        if not self._external_speaker(partner):
            blocked = set(recent_lines[-6:]) | {self._sentence(text).casefold()}
            if not retrieval and not correction and not contextual and reply.casefold() in blocked:
                reply = self._contribution(memory, avoid=blocked)
            recent_lines.append(reply.casefold())
            del recent_lines[:-8]

        # Learned vocabulary colors every kind of conversational construction,
        # not just mood reports. Keep explicit fact retrieval and corrections exact.
        if not retrieval and not correction and not contextual and 'cannot follow that sentence' not in reply:
            reply = self._wordplay(reply, wordplay)
        semantic_reply = reply.rsplit('! ', 1)[-1]
        subject = re.match(r'I am in (.+?)(?:\.|$)', semantic_reply)
        feeling_subject = re.fullmatch(r'I feel (.+)\.', semantic_reply)
        preference_subject = re.fullmatch(r'I lean toward (.+)\.', semantic_reply)
        if subject:
            memory['last_subject'] = {'kind': 'location', 'value': subject[1]}
        elif feeling_subject:
            memory['last_subject'] = {'kind': 'feeling', 'value': feeling_subject[1]}
        elif preference_subject:
            memory['last_subject'] = {'kind': 'preference', 'value': preference_subject[1]}
        elif semantic_reply.startswith('You think I will '):
            memory['last_subject'] = {'kind': 'prediction', 'value': semantic_reply}
        else:
            memory['last_subject'] = {'kind': 'statement', 'value': reply}
        if not retrieval and not correction and not joke_reply:
            reply = express_emojis(reply, wordplay, include_mood=raw_input is None)
        memory['last_reply'] = reply
        memory['pending'] = reply.split()[0].lower() if reply.endswith('?') else None
        world = getattr(self.lonk, 'world', None)
        trace = getattr(world, 'semantic_trace', self.trace)
        sequence = trace.append(getattr(self.lonk, 'semantic_id', getattr(self.lonk, 'name', 'Lonk')),
                               str(partner), getattr(world, 'tick', 0), raw_input,
                               interpretation, reply, before, memory)
        if self.lonk is not None:
            self.lonk.last_spoken = reply
            self.lonk.semantic_summary = {**interpretation, 'trace_sequence': sequence}
        return reply
