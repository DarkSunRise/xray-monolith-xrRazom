"""One time, one next emission and one next psi storm for all maps of a world.

Each map advances its own clock, and stands still without players. The map that
is furthest ahead is right. The others are moved forward, never back.
"""
from datetime import datetime, timedelta
import re

STAMP = r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)"
REPORT = re.compile(rf"clock {STAMP} (\d+(?:\.\d+)?) {STAMP} (\d+) {STAMP} (\d+)( calm)?")
SAME = timedelta(minutes=1)  # of game time, as exact as a map can be moved
CALM = timedelta(hours=1)    # of game time, longer than an emission lasts
SILENCE = 60                 # reports come every 30 s while somebody plays


class WorldClock:
    def __init__(self, clock):
        self.clock = clock
        self.at = None        # when the reported time was right
        self.schedules = {}   # event -> when the last one ended, seconds until the next

    def now(self):
        return self.time + timedelta(seconds=min(self.clock() - self.at, SILENCE) * self.rate)

    def hear(self, report):
        """Whether the map that has reported this has to be told()."""
        found = REPORT.fullmatch(report).groups()
        time, wrong = datetime.fromisoformat(found[0]), False
        if self.at is None or time > self.now() - SAME:
            self.time, self.rate, self.at = time, float(found[1]), self.clock()
        else:
            wrong = True
        for event, last, wait in (("emission", *found[2:4]), ("psi storm", *found[4:6])):
            new = datetime.fromisoformat(last), int(wait)
            # A map draws the next one when an event is over. The first draw counts. An underground
            # draws at once, while the maps above still go through it. It counts if they stay silent.
            if event not in self.schedules or new[0] >= self.due(event) + (CALM if found[6] else timedelta()):
                self.schedules[event] = new
            wrong |= new != self.schedules[event]
        return wrong

    def due(self, event):
        last, wait = self.schedules[event]
        return last + timedelta(seconds=wait)

    def hasten(self, event, seconds):
        """Bring the next one closer, in real seconds from now."""
        last, _ = self.schedules[event]
        self.schedules[event] = last, int((self.now() - last).total_seconds() + seconds * self.rate)

    def told(self):
        """The command for a map, or nothing before the first report."""
        if self.at is None:
            return None
        words = [self.now()]
        for last, wait in self.schedules.values():
            words += [last, wait]
        return "clock " + " ".join(one.isoformat(timespec="seconds") if isinstance(one, datetime) else str(one)
                                   for one in words)
