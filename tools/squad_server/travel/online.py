"""An online world: logins, maps on demand, and recovery from any failure.

Every map keeps running without this process. When it returns, or when a move or
the database failed halfway, the same reconcile step brings a map and the
database back together. Only a map that cannot do that is restarted.
"""
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import time

from headless_assets import check_maps
from .capacity import Capacity
from .common import require
from .copies import GRACE_HOURS, SEEN_SECONDS, Settings, template
from .coordinator import Coordinator
from .database import DatabaseLost
from .host import HostFailed, Login, publish
from .mapserver import MapServer
from .rules import for_map
from .store import CharacterStore
from .worldclock import WorldClock

CHARACTERS = 256     # XrrPeerDb::profile_limit, also counts who is offline
LOGIN_SECONDS = 170  # the engine closes the connection after 180 s
TRIP_SECONDS = 170   # the source withdraws an unanswered request after 180 s
START_SECONDS = 90   # it takes 15 to 40 s. One that hangs is started again while travellers still wait
REST_SECONDS = 60   # between two starts of a map that has failed three times in ten minutes
CREATE_SECONDS = 300  # a map that nobody has played or prepared yet
FAULTS = RuntimeError, OSError, ValueError  # of one map: no answer, a file, or a damaged save
BACKUP_SECONDS = 24 * 3600
ARRIVE_SECONDS = 60  # a player who was sent to a map may need that long to appear there


@dataclass
class Map:
    level: str
    start: str       # section of new_game_start_locations.ltx for its first start
    folder: Path
    port: int
    name: str        # its level, unless it is one of several copies
    copy: bool = False
    template: bool = False  # what copies are made of
    server: MapServer = None
    state: str = "stopped"  # stopped, starting, running, stopping
    since: float = 0        # of that state
    empty_since: float = 0
    visits: int = 0
    occupied: bool = False
    expects_until: float = 0  # somebody has been sent here
    save_at: float = 0
    seen_at: float = 0
    failures: list = field(default_factory=list)


@dataclass
class Waiting:
    """A player at the door of a map, held by its engine."""
    where: Map
    login: Login
    until: float
    checked: bool = False


