"""Moves characters between running map servers, one crossing at a time."""
from uuid import uuid4

from .common import WaitTimeout, require, wait_for
from .host import Departure, Host, Refused
from .roster import parse_roster
from .store import CharacterStore, DestinationFull


class Transfer:
    """One frozen character. Both gates stay shut on any uncertain result."""
    def __init__(self, store: CharacterStore, source: Host, nickname, netid=0):
        self.store, self.source, self.nickname = store, source, nickname
        self.target = None
        self.closed = False
        # freeze refuses a connected player, so GOODBYE has already been handled.
        source.gate("freeze", nickname, netid)
        source.save()
        self.frozen = source.roster()
        profiles = parse_roster(self.frozen)
        self.profile = profiles.get(nickname)
        require(self.profile and netid in (0, self.profile.netid), "traveller identity mismatch")
        require(self.profile.items and 0 < self.profile.health <= 1, "traveller cannot cross")
        self.netid = self.profile.netid
        # Everybody saved here takes a slot, including those who stay.
        for profile in profiles.values():
            store.checkpoint(source.boot, profile)

    def prepare(self, target: Host):
        require(not self.closed and self.target is None, "transfer already in progress or closed")
        self.ticket = uuid4()
        try:
            profile = self.store.prepare(self.ticket, self.netid, self.source.boot, target.boot)
        except DestinationFull:
            self.resume_source()
            raise
        self.target = target
        try:
            target.stage(self.nickname, self.netid, profile.for_transfer())
        except Refused:
            self._cancel()
            self.resume_source()
            raise

    def resume_source(self):
        require(not self.closed and self.target is None, "reservation not released")
        self.closed = True
        self.source.gate("open", self.nickname, self.netid)

    def _cancel(self):
        require(self.store.finish(self.ticket, self.netid, self.target.boot, False) == "cancelled",
                "cannot cancel reservation")
        self.target = None

    def cancel_dead_target(self):
        # A dead process cannot serve the staged record. Keep the source frozen
        # for retry, so no gameplay can make the original snapshot stale.
        require(not self.target.alive(), "target still alive")
        self._cancel()

    def accept(self):
        # SQL is the decision point. The destination opens only after the
        # accepted character is checkpointed there and retired at the source.
        target = self.target
        require(not self.closed and target is not None and target.alive(), "destination not available")
        require(self.store.finish(self.ticket, self.netid, target.boot, True) == "accepted", "accept failed")
        self.closed = True
        target.save()
        self.source.gate("drop", self.nickname, self.netid)
        self.source.save()
        target.gate("open", self.nickname, self.netid)


class Coordinator:
    """Serves exits validated by any attached server. It never signals a client."""
    def __init__(self, store: CharacterStore, capacity: int):
        self.store, self.capacity = store, capacity
        self.hosts = {}

    def attach(self, host: Host):
        """Add a started server, or replace a stopped one on the same map."""
        old = self.hosts.get(host.level)
        require(old is None or not old.alive(), "map already has a running server")
        host.ready()
        self.store.register(host.boot, host.level, self.capacity)
        self.hosts[host.level] = host

    def serve(self, timeout, check=lambda: None) -> Transfer:
        """Wait for one completed crossing. Declined exits do not end the wait."""
        def crossing():
            self._check(check)
            for source in self.hosts.values():
                trip = source.departure()
                if trip:
                    done = self._cross(source, trip, check)
                    if done:
                        return done
                    print(source.level, "crossing declined")
            return None
        return wait_for(crossing, "completed crossing", timeout)

    def _check(self, check):
        check()
        for host in self.hosts.values():
            require(host.alive(), host.level + " stopped")

    def _cross(self, source: Host, trip: Departure, check):
        who = trip.nickname, trip.netid
        target = self.hosts.get(trip.level)
        try:
            if target is None:
                raise Refused("no server for " + trip.level)
            target.gate("expect", *who)
        except Refused:
            self._deny(source, who)
            return None
        try:
            # The GOODBYE can arrive before the grant acknowledgement is read.
            start = len(source.events())
            source.gate("grant", *who, target.port)
            self._departed(source, trip, start, check)
        except (Refused, WaitTimeout) as error:
            target.gate("forget", *who)
            if isinstance(error, WaitTimeout):
                raise
            return None
        transfer = Transfer(self.store, source, *who)
        try:
            transfer.prepare(target)
        except (DestinationFull, Refused):
            # The source is open again. A missing acknowledgement or an
            # uncertain SQL result never reaches this branch.
            target.gate("forget", *who)
            return None
        transfer.accept()
        return transfer

    @staticmethod
    def _deny(source, who):
        try:
            source.gate("deny", *who)
        except Refused:
            pass  # the request expired by itself

    def _departed(self, source, trip, start, check):
        def departed():
            self._check(check)
            lines = source.events()[start:]
            if f"travel denied {trip.nickname} {trip.nonce}" in lines:
                raise Refused("source refused departure")
            return f"travel departed {trip.nickname} {trip.nonce}" in lines
        # The source gives an approved client 30 s to leave.
        wait_for(departed, "confirmed departure", 60)
