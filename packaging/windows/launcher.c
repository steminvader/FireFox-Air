/*
 * FireFox Air Windows launcher.
 *
 * Mirrors packaging/AppRun:
 *   - Disables the crash reporter.
 *   - Passes --version/--help and explicit profile flags straight through.
 *   - Otherwise starts firefox.exe with a dedicated profile.
 *   - Default profile: %APPDATA%\FireFox Air\Profile
 *   - Override: FIREFOX_AIR_PROFILE_DIR
 *
 * Built as a native x64 Windows GUI executable with no extra runtime deps.
 */
#define UNICODE
#define _UNICODE
#define WIN32_LEAN_AND_MEAN

#include <windows.h>
#include <shellapi.h>
#include <shlobj.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <wchar.h>

#ifndef ERROR_ALREADY_EXISTS
#define ERROR_ALREADY_EXISTS 183L
#endif
#ifndef ERROR_FILE_EXISTS
#define ERROR_FILE_EXISTS 80L
#endif

typedef struct {
    wchar_t *data;
    size_t len;
    size_t cap;
    int oom;
} WStr;

static void ws_init(WStr *s) {
    s->data = NULL;
    s->len = 0;
    s->cap = 0;
    s->oom = 0;
}

static void ws_free(WStr *s) {
    free(s->data);
    ws_init(s);
}

static void ws_append_n(WStr *s, const wchar_t *p, size_t n) {
    size_t need;
    size_t cap;
    wchar_t *next;

    if (s->oom || n == 0) {
        return;
    }
    need = s->len + n + 1;
    if (need < s->len) {
        s->oom = 1;
        return;
    }
    if (need > s->cap) {
        cap = s->cap ? s->cap : 256;
        while (cap < need) {
            if (cap > ((size_t)-1) / 2 / sizeof(wchar_t)) {
                s->oom = 1;
                return;
            }
            cap *= 2;
        }
        next = (wchar_t *)realloc(s->data, cap * sizeof(wchar_t));
        if (!next) {
            s->oom = 1;
            return;
        }
        s->data = next;
        s->cap = cap;
    }
    memcpy(s->data + s->len, p, n * sizeof(wchar_t));
    s->len += n;
    s->data[s->len] = L'\0';
}

static void ws_append(WStr *s, const wchar_t *p) {
    ws_append_n(s, p, wcslen(p));
}

static void ws_append_ch(WStr *s, wchar_t c) {
    ws_append_n(s, &c, 1);
}

/* Append one argument using the quoting rules parsed by CommandLineToArgvW. */
static void ws_quote(WStr *s, const wchar_t *arg) {
    const wchar_t *p;
    size_t backslashes;
    int needs_quotes = (*arg == L'\0');

    for (p = arg; *p && !needs_quotes; ++p) {
        if (*p == L' ' || *p == L'\t' || *p == L'"' || *p == L'\n' || *p == L'\v') {
            needs_quotes = 1;
        }
    }
    if (!needs_quotes) {
        ws_append(s, arg);
        return;
    }

    ws_append_ch(s, L'"');
    backslashes = 0;
    for (p = arg;; ++p) {
        if (*p == L'\\') {
            ++backslashes;
            continue;
        }
        if (*p == L'"') {
            size_t i;
            for (i = 0; i < backslashes * 2 + 1; ++i) {
                ws_append_ch(s, L'\\');
            }
            ws_append_ch(s, L'"');
            backslashes = 0;
            continue;
        }
        if (*p == L'\0') {
            size_t i;
            for (i = 0; i < backslashes * 2; ++i) {
                ws_append_ch(s, L'\\');
            }
            ws_append_ch(s, L'"');
            break;
        }
        while (backslashes > 0) {
            ws_append_ch(s, L'\\');
            --backslashes;
        }
        ws_append_ch(s, *p);
    }
}

static void show_error(const wchar_t *message) {
    MessageBoxW(NULL, message, L"FireFox Air", MB_OK | MB_ICONERROR);
}

static void show_errno(const wchar_t *prefix, DWORD code) {
    wchar_t buf[1024];
    swprintf(buf, sizeof(buf) / sizeof(buf[0]), L"%ls\n\nWindows error %lu.", prefix, (unsigned long)code);
    buf[(sizeof(buf) / sizeof(buf[0])) - 1] = L'\0';
    show_error(buf);
}

static wchar_t *get_module_path(void) {
    DWORD cap = 1024;
    for (;;) {
        wchar_t *buf = (wchar_t *)malloc((size_t)cap * sizeof(wchar_t));
        DWORD n;
        if (!buf) {
            return NULL;
        }
        n = GetModuleFileNameW(NULL, buf, cap);
        if (n == 0) {
            free(buf);
            return NULL;
        }
        if (n < cap - 1) {
            buf[n] = L'\0';
            return buf;
        }
        free(buf);
        if (cap > 32768) {
            return NULL;
        }
        cap *= 2;
    }
}

