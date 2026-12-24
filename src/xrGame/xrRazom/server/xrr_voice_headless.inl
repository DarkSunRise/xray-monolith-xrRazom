// The host still routes real packets using the shared session rules. Neither
// headless role has a local microphone, speaker, decoder or audio context.
void xrr_voice_tick(XrrHost& host)
{
    xrr_voice_interference_tick();
    xrr_voice_relay_tick(host);
}
void xrr_voice_tick(XrrPeer&) {}
void xrr_voice_end_session()
{
    xrr_voice_relay_end_session();
    xrr_voice_interference_end_session();
}
void xrr_voice_on_peer_left(u64 netid) { xrr_voice_relay_on_peer_left(netid); }
void xrr_voice_selftest_tick(XrrNetManager&) {}
void xrr_voice_play_packet(u64, const XrrVoicePacket&) {}
void xrr_voice_ptt(bool) {}
void xrr_voice_set_muted(u64, bool) {}
bool xrr_voice_is_muted(u64) { return false; }
XrrVoiceTalk xrr_voice_talk_state(u64) { return XRR_VTALK_NONE; }
XrrVoiceMic xrr_voice_mic_state() { return XRR_VMIC_IDLE; }
pcstr xrr_voice_selftest(bool on) { return on ? "ui_xrr_selftest_no_mic" : nullptr; }
bool xrr_voice_selftest_running() { return false; }
pcstr xrr_voice_device_name() { return ""; }
void xrr_voice_capture_device_names(xr_vector<xr_string>& names) { names.clear(); }
bool xrr_voice_enabled() { return false; }
float xrr_voice_volume() { return 0.f; }
float xrr_voice_mic_volume() { return 0.f; }
float xrr_voice_radio_volume() { return 0.f; }
float xrr_voice_radio_noise() { return 0.f; }
