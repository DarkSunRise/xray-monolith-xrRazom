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
using Clock = std::chrono::steady_clock;
const auto start = Clock::now();
uint64_t clock_ms() {
    return 1 + std::chrono::duration_cast<std::chrono::milliseconds>(Clock::now() - start).count();
}

struct Options {
    int players = 0, observers = 0, port = 0, seconds = 60, stagger = 500, drain = 250, timeout = 90;
    std::string profile;
};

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
        if (key == "--players") o.players = parse(1, 32);
        else if (key == "--observers") o.observers = parse(0, 1);
        else if (key == "--port") o.port = parse(1024, 65535);
        else if (key == "--seconds") o.seconds = parse(1, 600);
        else if (key == "--stagger") o.stagger = parse(100, 10000);
        else if (key == "--drain") o.drain = parse(100, 10000);
        else if (key == "--timeout") o.timeout = parse(5, 300);
        else if (key == "--profile") o.profile = value;
        else throw std::runtime_error("Unknown option " + key);
    }
    if (!o.players || !o.port || o.profile.empty())
        throw std::runtime_error("Required --players 1..32 --port PORT --profile QA_LOG");
    if (o.players + o.observers > 32)
        throw std::runtime_error("The observer occupies one of 32 slots");
    std::ifstream marker("../s3-instance.txt");
    std::string role, kind;
    if (!(marker >> role >> kind) || role != "server" || kind != "qa")
        throw std::runtime_error("Run from the bin folder of an isolated QA server");
    std::ifstream settings("../appdata/user.ltx");
    int port = 0;
    for (std::string line; std::getline(settings, line);) {
        const std::string prefix = "xrr_host_lan_port ";
        if (line.starts_with(prefix)) port = std::stoi(line.substr(prefix.size()));
    }
    if (o.port != port) throw std::runtime_error("Port must match the QA world");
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
    p.dial_ms = now;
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

void poll(Peer& p, uint64_t now) {
    if (p.failed || p.closing || !p.conn) return;
    SteamNetConnectionInfo_t info{};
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
        if (!p.ready_ms) {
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
    uint64_t min_seen = 32, min_live = 32, max_ping = 0;
    double gns_rx_pps = 0, gns_tx_pps = 0;

    explicit Metrics(const std::vector<Peer>& peers) {
        for (const Peer& p : peers) {
            worlds += p.world;
            ready += p.ready && p.connected && !p.failed;
            connected += p.connected && !p.failed;
            failures += p.failed;
            disconnects += p.failed && p.connected_ms != 0;
            if (p.ready_ms) max_join = std::max(max_join, unsigned(p.ready_ms - p.dial_ms));
            tx += p.tx; rx += p.rx; tx_bytes += p.tx_bytes; rx_bytes += p.rx_bytes;
            send_failures += p.send_failures;
            const auto stats = state_stats(p);
            player_tx += stats.tx; player_rx += stats.rx;
            ai_frames += stats.ai_frames; ai_updates += stats.ai_updates;
            gaps += stats.missed; skips += stats.send_skips;
            min_seen = std::min(min_seen, stats.remote_players);
            min_live = std::min(min_live, stats.live_players);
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
            << " tx=" << tx << " rx=" << rx << " tx_bytes=" << tx_bytes << " rx_bytes=" << rx_bytes
            << " player_tx=" << player_tx << " player_rx=" << player_rx << " ai_frames=" << ai_frames
            << " ai_updates=" << ai_updates << " gaps=" << gaps << " skips=" << skips
            << " send_failures=" << send_failures << " max_ping_ms=" << max_ping
            << " gns_rx_pps=" << gns_rx_pps << " gns_tx_pps=" << gns_tx_pps << std::endl;
    }
};

int run(const Options& o) {
    std::vector<Peer> peers(o.players);
    for (int i = 0; i < o.players; ++i) {
        Peer& p = peers[i];
        p.id = i + 1;
        p.nick = std::string("S3Bot") + (p.id < 10 ? "0" : "") + std::to_string(p.id);
        p.netid = 0x53334c000001ull + uint64_t(i) * 2;
    }
    std::cout << std::fixed << std::setprecision(2) << "START players=" << o.players
        << " observers=" << o.observers << " total=" << o.players + o.observers
        << " port=" << o.port << " seconds=" << o.seconds << " stagger_ms=" << o.stagger
        << " drain_ms=" << o.drain << std::endl;
    uint64_t next_launch = 0, next_sample = 0, hold = 0, hold_end = 0;
    int launched = 0;
    Metrics baseline(peers), result(peers);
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
            if (!p.failed && !p.ready && now - p.dial_ms >= uint64_t(o.timeout) * 1000) {
                p.log("join timeout");
                p.failed = true;
            }
            if (p.failed && !p.closing) close(p);
            if (p.failed || p.ready) ++settled;
        }
        if (now >= next_sample) {
            Metrics(peers).show("SAMPLE", now);
            next_sample = now + 1000;
        }
        if (!hold && settled == o.players) {
            hold = now;
            baseline = Metrics(peers);
            baseline.show("HOLD", now);
        }
        if (hold && (!baseline.ready || now - hold >= uint64_t(o.seconds) * 1000)) {
            hold_end = now;
            result = Metrics(peers);
            result.show("RESULT", now);
            const auto dt = double(std::max<uint64_t>(1, now - hold)) / 1000.;
            std::cout << "RATES seconds=" << dt << " rx_msgs_sec=" << (result.rx - baseline.rx) / dt
                << " tx_msgs_sec=" << (result.tx - baseline.tx) / dt
                << " rx_bytes_sec=" << (result.rx_bytes - baseline.rx_bytes) / dt
                << " tx_bytes_sec=" << (result.tx_bytes - baseline.tx_bytes) / dt
                << " player_tx_sec=" << (result.player_tx - baseline.player_tx) / dt
                << " player_rx_sec=" << (result.player_rx - baseline.player_rx) / dt
                << " ai_updates_sec=" << (result.ai_updates - baseline.ai_updates) / dt << std::endl;
            break;
        }
        std::this_thread::sleep_for(std::chrono::milliseconds(2));
    }

    unsigned intentional = 0;
    uint64_t next_close = 0;
    for (int left = o.players; left;) {
        const auto now = clock_ms();
        gns->RunCallbacks();
        for (auto& p : peers) poll(p, now);
        if (now >= next_close) {
            Peer& p = peers[--left];
            if (p.connected && !p.failed) ++intentional;
            close(p);
            next_close = now + o.drain;
        }
        std::this_thread::sleep_for(std::chrono::milliseconds(2));
    }
    const auto final = Metrics(peers);
    // The full observer joins and exits independently. Observe.ps1 checks
    // its roster while it is in the game.
    const unsigned required = unsigned(o.players - 1);
    const bool ok = result.ready == unsigned(o.players) && result.worlds == unsigned(o.players) &&
        !final.failures && !final.send_failures && result.min_seen >= required &&
        result.min_seen <= required + o.observers && result.min_live >= required;
    std::cout << "DRAIN elapsed_ms=" << clock_ms() - hold_end << " closed=" << intentional
        << " disconnects=" << final.disconnects << " status=" << (ok ? "PASS" : "FAIL") << std::endl;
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