static wchar_t *join_path(const wchar_t *a, const wchar_t *b) {
    size_t alen = wcslen(a);
    size_t blen = wcslen(b);
    int need_sep = alen > 0 && a[alen - 1] != L'\\' && a[alen - 1] != L'/';
    wchar_t *out = (wchar_t *)malloc((alen + (size_t)need_sep + blen + 1) * sizeof(wchar_t));
    if (!out) {
        return NULL;
    }
    memcpy(out, a, alen * sizeof(wchar_t));
    if (need_sep) {
        out[alen++] = L'\\';
    }
    memcpy(out + alen, b, (blen + 1) * sizeof(wchar_t));
    return out;
}

static wchar_t *path_dirname(const wchar_t *path) {
    const wchar_t *slash = NULL;
    const wchar_t *p;
    size_t n;
    wchar_t *out;

    for (p = path; *p; ++p) {
        if (*p == L'\\' || *p == L'/') {
            slash = p;
        }
    }
    if (!slash) {
        out = (wchar_t *)malloc(sizeof(wchar_t));
        if (out) {
            out[0] = L'\0';
        }
        return out;
    }
    n = (size_t)(slash - path);
    out = (wchar_t *)malloc((n + 1) * sizeof(wchar_t));
    if (!out) {
        return NULL;
    }
    memcpy(out, path, n * sizeof(wchar_t));
    out[n] = L'\0';
    return out;
}

static int file_exists(const wchar_t *path) {
    DWORD attrs = GetFileAttributesW(path);
    return attrs != INVALID_FILE_ATTRIBUTES && !(attrs & FILE_ATTRIBUTE_DIRECTORY);
}

static int dir_exists(const wchar_t *path) {
    DWORD attrs = GetFileAttributesW(path);
    return attrs != INVALID_FILE_ATTRIBUTES && (attrs & FILE_ATTRIBUTE_DIRECTORY);
}

static int ensure_dir(const wchar_t *path) {
    int rc = SHCreateDirectoryExW(NULL, path, NULL);
    if (rc != ERROR_SUCCESS && rc != ERROR_ALREADY_EXISTS && rc != ERROR_FILE_EXISTS) {
        return 0;
    }
    return dir_exists(path);
}

static wchar_t *get_env_alloc(const wchar_t *name) {
    DWORD n = GetEnvironmentVariableW(name, NULL, 0);
    wchar_t *buf;
    DWORD m;
    if (n == 0) {
        return NULL;
    }
    buf = (wchar_t *)malloc((size_t)n * sizeof(wchar_t));
    if (!buf) {
        return NULL;
    }
    m = GetEnvironmentVariableW(name, buf, n);
    if (m == 0 || m >= n) {
        free(buf);
        return NULL;
    }
    return buf;
}

static wchar_t *get_profile_dir(void) {
    wchar_t *env = get_env_alloc(L"FIREFOX_AIR_PROFILE_DIR");
    if (env) {
        if (env[0] != L'\0') {
            return env;
        }
        free(env);
    }

    {
        wchar_t appdata[MAX_PATH];
        if (SUCCEEDED(SHGetFolderPathW(NULL, CSIDL_APPDATA, NULL, SHGFP_TYPE_CURRENT, appdata)) &&
            appdata[0] != L'\0') {
            wchar_t *base = join_path(appdata, L"FireFox Air");
            wchar_t *profile;
            if (!base) {
                return NULL;
            }
            profile = join_path(base, L"Profile");
            free(base);
            return profile;
        }
    }

    env = get_env_alloc(L"APPDATA");
    if (env && env[0] != L'\0') {
        wchar_t *base = join_path(env, L"FireFox Air");
        wchar_t *profile;
        free(env);
        if (!base) {
            return NULL;
        }
        profile = join_path(base, L"Profile");
        free(base);
        return profile;
    }
    free(env);
    return NULL;
}

static int is_profile_arg(const wchar_t *arg) {
    if (_wcsicmp(arg, L"--profile") == 0 || _wcsicmp(arg, L"-profile") == 0 ||
        _wcsicmp(arg, L"-P") == 0 || _wcsicmp(arg, L"--ProfileManager") == 0 ||
        _wcsicmp(arg, L"-ProfileManager") == 0 || _wcsicmp(arg, L"--profilemanager") == 0) {
        return 1;
    }
    if (_wcsnicmp(arg, L"--profile=", 10) == 0 || _wcsnicmp(arg, L"-profile=", 9) == 0) {
        return 1;
    }
    /* -P<name>, uppercase P only (do not match -private-window). */
    return arg[0] == L'-' && arg[1] == L'P' && arg[2] != L'\0';
}

