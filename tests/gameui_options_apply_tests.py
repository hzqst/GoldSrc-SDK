from pathlib import Path
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from cxx_toolchain import compile_program

ROOT = Path(__file__).resolve().parents[1] / 'GoldSrc-SDK'


def extract(source, signature):
    start = source.index(signature)
    return source[start:source.index('\n}', start) + 2]


def run(code):
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        source = work / 'test.cpp'
        source.write_text(code, encoding='utf-8')
        program = compile_program([source], work / 'test', sanitizers=['address', 'undefined'])
        subprocess.run([str(program)], cwd=work, check=True)


page = (ROOT / 'GameUI/OptionsSubAdvanced.cpp').read_text(encoding='utf-8')
button = (ROOT / 'GameUI/CvarToggleCheckButton.cpp').read_text(encoding='utf-8')
run(r'''
#include <cassert>
#include <cstddef>
#include <cstring>
namespace vgui2 { struct Panel {}; }
struct KeyValues {
    const char* name;
    vgui2::Panel* panel = nullptr;
    int state = 0;
    explicit KeyValues(const char* event) : name(event) {}
    int GetInt(const char*, int) { return state; }
    void* GetPtr(const char*, void*) { return panel; }
};
static struct Renderer {
    void GetCurrentRenderer(char*, int, int*, int* hd, int* addons) { *hd = 1; *addons = 0; }
} renderer, *gameuifuncs = &renderer;
struct COptionsSubAdvanced {
    vgui2::Panel *m_pOriginalModels, *m_pAddonsFolder, *m_pDetailTextures;
    int changes = 0;
    void OnDataChanged() { ++changes; }
    void OnButtonChecked(KeyValues*);
};
struct CCvarToggleCheckButton : vgui2::Panel {
    bool m_bStartValue = true, selected = true;
    int changes = 0;
    bool IsSelected() { return selected; }
    void PostActionSignal(KeyValues* event) {
        assert(0 == std::strcmp("ControlModified", event->name));
        ++changes;
        delete event;
    }
    void OnButtonChecked();
};
''' + extract(page, 'void COptionsSubAdvanced::OnButtonChecked(') + '\n' +
    extract(button, 'void CCvarToggleCheckButton::OnButtonChecked(') + r'''
int main()
{
    vgui2::Panel models, addons;
    CCvarToggleCheckButton detail;
    COptionsSubAdvanced page{&models, &addons, &detail};
    KeyValues event("CheckButtonChecked");
    event.panel = &detail;
    event.state = 1;
    page.OnButtonChecked(&event);
    detail.OnButtonChecked();
    assert(0 == page.changes && 0 == detail.changes);
    detail.selected = false;
    event.state = 0;
    page.OnButtonChecked(&event);
    detail.OnButtonChecked();
    assert(0 == page.changes && 1 == detail.changes);
    event.panel = &addons;
    event.state = 1;
    page.OnButtonChecked(&event);
    assert(1 == page.changes);
}
''')
