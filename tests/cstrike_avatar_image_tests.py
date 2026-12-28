"""Exercise cstrike Steam avatar loading and texture and image ownership in the scoreboard and avatar panel.

Run: python tests/cstrike_avatar_image_tests.py
Requires a C++17 compiler; cxx_toolchain.py picks CXX, MSVC on Windows or c++.
"""
from pathlib import Path
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from cxx_toolchain import compile_program

ROOT = Path(__file__).resolve().parents[1] / 'GoldSrc-SDK'


def function(source, signature):
    start = source.index(signature)
    return source[start:source.index('\n}', start) + 2]


def declaration(source, signature):
    start = source.index(signature)
    return source[start:source.index('\n};', start) + 3]


STUBS = r'''
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <deque>
#include <set>
#include <vector>

// every texture and avatar image alive, so leaked and freed twice ones are counted
static std::set<int> liveTextures;
static std::set<const void*> liveAvatars;
static int nextTexture = 1;

struct Color {
 Color() {}
 Color(int, int, int, int) {}
};

enum EUniverse { k_EUniverseInvalid };
enum EAccountType { k_EAccountTypeInvalid };
static const unsigned k_unSteamUserDefaultInstance = 1;
typedef uint32_t uint32;
typedef uint64_t uint64;
class CSteamID {
public:
 CSteamID() {}
 explicit CSteamID(uint64 id) : id(id) {}
 CSteamID(unsigned, unsigned, EUniverse, EAccountType) {}
 bool IsValid() const { return id != 0; }
 bool BIndividualAccount() const { return id != server; }
 bool operator!=(CSteamID other) const { return id != other.id; }
 bool operator==(CSteamID other) const { return id == other.id; }
 static constexpr uint64 server = 100;
 uint64 id = 0;
};

struct ISteamFriends {
 int avatar = 1;
 std::vector<uint64> requests;
 int GetMediumFriendAvatar(CSteamID) { return avatar; }
 bool RequestUserInformation(CSteamID player, bool nameOnly) {
  assert(!nameOnly);
  requests.push_back(player.id);
  return pending;
 }
 bool pending = true;
};
struct ISteamUtils {
 bool pixelsReady = true;
 bool GetImageSize(int image, uint32* width, uint32* height) {
  if (image <= 0) return false;
  *width = *height = 1;
  return true;
 }
 bool GetImageRGBA(int, unsigned char*, int) { return pixelsReady; }
};
static ISteamFriends steamFriends;
static ISteamUtils steamUtils;
static ISteamFriends* SteamFriends() { return &steamFriends; }
static ISteamUtils* SteamUtils() { return &steamUtils; }

struct VGuiLibraryPlayer_t { uint64 m_nSteamID; };
struct IClientVGUI {
 uint64 occupant = 0;
 VGuiLibraryPlayer_t CallEnghudGetPlayerInfo(int player) { return { occupant ? occupant : (uint64)player }; }
};
struct IViewPort { IClientVGUI* GetClientDllInterface() { return &client; } IClientVGUI client; };
static IViewPort viewPort;
static IViewPort* gViewPortInterface = &viewPort;

#define DECLARE_CLASS_SIMPLE_NAMED( className, baseClassName, baseMapName ) public: typedef baseClassName BaseClass

namespace vgui2 {
struct ISystem {
 double now = 0;
 double GetCurrentTime() { return now; }
};
static ISystem clock;
static ISystem* system() { return &clock; }

class IImage {
public:
 virtual void Paint() = 0;
 virtual void SetPos(int x, int y) = 0;
 virtual void GetContentSize(int& width, int& height) = 0;
 virtual void GetSize(int& width, int& height) = 0;
 virtual void SetSize(int width, int height) = 0;
 virtual void SetColor(Color color) = 0;
 virtual ~IImage() {}
 virtual void SetAdditive(bool additive) = 0;
};

// texture ids are never 0, like GL texture names
class ISurface {
public:
 int CreateNewTextureID(bool) { liveTextures.insert(nextTexture); return nextTexture++; }
 bool DeleteTextureByID(int texture) { assert(liveTextures.erase(texture)); return true; }
 void DrawSetTextureRGBA(int texture, const unsigned char*, int, int, bool, bool) { assert(liveTextures.count(texture)); }
};
static ISurface theSurface;
static ISurface* surface() { return &theSurface; }

struct IScheme {
 IImage* GetImage(const char*, bool) { return nullptr; }
};
static IScheme theScheme;
static IScheme* scheme() { return &theScheme; }

struct Panel {};

// only the members the avatar panel uses; like ImagePanel it shows the image without owning it
class ImagePanel : public Panel {
public:
 ImagePanel(Panel*, const char*) {}
 virtual ~ImagePanel() {}
 virtual void SetImage(IImage* image) { m_pImage = image; }
 void SetImage(IImage* image, bool) { SetImage(image); }
 virtual IImage* GetImage() { return m_pImage; }
 virtual void PaintBackground() {}
 void SetSize(int, int) {}
 int GetTall() { return 32; }
 // sets the image of the "image" key like ImagePanel::ApplySchemeSettings
 void ApplySchemeImage(IImage* image) { SetImage(image); }
 IImage* m_pImage = nullptr;
};
}

template <class T> class CUtlVector {
public:
 int Count() const { return (int)items.size(); }
 int AddToTail(const T& item) { items.push_back(item); return Count() - 1; }
 T& operator[](int i) { return items[i]; }
private:
 std::vector<T> items;
};
'''