static int is_info_arg(const wchar_t *arg) {
    return _wcsicmp(arg, L"--version") == 0 || _wcsicmp(arg, L"--full-version") == 0 ||
           _wcsicmp(arg, L"-v") == 0 || _wcsicmp(arg, L"--help") == 0 ||
           _wcsicmp(arg, L"-h") == 0;
}

static int build_command_line(const wchar_t *firefox_path, const wchar_t *profile_dir,
                              wchar_t **argv, int argc, WStr *out) {
    int i;
    ws_init(out);
    ws_quote(out, firefox_path);
    if (profile_dir) {
        ws_append(out, L" --profile ");
        ws_quote(out, profile_dir);
    }
    for (i = 1; i < argc; ++i) {
        ws_append_ch(out, L' ');
        ws_quote(out, argv[i]);
    }
    return !out->oom && out->data != NULL;
}

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE previous, PWSTR command_line, int show_cmd) {
    LPWSTR *argv = NULL;
    int argc = 0;
    int passthrough = 0;
    int exit_code = 1;
    int i;
    wchar_t *module_path = NULL;
    wchar_t *exe_dir = NULL;
    wchar_t *firefox_path = NULL;
    wchar_t *profile_dir = NULL;
    WStr cmdline;
    STARTUPINFOW si;
    PROCESS_INFORMATION pi;

    (void)instance;
    (void)previous;
    (void)command_line;
    (void)show_cmd;
    ws_init(&cmdline);

    SetEnvironmentVariableW(L"MOZ_CRASHREPORTER_DISABLE", L"1");

    argv = CommandLineToArgvW(GetCommandLineW(), &argc);
    if (!argv) {
        show_errno(L"Cannot read the command line.", GetLastError());
        return 1;
    }

    for (i = 1; i < argc; ++i) {
        if (is_info_arg(argv[i]) || is_profile_arg(argv[i])) {
            passthrough = 1;
            break;
        }
    }

    module_path = get_module_path();
    if (!module_path) {
        show_errno(L"Cannot locate the FireFox Air launcher.", GetLastError());
        goto cleanup;
    }
    exe_dir = path_dirname(module_path);
    if (!exe_dir) {
        show_error(L"Out of memory while resolving the FireFox Air install directory.");
        goto cleanup;
    }
    firefox_path = join_path(exe_dir, L"firefox.exe");
    if (!firefox_path) {
        show_error(L"Out of memory while resolving firefox.exe.");
        goto cleanup;
    }
    if (!file_exists(firefox_path)) {
        wchar_t msg[2048];
        swprintf(msg, sizeof(msg) / sizeof(msg[0]),
                 L"Cannot find firefox.exe next to FireFox Air.exe:\n\n%ls", firefox_path);
        msg[(sizeof(msg) / sizeof(msg[0])) - 1] = L'\0';
        show_error(msg);
        goto cleanup;
    }

    if (!passthrough) {
        profile_dir = get_profile_dir();
        if (!profile_dir || profile_dir[0] == L'\0') {
            show_error(L"Cannot determine the FireFox Air profile directory.\n\n"
                       L"Set FIREFOX_AIR_PROFILE_DIR to a writable folder and try again.");
            goto cleanup;
        }
        if (!ensure_dir(profile_dir)) {
            wchar_t msg[2048];
            swprintf(msg, sizeof(msg) / sizeof(msg[0]),
                     L"Cannot create the FireFox Air profile directory:\n\n%ls", profile_dir);
            msg[(sizeof(msg) / sizeof(msg[0])) - 1] = L'\0';
            show_error(msg);
            goto cleanup;
        }
    }

    if (!build_command_line(firefox_path, profile_dir, argv, argc, &cmdline)) {
        show_error(L"Out of memory while building the FireFox Air command line.");
        goto cleanup;
    }

    ZeroMemory(&si, sizeof(si));
    si.cb = sizeof(si);
    ZeroMemory(&pi, sizeof(pi));

    if (!CreateProcessW(firefox_path, cmdline.data, NULL, NULL, FALSE, 0, NULL, NULL, &si, &pi)) {
        DWORD err = GetLastError();
        show_errno(L"Cannot start FireFox Air.", err);
        goto cleanup;
    }

    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    exit_code = 0;

cleanup:
    ws_free(&cmdline);
    free(profile_dir);
    free(firefox_path);
    free(exe_dir);
    free(module_path);
    if (argv) {
        LocalFree(argv);
    }
    return exit_code;
}
