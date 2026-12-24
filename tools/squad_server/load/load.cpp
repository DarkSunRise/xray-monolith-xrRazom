// Standalone LAN workload for an isolated local xrRazom QA host.
// One GNS endpoint per peer; no Steam login, renderer or simulation in this process.
#include "load.h"
#include "join.h"
#include "state.h"

#define STEAMNETWORKINGSOCKETS_STANDALONELIB
#include <steam/isteamnetworkingsockets.h>

#include <algorithm>
#include <charconv>
#include <chrono>
#include <cmath>
#include <cstring>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <stdexcept>
#include <string_view>
#include <thread>

extern "C" {
    __declspec(dllimport) bool GameNetworkingSockets_Init(const SteamNetworkingIdentity*, SteamNetworkingErrMsg&);
    __declspec(dllimport) void GameNetworkingSockets_Kill();
}

namespace {
// Cover the 32/33 boundary and every possible configured capacity, including
// non-powers of two. Small co-op games keep their legacy 512-ID grants.
static_assert([] {
    using namespace xrr::idspace;
    for (unsigned cap = 1; cap <= max_load_players; ++cap) {
        const unsigned n = lease_for_capacity(cap);
        if (n < 128 || n > LEASE_INITIAL || n % 16) return false;
        if (cap <= 32 ? n != LEASE_INITIAL : n * cap > LEASE_BUDGET) return false;
        if (cap > 1 && n > lease_for_capacity(cap - 1)) return false;
    }
    return true;
}(), "invalid initial lease size");

using Clock = std::chrono::steady_clock;
const auto start = Clock::now();
uint64_t clock_ms() {
    return 1 + std::chrono::duration_cast<std::chrono::milliseconds>(Clock::now() - start).count();
}

struct Options {
    int players = 0, observers = 0, port = 0, seconds = 60, stagger = 500, drain = 250, timeout = 90;
    Scenario scenario = Scenario::idle;
    int capacity = 0, cohort = 0;
    bool tags = false, shots = false, cross = false, abrupt = false, refill = false;
    bool refill_burst = false;
    std::string profile;
    // A lasting world: where characters of this faction have to end up.
    std::string faction, level;
    std::string walk;   // places of the level, written by its server when it starts
    std::string go;     // the hold waits for this file, for several groups at once
    float x = 0, y = 0, z = 0;
};

// Always to the nearest place that is left, and back to the start.
Walk round_trip(const std::string& path) {
    std::ifstream file(path);
    std::vector<Stop> left;
    for (Stop s{}; file >> s.x >> s.y >> s.z;) left.push_back(s);
    if (left.size() < 2) throw std::runtime_error("No places to walk to in " + path);
    Walk walk;
    const auto distance = [](const Stop& a, const Stop& b) { return std::hypot(a.x - b.x, a.y - b.y, a.z - b.z); };
    const auto go = [&](Stop next) {
        next.at = walk.stops.empty() ? 0 : walk.length() + distance(walk.stops.back(), next);
        if (walk.stops.empty() || next.at > walk.length()) walk.stops.push_back(next);
    };
    go(left.front());
    for (left.erase(left.begin()); !left.empty();) {
        const auto next = std::min_element(left.begin(), left.end(), [&](const Stop& a, const Stop& b) {
            return distance(walk.stops.back(), a) < distance(walk.stops.back(), b); });
        go(*next);
        left.erase(next);
    }
    go(walk.stops.front());
    std::cout << "WALK places=" << walk.stops.size() - 1 << " metres=" << walk.length() << std::endl;
    return walk;
}

Options arguments(int argc, char** argv) {
    Options o;
    for (int i = 1; i < argc; i += 2) {
        const std::string key = argv[i];
        if (i + 1 == argc) throw std::runtime_error("Missing value for " + key);
        std::string_view value = argv[i + 1];
        auto parse = [&](int min, int max) {
            int n = 0;
            const auto result = std::from_chars(value.data(), value.data() + value.size(), n);
            if (result.ec != std::errc{} || result.ptr != value.data() + value.size() || n < min || n > max)
                throw std::runtime_error("Invalid value for " + key);
            return n;
        };
        if (key == "--players") o.players = parse(1, max_load_players);
        else if (key == "--scenario") {
            if (value == "idle") o.scenario = Scenario::idle;
            else if (value == "loose") o.scenario = Scenario::loose;
            else if (value == "patrol") o.scenario = Scenario::patrol;
            else if (value == "move") o.scenario = Scenario::move;
            else if (value == "spread") o.scenario = Scenario::spread;
            else if (value == "split") o.scenario = Scenario::split;
            else if (value == "cross") { o.scenario = Scenario::spread; o.cross = true; }
            else throw std::runtime_error("Expected --scenario idle, loose, move, spread, split, patrol or cross");
        }
        else if (key == "--tags") o.tags = parse(0, 1) != 0;
        else if (key == "--shots") o.shots = parse(0, 1) != 0;
        else if (key == "--refill") o.refill = parse(0, 1) != 0;
        else if (key == "--refill-burst") o.refill_burst = parse(0, 1) != 0;
        else if (key == "--cohort") o.cohort = parse(0, 9);
        else if (key == "--abrupt") o.abrupt = parse(0, 1) != 0;
        else if (key == "--observers") o.observers = parse(0, 4);
        else if (key == "--port") o.port = parse(1024, 65535);
        else if (key == "--seconds") o.seconds = parse(1, 7200);
        else if (key == "--stagger") o.stagger = parse(100, 10000);
        else if (key == "--drain") o.drain = parse(100, 10000);
        else if (key == "--timeout") o.timeout = parse(5, 600);
        else if (key == "--profile") o.profile = value;
        else if (key == "--online") o.faction = value;
        else if (key == "--level") o.level = value;
        else if (key == "--go") o.go = value;
        else if (key == "--walk") o.walk = value;
        else if (key == "--home") {
            if (std::sscanf(argv[i + 1], "%f,%f,%f", &o.x, &o.y, &o.z) != 3)
                throw std::runtime_error("Expected --home X,Y,Z");
        }
        else throw std::runtime_error("Unknown option " + key);
    }
    if (!o.players || !o.port || o.profile.empty())
        throw std::runtime_error("Required --players 1..100 --port PORT --profile QA_LOG");
    if (o.cross && (o.scenario != Scenario::spread || o.seconds < 40))
        throw std::runtime_error("--scenario cross requires --seconds 40 or longer");
    if (o.refill_burst) o.refill = true;
    if ((o.tags || o.shots || o.refill) && o.seconds < 6)
        throw std::runtime_error("Use --seconds 6 or longer to measure event delivery");
    std::ifstream marker("../s3-instance.txt");
    std::string role, kind;
    if (!(marker >> role >> kind) || role != "server" ||
        kind != (o.faction.empty() ? "qa" : "online"))
        throw std::runtime_error("Run from the bin folder of an isolated QA server");
    std::ifstream settings("../appdata/user.ltx");
    int port = 0;
    for (std::string line; std::getline(settings, line);) {
        const std::string prefix = "xrr_host_lan_port ";
        if (line.starts_with(prefix)) port = std::stoi(line.substr(prefix.size()));
        const std::string slots = "xrr_max_players ";
        if (line.starts_with(slots)) o.capacity = std::stoi(line.substr(slots.size()));
    }
    if (!o.faction.empty() && (o.level.empty() || o.scenario != Scenario::idle || o.refill))
        throw std::runtime_error("--online needs --level and --home, and works with --tags and --shots");
    if (o.port != port) throw std::runtime_error("Port must match the QA world");
    if (o.capacity > max_load_players || o.players + o.observers > o.capacity)
        throw std::runtime_error("Bots plus observers must fit the configured server capacity (max 100)");
    return o;
}

ISteamNetworkingSockets* gns = nullptr;
struct Library {
    Library() {
        SteamNetworkingErrMsg err{};
        if (!GameNetworkingSockets_Init(nullptr, err)) throw std::runtime_error(err);
        gns = SteamNetworkingSockets_LibV12();
        if (!gns) {
            GameNetworkingSockets_Kill();
            throw std::runtime_error("Cannot initialize GNS v12");
        }
    }
    ~Library() { GameNetworkingSockets_Kill(); }
};
} // namespace