class World(Coordinator):
    def __init__(self, root: Path, database, clock=time.monotonic):
        config = json.loads((root / "world.json").read_text("utf-8"))
        self.root, self.database = root, database
        self.autosave = config.get("autosave_seconds", 300)
        self.retention = Capacity(config)
        self.warm_file = root / "sync/warm.txt" if config.get("database", "").endswith("-qa") and \
            "-s3_loopback" in config.get("server_flags", []) else None
        self.next_hint = 0
        self.hint = None
        self.maps_at_once = config.get("maps_at_once", 10)
        self.flags = config.get("server_flags", [])
        self.rules = for_map(config)
        self.maps = {}
        for index, one in enumerate(config["maps"]):
            require(re.fullmatch(r"[a-z0-9_]+", one["level"]) and re.fullmatch(r"[a-z0-9_]+", one["start"]),
                    "invalid map in world.json")
            self.maps[one["level"]] = Map(one["level"], one["start"], root / "maps" / one["level"],
                                          config["port"] + index, one["level"])
        self.private = Settings(config)
        check_maps(root, config)
        self.entry = next(iter(self.maps.values()))  # new characters begin here, and it never sleeps
        self.waiting, self.trips = [], []
        for level in self.private.levels:
            self._copy(level, template(level)).template = True
        # A map that has become private stays for whoever is still in it, but nobody else needs it.
        self.unborn = [one for one in self.maps.values() if (one.copy or one.level not in self.private.levels) and
                       not self._server(one).known()]
        self.backup_at = self.sweep_at = 0
        self.lost = self.closing = False  # the database, and the whole world
        self.time = WorldClock(clock)
        super().__init__(CharacterStore(database.sql), CHARACTERS, clock)
        for name, level in self.store.copies():
            if level in self.maps:
                self._copy(level, name)

    # Maps.
    def _copy(self, level, name):
        shared = self.maps[level]
        self.maps[name] = Map(level, shared.start, shared.folder, self.private.ports[0], name, True)
        return self.maps[name]

    @staticmethod
    def _server(one: Map):
        return MapServer(one.folder, one.level, one.port, name=one.name)

    def _set(self, one: Map, state):
        one.state, one.since = state, self.clock()
        print(one.name, state, flush=True)

    def _room(self):
        """Stop an empty map when another one needs its memory."""
        active = [one for one in self.maps.values() if one.state != "stopped"]
        return len(active) < self.maps_at_once or self._make_room(active)

    def _make_room(self, active):
        if not any(one.state == "stopping" for one in active):
            empty = [one for one in active if self._unused(one)]
            if empty:
                self._stop(min(empty, key=self.retention.expiry))
        return False

    def _furnish(self, one: Map):
        """Whether a copy has what it needs to start: a port, and the first save of its map."""
        first = self.maps.get(template(one.level)) or self._copy(one.level, template(one.level))
        first.template = True
        if one is not first and not self._server(one).known() and not self._server(first).known():
            self._start(first)
            return False
        active = [each for each in self.maps.values() if each.copy and each.state != "stopped"]
        free = [port for port in self.private.ports if port not in [each.port for each in active]]
        if not free:
            return self._make_room(active)
        if one.port not in free:
            one.port = free[0]
        self._server(one).furnish(None if one is first else self._server(first))
        return True

    def _unused(self, one: Map):
        return (one.state == "running" and one is not self.entry and one.server.count_players() == 0 and
                self.clock() >= one.expects_until and
                not any(waiting.where is one for waiting in self.waiting) and
                not any(one.server in (leaving.source, leaving.target) for leaving in self.leaving) and
                not any(source is one.server or trip.level == one.name for source, trip, _ in self.trips))

    def _capacity(self):
        """Real requests have priority. Never queue a trip, change ownership or bypass _unused for a hint."""
        now = self.clock()
        if any(one.state == "stopping" for one in self.maps.values()):
            return
        if self.retention.pressure(now):
            empty = [one for one in self.maps.values() if self._unused(one)]
            if empty:
                victim = min(empty, key=self.retention.expiry)
                print(victim.name, "low memory, retiring empty map", flush=True)
                self._stop(victim)
                self.retention.next_sample = now  # remeasure when the process has stopped
            return
        if not self.warm_file or now < self.next_hint or self.unborn or self.trips or self.waiting:
            return
        self.next_hint = now + 0.5
        try:
            hint = self.warm_file.read_text("ascii")
        except (OSError, UnicodeError):
            return
        if hint == self.hint:
            return
        self.hint = hint
        target = self.maps.get(hint.partition(" ")[2])
        if not target or target.level in self.private.levels or target.state != "stopped" or target.failures:
            return
        active = [one for one in self.maps.values() if one.state != "stopped"]
        if any(one.state != "running" for one in active):
            self.hint = None
            return
        if len(active) >= self.maps_at_once:
            # Only replace an unused map on this QA stand. Never wait for a player to leave.
            if any(self._unused(one) for one in active):
                self._room()
                self.hint = None
            return
        print(target.level, "QA preload", flush=True)
        self._start(target)

    def _start(self, one: Map):
        """Start a map that somebody needs. Repeated calls do nothing."""
        now = self.clock()
        one.failures = [at for at in one.failures if now - at < 600]
        resting = len(one.failures) >= 3 and now - one.failures[-1] < REST_SECONDS
        if one.state != "stopped" or resting or not self._room():
            return
        try:
            if one.copy and not self._furnish(one):
                return
            one.server = self._server(one)
            known = one.server.launch(one.start, self.flags, self.rules)
        except FAULTS as error:
            print(one.name, "could not start:", error, flush=True)
            one.failures.append(now)
            if one.server:
                one.server.kill()
            return
        self._set(one, "starting")
        print(one.name, "continues" if known else "is a new world", "port", one.port, flush=True)

    def _ready(self, one: Map):
        self.hosts.pop(one.name, None)
        self.attach(one.server)
        if not one.server.known():
            one.server.save()
        self._running(one)

    def _create(self):
        """A first start takes minutes, longer than a player waits at an exit. Do it ahead."""
        self.unborn = [one for one in self.unborn if one.state != "running" and len(one.failures) < 3]
        if self.unborn and all(one.state in ("stopped", "running") for one in self.maps.values()):
            self._start(self.unborn[0])

    def _running(self, one: Map):
        one.server.saved()
        one.visits, one.occupied = 0, False
        one.empty_since = self.clock()
        one.save_at = self.clock() + self.autosave
        self._set(one, "running")

    def open_gates(self, host):
        """Each login opens its own gate."""

    def _stop(self, one: Map):
        one.server.ask_to_stop()
        self._set(one, "stopping")

    def _store(self, one: Map):
        """Copy what the map has just saved to the database."""
        for profile in one.server.characters().values():
            self.store.checkpoint(one.server.boot, profile)
        one.save_at = self.clock() + self.autosave

    def _stopped(self, one: Map):
        clean = one.server.finish()
        self.hosts.pop(one.name, None)
        self._set(one, "stopped")
        if not clean:  # the server only ends after a confirmed save, so nothing is lost
            print(one.name, "did not stop cleanly", flush=True)
        self._store(one)

    def _failed(self, one: Map, why):
        """Give up on this process. Its characters continue from the last confirmed save."""
        print(one.name, "failed:", why, flush=True)
        one.failures.append(self.clock())
        if one.state != "running" and one.state != "stopping":
            one.server.kill()  # it takes no commands yet, and nobody has played there
        elif one.server.alive():
            try:
                one.server.ask_to_stop()
                one.server.finish()
            except FAULTS:
                one.server.kill()
        self.hosts.pop(one.name, None)
        self.leaving = [each for each in self.leaving if one.server not in (each.source, each.target)]
        self.waiting = [each for each in self.waiting if each.where is not one]
        self._set(one, "stopped")
        if one.server.players and not self.closing:
            self._start(one)  # they are already trying to come back

    def _tend(self, one: Map):
        """What is due for one map, whatever happens to the others."""
        now = self.clock()
        if one.state == "stopped":
            if one is self.entry:
                self._start(one)
        elif one.state == "stopping":
            if not one.server.alive() or now - one.since > 60:
                self._stopped(one)
        elif not one.server.alive():
            raise HostFailed(one.server, "the process ended")
        elif one.state == "starting":
            if one.server.started():
                self._ready(one)
            elif now - one.since > (START_SECONDS if one.server.known() else CREATE_SECONDS):
                raise HostFailed(one.server, "did not start in time")
        else:
            report = one.server.clock_report()
            if report and self.time.hear(report):
                one.server.set_clock(self.time.told())
            if one.server.saved():  # after its last player left
                one.server.commit()
                self._store(one)
            if one.server.count_players():
                if not one.occupied:
                    one.visits += 1
                    one.occupied = True
                    one.expects_until = 0  # they are here. Later the map may give its place away at once
                one.empty_since = now
                if one.copy and now >= one.seen_at:
                    one.seen_at = now + SEEN_SECONDS
                    self.store.see_copy(one.name)
                if now >= one.save_at:
                    one.server.save()
                    self._store(one)
            else:
                one.occupied = False
                if now > self.retention.expiry(one) and self._unused(one):
                    self._stop(one)

    def emission(self, seconds):
        """The owner does not want to wait for the next one."""
        if self.time.at is None:
            print("no map has told the time yet", flush=True)
            return
        self.time.hasten("emission", seconds)
        self._tell(lambda server: server.set_clock(self.time.told()))
        print("the next emission begins at", self.time.due("emission"), flush=True)

    def say(self, text):
        print("to everybody:", text, flush=True)
        self._tell(lambda server: server.count_players() and server.say(text))

    def _tell(self, action):
        for one in self._running_maps():
            try:
                action(one.server)
            except FAULTS as error:
                self._failed(one, error)

    # Logins.
    def _verdict(self, one: Waiting):
        """What to tell a player at the door, or nothing while that has to wait."""
        login = one.login
        if any(each.trip.netid == login.netid for each in self.leaving):
            return None  # between two maps
        if not one.checked:
            result = self.store.login(login.netid, login.nickname, login.key)
            if result != "ok":
                return "st_s3_login_" + result
            one.checked = True
        home = self.maps.get(self.store.location(login.netid) or self.entry.name)
        if home is one.where:
            return "open"
        if home and home.state == "running":
            return f"s3_goto:{home.port}"
        if home:
            self._start(home)
            return None
        return "st_s3_login_nomap"  # its map is no longer part of this world

    def _logins(self):
        for one in self._running_maps():
            self.waiting += [Waiting(one, login, self.clock() + LOGIN_SECONDS) for login in one.server.logins()]
        for one in list(self.waiting):
            verdict = self._verdict(one)
            if verdict is None and self.clock() < one.until:
                continue
            self.waiting.remove(one)
            if one.where.state != "running":
                continue  # the connection ended with its map
            verdict = verdict or "st_s3_login_timeout"
            if verdict == "open" and not one.where.server.players and self.time.told():
                one.where.server.set_clock(self.time.told())  # it stood still
            for each in self._running_maps():
                if verdict == f"s3_goto:{each.port}" or verdict == "open" and each is one.where:
                    each.expects_until = self.clock() + ARRIVE_SECONDS
            done = one.where.server.answer_login(one.login.connection, verdict)
            print(one.where.name, "login", one.login.nickname, verdict if done else "gone", flush=True)
            if not done and verdict == "open":
                # Still there, but this map knows the account by another name.
                one.where.server.answer_login(one.login.connection, "st_s3_login_renamed")

    def _running_maps(self):
        return [one for one in self.maps.values() if one.state == "running"]

    # Dungeons of a squad, see copies.py.
    def _found(self, level, netid):
        """The copy where this player belongs now, and the squad. Mates who are inside count first, whoever's it is."""
        squad = self.squads.get(netid)
        mates = [one for one, theirs in self.squads.items() if squad and theirs == squad and one != netid]
        busy = {one.name for one in self._running_maps() if one.copy and one.level == level and one.server.players}
        for mate in mates if busy else ():
            if (place := self.store.location(mate)) in busy:
                return place, squad, mates
        return self.store.find_copy(level, netid, squad, self.private.hours, GRACE_HOURS), squad, mates

    def _behind(self, trip):
        """The map that this exit leads to."""
        one = self.maps.get(trip.level)
        if not one or one.copy or one.level not in self.private.levels:
            return one if one and not one.copy else None
        name, squad, mates = self._found(one.level, trip.netid)
        if name not in self.maps:
            name = self.store.make_copy(one.level)
            self._server(self._copy(one.level, name)).discard()  # an older backup of the database counts anew
            print(name, "is made for", trip.nickname, flush=True)
        self.store.visit_copy(name, trip.netid, squad)
        self._grant(name, [trip.netid, *mates])
        return self.maps[name]

    def _grant(self, name, netids):
        wishes = self.store.grant_wishes(name, netids)
        if wishes and self.maps[name].state == "running":
            self.maps[name].server.share_news(wishes)

    def _errand(self, source, to, words):
        """A task that wants something in a dungeon wants it in each copy that its player will enter."""
        level, copy = to[1:], self.maps[source.name].copy
        verb, player, *rest = words.split()
        if verb in ("keep", "taken") and copy and source.level == level:
            wish = " ".join((player, *rest))
            if verb == "taken":
                self.store.drop_wish(level, int(rest[0]), wish)
            else:
                self.store.add_wish(level, int(rest[0]), wish, source.name)
            return []
        if level not in self.private.levels or verb in ("keep", "taken"):
            return super()._errand(source, to, words)
        if int(player):  # else no copy is meant
            self.store.add_wish(level, int(player), words)
            name, _, _ = self._found(level, int(player))
            if name in self.maps:
                return self.store.grant_wishes(name, [int(player)])
        return []

    def _sweep(self):
        """Copies that are old and empty. Their folders first: a row without a folder is found again."""
        for name in self.store.old_copies(self.private.hours, GRACE_HOURS):
            one = self.maps.get(name)
            if not one or one.state != "stopped":
                continue
            try:
                self._server(one).discard()
            except OSError as error:
                print(name, "stays for now:", error, flush=True)
                continue
            self.store.forget_copy(name)
            del self.maps[name]
            print(name, "is old and empty, removed", flush=True)

    # Trips to a map that is not running yet.
    def _request(self, source, trip):
        try:
            target = self._behind(trip)
        except (DatabaseLost, HostFailed):
            self.asked.insert(0, (source, trip))
            raise
        trip = trip._replace(level=target.name if target else "")
        if target and target.state != "running":
            self._start(target)
            self.trips.append((source, trip, self.clock() + TRIP_SECONDS))
            return
        try:
            super()._request(source, trip)
        except HostFailed as error:
            if error.host is not source:  # it is started again, and the player still waits
                self.trips.append((source, trip, self.clock() + TRIP_SECONDS))
            raise

    def _trips(self):
        for one in list(self.trips):
            self.trips.remove(one)  # first, so that a failing map takes only its own along
            source, trip, until = one
            if not source.alive():
                continue
            if self.maps[trip.level].state == "running" or self.clock() >= until:
                Coordinator._request(self, source, trip)
            else:
                self._start(self.maps[trip.level])
                self.trips.append((source, trip, until))

    # The whole world.
    def _repair(self, *levels):
        """Settle the ownership of maps that keep running after a move or the database failed."""
        self.store.cancel_moves()
        for one in self._running_maps():
            if levels and one.name not in levels:
                continue
            try:
                one.server.save()
                self.reconcile(one.server)
            except FAULTS as error:
                self._failed(one, error)

    def _cross(self, party):
        source, target = party[0].source, party[0].target
        try:
            crossing = super()._cross(party)
            self.maps[target.name].expects_until = self.clock() + ARRIVE_SECONDS
            return crossing
        except FAULTS as error:
            print("a move failed halfway:", error, flush=True)
            self._repair(source.name, target.name)

    def resume(self):
        """Continue with the maps that an earlier coordinator left running."""
        for one in self.maps.values():
            one.server = MapServer.adopt(one.folder, one.level, one.port, one.name)
            if not one.server:
                continue
            one.port = one.server.port
            print(one.name, "still runs", flush=True)
            try:
                require(one.server.started(), "was not ready when the coordinator stopped")
                self.hosts[one.name] = one.server
                self._running(one)
            except FAULTS as error:
                self._failed(one, error)
        self._repair()
        squads = self.store.squads()
        self._tell(lambda server: server.share_squads(squads))

    def _reconnect(self):
        """One attempt. The owner can stop the world between two."""
        try:
            self.database.open()
            self._repair()
            self.lost = False
        except (DatabaseLost, *FAULTS) as error:
            print(error, flush=True)
            time.sleep(5)

    def step(self):
        """One round. Never ends the world because of one map."""
        if self.lost:
            return self._reconnect()
        try:
            self._round()
        except DatabaseLost:
            print("the database is gone, waiting for it", flush=True)
            self.lost = True

    def _round(self):
        try:
            if self.clock() >= self.backup_at:
                self.backup_at = self.clock() + BACKUP_SECONDS
                self.database.backup(self.root / "backups")
            if self.clock() >= self.sweep_at:
                self.sweep_at = self.clock() + SEEN_SECONDS
                self._sweep()
            for one in list(self.maps.values()):
                try:
                    self._tend(one)
                except FAULTS as error:
                    self._failed(one, error)
            self._create()
            self._logins()
            self._trips()
            self.poll()
            self._capacity()
        except HostFailed as error:
            self._failed(next(one for one in self.maps.values() if one.server is error.host), error)
        except FAULTS as error:
            # Not the fault of one map. Everybody keeps playing while it is settled.
            print("unexpected:", error, flush=True)
            self._repair()

    def close(self):
        """Save and stop every map. What the database misses now it gets at the next start."""
        self.closing = True
        for one in self.waiting:
            if one.where.state == "running":
                try:
                    one.where.server.answer_login(one.login.connection, "st_s3_login_closing")
                except FAULTS as error:
                    self._failed(one.where, error)
        for one in self.maps.values():
            if one.state == "starting":
                one.server.kill()  # nobody has played there since its confirmed save
                self._set(one, "stopped")
            elif one.state == "running":
                try:
                    self._stop(one)
                except FAULTS as error:
                    self._failed(one, error)
        for one in self.maps.values():
            if one.state == "stopping":
                try:
                    self._stopped(one)
                except DatabaseLost as error:
                    print(one.name, "is saved, but not in the database yet:", error, flush=True)
                except FAULTS as error:
                    self._failed(one, error)

    def status(self):
        known = self.time.at is not None
        return {"time": time.strftime("%Y-%m-%d %H:%M:%S"),
                "zone_time": str(self.time.now()) if known else None,
                "next": {event: str(self.time.due(event)) for event in self.time.schedules},
                "waiting": len(self.waiting),
                "maps": [{"level": one.name, "port": one.port, "state": one.state,
                          "players": one.server.players if one.state == "running" else 0}
                         for one in self.maps.values()]}
