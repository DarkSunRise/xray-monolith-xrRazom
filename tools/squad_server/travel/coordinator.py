"""Moves characters between running map servers.

Leaving is concurrent: every player asks, is granted and disconnects on their
own. Moving is serial and short. Players who left the same map for the same
destination at about the same time move as one Crossing, with one pair of saves.
Only squadmates wait for each other, and only for a moment.
"""
from dataclasses import dataclass
import time
from uuid import UUID, uuid4

from .common import require, wait_for
from .host import Departure, Host, Refused
from .roster import Profile, parse_roster
from .store import CharacterStore, DestinationFull

LEAVE_SECONDS = 45  # the source withdraws an unused grant after 30 s
PARTY_SECONDS = 3   # wait this long for squadmates already granted the same route
SQUAD_LIMIT = 5     # also in s3_squad_host.script


@dataclass
class Traveller:
    nickname: str
    netid: int = 0
    arrival: tuple = None
    profile: Profile = None
    ticket: UUID = None


class Crossing:
    """Frozen characters on one route. Gates stay shut on any uncertain result."""
    def __init__(self, store: CharacterStore, source: Host, travellers):
        self.store, self.source, self.target = store, source, None
        self.travellers = list(travellers)
        self.returned = []  # reopened at the source after an explicit refusal
        # freeze refuses a connected player, so GOODBYE has already been handled.
        for one in self.travellers:
            source.gate("freeze", one.nickname, one.netid)
        source.save()
        self.frozen = source.roster()
        profiles = parse_roster(self.frozen)
        for one in self.travellers:
            one.profile = profiles.get(one.nickname)
            require(one.profile and one.netid in (0, one.profile.netid), "traveller identity mismatch")
            require(one.profile.items and 0 < one.profile.health <= 1, "traveller cannot cross")
            one.netid = one.profile.netid
        # Everybody saved here takes a slot, including those who stay.
        for profile in profiles.values():
            store.checkpoint(source.boot, profile)

    def prepare(self, target: Host):
        require(self.target is None and self.travellers, "crossing already in progress or closed")
        self.target = target
        for one in list(self.travellers):
            one.ticket = uuid4()
            try:
                profile = self.store.prepare(one.ticket, one.netid, self.source.boot, target.boot)
            except DestinationFull:
                self.give_back(one)
                continue
            try:
                target.stage(one.nickname, one.netid, profile.for_transfer(target.level, one.arrival))
            except Refused:
                self._cancel(one)
                self.give_back(one)

    def give_back(self, one):
        self.source.gate("open", one.nickname, one.netid)
        self.travellers.remove(one)
        self.returned.append(one)

    def _cancel(self, one):
        require(self.store.finish(one.ticket, one.netid, self.target.boot, False) == "cancelled",
                "cannot cancel reservation")

    def cancel_dead_target(self):
        # A dead process cannot serve the staged records. Keep the source frozen
        # for retry, so no gameplay can make the original snapshot stale.
        require(not self.target.alive(), "target still alive")
        for one in self.travellers:
            self._cancel(one)
        self.target = None

    def accept(self):
        # SQL is the decision point. The destination opens only after the
        # accepted characters are checkpointed there and retired at the source.
        target = self.target
        require(target is not None and self.travellers and target.alive(), "destination not available")
        for one in self.travellers:
            require(self.store.finish(one.ticket, one.netid, target.boot, True) == "accepted", "accept failed")
        target.save()
        self.store.settle(target.boot)
        for one in self.travellers:
            self.source.gate("drop", one.nickname, one.netid)
        self.source.save()
        for one in self.travellers:
            target.gate("open", one.nickname, one.netid)


@dataclass
class Leaving:
    """A granted exit whose player has not disconnected yet."""
    trip: Departure
    source: Host
    target: Host
    seen: int  # source events before the grant, which the GOODBYE can overtake
    until: float
    gone_at: float = None