void Peer::log(const std::string& msg) {
    std::cout << "PEER ms=" << clock_ms() << " id=" << id << " " << msg << std::endl;
}

bool Peer::send(const Bytes& data, bool reliable) {
    if (!connected || failed || closing || data.empty()) return false;
    const int flags = reliable ? k_nSteamNetworkingSend_Reliable : k_nSteamNetworkingSend_UnreliableNoNagle;
    const auto rc = gns->SendMessageToConnection(conn, data.data(), uint32_t(data.size()), flags, nullptr);
    if (rc != k_EResultOK) {
        if (++send_failures == 1 || reliable) log("send failed result=" + std::to_string(int(rc)));
        if (reliable) failed = true;
        return false;
    }
    ++tx;
    tx_bytes += data.size();
    return true;
}

namespace {
void dial(Peer& p, int port, uint64_t now) {
    if (!p.dial_ms) p.dial_ms = now;
    p.port = port;
    SteamNetworkingIPAddr ip{};
    ip.SetIPv4(0x7f000001u, uint16_t(port));
    SteamNetworkingConfigValue_t opt[5];
    opt[0].SetInt32(k_ESteamNetworkingConfig_IP_AllowWithoutAuth, 2);
    opt[1].SetInt32(k_ESteamNetworkingConfig_SendBufferSize, 16 * 1024 * 1024);
    opt[2].SetInt32(k_ESteamNetworkingConfig_SendRateMin, 256 * 1024);
    opt[3].SetInt32(k_ESteamNetworkingConfig_SendRateMax, 4 * 1024 * 1024);
    opt[4].SetInt64(k_ESteamNetworkingConfig_ConnectionUserData, int64_t(p.netid));
    p.conn = gns->ConnectByIPAddress(ip, 5, opt);
    if (!p.conn) {
        p.log("connect failed");
        p.failed = true;
    }
}

void close(Peer& p) {
    p.closing = true;
    p.connected = false;
    if (p.conn) {
        gns->CloseConnection(p.conn, 0, "session_end", false);
        p.conn = 0;
    }
}

bool goodbye(Peer& p) {
    Bytes packet{uint8_t(XrrMsgType::PEER_GOODBYE)};
    for (unsigned shift = 0; shift < 64; shift += 8) packet.push_back(uint8_t(p.netid >> shift));
    if (!p.send(packet)) return false;
    gns->FlushMessagesOnConnection(p.conn);
    p.closing = true;
    return true;
}

// Another map of the same world has the character now.
void redial(Peer& p, int port, uint64_t now) {
    p.log("goes to port=" + std::to_string(port));
    close(p);
    p.closing = p.world = p.ready = false;
    p.route = 0;
    p.lease_unique = 0;
    ++p.moves;
    state_reset(p);
    join_leave(p);
    dial(p, port, now);
}

void poll(Peer& p, uint64_t now) {
    if (p.failed || !p.conn || (p.closing && !p.route)) return;
    SteamNetConnectionInfo_t info{};
    if (p.online && gns->GetConnectionInfo(p.conn, &info) &&
        info.m_eState == k_ESteamNetworkingConnectionState_ClosedByPeer && p.moves < 6) {
        if (p.route) return redial(p, p.route, now);  // the map has taken leave
        int port = 0;
        if (std::sscanf(info.m_szEndDebug, "s3_goto:%d", &port) == 1) return redial(p, port, now);
    }
    if (p.closing) return;
    if (!gns->GetConnectionInfo(p.conn, &info) || info.m_eState <= k_ESteamNetworkingConnectionState_None ||
        info.m_eState == k_ESteamNetworkingConnectionState_ClosedByPeer ||
        info.m_eState == k_ESteamNetworkingConnectionState_ProblemDetectedLocally) {
        p.log("disconnect reason=" + std::to_string(info.m_eEndReason) + " " + info.m_szEndDebug);
        p.failed = true;
        return;
    }
    if (info.m_eState != k_ESteamNetworkingConnectionState_Connected) return;
    if (!p.connected) {
        if (uint64_t(info.m_nUserData) != p.netid) {
            p.log("connection user data mismatch");
            p.failed = true;
            return;
        }
        p.connected = true;
        p.connected_ms = now;
        p.log("connected netid=" + std::to_string(p.netid) + " nick=" + p.nick);
        join_connect(p, now);
    }
    // Drain in bounded batches to avoid starving existing clients during world transfer.
    SteamNetworkingMessage_t* messages[128];
    for (int batch = 0; batch < 4 && !p.failed; ++batch) {
        const int n = gns->ReceiveMessagesOnConnection(p.conn, messages, 128);
        if (n < 0) { p.failed = true; p.log("receive failed"); return; }
        for (int i = 0; i < n; ++i) {
            auto* msg = messages[i];
            ++p.rx;
            p.rx_bytes += msg->m_cbSize;
            if (msg->m_cbSize && !p.failed) {
                try {
                    const auto* data = static_cast<const uint8_t*>(msg->m_pData);
                    join_receive(p, data, msg->m_cbSize, now);
                    state_receive(p, data, msg->m_cbSize, now);
                } catch (const std::exception& e) {
                    p.log(e.what());
                    p.failed = true;
                }
            }
            msg->Release();
        }
        if (n < 128) break;
    }
    if (!p.failed) join_tick(p, now);
    if (p.ready && !p.failed) {
        if (p.route && !p.closing) {
            goodbye(p);
            return;
        }
        if (!p.ready_ms && (!p.online || p.level == p.home_level)) {
            p.ready_ms = now;
            p.log("ready join_ms=" + std::to_string(now - p.dial_ms));
        }
        state_tick(p, now);
    }
}

struct Metrics {
    unsigned worlds = 0, ready = 0, connected = 0, failures = 0, disconnects = 0, max_join = 0;
    uint64_t tx = 0, rx = 0, tx_bytes = 0, rx_bytes = 0, send_failures = 0;
    uint64_t player_tx = 0, player_rx = 0, ai_frames = 0, ai_updates = 0, gaps = 0, skips = 0;
    uint64_t min_seen = max_load_players, min_live = max_load_players, max_ping = 0;
    uint64_t min_near_live = max_load_players, min_far_live = max_load_players, min_live_bots = max_load_players;
    uint64_t near_rx = 0, far_rx = 0, near_live = 0, far_live = 0;
    uint64_t tag_tx = 0, tag_rx = 0, remove_tx = 0, remove_rx = 0;
    uint64_t shot_tx = 0, shot_rx = 0, event_errors = 0, crossed = 0;
    unsigned refill_tx = 0, refill_rx = 0, refill_ok = 0, refill_ids = 0;
    unsigned lease_unique = 0, lease_conflicts = 0;
    double gns_rx_pps = 0, gns_tx_pps = 0;

