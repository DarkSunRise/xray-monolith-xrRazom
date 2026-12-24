// Runs on the loopback interface without a game install or a Steam login.
// Exercise the same state encoder/decoder and standalone GNS ABI as S3Load.
#include "state.h"
#include "standalone.h"
#include <chrono>
#include <cstdio>
#include <stdexcept>
#include <thread>

namespace {
ISteamNetworkingSockets* sockets = nullptr;
void check(bool ok, const char* message) {
    if (!ok) throw std::runtime_error(message);
}

struct Network {
    HSteamNetConnection tx{}, rx{};
    ~Network() {
        if (tx) sockets->CloseConnection(tx, 0, "test end", false);
        if (rx) sockets->CloseConnection(rx, 0, "test end", false);
        GameNetworkingSockets_Kill();
    }
};
}

void Peer::log(const std::string& msg) { std::fprintf(stderr, "%s\n", msg.c_str()); }
bool Peer::send(const Bytes& data, bool reliable) {
    check(!data.empty() && data[0] == uint8_t(XrrMsgType::PLAYER_STATE), "unexpected message");
    return sockets->SendMessageToConnection(conn, data.data(), uint32_t(data.size()),
        reliable ? k_nSteamNetworkingSend_Reliable : k_nSteamNetworkingSend_UnreliableNoNagle,
        nullptr) == k_EResultOK;
}

int main() try {
    SteamNetworkingErrMsg err{};
    check(GameNetworkingSockets_Init(nullptr, err), err);
    Network net;
    sockets = SteamNetworkingSockets_LibV12();
    check(sockets, "GNS v12 missing");
    check(sockets->CreateSocketPair(&net.tx, &net.rx, true, nullptr, nullptr), "socket pair");
    Peer a, b;
    a.id = 1; b.id = 2;
    a.conn = net.tx; b.conn = net.rx;
    a.first_netid = b.first_netid = a.netid = 1000;
    b.netid = 1002;
    a.player_count = b.player_count = 2;
    a.ready = b.ready = true;
    a.scenario = Scenario::move;
    state_reset(a);
    state_reset(b);
    using namespace std::chrono;
    const auto until = steady_clock::now() + seconds(5);
    for (uint64_t time = 1; time < 1000 && steady_clock::now() < until; time += 60) {
        state_tick(a, time);
        sockets->FlushMessagesOnConnection(net.tx);
        const auto due = steady_clock::now() + milliseconds(60);
        do {
            sockets->RunCallbacks();
            SteamNetworkingMessage_t* packet = nullptr;
            const int received = sockets->ReceiveMessagesOnConnection(net.rx, &packet, 1);
            check(received >= 0, "GNS connection closed");
            if (received) {
                state_receive(b, static_cast<const uint8_t*>(packet->m_pData), packet->m_cbSize, time);
                packet->Release();
            }
            if (state_stats(b).rx >= 3) break;
            std::this_thread::sleep_for(milliseconds(1));
        } while (steady_clock::now() < due);
        if (state_stats(b).rx >= 3) break;
    }
    const auto stats = state_stats(b);
    check(stats.rx >= 3 && stats.live_bots == 1 && !a.failed, "missing player states");
    std::printf("GNS V12 loopback PASS, received %u synthetic PLAYER_STATE packets\n", unsigned(stats.rx));
    return 0;
} catch (const std::exception& e) {
    std::fprintf(stderr, "FAIL %s\n", e.what());
    return 1;
}
