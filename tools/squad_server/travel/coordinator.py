"""Moves characters between running map servers.

Leaving is concurrent: every player asks, is granted and disconnects on their
own. Moving is serial and short. Players who left the same map for the same
destination at about the same time move as one Crossing, with one pair of saves.
Nobody waits for a player who is still packing, on this map or another one.
"""
from dataclasses import dataclass
import time
from uuid import UUID, uuid4

from .common import require, wait_for
from .host import Departure, Host, Refused
from .roster import Profile, parse_roster
from .store import CharacterStore, DestinationFull

LEAVE_SECONDS = 45  # the source withdraws an unused grant after 30 s
PARTY_SECONDS = 3   # wait this long for others already granted the same route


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

    def attach(self, host: Host):
        """Add a started server, or replace a stopped one on the same map."""
        old = self.hosts.get(host.level)
        require(old is None or not old.alive(), "map already has a running server")
        host.ready()
        self.store.register(host.boot, host.level, self.capacity)
        self.hosts[host.level] = host

    def serve(self, timeout, check=lambda: None) -> Crossing:
        """Wait for the next crossing that moved or returned somebody."""
        def step():
            check()
            return self.poll()
        return wait_for(step, "completed crossing", timeout)

    def poll(self):
        """Do whatever is due now. A stopped map only affects its own routes."""
        for source in self.hosts.values():
            if source.alive():
                for trip in source.departures():
                    self._request(source, trip)
        for one in list(self.leaving):
            self._follow(one)
        party = self._ready_party()
        return self._cross(party) if party else None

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

    def _ready_party(self):
        gone = [one for one in self.leaving if one.gone_at is not None]
        for first in sorted(gone, key=lambda one: one.gone_at):
            route = [one for one in self.leaving if one.source is first.source and one.target is first.target]
            party = [one for one in route if one.gone_at is not None]
            if len(party) == len(route) or self.clock() >= first.gone_at + PARTY_SECONDS:
                return party
        return None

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