SCOREBOARD = r'''
struct KeyValues {
 int avatar = 0;
 void SetInt(const char*, int value) { avatar = value; }
};

class CCSClientScoreBoardDialog {
public:
 bool m_bAvatarColumnEnabled = true;
 vgui2::ImageList list{true};
 vgui2::ImageList* m_pImageList = &list;
 int m_iAvatarIndices[2] = {};
 int GetAvatarHeightForScreenHeight(int) { return 32; }
 void UpdatePlayerAvatar(int playerIndex, KeyValues* kv);
};
'''

TESTS = r'''
using vgui2::ImageList;

// counts itself alive so the image list deleting it is seen
struct TrackedAvatar : CAvatarImage {
 TrackedAvatar() : CAvatarImage(nullptr, nullptr) { liveAvatars.insert(this); }
 ~TrackedAvatar() override { assert(liveAvatars.erase(this)); }
};

static const unsigned char RGBA[4] = { 255, 255, 255, 255 };

// an image the scheme or the caller owns, which the panel must neither delete nor treat as an avatar
struct ForeignImage : vgui2::IImage {
 ForeignImage() { liveAvatars.insert(this); }
 ~ForeignImage() override { assert(liveAvatars.erase(this)); }
 void Paint() override {}
 void SetPos(int, int) override {}
 void GetContentSize(int& width, int& height) override { width = height = 0; }
 void GetSize(int& width, int& height) override { width = height = 0; }
 void SetSize(int, int) override { ++sizes; }
 void SetColor(Color) override {}
 void SetAdditive(bool) override {}
 int sizes = 0;
};

static void AnAvatarFreesItsTexture() {
 {
  CAvatarImage image(nullptr, nullptr);
  assert(0 == liveTextures.size());
 }
 {
  CAvatarImage image(nullptr, nullptr);
  image.InitFromRGBA(RGBA, 1, 1);
  assert(1 == liveTextures.size());
 }
 assert(0 == liveTextures.size());
 puts("PASS: an avatar image frees the texture it created, and one without avatar data frees none");
}

static void AReinitializedAvatarFreesItsPreviousTexture() {
 {
  CAvatarImage image(nullptr, nullptr);
  image.InitFromRGBA(RGBA, 1, 1);
  image.InitFromRGBA(RGBA, 1, 1);
  image.InitFromRGBA(RGBA, 1, 1);
  assert(1 == liveTextures.size());
 }
 assert(0 == liveTextures.size());
 puts("PASS: an avatar image given new avatar data frees the texture of its previous avatar");
}

static void AnOwningImageListDeletesItsAvatars() {
 {
  // the scoreboard list, which holds only the avatar images it creates
  ImageList list(true);
  for (int i = 0; i < 3; ++i) {
   TrackedAvatar* avatar = new TrackedAvatar;
   avatar->InitFromRGBA(RGBA, 1, 1);
   assert(list.IsValidIndex(list.AddImage(avatar)));
  }
  assert(3 == liveAvatars.size() && 3 == liveTextures.size());
 }
 assert(0 == liveAvatars.size() && 0 == liveTextures.size());
 TrackedAvatar* kept = new TrackedAvatar;
 {
  ImageList list(false);
  list.AddImage(kept);
 }
 assert(1 == liveAvatars.count(kept));
 delete kept;
 puts("PASS: an image list made with deleteImagesWhenDone deletes its avatar images and their textures, and one without keeps them");
}

static void APanelDeletesTheAvatarItCreated() {
 {
  CAvatarImagePanel panel(nullptr, "avatar");
  assert(!panel.IsValid());
  panel.SetPlayer(1, nullptr, nullptr);
  vgui2::IImage* first = panel.GetImage();
  assert(first && panel.IsValid());
  panel.SetPlayer(2, nullptr, nullptr);
  panel.SetPlayer(3, nullptr, nullptr);
  assert(first == panel.GetImage());
  assert(1 == liveTextures.size());
  panel.SetPlayer(0, nullptr, nullptr);
  assert(first == panel.GetImage() && !panel.IsValid());
 }
 assert(0 == liveTextures.size());
 {
  CAvatarImagePanel panel(nullptr, "avatar");
 }
 puts("PASS: an avatar panel creates one avatar image for all its players and deletes it with its texture when destroyed");
}

static void AReplacedAvatarIsDeletedAndTheNewImageIsKept() {
 ForeignImage foreign, scheme;
 {
  CAvatarImagePanel panel(nullptr, "avatar");
  panel.SetPlayer(1, nullptr, nullptr);
  panel.SetImage(&foreign);
  assert(&foreign == panel.GetImage());
  assert(0 == liveTextures.size());
  assert(!panel.IsValid());
  int sizes = foreign.sizes;
  panel.SetPlayer(0, nullptr, nullptr);
  assert(&foreign == panel.GetImage() && sizes == foreign.sizes);
  panel.SetPlayer(2, nullptr, nullptr);
  assert(&foreign != panel.GetImage() && panel.IsValid());
  assert(sizes == foreign.sizes && 1 == liveTextures.size());
  panel.ApplySchemeImage(&scheme);
  assert(&scheme == panel.GetImage() && 0 == liveTextures.size());
  panel.SetPlayer(3, nullptr, nullptr);
  panel.SetImage(nullptr, true);
  assert(!panel.GetImage() && 0 == liveTextures.size());
  panel.SetImage(&foreign);
 }
 assert(1 == liveAvatars.count(&foreign) && 1 == liveAvatars.count(&scheme));
 assert(0 == liveTextures.size());
 puts("PASS: an avatar panel deletes its avatar image once another image replaces it, keeps the scheme or caller image and creates a new avatar image for the next player");
}

static void MissingProfilesAreRequestedOncePerPlayer() {
 CAvatarImage image(nullptr, nullptr), other(nullptr, nullptr);
 const CSteamID first(1), second(2);
 steamFriends.avatar = 0;
 assert(!image.SetAvatarSteamID(CSteamID()));
 assert(!image.SetAvatarSteamID(CSteamID(CSteamID::server)));
 steamFriends.avatar = -1;
 assert(!image.SetAvatarSteamID(first));
 assert(steamFriends.requests.empty());

 steamFriends.avatar = 0;
 assert(!image.SetAvatarSteamID(first));
 assert(1 == steamFriends.requests.size() && first.id == steamFriends.requests.back());
 assert(!other.SetAvatarSteamID(first));
 steamFriends.pending = false; // Steam knows this profile but the player has no avatar.
 assert(!other.SetAvatarSteamID(second));
 assert(2 == steamFriends.requests.size() && second.id == steamFriends.requests.back());
 vgui2::clock.now = 29;
 assert(!other.SetAvatarSteamID(second));
 assert(!image.SetAvatarSteamID(first));
 assert(2 == steamFriends.requests.size());

 vgui2::clock.now = 30;
 assert(!image.SetAvatarSteamID(second));
 assert(3 == steamFriends.requests.size() && second.id == steamFriends.requests.back());
 puts("PASS: missing player profiles request avatars, throttle per user and retry after the cooldown");
}

static void ScoreboardRefreshesTheSameSlot() {
 CCSClientScoreBoardDialog scoreboard;
 KeyValues row;
 const int slot = 1;
 viewPort.client.occupant = 10;
 steamFriends.pending = true;
 steamFriends.avatar = 0;
 const auto requests = steamFriends.requests.size();
 scoreboard.UpdatePlayerAvatar(slot, &row);
 assert(requests + 1 == steamFriends.requests.size());
 assert(0 < row.avatar && scoreboard.list.IsValidIndex(row.avatar));
 auto* image = static_cast<CAvatarImage*>(scoreboard.list.GetImage(row.avatar));
 assert(!image->IsValid());

 // The medium handle arrives before the pixels. Both must be checked during the cooldown.
 steamFriends.avatar = 7;
 steamUtils.pixelsReady = false;
 scoreboard.UpdatePlayerAvatar(slot, &row);
 assert(!image->IsValid());
 steamUtils.pixelsReady = true;
 scoreboard.UpdatePlayerAvatar(slot, &row);
 assert(image->IsValid());
 const int next = nextTexture;
 scoreboard.UpdatePlayerAvatar(slot, &row);
 assert(next == nextTexture && requests + 1 == steamFriends.requests.size());

 // A new occupant can have the same handle, or no image yet.
 viewPort.client.occupant = 11;
 scoreboard.UpdatePlayerAvatar(slot, &row);
 assert(next + 1 == nextTexture);
 steamFriends.avatar = 0;
 scoreboard.UpdatePlayerAvatar(slot, &row);
 assert(!image->IsValid() && requests + 2 == steamFriends.requests.size());
 assert(image == scoreboard.list.GetImage(row.avatar));
 assert(2 == scoreboard.list.GetImageCount()); // blank image and this slot
 puts("PASS: the scoreboard retries missing pixels and reuses one image as the player and avatar change");
}

int main() {
 setvbuf(stdout, nullptr, _IONBF, 0);
 AnAvatarFreesItsTexture();
 AReinitializedAvatarFreesItsPreviousTexture();
 AnOwningImageListDeletesItsAvatars();
 APanelDeletesTheAvatarItCreated();
 AReplacedAvatarIsDeletedAndTheNewImageIsKept();
 MissingProfilesAreRequestedOncePerPlayer();
 ScoreboardRefreshesTheSameSlot();
 assert(liveTextures.empty());
}
'''


