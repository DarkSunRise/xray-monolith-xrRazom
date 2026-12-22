#pragma once

// 256 random bits as lowercase hexadecimal.
constexpr size_t S3_ACCOUNT_KEY_LENGTH = 64;

// "open" admits the waiting connection. Anything else closes it with this reason.
bool xrr_server_answer_login(u64 conn, pcstr verdict);

bool xrr_account_key_valid(const xr_string& key);
