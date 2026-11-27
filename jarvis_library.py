"""Local reference materials and read-only Wikipedia access for Jarvis."""

from dataclasses import dataclass
from hashlib import sha256
from html import unescape
import json
from pathlib import Path
import re
from urllib.error import HTTPError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

FORMATS = {".md", ".txt", ".csv", ".tsv", ".jsonl", ".vtt", ".srt"}
CAPTIONS = {".vtt", ".srt", ".txt"}
STOP = set("about and are can could does for from how into the tell that this was were what when where which who why with would you your".split())
CLOCK = r"(?:\d{1,3}:)?[0-5]?\d:[0-5]\d(?:[.,]\d{1,3})?"


def clean(text):
    return "".join(c for c in text if c.isprintable() or c in "\n\t")


def tokens(text):
    return set(re.findall(r"\w{2,}", text.casefold())) - STOP


def seconds(stamp):
    if not re.fullmatch(CLOCK, stamp):
        raise ValueError("Use a timestamp such as 02:30 or 01:02:30.")
    value = 0
    for part in stamp.replace(",", ".").split(":"):
        value = 60 * value + float(part)
    return value


@dataclass(frozen=True)
class Reference:
    source: str
    text: str


class Library:
    def __init__(self, folder: Path):
        self.folder = folder
        self.folder.mkdir(exist_ok=True)
        self.video = None

    def files(self):
        return sorted(path for path in self.folder.iterdir()
                      if path.suffix.casefold() in FORMATS and not path.is_symlink() and path.is_file())

    @staticmethod
    def read(path):
        with path.open(encoding="utf-8-sig", errors="replace") as stream:
            return clean(stream.read(2_000_000))

    def cues(self, path):
        text = self.read(path)
        if path.suffix.casefold() == ".txt":
            yield from self.transcript(path, text)
            return
        timing = re.compile(rf"^({CLOCK})\s+-->\s+({CLOCK})(?:\s.*)?$")
        for block in re.split(r"\n\s*\n", text):
            lines = block.strip().splitlines()
            for index, line in enumerate(lines):
                match = timing.fullmatch(line.strip())
                if match:
                    cue = clean(unescape(re.sub(r"<[^>]*>", "", " ".join(lines[index + 1:])))).strip()
                    if cue:
                        yield seconds(match[1]), seconds(match[2]), Reference(f"{path.name} @ {match[1]}", cue)
                    break

    @staticmethod
    def transcript(path, text):
        """Read timestamps copied from YouTube's Show transcript panel."""
        marker = re.compile(rf"^({CLOCK})(?:\s+(.+))?$")
        previous, lines = None, []
        for line in text.splitlines():
            match = marker.fullmatch(line.strip())
            if match:
                start = seconds(match[1])
                if previous and lines and start > previous[0]:
                    yield previous[0], start, Reference(f"{path.name} @ {previous[1]}", " ".join(lines))
                previous, lines = (start, match[1]), [match[2]] if match[2] else []
            elif previous and line.strip():
                lines.append(line.strip())
        if previous and lines:
            yield previous[0], previous[0] + 10, Reference(f"{path.name} @ {previous[1]}", " ".join(lines))

    def passages(self, path):
        if path.suffix.casefold() in CAPTIONS:
            cues = iter(self.cues(path))
            first = next(cues, None)
            if first is not None:
                yield first[2]
                yield from (ref for _, _, ref in cues)
                return
            if path.suffix.casefold() != ".txt":
                return
        text = self.read(path)
        source = path.name
        if text.startswith("Source: https://en.wikipedia.org/wiki/"):
            first, _, text = text.partition("\n")
            source = first.removeprefix("Source: ")
        split = r"\n+" if path.suffix.casefold() in {".csv", ".tsv", ".jsonl"} else r"\n\s*\n"
        chunks = re.split(split, text)
        header = chunks[0] if path.suffix.casefold() in {".csv", ".tsv"} else ""
        for block in chunks:
            for offset in range(0, len(block), 800):
                excerpt = block[offset:offset + 950].strip()
                if excerpt:
                    yield Reference(source, f"{header}\n{excerpt}" if header and excerpt != header else excerpt)

    def ask(self, topic):
        terms = tokens(topic)
        if not terms:
            raise ValueError("Give me a topic to look up.")
        best, best_score = None, (0, 0, 0)
        for path in self.files():
            for ref in self.passages(path):
                words = tokens(ref.text)
                matches = len(terms & words)
                score = (matches, len(terms & tokens(path.stem)), -len(ref.text))
                if matches and score > best_score:
                    best, best_score = ref, score
        return best

    def remember(self, text):
        note = " ".join(clean(text).split())[:2000]
        if not note:
            raise ValueError("Use /remember followed by something you want me to keep.")
        with (self.folder / "experience.txt").open("a", encoding="utf-8") as stream:
            stream.write(note + "\n\n")
        return Reference("experience.txt (your note)", note)

    def wiki(self, title):
        if not title or len(title) > 180:
            raise ValueError("Use /wiki followed by a Wikipedia article title.")
        slug = quote(title.replace(" ", "_"), safe="")
        headers = {"User-Agent": "JarvisLonk/1.0 (https://probablyapigeon.github.io/)"}
        req = Request(f"https://en.wikipedia.org/api/rest_v1/page/summary/{slug}", headers=headers)
        try:
            with urlopen(req, timeout=8) as response:
                article = json.loads(response.read(256_000))
        except HTTPError as error:
            if error.code != 404:
                raise
            query = urlencode({"action": "opensearch", "search": title, "limit": 3, "format": "json"})
            try:
                request = Request(f"https://en.wikipedia.org/w/api.php?{query}", headers=headers)
                with urlopen(request, timeout=8) as response:
                    suggestions = json.loads(response.read(32_000))[1]
            except (OSError, ValueError, IndexError):
                suggestions = []
            if suggestions:
                options = " or ".join(f"/wiki {clean(item)}" for item in suggestions)
                raise ValueError(f"I couldn't find that article. Try {options}.") from None
            raise ValueError("I couldn't find that Wikipedia article. Try another title.") from None
        extract = clean(article.get("extract") or "").strip()[:1800]
        if not extract or article.get("type") == "disambiguation":
            raise ValueError("I couldn't use that article. Try a more specific title.")
        page = article.get("titles", {}).get("canonical") or title.replace(" ", "_")
        source = "https://en.wikipedia.org/wiki/" + quote(page, safe="_")
        key = sha256(source.encode()).hexdigest()[:16]
        (self.folder / f"wiki-{key}.txt").write_text(f"Source: {source}\n\n{extract}\n", encoding="utf-8")
        return Reference(source, extract)

    def watch(self, filename):
        for path in self.files():
            if path.name.casefold() == filename.casefold() and path.suffix.casefold() in CAPTIONS:
                if next(self.cues(path), None) is None:
                    raise ValueError("I couldn't find any timed captions in that file.")
                self.video = path
                return path.name
        raise ValueError("Put the video's .vtt, .srt, or timestamped .txt transcript in the library, then give me the filename.")

    def at(self, stamp):
        if self.video is None:
            raise ValueError("Use /watch with a caption filename first.")
        moment = seconds(stamp)
        return next((ref for start, end, ref in self.cues(self.video) if start <= moment < end), None)

    def command(self, name, argument):
        if name == "/library":
            titles = ", ".join(path.name for path in self.files()) or "(empty)"
            return f"Library: {self.folder}\n{titles}"
        if name == "/watch":
            return f"Following {self.watch(argument)}. Tell me where you are with /at 02:30."
        if name == "/ask":
            ref = self.ask(argument)
        elif name == "/remember":
            ref = self.remember(argument)
        elif name == "/wiki":
            ref = self.wiki(argument)
        else:
            ref = self.at(argument)
        if ref is None:
            return "I couldn't find a matching passage or caption."
        return f"Jarvis found in {ref.source}:\n{ref.text}"
