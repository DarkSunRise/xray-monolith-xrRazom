#include "stdafx.h"
#include "pch_script.h"
#include "../../../xrCore/platform/io.h"
#include "xrr_account.h"
#include "xrr_server_hooks.h"
#include "../core/xrr_buf.h"
#include "../core/xrr_lua_call.h"
#include "../net/xrr_net_manager.h"
#include "ai_space.h"
#include "script_engine.h"
#include <random>

static constexpr pcstr GOTO_PREFIX = "s3_goto:";

bool xrr_account_key_valid(const xr_string& key)
{
    return key.size() == S3_ACCOUNT_KEY_LENGTH &&
           key.find_first_not_of("0123456789abcdef") == xr_string::npos;
}

// The LAN identity is visible to every other player, so it proves nothing. This
// key is random, stays in its own file and goes only to the server in the HELLO.
static xr_string client_key()
{
    string_path path;
    xr_strcpy(path, FS.get_path("$app_data_root$")->m_Path);
    xr_strcat(path, "s3_account.key");
    if (FILE* file = xr::io::open_stream(path, "rb"))
    {
        char text[S3_ACCOUNT_KEY_LENGTH + 1] = {};
        fread(text, 1, S3_ACCOUNT_KEY_LENGTH, file);
        fclose(file);
        // Never replace a damaged file. It may be the only way back to a character.
        if (!xrr_account_key_valid(text)) Msg("![s3online] s3_account.key is damaged");
        return text;
    }
    std::random_device random;
    xr_string key;
    while (key.size() < S3_ACCOUNT_KEY_LENGTH)
    {
        char word[9];
        xr_sprintf(word, "%08x", u32(random()));
        key += word;
    }
    FILE* file = xr::io::open_stream(path, "wb");
    const bool written = file && fwrite(key.data(), 1, key.size(), file) == key.size();
    if (file) fclose(file);
    if (!written)
    {
        Msg("![s3online] could not store s3_account.key");
        return {};
    }
    return key;
}

void xrr_client_write_account(XrrWriter& writer)
{
    if (xrr_client_online()) writer.w_str(client_key().c_str());
}

xr_string xrr_server_read_account(XrrReader& reader)
{
    if (!xrr_server_online() || !reader.good() || !reader.remaining()) return {};
    const XrrStrView key = reader.r_str();
    return xr_string(key.ptr, key.len);
}

bool xrr_client_on_lost(pcstr reason)
{
    if (!xrr_client_online()) return false;
    // The character lives on another map of this world. Not an error for the player.
    const bool redirected = !strncmp(reason, GOTO_PREFIX, xr_strlen(GOTO_PREFIX));
    if (lua_State* L = ai().script_engine().lua())
    {
        lua_pushstring(L, redirected ? reason + xr_strlen(GOTO_PREFIX) : "");
        lua_pushstring(L, reason);
        xrr_lua_call_safe(L, "OnS3Lost", 2);
    }
    return redirected;
}
