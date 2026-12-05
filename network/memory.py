"""Long-term memory per agent: what it pitched and how John reacted."""
import json
from datetime import date
from .config import DATA


class Memory:
    def __init__(self, agent):
        self.path = DATA / agent / "memory.json"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.data = json.loads(self.path.read_text()) if self.path.exists() else {"pitches": [], "feedback": []}

    def save(self):
        self.path.write_text(json.dumps(self.data, indent=2))

    def next_pitch_no(self):
        return max([p["no"] for p in self.data["pitches"]], default=0) + 1

    def add_pitch(self, pitch):
        self.data["pitches"].append(pitch)
        self.save()

    def add_feedback(self, text, pitch_no=None, verdict=None):
        self.data["feedback"].append({"date": date.today().isoformat(), "pitch_no": pitch_no,
                                      "verdict": verdict, "text": text})
        self.save()

    def summary(self, n=25):
        """Compact history for prompts so agents don't repeat themselves and learn John's taste."""
        p = [{k: x.get(k) for k in ("no", "date", "title", "product", "use", "status", "total")}
             for x in self.data["pitches"][-n:]]
        return {"recent_pitches": p, "johns_feedback": self.data["feedback"][-n:]}
