"""Exercise intermission cleanup before the new map's first HUD messages and redraw."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from cxx_toolchain import compile_program

ROOT = Path(__file__).resolve().parents[1] / 'GoldSrc-SDK'

STUBS = r'''
#include <cassert>
#include <cstdio>
#include <cstring>
using HSPRITE = int;
constexpr int ScreenWidth = 640, ScreenHeight = 480, MAX_SPRITE_NAME_LENGTH = 24;
struct wrect_t { int left, right, top, bottom; };
struct client_sprite_t { int iRes; char szSprite[24], szName[24]; wrect_t rc; };
struct ScreenInfo { int iSize; };
struct cvar_t { float value; };
static cvar_t scoreboard = {0}, otherCvar = {0};
struct HudElement {
 cvar_t* m_scoreboard = &scoreboard;
 void VidInit() {}
};
struct ParticleMan { void ResetParticles() {} };
static ParticleMan* g_pParticleMan;
static void GetScreenInfo(ScreenInfo*) {}
static HSPRITE SPR_Load(const char*) { return 1; }
static client_sprite_t* SPR_GetList(const char*, int* count) {
 static client_sprite_t sprite = {640, "number_0", "number_0", {0, 8, 0, 8}};
 *count = 1;
 return &sprite;
}
static HudElement* GetClientVoiceMgr() { static HudElement voice; return &voice; }
static HudElement* GetClientVoiceHud() { return GetClientVoiceMgr(); }
namespace vgui2 {
struct Surface { int GetFontTall(int) { return 8; } };
static Surface* surface() { static Surface value; return &value; }
}
static int _font;
static struct {
 decltype(&GetScreenInfo) pfnGetScreenInfo = GetScreenInfo;
 decltype(&SPR_GetList) pfnSPR_GetList = SPR_GetList;
 cvar_t* (*pfnGetCvarPointer)(const char*) = [](const char*) { return &otherCvar; };
 float (*pfnGetCvarFloat)(const char*) = [](const char*) { return 0.0f; };
 void (*pfnClientCmd)(const char*) = [](const char*) {};
} gEngfuncs;
static cvar_t *cl_drawviewmodel, *cl_lightgamma, *cl_direct;
static int g_SpecScoreboardActive;
static void ToggleScores() {}
#define CVAR_GET_FLOAT(name) gEngfuncs.pfnGetCvarFloat(name)

struct ViewPort {
 bool menuVisible = true, scoreboardVisible = true;
 int menuHides = 0, scoreboardHides = 0, spectatorUpdates = 0;
 void HideAllVGUIMenu() { menuVisible = false; ++menuHides; }
 void HideCommandMenu() { menuVisible = false; ++menuHides; }
 void HideVGUIMenu() { menuVisible = false; }
 void HideScoreBoard() { scoreboardVisible = false; ++scoreboardHides; }
 void ShowScoreBoard() { scoreboardVisible = true; }
 void UpdateSpectatorPanel() { ++spectatorUpdates; }
 int GetCurrentMenuID() { return 0; }
};
static ViewPort *gViewPort, *gViewPortInterface;

class CHud {
public:
 int m_iIntermission = 0, m_iRes = 0, m_iSpriteCountAllRes = 0, m_iSpriteCount = 0;
 int m_hsprLogo = 0, m_hsprCursor = 0, m_HUD_number_0 = 0, m_iFontHeight = 0, m_iFontEngineHeight = 0;
 float m_flTime = 0, m_fOldTime = 0, m_flCheatCheckTime = 0, m_flExpensiveCheckTime = 0;
 double m_flTimeDelta = 0;
 ScreenInfo m_scrinfo = {};
 client_sprite_t* m_pSpriteList = nullptr;
 HSPRITE* m_rghSprites = nullptr;
 wrect_t* m_rgrcRects = nullptr;
 char* m_rgszSpriteNames = nullptr;
 HudElement m_Ammo, m_Health, m_Spectator, m_Geiger, m_Train, m_Battery, m_Flash, m_Message;
 HudElement m_StatusBar, m_DeathNotice, m_SayText, m_Menu, m_AmmoSecondary, m_TextMessage, m_StatusIcons;
 HudElement m_NightVision, m_sniperScope, m_accountBalance, m_roundTimer, m_progressBar;
 HudElement m_careerTaskTimer, m_scenarioStatus, m_VGUI2Print;
 int GetSpriteIndex(const char*) { return 0; }
 wrect_t& GetSpriteRect(int index) { return m_rgrcRects[index]; }
 void VidInit();
 int Redraw(float, int);
 ~CHud() { delete[] m_rghSprites; delete[] m_rgrcRects; delete[] m_rgszSpriteNames; }
private:
 void LeaveIntermission();
};
static CHud gHUD;
'''

TESTS = r'''
int main()
{
 ViewPort viewport;
 gViewPort = gViewPortInterface = &viewport;
 // The old map ended in intermission. New-map messages precede its first Redraw.
 gHUD.m_iIntermission = 1;
 gHUD.VidInit();
 assert(0 == gHUD.m_iIntermission);
 assert(1 == viewport.menuHides && 1 == viewport.scoreboardHides);
 assert(!viewport.menuVisible && !viewport.scoreboardVisible);
 // A new-map menu received now must survive the first redraw.
 viewport.menuVisible = true;
 assert(1 == gHUD.Redraw(0, 0));
 assert(viewport.menuVisible);
 assert(1 == viewport.menuHides && 1 == viewport.scoreboardHides);
 // Reinitializing video outside intermission must not close an active menu.
 gHUD.VidInit();
 assert(viewport.menuVisible && 1 == viewport.menuHides);
 // A normal Redraw-driven exit still uses the same cleanup.
 assert(1 == gHUD.Redraw(1, 1));
 assert(1 == gHUD.m_iIntermission && viewport.scoreboardVisible);
 assert(1 == gHUD.Redraw(2, 0));
 assert(0 == gHUD.m_iIntermission && !viewport.scoreboardVisible);
 assert(2 == viewport.scoreboardHides);
 // Early startup can initialize video before the viewport exists.
 gViewPort = gViewPortInterface = nullptr;
 gHUD.m_iIntermission = 1;
 gHUD.VidInit();
 assert(0 == gHUD.m_iIntermission);
}
'''


def function(source, name):
    match = re.search(r'(?:void|int) CHud\s*::\s*' + name + r'\([^;]*?\)\s*\n\{', source)
    if not match:
        return ''
    return source[match.start():source.index('\n}', match.end()) + 2]


def main():
    for client in sys.argv[1:] or ['valve', 'cstrike']:
        directory = ROOT / client / 'cl_dll'
        hud = (directory / 'hud.cpp').read_text(encoding='utf-8')
        redraw = (directory / 'hud_redraw.cpp').read_text(encoding='utf-8')
        # Compile the full VidInit and cleanup; render-independent Redraw ends before HUD element drawing.
        redraw_prefix = function(redraw, 'Redraw').split('\n\t// if no redrawing', 1)[0]
        production = [function(redraw, 'LeaveIntermission'), function(hud, 'VidInit'),
                      redraw_prefix + '\n\treturn 1;\n}\n']
        with tempfile.TemporaryDirectory(prefix='goldsrc-hud-intermission-') as folder:
            work = Path(folder)
            source = work / 'test.cpp'
            source.write_text('\n'.join([STUBS, *production, TESTS]), encoding='utf-8')
            executable = compile_program([source], work / 'test', sanitizers=['address', 'undefined'])
            subprocess.run([str(executable)], cwd=work, check=True)
        print('PASS: HUD intermission lifecycle', client, flush=True)


if __name__ == '__main__':
    main()
