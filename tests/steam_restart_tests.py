"""Exercise engine client Steam initialization and teardown without a Steam session."""
from pathlib import Path
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from cxx_toolchain import compile_program

SOURCE = Path(__file__).resolve().parents[1] / "GoldSrc-SDK/engine/sv_steam3.cpp"

STUBS = r'''
#include <cassert>
#include <cstdio>
#include <cstdlib>

static bool active, allowInit = true;
static int callbacks, initializations, shutdowns, errors;

static bool SteamAPI_Init()
{
    assert(!active && callbacks == 0);
    ++initializations;
    return active = allowInit;
}

static void SteamAPI_Shutdown()
{
    assert(active && callbacks == 0);
    active = false;
    ++shutdowns;
}

static int GetGameAppID() { return 0; }
static void Sys_Error(const char*) { ++errors; }
#define _unlink(path) ((void)0)

struct Input {
    bool initialized = false;
    void Init(bool) { assert(active && !initialized && callbacks == 5); initialized = true; }
    void Shutdown() { assert(active && initialized); initialized = false; }
};
static Input input;
static Input* SteamInput() { return &input; }

struct Port {
    bool destroyed = false;
    void DestroyFakeUDPPort() { assert(active && !destroyed); destroyed = true; }
};
static Port port;
enum { NS_CLIENT };
static Port* ip_fakeudpports[] = {nullptr};
static bool SteamNetworkingSockets_SteamAPI() { return active; }

struct Callback {
    bool registered = false;
    template<class T> void Register(T*, void (T::*)())
    {
        assert(active && !registered);
        registered = true;
        ++callbacks;
    }
    void Unregister()
    {
        assert(active && registered);
        registered = false;
        --callbacks;
    }
};

struct CSteam3Client {
    void InitClient();
    void Shutdown();
    bool m_bLoggedOn = false;
    bool m_bLogOnResult = false;
    Callback m_CallbackClientGameServerDeny, m_CallbackGameServerChangeRequested;
    Callback m_CallbackGameOverlayActivated, m_CallbackNewUrlLaunchParameters;
    Callback m_CallbackGameRichPresenceJoinRequested;
    void OnClientGameServerDeny() {}
    void OnGameServerChangeRequested() {}
    void OnGameOverlayActivated() {}
    void OnNewUrlLaunchParameters() {}
    void OnGameRichPresenceJoinRequested() {}
};
'''

TESTS = r'''
int main()
{
    CSteam3Client client;
    client.Shutdown();
    assert(shutdowns == 0);

    allowInit = false;
    client.InitClient();
    client.Shutdown();
    assert(errors == 1 && callbacks == 0 && shutdowns == 0);

    allowInit = true;
    client.InitClient();
    client.InitClient();
    assert(initializations == 2 && active && callbacks == 5 && input.initialized);
    ip_fakeudpports[NS_CLIENT] = &port;
    client.Shutdown();
    client.Shutdown();
    assert(shutdowns == 1 && !active && callbacks == 0 && !input.initialized);
    assert(port.destroyed && !ip_fakeudpports[NS_CLIENT]);

    client.InitClient();
    assert(initializations == 3 && active && callbacks == 5 && input.initialized);
    client.Shutdown();
    assert(shutdowns == 2 && !active && callbacks == 0 && !input.initialized);
}
'''

source = SOURCE.read_text(encoding="utf-8")
code = STUBS
for signature in ("void CSteam3Client::InitClient()", "void CSteam3Client::Shutdown()"):
    start = source.index(signature)
    code += source[start:source.index("\n}", start) + 2] + "\n"

with tempfile.TemporaryDirectory() as directory:
    path = Path(directory)
    test = path / "steam_restart.cpp"
    test.write_text(code + TESTS, encoding="utf-8")
    executable = compile_program([test], path / "steam_restart")
    subprocess.run([str(executable)], cwd=path, check=True)