def main():
    image_list_header = (ROOT / 'vgui2/controls/ImageList.h').read_text(encoding='utf-8')
    image_list = (ROOT / 'vgui2/controls/ImageList.cpp').read_text(encoding='utf-8')
    avatar_header = (ROOT / 'cstrike/public/game_controls/vgui_avatarimage.h').read_text(encoding='utf-8')
    avatar = (ROOT / 'cstrike/vgui2/game_controls/vgui_avatarimage.cpp').read_text(encoding='utf-8')
    scoreboard = (ROOT / 'cstrike/cl_dll/VGUI/cstrikeclientscoreboard.cpp').read_text(encoding='utf-8')
    code = STUBS
    code += 'namespace vgui2 {\n' + declaration(image_list_header, 'class ImageList') + '\n}\n'
    code += declaration(image_list, 'class BlankImage : public vgui2::IImage') + '\n'
    code += function(image_list, 'void BlankImage::GetContentSize( int& width, int& height )') + '\n'
    code += function(image_list, 'void BlankImage::GetSize( int& width, int& height )') + '\n'
    code += 'namespace vgui2 {\n'
    for signature in ('ImageList::ImageList( bool deleteImagesWhenDone )', 'ImageList::~ImageList()',
                      'int ImageList::GetImageCount()', 'IImage* ImageList::GetImage( int index )',
                      'bool ImageList::IsValidIndex( int index )', 'int ImageList::AddImage( IImage* image )'):
        code += function(image_list, signature) + '\n'
    code += '}\n'
    code += 'class CCSClientScoreBoardDialog;\nclass CAvatarImagePanel;\n'
    code += declaration(avatar_header, 'class CAvatarImage : public vgui2::IImage') + '\n'
    code += declaration(avatar_header, 'class CAvatarImagePanel : public vgui2::ImagePanel') + '\n'
    code += function(avatar, 'static void RequestMissingAvatar(') + '\n'
    for signature in ('CAvatarImage::CAvatarImage( vgui2::IImage* blockedImage, vgui2::IImage* friendImage )',
                      'CAvatarImage::~CAvatarImage()', 'void CAvatarImage::ClearAvatarSteamID()',
                      'void CAvatarImage::InitFromRGBA( const unsigned char* rgba, int width, int height )',
                      'void CAvatarImage::SetPos( int x, int y )', 'void CAvatarImage::GetContentSize( int& width, int& height )',
                      'void CAvatarImage::GetSize( int& width, int& height )', 'void CAvatarImage::SetSize( int width, int height )',
                      'void CAvatarImage::SetColor( Color color )', 'void CAvatarImage::SetAdditive( bool additive )',
                      'bool CAvatarImage::SetAvatarSteamID( CSteamID steamID )', 'bool CAvatarImage::IsValid()',
                      'CAvatarImagePanel::CAvatarImagePanel( vgui2::Panel* parent, const char* name )',
                      'CAvatarImagePanel::~CAvatarImagePanel()', 'void CAvatarImagePanel::SetImage( vgui2::IImage* image )',
                      'void CAvatarImagePanel::PaintBackground()',
                      'void CAvatarImagePanel::SetPlayer( int player, vgui2::IImage* blockedImage, vgui2::IImage* friendImage )',
                      'bool CAvatarImagePanel::IsValid()'):
        code += function(avatar, signature) + '\n'
    # painting draws with the surface and the friend status asks Steam, neither is under test
    code += 'void CAvatarImage::Paint() {}\nvoid CAvatarImage::UpdateFriendStatus() {}\n'
    code += SCOREBOARD + function(scoreboard, 'void CCSClientScoreBoardDialog::UpdatePlayerAvatar(') + '\n'
    code += TESTS
    with tempfile.TemporaryDirectory(prefix='goldsrc-cstrike-avatar-image-') as folder:
        folder = Path(folder)
        (folder / 'test.cpp').write_text(code, encoding='utf-8')
        executable = compile_program([folder / 'test.cpp'], folder / 'test', sanitizers=['address', 'undefined'])
        subprocess.run([str(executable)], check=True, cwd=folder)


if __name__ == '__main__':
    main()
