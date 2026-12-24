#pragma once

#ifdef S3_NATIVE
inline bool xr_hidden_window() { return true; }
#else
#include <shellapi.h>
#pragma comment(lib, "shell32.lib")

// The startup splash runs before Core._initialize. Read complete command-line
// arguments here so that the splash and the render window use one decision.
inline bool xr_hidden_window()
{
    static const bool hidden = [] {
        int argc = 0;
        LPWSTR* argv = CommandLineToArgvW(GetCommandLineW(), &argc);
        if (!argv) return false;
        bool result = false;
        for (int i = 1; i < argc; ++i)
        {
            if (!_wcsicmp(argv[i], L"-s3_server") || !_wcsicmp(argv[i], L"-s3_hidden") ||
                !_wcsicmp(argv[i], L"-s3_headless"))
            {
                result = true;
                break;
            }
        }
        LocalFree(argv);
        return result;
    }();
    return hidden;
}
#endif