    explicit Metrics(const std::vector<Peer>& peers) {
        for (const Peer& p : peers) {
            worlds += p.world;
            ready += p.ready_ms && p.ready && p.connected && !p.failed;
            connected += p.connected && !p.failed;
            failures += p.failed;
            disconnects += p.failed && p.connected_ms != 0;
            if (p.ready_ms) max_join = std::max(max_join, unsigned(p.ready_ms - p.dial_ms));
            tx += p.tx; rx += p.rx; tx_bytes += p.tx_bytes; rx_bytes += p.rx_bytes;
            send_failures += p.send_failures;
            refill_tx += p.refill_sent;
            refill_rx += p.refill_responses;
            refill_ok += p.refill_sent && p.refill_responses == 1 && p.refill_ids == refill_wanted(p.lease);
            refill_ids += p.refill_ids;
            lease_unique += p.lease_unique;
            lease_conflicts += p.lease_conflicts;
            const auto stats = state_stats(p);
            player_tx += stats.tx; player_rx += stats.rx;
            ai_frames += stats.ai_frames; ai_updates += stats.ai_updates;
            gaps += stats.missed; skips += stats.send_skips;
            min_seen = std::min(min_seen, stats.remote_players);
            min_live = std::min(min_live, stats.live_players);
            min_live_bots = std::min(min_live_bots, stats.live_bots);
            min_near_live = std::min(min_near_live, stats.near_live);
            min_far_live = std::min(min_far_live, stats.far_live);
            near_rx += stats.near_rx; far_rx += stats.far_rx;
            near_live += stats.near_live; far_live += stats.far_live;
            tag_tx += stats.tag_tx; tag_rx += stats.tag_rx;
            remove_tx += stats.remove_tx; remove_rx += stats.remove_rx;
            shot_tx += stats.shot_tx; shot_rx += stats.shot_rx;
            event_errors += stats.event_errors; crossed += stats.crossed;
            SteamNetConnectionRealTimeStatus_t s{};
            if (p.connected && gns->GetConnectionRealTimeStatus(p.conn, &s, 0, nullptr) == k_EResultOK) {
                if (s.m_nPing > 0) max_ping = std::max(max_ping, uint64_t(s.m_nPing));
                gns_rx_pps += s.m_flInPacketsPerSec;
                gns_tx_pps += s.m_flOutPacketsPerSec;
            }
        }
    }