class Coordinator:
    """Serves the exits of all attached servers. It never signals a client."""
    def __init__(self, store: CharacterStore, capacity: int, clock=time.monotonic):
        self.store, self.capacity, self.clock = store, capacity, clock
        self.hosts = {}
        self.leaving = []
        # Heard from the maps, which say it once. It stays here until it is done, whatever fails.
        self.asked, self.changes, self.told = [], [], []
        self.squads = {one.netid: one.squad for one in store.squads()}

    def attach(self, host: Host):
        """Add a started server, or replace a stopped one on the same map."""
        old = self.hosts.get(host.name)
        require(old is None or not old.alive(), "map already has a running server")
        host.ready()
        self.store.register(host.boot, host.name, self.capacity)
        self.reconcile(host)
        self.open_gates(host)
        self.hosts[host.name] = host
        host.share_squads(self.store.squads())  # also none: its save can remember a squad that has ended

    def reconcile(self, host: Host):
        """Make the last save of this map and the database agree on who is here.

        The save is newer for whoever played on. The database decides who has
        moved, in either direction, between that save and a failure.
        """
        owned = self.store.take_over(host.boot)
        saved = {one.netid: one for one in host.characters().values()}
        changed = False
        for netid, one in saved.items():
            home = "" if netid in owned else self.store.location(netid)
            require(home != host.name, "a character of this map is still on the way")
            if home or owned.get(netid) is False:
                host.gate("drop", one.nickname, netid)
                changed = True
            else:
                self.store.checkpoint(host.boot, one)
        for netid, settled in owned.items():
            if settled and netid in saved:
                continue
            one = self.store.record(netid)
            host.gate("expect", one.nickname, netid)
            host.stage(one.nickname, netid, one.for_transfer())
            host.gate("open", one.nickname, netid)
            changed = True
        if changed:
            print(host.name, "save brought up to date with the database")
            host.save()
        self.store.settle(host.boot)

    def open_gates(self, host: Host):
        """Every start has its gates shut."""
        for one in host.characters().values():
            host.gate("open", one.nickname, one.netid)

    def serve(self, timeout, check=lambda: None) -> Crossing:
        """Wait for the next crossing that moved or returned somebody."""
        def step():
            check()
            return self.poll()
        return wait_for(step, "completed crossing", timeout)

    def poll(self):
        """Do whatever is due now. A stopped map only affects its own routes."""
        self._change_squads()
        self._pass_news()
        # Until there are no more. A squadmate can ask while the first one is
        # being granted, and must be known before anybody moves.
        for _ in range(3):  # nor keep the others waiting
            for source in self.hosts.values():
                if source.alive():
                    self.asked += [(source, trip) for trip in source.departures()]
            if not self.asked:
                break
            while self.asked:
                source, trip = self.asked.pop(0)
                if source.alive():
                    self._request(source, trip)
        for one in list(self.leaving):
            self._follow(one)
        party = self._ready_party()
        return self._cross(party) if party else None

    def _change_squads(self):
        for host in self.hosts.values():
            if host.alive():
                self.changes += host.squad_requests()
        if not self.changes:
            return
        for one in self.changes:  # asking twice for the same does no harm
            if one.leader:
                result = self.store.join_squad(*one, SQUAD_LIMIT)
            else:
                result = self.store.leave_squad(one.netid)
            print("squad change:", result)
        # Also after a refusal. It is how the server learns that nothing changed.
        members = self.store.squads()
        self.squads = {one.netid: one.squad for one in members}
        for host in self.hosts.values():
            if host.alive():
                host.share_squads(members)
        self.changes = []

    def _pass_news(self):
        """Nobody has to know who is where: a map asks for whoever arrives and for
        itself, and gets what is new. The rows stay until what they tell is saved."""
        running = [host for host in self.hosts.values() if host.alive()]
        fresh = []
        for host in running:
            self.told += [(host, *one) for one in host.news()]
        while self.told:
            host, to, words = self.told[0]
            verb, *rest = words.split()
            errand = isinstance(to, str)
            if verb == "want":  # a map asks only for itself
                waiting = self.store.errands("@" + host.name, rest[0]) if errand else self.store.news(to)
                if waiting and host.alive():
                    host.share_news(waiting)
            elif errand:
                fresh += self._errand(host, to, words)
            else:
                fresh.append(self.store.add_news(to, words))
            self.told.pop(0)
        for host in running if fresh else ():
            host.share_news(fresh)

    def _errand(self, source, to, words):
        """What a task wants done on some map. Returns what is news to that map."""
        return [] if words.startswith(("keep ", "taken ")) else [self.store.add_errand(to, words)]

    def _together(self, one, other):
        squad = self.squads.get(one.trip.netid)
        return squad is not None and squad == self.squads.get(other.trip.netid)

    def _request(self, source, trip):
        who = trip.nickname, trip.netid
        target = self.hosts.get(trip.level)
        try:
            if target is None or target is source or not target.alive():
                raise Refused("no server for " + trip.level)
            target.gate("expect", *who)
        except Refused:
            print(source.level, "exit declined, destination unavailable")
            try:
                source.gate("deny", *who)
            except Refused:
                pass  # the request expired by itself
            return
        seen = len(source.events())
        try:
            source.gate("grant", *who, target.port, source.port)
        except Refused:
            self._forget(target, who)
            return
        self.leaving.append(Leaving(trip, source, target, seen, self.clock() + LEAVE_SECONDS))

    @staticmethod
    def _forget(target, who):
        try:
            if target.alive():
                target.gate("forget", *who)
        except Refused:
            pass  # expired and replaced

    def _follow(self, one):
        if one.gone_at is not None:
            return
        name = f"{one.trip.nickname} {one.trip.nonce}"
        lines = one.source.events()[one.seen:]
        if "travel departed " + name in lines:
            one.gone_at = self.clock()
        elif "travel denied " + name in lines or self.clock() >= one.until or not one.source.alive():
            # The player never left, so the character is still played or saved there.
            self.leaving.remove(one)
            self._forget(one.target, (one.trip.nickname, one.trip.netid))

    def _waiting(self, one):
        """Still held back by a squadmate who is packing for the same route."""
        return self.clock() < one.gone_at + PARTY_SECONDS and any(
            other.gone_at is None and other.source is one.source and other.target is one.target and
            self._together(one, other) for other in self.leaving)

    def _ready_party(self):
        ready = [one for one in self.leaving if one.gone_at is not None and not self._waiting(one)]
        if not ready:
            return None
        first = min(ready, key=lambda one: one.gone_at)
        return [one for one in ready if one.source is first.source and one.target is first.target]

    def _cross(self, party):
        source, target = party[0].source, party[0].target
        for one in party:
            self.leaving.remove(one)
        crossing = Crossing(self.store, source,
                            [Traveller(one.trip.nickname, one.trip.netid, one.trip.arrival) for one in party])
        if target.alive():
            crossing.prepare(target)
        else:
            for one in list(crossing.travellers):
                crossing.give_back(one)
        for one in crossing.returned:
            # The source is open again, so the waiting client can be turned away.
            # An uncertain result never gets here. It raises with both gates shut.
            print(source.level, "took a traveller back")
            self._forget(target, (one.nickname, one.netid))
        if crossing.travellers:
            crossing.accept()
        return crossing