    void show(const char* label, uint64_t now) const {
        std::cout << label << " ms=" << now << " ready=" << ready << " connected=" << connected
            << " worlds=" << worlds << " failures=" << failures << " disconnects=" << disconnects
            << " max_join_ms=" << max_join << " min_seen=" << min_seen << " min_live=" << min_live
            << " min_live_bots=" << min_live_bots << " min_near_live=" << min_near_live
            << " min_far_live=" << min_far_live << " near_rx=" << near_rx << " far_rx=" << far_rx
            << " near_live=" << near_live << " far_live=" << far_live << " crossed=" << crossed
            << " tag_tx=" << tag_tx << " tag_rx=" << tag_rx << " remove_tx=" << remove_tx
            << " remove_rx=" << remove_rx << " shot_tx=" << shot_tx << " shot_rx=" << shot_rx
            << " event_errors=" << event_errors
            << " refill_tx=" << refill_tx << " refill_rx=" << refill_rx << " refill_ok=" << refill_ok
            << " refill_ids=" << refill_ids << " lease_unique=" << lease_unique << " lease_conflicts=" << lease_conflicts
            << " tx=" << tx << " rx=" << rx << " tx_bytes=" << tx_bytes << " rx_bytes=" << rx_bytes
            << " player_tx=" << player_tx << " player_rx=" << player_rx << " ai_frames=" << ai_frames
            << " ai_updates=" << ai_updates << " gaps=" << gaps << " skips=" << skips
            << " send_failures=" << send_failures << " max_ping_ms=" << max_ping
            << " gns_rx_pps=" << gns_rx_pps << " gns_tx_pps=" << gns_tx_pps << std::endl;
    }
};

int run(const Options& o) {
    std::vector<Peer> peers(o.players);
    const bool grid = o.scenario == Scenario::spread || o.scenario == Scenario::split ||
                      o.scenario == Scenario::patrol;
    const auto lease = xrr::idspace::lease_for_capacity(o.capacity);
    const unsigned wanted = o.refill ? refill_wanted(lease) : 0;
    // Keep the default fixtures stable. Extra cohorts exercise the cumulative
    // campaign limit without manufacturing or editing any saved characters.
    const uint64_t first = (grid ? 0x53334d000001ull : 0x53334c000001ull) + 0x20000ull * o.cohort;
    const bool online = !o.faction.empty();
    const std::string prefix = o.cohort ? "S3C" + std::to_string(o.cohort) : "S3";
    for (int i = 0; i < o.players; ++i) {
        Peer& p = peers[i];
        p.id = i + 1;
        p.nick = prefix + (grid ? "Grid" : "Bot") + (p.id < 10 ? "0" : "") + std::to_string(p.id);
        p.first_netid = first;
        p.netid = first + uint64_t(i) * 2;
        p.lease = uint16_t(lease);
        p.scenario = o.scenario;
        p.player_count = o.players;
        p.online = online;
        if (online) {
            p.faction = o.faction;
            p.home_level = o.level;
            p.home_x = o.x; p.home_y = o.y; p.home_z = o.z;
        }
        p.tags = o.tags; p.shots = o.shots; p.cross = o.cross;
    }
    std::cout << std::fixed << std::setprecision(2) << "START players=" << o.players
        << " observers=" << o.observers << " total=" << o.players + o.observers
        << " scenario=" << (o.cross ? "cross" : o.scenario == Scenario::split ? "split" :
                            o.scenario == Scenario::loose ? "loose" : o.scenario == Scenario::patrol ? "patrol" :
                            grid ? "spread" : o.scenario == Scenario::move ? "move" : "idle")
        << " lease=" << lease << " capacity=" << o.capacity << " tags=" << o.tags
        << " shots=" << o.shots << " cross=" << o.cross << " abrupt=" << o.abrupt
        << " refill=" << o.refill << " refill_wanted=" << wanted
        << " refill_burst=" << o.refill_burst << " cohort=" << o.cohort
        << " port=" << o.port << " seconds=" << o.seconds << " stagger_ms=" << o.stagger
        << " drain_ms=" << o.drain << std::endl;
    uint64_t next_launch = 0, next_sample = 0, hold = 0, hold_end = 0;
    int launched = 0;
    bool home = false;
    Walk walk;
    Metrics baseline(peers), result(peers);
    std::vector<uint64_t> initial_ai(o.players);
    for (;;) {
        const auto now = clock_ms();
        if (launched < o.players && now >= next_launch) {
            dial(peers[launched++], o.port, now);
            next_launch = now + o.stagger;
        }
        gns->RunCallbacks();
        int settled = 0;
        for (Peer& p : peers) {
            if (!p.dial_ms) continue;
            poll(p, now);
            if (!p.failed && !p.ready_ms && now - p.dial_ms >= uint64_t(o.timeout) * 1000) {
                p.log("join timeout");
                p.failed = true;
            }
            if (p.failed && !p.closing) close(p);
            if (p.failed || p.ready_ms) ++settled;
        }
        if (now >= next_sample) {
            Metrics(peers).show("SAMPLE", now);
            next_sample = now + 1000;
        }
        if (!hold && settled == o.players && !home) {
            home = true;
            std::cout << "HOME ms=" << now << std::endl;
        }
        if (!hold && home && (o.go.empty() || std::ifstream(o.go).good())) {
            hold = now;
            if (!o.walk.empty()) walk = round_trip(o.walk);
            for (auto& p : peers) {
                if (!o.walk.empty()) p.walk = &walk;
                p.hold_ms = hold;
                p.hold_end_ms = hold + uint64_t(o.seconds) * 1000;
                if (o.refill) {
                    // Evenly space one request per bot across the middle half of
                    // HOLD, leaving the last quarter for replies before RESULT.
                    const auto duration = p.hold_end_ms - hold;
                    p.refill_due_ms = o.refill_burst ? hold + duration / 2 :
                        hold + duration / 4 + duration * (2 * p.id - 1) / (4 * o.players);
                }
                initial_ai[p.id-1] = state_stats(p).ai_updates;
            }
            baseline = Metrics(peers);
            baseline.show("HOLD", now);
        }
        if (hold && (!baseline.ready || now - hold >= uint64_t(o.seconds) * 1000)) {
            hold_end = now;
            result = Metrics(peers);
            result.show("RESULT", now);
            const auto dt = double(std::max<uint64_t>(1, now - hold)) / 1000.;
            // An aggregate can hide an AI broadcast mask that only reaches
            // the first 32 peers. Measure each connection after ramp-up.
            uint64_t min_ai = UINT64_MAX, max_ai = 0, with_ai = 0;
            for (const auto& p : peers) {
                const uint64_t count = state_stats(p).ai_updates - initial_ai[p.id-1];
                min_ai = std::min(min_ai, count);
                max_ai = std::max(max_ai, count);
                if (count) ++with_ai;
            }
            std::cout << "RATES seconds=" << dt << " rx_msgs_sec=" << (result.rx - baseline.rx) / dt
                << " tx_msgs_sec=" << (result.tx - baseline.tx) / dt
                << " rx_bytes_sec=" << (result.rx_bytes - baseline.rx_bytes) / dt
                << " tx_bytes_sec=" << (result.tx_bytes - baseline.tx_bytes) / dt
                << " player_tx_sec=" << (result.player_tx - baseline.player_tx) / dt
                << " player_rx_sec=" << (result.player_rx - baseline.player_rx) / dt
                << " near_rx_sec=" << (result.near_rx - baseline.near_rx) / dt
                << " far_rx_sec=" << (result.far_rx - baseline.far_rx) / dt
                << " peers_with_ai=" << with_ai << " ai_min=" << min_ai << " ai_max=" << max_ai
                << " ai_updates_sec=" << (result.ai_updates - baseline.ai_updates) / dt << std::endl;
            break;
        }
        std::this_thread::sleep_for(std::chrono::milliseconds(2));
    }

    unsigned intentional = 0, acknowledged = 0, pending = 0;
    std::vector<uint64_t> deadlines(o.players);
    uint64_t next_close = 0;
    for (int left = o.players; left || pending;) {
        const auto now = clock_ms();
        gns->RunCallbacks();
        for (auto& p : peers) {
            auto& deadline = deadlines[p.id - 1];
            if (!deadline) { poll(p, now); continue; }
            SteamNetConnectionInfo_t info{};
            if (gns->GetConnectionInfo(p.conn, &info) &&
                info.m_eState == k_ESteamNetworkingConnectionState_Connected && now < deadline) continue;
            if (info.m_eState == k_ESteamNetworkingConnectionState_ClosedByPeer &&
                std::strcmp(info.m_szEndDebug, "s3_goodbye") == 0) {
                ++acknowledged;
                ++intentional;
            } else {
                p.log("missing goodbye acknowledgement state=" + std::to_string(int(info.m_eState)));
                p.failed = true;
            }
            close(p);
            deadline = 0;
            --pending;
        }
        if (left && now >= next_close) {
            Peer& p = peers[--left];
            if (p.connected && !p.failed && !o.abrupt && goodbye(p)) {
                deadlines[left] = now + 3000;
                ++pending;
            } else {
                if (p.connected && !p.failed && o.abrupt) ++intentional;
                close(p);
            }
            next_close = now + o.drain;
        }
        std::this_thread::sleep_for(std::chrono::milliseconds(2));
    }
    const auto final = Metrics(peers);
    // Full clients join and exit independently. Observe.ps1 or Combat.ps1
    // checks their in-game rosters.
    const unsigned required = unsigned(o.players - 1);
    // Only a squad sees the marks of its members, and nobody here has one.
    const unsigned marked = o.faction.empty() ? required : 0;
    const bool events = !result.event_errors &&
        (!o.tags || (result.tag_tx && result.tag_tx == result.remove_tx &&
            result.tag_rx == result.tag_tx * marked && result.remove_rx == result.remove_tx * marked)) &&
        (!o.shots || (result.shot_tx && result.shot_rx == result.shot_tx * required));
    const unsigned requests = o.refill ? unsigned(o.players) : 0;
    const bool leases = result.refill_tx == requests && result.refill_rx == requests &&
        result.refill_ok == requests && result.refill_ids == wanted * requests &&
        result.lease_unique == (lease + wanted) * unsigned(o.players) &&
        !final.lease_conflicts && final.refill_rx == requests;
    const bool ok = leases && events && result.min_live_bots == required && intentional == unsigned(o.players) &&
        (o.abrupt || acknowledged == unsigned(o.players)) &&
        result.ready == unsigned(o.players) && result.worlds == unsigned(o.players) &&
        !final.failures && !final.send_failures && result.min_seen >= required &&
        // The first map of a lasting world also sees others pass through.
        (!o.faction.empty() || result.min_seen <= required + o.observers) && result.min_live >= required;
    std::cout << "DRAIN elapsed_ms=" << clock_ms() - hold_end << " closed=" << intentional
        << " disconnects=" << final.disconnects << " acked=" << acknowledged
        << " leases=" << (leases ? "PASS" : "FAIL")
        << " events=" << (events ? "PASS" : "FAIL") << " status=" << (ok ? "PASS" : "FAIL") << std::endl;
    return ok ? 0 : 1;
}
} // namespace

int main(int argc, char** argv) {
    try {
        auto opts = arguments(argc, argv);
        join_profile(opts.profile);
        Library library;
        return run(opts);
    } catch (const std::exception& e) {
        std::cerr << "ERROR " << e.what() << std::endl;
        return 2;
    }
}
