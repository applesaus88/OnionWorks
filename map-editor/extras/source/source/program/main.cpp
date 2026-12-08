// The map editor's code extras (share/make_extras_module.py): every extra in its own namespace, switched on by the flag bytes below,
// which the editor sets when it puts this module into a hack (backend/extras.py patch_module). Extras: no-type-limit, pikmin100, raw-material-100, build-unlock, gear-items, aim-fix, unlock-npcs, test-level, new-levels, build-lock-off
#include "lib.hpp"
#include "loggers.hpp"
#include "nn/fs.hpp"
#include "ue_call.hpp"
#include "apex_sigs.hpp"

// "P4XTRAS1", number of extras, one byte per extra (1 = install). volatile: read at run time, never folded by the compiler.
extern "C" __attribute__((used)) const volatile unsigned char kP4Extras[33] = {'P', '4', 'X', 'T', 'R', 'A', 'S', '1', 10, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0};
extern "C" __attribute__((used)) const char kMadeWith[] = "Made with OnionWorks 3.0.0-beta.2 by Piook8, Applesaus88 and K";

// ===== No type limit (no-type-limit.cpp) =====
namespace x_no_type_limit {


/*
 * Pikmin 4 v1.1.1 code mod "no-type-limit": remove the "up to three Pikmin types" limit in the Onion
 * "Call/Return Pikmin" menu.
 *
 * 2026-11-08 port to 1.1.1. The old build (backup: _backups/2026-11-08-no-type-limit) used 1.0 offsets and also
 * had SpawnActor/StateWatch trace hooks installed WITHOUT any check; on 1.1.1 those land mid-function and crash
 * ~24 s after boot (InstructionAbortLowerEl right after "[ntl] SpawnActor1"). The trace hooks are gone.
 *
 * Sites found in pikmin4-ghidra-111/main-relocated.elf by the same instruction pattern as in 1.0
 * (each pattern matches exactly once in each version; module offset = ELF VA - 0x100000):
 * 1. Selecting: the "types in use > 2" check (1.0 0x1d40e50, 1.1.1 0x1d9d880) -> return false;
 *    the menu then no longer grays out the other types.
 * 2. Confirming: the A handler (1.0 0x27ad480, 1.1.1 0x292b970) does
 *        if (CountTypesInUse(state) > 3) return;   // 1.1.1 count fn 0x1d9dab0 (= select fn + 0x230, as in 1.0)
 *    The b.gt after cmp w0,#3 (1.1.1 0x292b9f4) becomes a NOP.
 *
 * Every original instruction is checked first; if any differs (other game version), nothing is patched.
 */
struct InstPatch { uintptr_t offset; u32 original; u32 replacement; };

/*
 * 2026-11-08 v2 (user: "only 3 come out of the onion"): v1 only lifted the menu. The game's 3-type rule is ONE switch,
 * a byte in the current game rule (1.0 rule+0x374 via 0x920f2f8/0x920f2f0, 1.1.1 rule+0x37c via 0x9450568/0x9450560),
 * read in exactly 4 functions (5 reads; same list in 1.0 and 1.1.1 by a strict add/ldr/ldrb search). Each of them
 * returns false / 0 when the switch is off, so each now starts with mov w0,wzr; ret = the game without the rule:
 *   0x1d94530 (1.0 0x1d37b90) "more than 3 types out on the field" -> after the Onion closes FUN 1.0 0x1e879cc then
 *             sends the extra Pikmin back (FUN 1.0 0x1841660). This is why only 3 types came out.
 *   0x1d9d880 (1.0 0x1d40e50) menu: "3 types in use" -> gray out the other columns
 *   0x1d9dab0 (1.0 0x1d41080) menu: count of types in use (confirm refuses > 3)
 *   0x2354ef0 (1.0 0x2282fb0) per-slot type count (another UI list, callers in 1.0 0x2282xxx)
 */
static constexpr InstPatch kPatches[] = {
    {0x1d94530, 0x9003ade8, 0x2a1f03e0},  // field "> 3 types out": adrp x8,...       -> mov w0, wzr
    {0x1d94534, 0xf942b509, 0xd65f03c0},  //                         ldr x9,[x8,#1384] -> ret
    {0x1d9d880, 0xf003ad88, 0x2a1f03e0},  // menu "3 types in use": adrp x8,...       -> mov w0, wzr
    {0x1d9d884, 0xf942b509, 0xd65f03c0},  //                         ldr x9,[x8,#1384] -> ret
    {0x1d9dab0, 0xf003ad88, 0x2a1f03e0},  // menu type count:        adrp x8,...       -> mov w0, wzr
    {0x1d9dab4, 0xf942b509, 0xd65f03c0},  //                         ldr x9,[x8,#1384] -> ret
    {0x2354ef0, 0xa9be4ff4, 0x2a1f03e0},  // per-slot type count:    stp x20,x19,...   -> mov w0, wzr
    {0x2354ef4, 0xa9017bfd, 0xd65f03c0},  //                         stp x29,x30,...   -> ret
    {0x292b9f0, 0x71000c1f, 0x71000c1f},  // confirm: cmp w0,#3 (checked only, unchanged)
    {0x292b9f4, 0x5400010c, 0xd503201f},  // confirm: b.gt <refuse>             -> nop
};

// Credits: twice in plain form and once scrambled (byte i ^ (0xA5 + 7 i)); nothing is installed unless all three match.
extern "C" __attribute__((used)) const char kCredit_x_no_type_limit[] = "Pikmin 4: No type limit mod by Piook8, Applesaus88 and K";
extern "C" __attribute__((used)) const char kCreditAgain_x_no_type_limit[] = "Pikmin 4: No type limit mod by Piook8, Applesaus88 and K";
namespace {
__attribute__((used)) const unsigned char kCreditKey[] = {0xf5, 0xc5, 0xd8, 0xd7, 0xa8, 0xa6, 0xef, 0xe2, 0xe7, 0xc4, 0xa5, 0x9d, 0xd9, 0x74, 0x7e, 0x7e, 0x70, 0x3c, 0x4f, 0x43, 0x5c, 0x51, 0x4b, 0x66, 0x20, 0x3b, 0x3f, 0x42, 0x0b, 0x09, 0x57, 0x2e, 0xec, 0xe3, 0xfc, 0xf1, 0x99, 0x84, 0x8f, 0xf7, 0xcd, 0xb4, 0xa7, 0xb7, 0xaa, 0x81, 0x92, 0x9d, 0xcd, 0xc4, 0x23, 0x6b, 0x7f, 0x7c, 0x3f, 0x6d};
bool CreditsIntact() {
    const volatile char* a = kCredit_x_no_type_limit;
    const volatile char* b = kCreditAgain_x_no_type_limit;
    const volatile unsigned char* k = kCreditKey;
    unsigned n = sizeof(kCreditKey);
    for (unsigned i = 0; i < n; i++) {
        char c = static_cast<char>(k[i] ^ static_cast<unsigned char>(0xA5 + 7 * i));
        if (a[i] != c || b[i] != c) return false;
    }
    return a[n] == 0 && b[n] == 0;
}
}  // namespace

void Install(void* x0, void* x1) {
    if (!CreditsIntact()) return;
    Logging.Log("[no-type-limit] %s", kCredit_x_no_type_limit);
    for (const auto& p : kPatches) {
        u32 current = *reinterpret_cast<u32*>(exl::util::modules::GetTargetOffset(p.offset));
        if (current != p.original) {
            Logging.Log("[no-type-limit] %lx: unexpected %08x, NOT patched (needs game v1.1.1)", p.offset, current);
            return;
        }
    }
    for (const auto& p : kPatches)
        if (p.replacement != p.original) exl::patch::CodePatcher(p.offset).Write<u32>(p.replacement);
    Logging.Log("[no-type-limit] v1.1.1: three-type limit removed (field + menu + confirm + slot count, 9 words)");
}



}  // namespace x_no_type_limit

// ===== 100 Pikmin (pikmin100.cpp) =====
namespace x_pikmin100 {


/*
 * Pikmin 4 v1.1.1 test code mod "pikmin100": the party size limit is always 100 and the Onion always holds at least 100 Pikmin of EVERY type
 * (user 2026-10-17: was Red only).
 *
 * - The party limit comes from FUN_01d21270(game) (module 0x1c21270, 0x32 = 50 in some modes, 20 early on): it is what the Call/Return
 *   menu compares its selected total against (FUN_01e9d730 = "is full") and what shows as "/20". Hook: always return 100.
 * - The Onion's saved stock: (*SaveRoot 0x934b538)->+0x1f8 ->+0x290 [type 0x10 each] = TArray<int> {leaf, bud, flower}. Topped up to 100
 *   of every type (each type's leaf count gets what is missing) from the Onion menu's per-frame "is full" check (module 0x1d9d730), so you
 *   can take them out and get them back.
 * Built as exefs/subsdk3 (2026-10-17; was subsdk9, which the Glow Pikmin mod also uses) - it can run next to every other mod here.
 */
constexpr uintptr_t kPartyLimit = 0x1c21270;
constexpr uintptr_t kIsFull = 0x1d9d730;
constexpr uintptr_t kSaveRootPtr = 0x934b538;
constexpr s32 kWanted = 100;

static void TopUpAll();
HOOK_DEFINE_TRAMPOLINE(PartyLimit) {
    static s32 Callback(u8* game) {
        Orig(game);
        TopUpAll();             // 2026-10-17: also here (asked all the time, before the Onion menu reads the stock) - from the menu's own check only,
                                // the menu showed the old 10 per type although the save stock was already 100 (log 02:22)
        return kWanted;
    }
};

static void TopUpAll() {
    u8* root = *reinterpret_cast<u8**>(exl::util::modules::GetTargetOffset(kSaveRootPtr));
    u8* save = root ? *reinterpret_cast<u8**>(root + 0x1f8) : nullptr;
    u8* types = save ? *reinterpret_cast<u8**>(save + 0x290) : nullptr;
    s32 nTypes = save ? *reinterpret_cast<s32*>(save + 0x298) : 0;
    if (types == nullptr || nTypes < 1 || nTypes > 32) return;
    for (s32 t = 0; t < nTypes; t++) {                                  // every Pikmin type the save keeps (0x10 bytes each: TArray<int> {leaf, bud, flower})
        u8* ty = types + t * 0x10;
        s32* stock = *reinterpret_cast<s32**>(ty);
        if (stock == nullptr || *reinterpret_cast<s32*>(ty + 8) < 3) continue;
        s32 total = stock[0] + stock[1] + stock[2];
        if (total <= 0) continue;                                       // an empty slot (not a Pikmin type the save uses): left alone
        if (total < kWanted) {
            stock[0] += kWanted - total;
            static int logs = 0;
            if (logs++ < 40) Logging.Log("[pikmin100] type %d in the Onion topped up to %d (had %d)", t, kWanted, total);
        }
    }
}

HOOK_DEFINE_TRAMPOLINE(IsFull) {
    static u64 Callback(u8* st) {
        TopUpAll();
        return Orig(st);
    }
};

// Credits: twice in plain form and once scrambled (byte i ^ (0xA5 + 7 i)); nothing is installed unless all three match.
extern "C" __attribute__((used)) const char kCredit_x_pikmin100[] = "Pikmin 4: Pikmin 100 test mod by Piook8, Applesaus88 and K";
extern "C" __attribute__((used)) const char kCreditAgain_x_pikmin100[] = "Pikmin 4: Pikmin 100 test mod by Piook8, Applesaus88 and K";
namespace {
__attribute__((used)) const unsigned char kCreditKey[] = {0xf5, 0xc5, 0xd8, 0xd7, 0xa8, 0xa6, 0xef, 0xe2, 0xe7, 0xc4, 0xbb, 0x9b, 0x92, 0x6d, 0x6e, 0x60, 0x35, 0x2d, 0x13, 0x1a, 0x11, 0x4c, 0x5a, 0x35, 0x39, 0x74, 0x36, 0x0d, 0x0d, 0x50, 0x15, 0x07, 0xa5, 0xdc, 0xfa, 0xf5, 0xce, 0xc3, 0x97, 0x9a, 0x9d, 0x85, 0xbb, 0xa2, 0xb5, 0x85, 0x94, 0x8f, 0x80, 0x8f, 0x3b, 0x32, 0x31, 0x79, 0x71, 0x42, 0x0d, 0x7f};
bool CreditsIntact() {
    const volatile char* a = kCredit_x_pikmin100;
    const volatile char* b = kCreditAgain_x_pikmin100;
    const volatile unsigned char* k = kCreditKey;
    unsigned n = sizeof(kCreditKey);
    for (unsigned i = 0; i < n; i++) {
        char c = static_cast<char>(k[i] ^ static_cast<unsigned char>(0xA5 + 7 * i));
        if (a[i] != c || b[i] != c) return false;
    }
    return a[n] == 0 && b[n] == 0;
}
}  // namespace

void Install(void* x0, void* x1) {
    if (!CreditsIntact()) return;
    Logging.Log("[pikmin100] %s", kCredit_x_pikmin100);

    u32* pl = reinterpret_cast<u32*>(exl::util::modules::GetTargetOffset(kPartyLimit));
    if (pl[0] == 0xf003b968 && pl[1] == 0xf942b509) PartyLimit::InstallAtOffset(kPartyLimit);
    u32* fl = reinterpret_cast<u32*>(exl::util::modules::GetTargetOffset(kIsFull));
    if (fl[0] == 0xf81e0ff3 && fl[1] == 0xa9017bfd && fl[2] == 0x910043fd && fl[3] == 0xb9413008) IsFull::InstallAtOffset(kIsFull);
    Logging.Log("[pikmin100] installed");
}



}  // namespace x_pikmin100

// ===== Infinite raw materials (raw-material-100.cpp) =====
namespace x_raw_material_100 {


/*
 * Pikmin 4 v1.1.1 test code mod "raw-material-100" (user 2026-10-20: "sets raw material to 100").
 * Raw material never goes below 100 (same idea as pikmin100: topped up, so you can spend it and it comes back).
 *
 * Raw material = the save's PiecesNum[1]: (*SaveRoot 0x934b538)->+0x1f8 ->+0xa88 TArray<int> (EPiecesType: 0 Total, 1 Copper, 2 Silver,
 * 3 Gold, 4 Valve; the 100% save holds [0,105,0,0,0]). GetPieces(game, type) (module 0x1c52780) reads it for the HUD and the build code;
 * the hook tops it up before every read. AddPieces (0x1c521b0) clamps at 99999.
 * Built as exefs/subsdk4, shared with apex-slurker (all 9 slots are taken): do not enable both.
 */
constexpr uintptr_t kGetPieces = 0x1c52780;
constexpr uintptr_t kSaveRootPtr = 0x934b538;
constexpr s32 kRawMaterial = 1;
constexpr s32 kWanted = 100;

static void TopUp() {
    u8* root = *reinterpret_cast<u8**>(exl::util::modules::GetTargetOffset(kSaveRootPtr));
    u8* save = root ? *reinterpret_cast<u8**>(root + 0x1f8) : nullptr;
    s32* pieces = save ? *reinterpret_cast<s32**>(save + 0xa88) : nullptr;
    s32 n = save ? *reinterpret_cast<s32*>(save + 0xa90) : 0;
    if (pieces == nullptr || n <= kRawMaterial || n > 16) return;
    if (pieces[kRawMaterial] < kWanted) {
        static int logs = 0;
        if (logs++ < 40) Logging.Log("[rawmat] raw material topped up to %d (had %d)", kWanted, pieces[kRawMaterial]);
        pieces[kRawMaterial] = kWanted;
    }
}

HOOK_DEFINE_TRAMPOLINE(GetPieces) {
    static s32 Callback(void* game, u32 type) {
        TopUp();
        return Orig(game, type);
    }
};

// Credits: twice in plain form and once scrambled (byte i ^ (0xA5 + 7 i)); nothing is installed unless all three match.
extern "C" __attribute__((used)) const char kCredit_x_raw_material_100[] = "Pikmin 4: Raw material 100 test mod by Piook8, Applesaus88 and K";
extern "C" __attribute__((used)) const char kCreditAgain_x_raw_material_100[] = "Pikmin 4: Raw material 100 test mod by Piook8, Applesaus88 and K";
namespace {
__attribute__((used)) const unsigned char kCreditKey[] = {0xf5, 0xc5, 0xd8, 0xd7, 0xa8, 0xa6, 0xef, 0xe2, 0xe7, 0xc4, 0xb9, 0x93, 0x8e, 0x20, 0x6a, 0x6f, 0x61, 0x79, 0x51, 0x43, 0x50, 0x54, 0x1f, 0x77, 0x7d, 0x64, 0x7b, 0x16, 0x0c, 0x03, 0x03, 0x5e, 0xe8, 0xe3, 0xf7, 0xba, 0xc3, 0xd1, 0x8f, 0xe6, 0xd4, 0xab, 0xa4, 0xb9, 0xe1, 0xcc, 0xc7, 0xaf, 0x85, 0x8c, 0x6f, 0x6f, 0x62, 0x79, 0x6a, 0x55, 0x15, 0x0c, 0x1b, 0x23, 0x27, 0x34, 0x77, 0x15};
bool CreditsIntact() {
    const volatile char* a = kCredit_x_raw_material_100;
    const volatile char* b = kCreditAgain_x_raw_material_100;
    const volatile unsigned char* k = kCreditKey;
    unsigned n = sizeof(kCreditKey);
    for (unsigned i = 0; i < n; i++) {
        char c = static_cast<char>(k[i] ^ static_cast<unsigned char>(0xA5 + 7 * i));
        if (a[i] != c || b[i] != c) return false;
    }
    return a[n] == 0 && b[n] == 0;
}
}  // namespace

void Install(void* x0, void* x1) {
    if (!CreditsIntact()) return;
    Logging.Log("[rawmat] %s", kCredit_x_raw_material_100);

    u32* gp = reinterpret_cast<u32*>(exl::util::modules::GetTargetOffset(kGetPieces));
    if (gp[0] == 0xb003b7c8 && gp[1] == 0xf9429d08 && gp[2] == 0xf940fd08 && gp[3] == 0xf9454508) {
        GetPieces::InstallAtOffset(kGetPieces);
        Logging.Log("[rawmat] installed: raw material stays at 100 or more");
    } else {
        Logging.Log("[rawmat] NOT installed: GetPieces differs (other game version?)");
    }
}



}  // namespace x_raw_material_100

// ===== Oatchi has every skill (oatchi-skills.cpp) =====
namespace x_build_unlock {


/*
 * Pikmin 4 v1.1.1 code extra "oatchi-skills" of the map editor (user 2026-12-07: "The building from start and unlock all oatchi skills should be
 * only the unlock all oatchi skills" - building is the separate "Building lock off" extra). Only the Oatchi part of build-unlock.cpp:
 * IsSkillActive(GenseiControlComponent, skill) (module 0x139fb40; skill map at comp +0x14b8, elements 0xc bytes: +0 key, +1 bUnlock, +2 bActive,
 * +3 bNew; Num at +0x14c0) - every skill gets bUnlock + bActive before the game reads it (ride, jump, swim, dive, every level step), so the game
 * also saves them like its own unlocks. Prologue checked first. Log "[oatchi-skills] ...".
 */
constexpr uintptr_t kIsSkillActive = 0x139fb40;
HOOK_DEFINE_TRAMPOLINE(IsSkillActive) {
    static bool Callback(u8* comp, u32 skill) {
        // 2026-10-22 user: "give Oatchi all the abilities, also jump and swim": every skill in the map (0 Push .. 65 RadarLv3, incl.
        // 36 Swim, 37 SwimLv2, 38 Dive, 39 CarryAvatar = riding, 52 Jump, all level steps) gets bUnlock + bActive. bNew is left alone.
        if (comp != nullptr) {
            u8* data = *reinterpret_cast<u8**>(comp + 0x14b8);
            s32 num = *reinterpret_cast<s32*>(comp + 0x14c0);
            s32 changed = 0;
            for (s32 i = 0; data != nullptr && i < num && i < 128; i++) {
                u8* e = data + i * 0xc;
                if (e[0] >= 66 || (e[1] && e[2])) continue;
                e[1] = 1;
                e[2] = 1;
                changed++;
            }
            static int logs = 0;
            if (changed > 0 && logs++ < 5) Logging.Log("[oatchi-skills] Oatchi: %d skills switched on (all %d now on)", changed, num);
        }
        return Orig(comp, skill);
    }
};

// Credits: twice in plain form and once scrambled (byte i ^ (0xA5 + 7 i)); nothing is installed unless all three match.
extern "C" __attribute__((used)) const char kCredit_x_build_unlock[] = "Pikmin 4: Oatchi skills mod by Piook8, Applesaus88 and K";
extern "C" __attribute__((used)) const char kCreditAgain_x_build_unlock[] = "Pikmin 4: Oatchi skills mod by Piook8, Applesaus88 and K";
namespace {
__attribute__((used)) const unsigned char kCreditKey[] = {0xf5, 0xc5, 0xd8, 0xd7, 0xa8, 0xa6, 0xef, 0xe2, 0xe7, 0xc4, 0xa4, 0x93, 0x8d, 0x63, 0x6f, 0x67, 0x35, 0x6f, 0x48, 0x43, 0x5d, 0x54, 0x4c, 0x66, 0x20, 0x3b, 0x3f, 0x42, 0x0b, 0x09, 0x57, 0x2e, 0xec, 0xe3, 0xfc, 0xf1, 0x99, 0x84, 0x8f, 0xf7, 0xcd, 0xb4, 0xa7, 0xb7, 0xaa, 0x81, 0x92, 0x9d, 0xcd, 0xc4, 0x23, 0x6b, 0x7f, 0x7c, 0x3f, 0x6d};
bool CreditsIntact() {
    const volatile char* a = kCredit_x_build_unlock;
    const volatile char* b = kCreditAgain_x_build_unlock;
    const volatile unsigned char* k = kCreditKey;
    unsigned n = sizeof(kCreditKey);
    for (unsigned i = 0; i < n; i++) {
        char c = static_cast<char>(k[i] ^ static_cast<unsigned char>(0xA5 + 7 * i));
        if (a[i] != c || b[i] != c) return false;
    }
    return a[n] == 0 && b[n] == 0;
}
}  // namespace

void Install(void* x0, void* x1) {
    if (!CreditsIntact()) return;
    Logging.Log("[oatchi-skills] %s", kCredit_x_build_unlock);

    u32* sk = reinterpret_cast<u32*>(exl::util::modules::GetTargetOffset(kIsSkillActive));
    if (sk[0] == 0xd10083ff && sk[1] == 0xa9017bfd && sk[2] == 0x910043fd && sk[3] == 0x12001c28) {
        IsSkillActive::InstallAtOffset(kIsSkillActive);
        Logging.Log("[oatchi-skills] installed: Oatchi has every skill (ride, jump, swim, dive ...)");
    } else {
        Logging.Log("[oatchi-skills] NOT installed: the skill check differs (other game version?)");
    }
}



}  // namespace x_build_unlock

// ===== All gear and 99 items (gear-items.cpp) =====
namespace x_gear_items {


/*
 * Pikmin 4 v1.1.1 code extra "gear-items" of the map editor (user 2026-12-07: "make a full backpack unlocked and give 99 of each item", then
 * "the gear and items will be separate button when mod is made" - its own extra, not part of the test save).
 *
 * Works on ANY save, through the game's own bag code (1.0 decompile, ported by byte match + read in the 1.1.1 ELF):
 *   - bag object      = (*Global 0x9350bb8) +0x430, only when +0x4c0 is set (1.0 SequenceEvent::SeqEventAddBagItem FUN 0x1cb2c50 = 1.1.1 0x1d104e0)
 *   - BagCount(bag, type)                    1.1.1 0x1c300b0 (1.0 FUN_01cd6630): count of one item kind in the bag list
 *   - BagAdd(bag, type, n, noSave, 0, quiet) 1.1.1 0x1c30b00 (1.0 FUN_01cd6d00): the core of AddBagItem. Gear kinds (0x15..0x38) go to the save's
 *     Inventory (+ owned flag), other kinds to the bag (new kind only while kinds < BagItemListNum, each kind up to BagItemNum, the rest to
 *     storage). noSave 0 = the save's Bag map is updated too, quiet 1 = no pop-up. The wrapper 1.1.1 0x1c30290 is NOT used: it also counts the
 *     items in the game's records (1.0 FUN_01f55bd0) - the same mode gate as the wrapper is copied below (no adding in modes 6 / 8).
 *   - InvNum(save, type)                     1.1.1 0x20fd660 (1.0 FUN_0215ded0): Num of a gear kind in Inventory (save +0x9d0)
 *   - save = (*0x934b538) +0x1f8; BagItemListNum (kinds) +0xa70, BagItemNum (each) +0xa74 (1.0 +0x958 / +0x95c, read by the core)
 * Item ids are the 1.1.1 EItemTypeIDEditor numbers (1.1.1 added PhotoCamera = 19: everything from 19 on is one higher than in 1.0).
 *
 * When: every 30th frame of the game's UI update (1.1.1 0x2161280 (UI manager, dt): the per-frame driver of every screen; it calls each
 * active presenter's Tick, vtable +0x280). Round 1 used the bag-count read instead - the game did not call it while playing (user run
 * 2026-12-07 23:58: no "[gear-items] gave" line, "not all my items in my backpack are unlocked"):
 *   gear: every piece of a 100 % save (save C: tier 3 suits, lamp 2, treasure sensor plus ...) + the carry arm;
 *   items: 99 of each of the 16 bag items, topped up again after you use one; bag limits raised to 24 kinds x 99 each (never lowered).
 * Log "[gear-items] ...".
 */
constexpr uintptr_t kBagCount = 0x1c300b0, kBagAdd = 0x1c30b00, kInvNum = 0x20fd660, kUiTick = 0x2161280;
constexpr uintptr_t kBagGlobal = 0x9350bb8, kSaveRootPtr = 0x934b538, kModeObj = 0x9340e50, kObjChunks = 0x98555f0, kObjNum = 0x9855604;

struct Want { u8 type; u8 num; };
const Want kGear[] = {{23, 3}, {26, 3}, {27, 1}, {28, 1}, {29, 1}, {30, 1}, {31, 1}, {32, 1}, {33, 1}, {35, 2}, {36, 1}, {37, 1}, {38, 1},
                      {39, 1}, {40, 1}, {41, 1}, {43, 2}, {44, 1}, {47, 3}, {50, 3}, {51, 1}, {52, 1}, {53, 1}, {54, 1}, {55, 1}, {56, 1}};
// Gekikara, BirthPikminHead10, SensorBomb, Warp, FallingRock, Bomb, HomingBomb, IceBomb, ThunderAll, YuudouEsa, DogFood, RecoveryKit,
// PhotonBall, BirthPikminPhotonType, Honey, TrapBikkuri
const u8 kItems[] = {2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 18};
constexpr s32 kItemNum = 99, kKinds = 24;

template <class T> T At(uintptr_t off) { return *reinterpret_cast<T*>(exl::util::modules::GetTargetOffset(off)); }
using AddFn = void (*)(void*, u32, s32, u32, u32, u32);
using NumFn = s32 (*)(void*, u32);

static bool g_busy = false;
static u32 g_calls = 0;
static s32 CountOrig(void* bag, u32 type);

// copy of the 1.1.1 AddBagItem wrapper's gate (0x1c302a0..0x1c30388): the mode object's weak pointer resolves -> its byte +0xd0 6 or 8 = no adding
static bool ModeBlocks() {
    u8* m = At<u8*>(kModeObj);
    if (m == nullptr) return false;
    s32 idx = *reinterpret_cast<s32*>(m), serial = *reinterpret_cast<s32*>(m + 4);
    if (serial == 0 || idx < 0 || idx >= At<s32>(kObjNum)) return false;
    u8** chunks = At<u8**>(kObjChunks);
    if (chunks == nullptr) return false;
    u8* chunk = chunks[idx >> 16];
    if (chunk == nullptr) return false;
    u8* item = chunk + (idx & 0xffff) * 0x18;
    if (*reinterpret_cast<s32*>(item + 0x10) != serial || *reinterpret_cast<void**>(item) == nullptr || (item[0xb] & 0x30) != 0) return false;
    return m[0xd0] == 6 || m[0xd0] == 8;
}

// in a level, not on the title (2026-12-08 ship cleanup: round 21 topped up already on the loading title, before save E was loaded): the
// scene manager (GameInstance *0x934b538 +0x1b0) and its current scene (+0x80, the test-level extra reads the same), FName "SD_Title" found
// with the game's FName constructor (0x37725d0, find only). If that name is never found, any scene counts.
static bool InLevel() {
    u8* gi = At<u8*>(kSaveRootPtr);
    u8* mgr = gi ? *reinterpret_cast<u8**>(gi + 0x1b0) : nullptr;
    u8* cur = mgr ? *reinterpret_cast<u8**>(mgr + 0x80) : nullptr;
    if (cur == nullptr) return false;
    static u32 title = 0; static int tries = 0;
    if (title == 0 && tries < 600) {
        tries++;
        const char16_t* n = u"SD_Title";
        title = static_cast<u32>(reinterpret_cast<u64 (*)(const char16_t*, u64, int)>(exl::util::modules::GetTargetOffset(0x37725d0))(n, 8, 0));
    }
    return title == 0 || *reinterpret_cast<u32*>(cur + 0x18) != title;
}
static int g_why = -1;
static void Why(int w, const char* t) { if (w != g_why) { g_why = w; Logging.Log("[gear-items] waiting: %s", t); } }
static void TopUp() {
    u8* g = At<u8*>(kBagGlobal);
    if (!InLevel()) { Why(5, "not in a level yet (title / loading)"); return; }
    if (g == nullptr || *reinterpret_cast<void**>(g + 0x4c0) == nullptr) { Why(1, "no game world yet"); return; }
    void* bag = *reinterpret_cast<void**>(g + 0x430);
    u8* root = At<u8*>(kSaveRootPtr);
    u8* save = root ? *reinterpret_cast<u8**>(root + 0x1f8) : nullptr;
    if (bag == nullptr) { Why(2, "no bag object"); return; }
    if (save == nullptr) { Why(3, "no save data"); return; }
    if (ModeBlocks()) { Why(4, "a mode without the bag (battle)"); return; }
    if (g_why != 0) { g_why = 0; Logging.Log("[gear-items] bag %p, save %p: topping up", bag, save); }
    auto add = reinterpret_cast<AddFn>(exl::util::modules::GetTargetOffset(kBagAdd));
    auto inv = reinterpret_cast<NumFn>(exl::util::modules::GetTargetOffset(kInvNum));
    s32* kinds = reinterpret_cast<s32*>(save + 0xa70);
    s32* each = reinterpret_cast<s32*>(save + 0xa74);
    static int limitLogs = 0;
    if (*kinds < kKinds || *each < kItemNum) {
        if (limitLogs++ < 4) Logging.Log("[gear-items] bag limits were %d kinds x %d each -> at least %d x %d", *kinds, *each, kKinds, kItemNum);
        if (*kinds < kKinds) *kinds = kKinds;
        if (*each < kItemNum) *each = kItemNum;
    }
    s32 gear = 0, items = 0;
    for (const Want& w : kGear) {
        s32 have = inv(save, w.type);
        if (have < w.num) { add(bag, w.type, w.num - have, 0, 0, 1); gear++; }
    }
    for (u8 t : kItems) {
        s32 have = CountOrig(bag, t);
        if (have < kItemNum) { add(bag, t, kItemNum - have, 0, 0, 1); items++; }
    }
    static int logs = 0;
    if ((gear > 0 || items > 0) && logs++ < 12) Logging.Log("[gear-items] gave %d gear pieces, topped up %d item kinds to %d", gear, items, kItemNum);
}

static s32 CountOrig(void* bag, u32 type) {
    return reinterpret_cast<s32 (*)(void*, u32)>(exl::util::modules::GetTargetOffset(kBagCount))(bag, type);
}
HOOK_DEFINE_TRAMPOLINE(UiTick) {
    static void Callback(void* ui, float dt) {
        Orig(ui, dt);
        if (!g_busy && (g_calls++ % 30) == 0) {
            g_busy = true;
            TopUp();
            g_busy = false;
        }
    }
};

// Credits: twice in plain form and once scrambled (byte i ^ (0xA5 + 7 i)); nothing is installed unless all three match.
extern "C" __attribute__((used)) const char kCredit_x_gear_items[] = "Pikmin 4: Gear and items mod by Piook8, Applesaus88 and K";
extern "C" __attribute__((used)) const char kCreditAgain_x_gear_items[] = "Pikmin 4: Gear and items mod by Piook8, Applesaus88 and K";
namespace {
__attribute__((used)) const unsigned char kCreditKey[] = {0xf5, 0xc5, 0xd8, 0xd7, 0xa8, 0xa6, 0xef, 0xe2, 0xe7, 0xc4, 0xac, 0x97, 0x98, 0x72, 0x27, 0x6f, 0x7b, 0x78, 0x03, 0x43, 0x45, 0x5d, 0x52, 0x35, 0x6d, 0x39, 0x34, 0x06, 0x49, 0x12, 0x0e, 0x5e, 0xd5, 0xe5, 0xfc, 0xf5, 0xca, 0x90, 0x83, 0x96, 0xfc, 0xb4, 0xbb, 0xbe, 0xbc, 0x93, 0x86, 0x9b, 0x86, 0xc4, 0x3b, 0x2a, 0x70, 0x76, 0x7b, 0x06, 0x66};
bool CreditsIntact() {
    const volatile char* a = kCredit_x_gear_items;
    const volatile char* b = kCreditAgain_x_gear_items;
    const volatile unsigned char* k = kCreditKey;
    unsigned n = sizeof(kCreditKey);
    for (unsigned i = 0; i < n; i++) {
        char c = static_cast<char>(k[i] ^ static_cast<unsigned char>(0xA5 + 7 * i));
        if (a[i] != c || b[i] != c) return false;
    }
    return a[n] == 0 && b[n] == 0;
}
bool Head(uintptr_t off, u32 a, u32 b, u32 c, u32 d) {
    const u32* w = reinterpret_cast<const u32*>(exl::util::modules::GetTargetOffset(off));
    return w[0] == a && w[1] == b && w[2] == c && w[3] == d;
}
}  // namespace

void Install(void* x0, void* x1) {
    if (!CreditsIntact()) return;
    Logging.Log("[gear-items] %s", kCredit_x_gear_items);

    if (Head(kBagCount, 0xd10103ff, 0xf9000bf5, 0xa9024ff4, 0xa9037bfd) && Head(kBagAdd, 0xd10203ff, 0xa9026ffc, 0xa90367fa, 0xa9045ff8) &&
        Head(kInvNum, 0xd10043ff, 0xb9000fe1, 0xb9400fe8, 0xb949d809) && Head(kUiTick, 0xd10283ff, 0x6d0323e9, 0xa9046ffc, 0xa90567fa)) {
        UiTick::InstallAtOffset(kUiTick);
        Logging.Log("[gear-items] installed: every gear piece, 99 of every item, bag %d kinds x %d", kKinds, kItemNum);
    } else {
        Logging.Log("[gear-items] NOT installed: the bag code differs (other game version?)");
    }
}



}  // namespace x_gear_items

// ===== Aim fix (aim-fix.cpp) =====
namespace x_aim_fix {


/*
 * Pikmin 4 v1.1.1 test code mod "aim-fix" (user 2026-10-23 on own maps: "no lock-on at all, the cursor is randomly 5-10 m off and it gets
 * worse with height differences"; 2026-10-24: "implement the aim fix and i will test it").
 *
 * Why (map editor ROADMAP_V3 S96): the game's cursor works at the captain's height (UGameConfig ControlConfig CursorFieldHitType =
 * PlayerPosHeight). GCCursorComponent finds the ground with an arc trace from the captain to the cursor point at the captain's height,
 * and if that misses, with a straight trace down that is only 100 cm long (literal -100.0 at VA 0x801c398). Ground more than 1 m below
 * the captain inside the 2-6 m aim reach is never found: the cursor floats at the captain's height and lock-on (60 cm from the cursor,
 * in 3D) fails. The game's own areas are flat terraces, so they rarely show it; own maps with slopes and cliffs do.
 *
 * Patch: the one load of that -100.0 in the cursor code (module 0x1ab6098, ldr s1, [x8, #0x398]) reads -300.0 from the same page
 * instead (VA 0x801c730): the cursor finds ground up to 3 m below the captain. Deeper than that it stays level at the captain's height
 * like before, so nothing far below is aimed at or locked onto (user 2026-10-24 after the first test with 15 m: "set a max distance and
 * if it cant [find] something in that distance than it just not lock onto anything and stays horizontal"). Nothing else uses that
 * instruction.
 *
 * Proof line: the cursor's tick (GCCursorComponent vf108, module 0x1ab9530) logs where the cursor is when it is more than 1.5 m below
 * the captain or more than 7 m away: "[aim] cursor A.A m ahead, B.B m below the captain, lock-on yes|no" (the captain stands ~1.6 m
 * higher while riding Oatchi, so riding lines show ~1.6-1.8 m for flat ground).
 */
constexpr uintptr_t kDownLoad = 0x1ab6098;
constexpr u32 kDownLoadOrig = 0xbd439901;   // ldr s1, [x8, #0x398]  (-100.0)
constexpr u32 kDownLoadNew = 0xbd473101;    // ldr s1, [x8, #0x730]  (-300.0)
constexpr uintptr_t kCursorTick = 0x1ab9530;

static int s_logged = 0;
static int s_frames = 0;

HOOK_DEFINE_TRAMPOLINE(CursorTick) {
    static void Callback(u8* cursor, float dt, int type, void* fn) {
        Orig(cursor, dt, type, fn);
        if (cursor == nullptr || ++s_frames % 30 != 0 || s_logged >= 40) return;
        u8* owner = *reinterpret_cast<u8**>(cursor + 0x208);
        if (owner == nullptr || (reinterpret_cast<uintptr_t>(owner) & 7) != 0) return;
        u8* root = *reinterpret_cast<u8**>(owner + 0x130);
        if (root == nullptr || (reinterpret_cast<uintptr_t>(root) & 7) != 0) return;
        float* captain = reinterpret_cast<float*>(root + 0x1d0);   // world location x y z
        float* cur = reinterpret_cast<float*>(cursor + 0x28c);     // GCCursorComponent Global x y z
        float dx = cur[0] - captain[0], dy = cur[1] - captain[1];
        float ahead2 = dx * dx + dy * dy;
        float below = captain[2] - cur[2];
        if (!(below > 150.0f && below < 3000.0f) && !(ahead2 > 700.0f * 700.0f && ahead2 < 1.0e8f)) return;
        bool lock = false;
        u8* assist = *reinterpret_cast<u8**>(cursor + 0x308);       // PointerAssist; its lock target is a weak pointer at +0xf0
        if (assist != nullptr && (reinterpret_cast<uintptr_t>(assist) & 7) == 0) lock = *reinterpret_cast<u32*>(assist + 0xf4) != 0;
        int ahead10 = 0;
        while ((ahead10 + 1) * (ahead10 + 1) * 100.0f * 100.0f <= ahead2 && ahead10 < 999) ahead10++;   // whole metres, no sqrt needed
        s_logged++;
        Logging.Log("[aim] cursor %d m ahead, %.1f m below the captain, lock-on %s", ahead10, below / 100.0f, lock ? "yes" : "no");
    }
};

// Credits: twice in plain form and once scrambled (byte i ^ (0xA5 + 7 i)); nothing is installed unless all three match.
extern "C" __attribute__((used)) const char kCredit_x_aim_fix[] = "Pikmin 4: Aim fix test mod by Piook8, Applesaus88 and K";
extern "C" __attribute__((used)) const char kCreditAgain_x_aim_fix[] = "Pikmin 4: Aim fix test mod by Piook8, Applesaus88 and K";
namespace {
__attribute__((used)) const unsigned char kCreditKey[] = {0xf5, 0xc5, 0xd8, 0xd7, 0xa8, 0xa6, 0xef, 0xe2, 0xe7, 0xc4, 0xaa, 0x9b, 0x94, 0x20, 0x61, 0x67, 0x6d, 0x3c, 0x57, 0x4f, 0x42, 0x4c, 0x1f, 0x2b, 0x22, 0x30, 0x7b, 0x00, 0x10, 0x50, 0x27, 0x17, 0xea, 0xe3, 0xf8, 0xa2, 0x8d, 0x88, 0xee, 0xc6, 0xcd, 0xa8, 0xae, 0xa1, 0xb8, 0x95, 0x94, 0xd6, 0xcd, 0xdc, 0x62, 0x64, 0x75, 0x38, 0x54};
bool CreditsIntact() {
    const volatile char* a = kCredit_x_aim_fix;
    const volatile char* b = kCreditAgain_x_aim_fix;
    const volatile unsigned char* k = kCreditKey;
    unsigned n = sizeof(kCreditKey);
    for (unsigned i = 0; i < n; i++) {
        char c = static_cast<char>(k[i] ^ static_cast<unsigned char>(0xA5 + 7 * i));
        if (a[i] != c || b[i] != c) return false;
    }
    return a[n] == 0 && b[n] == 0;
}
}  // namespace

void Install(void* x0, void* x1) {
    if (!CreditsIntact()) return;
    Logging.Log("[aim] %s", kCredit_x_aim_fix);
    u32 current = *reinterpret_cast<u32*>(exl::util::modules::GetTargetOffset(kDownLoad));
    if (current != kDownLoadOrig) {
        Logging.Log("[aim] %lx: unexpected %08x, NOT patched (other game version?)", kDownLoad, current);
        return;
    }
    exl::patch::CodePatcher(kDownLoad).Write<u32>(kDownLoadNew);
    Logging.Log("[aim] installed: the cursor finds ground up to 3 m below the captain (was 1 m), deeper it stays level");

    u32* t = reinterpret_cast<u32*>(exl::util::modules::GetTargetOffset(kCursorTick));
    if (t[0] == 0xd10543ff && t[1] == 0xfd007bea && t[2] == 0x6d1023e9 && t[3] == 0xa9115ffc) {
        CursorTick::InstallAtOffset(kCursorTick);
        Logging.Log("[aim] proof logging on");
    }
}



}  // namespace x_aim_fix

// ===== All NPCs unlocked (unlock-npcs.cpp) =====
namespace x_unlock_npcs {


/*
 * Pikmin 4 v1.1.1 test code mod "unlock-npcs" (user 2026-10-20: "make all npc instantly unlocked on every savefile for testing").
 *
 * The base camp NPCs (Area500_NPC.umap / AP_Area500_P_NPC, and the ending base) each have a RebirthInfo.BirthCond:
 *   MoreRescuerNumber N     (5)  castaways at base: the save's RescuerNum (+0x9b8) must be >= N
 *   MoreRescuerLeafNumber N (8)  leafling castaways:  RescuerLeafNum (+0x9bc) >= N
 *   MoreRescuerNpcNumber N  (9)  rescue-crew NPCs and Louie: RescuerNpcZukan entry count >= N
 * These three conditions are used nowhere else in the game data (assets_json grep). The conditions are also copied into the
 * save (gen/Area500_P.sav), so a map edit would not reach old saves; the check itself is hooked instead.
 * The check is the EActorPlacementCondition evaluator FUN_01d202c0 (module 0x1c202c0, 1.0: FUN_01cc6310):
 *   bool Check(?, const Cond* c)   c+0 = condition type (u8), c+4 = CondInt, c+8 = CondName
 * For the three types above it now always returns true. Quest-gated NPCs (tutorial guide, Olimar, Lucky) are left alone.
 * Shares exefs/subsdk6 with apex-testspawns (all 9 slots are taken): do not enable both.
 */
constexpr uintptr_t kPlacementCond = 0x1c202c0;

HOOK_DEFINE_TRAMPOLINE(PlacementCond) {
    static u64 Callback(u64 a0, const u8* cond) {
        u64 r = Orig(a0, cond);
        if (cond == nullptr) return r;
        u8 type = cond[0];
        if (type != 5 && type != 8 && type != 9) return r;
        static int logs = 0;
        if (!(r & 1) && logs++ < 60)
            Logging.Log("[npcs] rescue condition %u (need %d) forced true", type, *reinterpret_cast<const s32*>(cond + 4));
        return 1;
    }
};

// Credits: twice in plain form and once scrambled (byte i ^ (0xA5 + 7 i)); nothing is installed unless all three match.
extern "C" __attribute__((used)) const char kCredit_x_unlock_npcs[] = "Pikmin 4: Unlock all NPCs test mod by Piook8, Applesaus88 and K";
extern "C" __attribute__((used)) const char kCreditAgain_x_unlock_npcs[] = "Pikmin 4: Unlock all NPCs test mod by Piook8, Applesaus88 and K";
namespace {
__attribute__((used)) const unsigned char kCreditKey[] = {0xf5, 0xc5, 0xd8, 0xd7, 0xa8, 0xa6, 0xef, 0xe2, 0xe7, 0xc4, 0xbe, 0x9c, 0x95, 0x6f, 0x64, 0x65, 0x35, 0x7d, 0x4f, 0x46, 0x11, 0x76, 0x6f, 0x05, 0x3e, 0x74, 0x2f, 0x07, 0x1a, 0x04, 0x57, 0x13, 0xea, 0xe8, 0xb3, 0xf8, 0xd8, 0x88, 0xff, 0xdf, 0xd2, 0xab, 0xa0, 0xea, 0xf5, 0xc0, 0xa6, 0x9e, 0x85, 0x90, 0x66, 0x79, 0x70, 0x6d, 0x6c, 0x1e, 0x15, 0x14, 0x5a, 0x2c, 0x2d, 0x70, 0x1c};
bool CreditsIntact() {
    const volatile char* a = kCredit_x_unlock_npcs;
    const volatile char* b = kCreditAgain_x_unlock_npcs;
    const volatile unsigned char* k = kCreditKey;
    unsigned n = sizeof(kCreditKey);
    for (unsigned i = 0; i < n; i++) {
        char c = static_cast<char>(k[i] ^ static_cast<unsigned char>(0xA5 + 7 * i));
        if (a[i] != c || b[i] != c) return false;
    }
    return a[n] == 0 && b[n] == 0;
}
}  // namespace

void Install(void* x0, void* x1) {
    if (!CreditsIntact()) return;
    Logging.Log("[npcs] %s", kCredit_x_unlock_npcs);

    u32* pc = reinterpret_cast<u32*>(exl::util::modules::GetTargetOffset(kPlacementCond));
    if (pc[0] == 0x6dbb23e9 && pc[1] == 0xf9000bf7 && pc[2] == 0xa90257f6 && pc[3] == 0xa9034ff4) {
        PlacementCond::InstallAtOffset(kPlacementCond);
        Logging.Log("[npcs] installed: every base NPC is unlocked");
    } else {
        Logging.Log("[npcs] NOT installed: placement check differs (other game version?)");
    }
}



}  // namespace x_unlock_npcs

// ===== Test this level (test-level.cpp) =====
namespace x_test_level {




/*
 * Pikmin 4 v1.1.1 code extra "test-level" of the map editor (user 2026-11-30: "make it so you can put a test this level and on the main menu you
 * get a test level button that brings you to that exact level ... also not every player is going to use ryujinx").
 *
 * The editor's "Test this level" builds only the open map and writes rom:/testlevel/level.txt:
 *   line 1  the level's scene name as the game jumps to it ("Cave900_F00", "Cave001_F00", "Area001")
 *   line 2  its name for the button ("My Cave")
 * Then, in the game:
 *   1. the title's main button (PA_Title_Button_000, the Story button) reads "Test: <name>" (set every 300 ms; its message label cleared first,
 *      or the game puts "Story" back - colossal-live 2026-11-30, the user saw it work);
 *   2. the game loads save E by itself: the title flow is moved to its 'load this slot' step (nothing is pressed, by the player or the mod);
 *   3. once that save's world is up (the scene manager's running scene is an area / cave / Shipwreck Tale scene that has not changed for 8 s),
 *      ONE jump to the test level: GameSceneMgr::SceneJumpFromStr(mgr, name, true) - module 0x1f44670, the warp pilot's proven way
 *      (mgr = game instance (module 0x934b538) +0x1b0, running scene +0x80, its FName -> text through the name pool 0x983b668).
 * Driven by the game mode's tick (module 0x1a06dc0, as colossal-live; it runs on the title too). Every step is a "[testlevel] ..." log line.
 * GAME-untested.
 */
typedef uint8_t u8; typedef uint16_t u16; typedef uint32_t u32; typedef uint64_t u64; typedef int32_t s32; typedef int64_t s64;

extern "C" Result _ZN2nn2fs8ReadFileEPmNS0_10FileHandleElPvm(ulong* bytesRead, ::nn::fs::FileHandle handle, long position, void* buffer, ulong size);

namespace {
using uec::Ok;
constexpr uintptr_t kGameInstance = 0x934b538, kGameModeTick = 0x1a06dc0, kSceneJumpFromStr = 0x1f44670, kNamePool = 0x983b668;
constexpr uintptr_t kSceneApply = 0x1f43cc0;           // GameSceneMgr's update (colossal-live's scene hold): mgr +0x78 = the next scene asked for
constexpr uintptr_t kGrowApply = 0x1413b10;            // 1.1.1 port of 1.0 FUN_014de8b0 (Oatchi: the grow step's row -> Scale / Size on the actor)
u64 Ms() { u64 t; asm volatile("mrs %0, cntpct_el0" : "=r"(t)); return t / 19200; }
bool Starts(const char* s, const char* p) { while (*p) if (*s++ != *p++) return false; return true; }
bool Same(const char* a, const char* b) { while (*a && *a == *b) { a++; b++; } return *a == *b; }

char g_scene[64] = {0}, g_title[64] = {0};
bool g_have = false, g_jumped = false, g_tools = false;
void* g_gm = nullptr; float g_dt = 0.016f;               // the game mode (a world context) and the frame time, from the tick hook
void AutoTick(u64 now);
void Ensure();
extern bool g_swapHook;
void ToolsTick(u64 now);
void ToolsScene();

bool ReadLevel() {
    ::nn::fs::FileHandle fh; char buf[256];
    if (::nn::fs::OpenFile(&fh, "rom:/testlevel/level.txt", ::nn::fs::OpenMode_Read) != 0) return false;
    s64 size = 0; ulong got = 0;
    bool ok = ::nn::fs::GetFileSize(&size, fh) == 0 && size > 0 && size < 250 && _ZN2nn2fs8ReadFileEPmNS0_10FileHandleElPvm(&got, fh, 0, buf, static_cast<ulong>(size)) == 0;
    ::nn::fs::CloseFile(fh);
    if (!ok) return false;
    buf[got] = 0;
    int i = 0, k = 0;
    while (buf[i] && buf[i] != '\n' && buf[i] != '\r' && k < 63) g_scene[k++] = buf[i++];
    g_scene[k] = 0;
    while (buf[i] == '\n' || buf[i] == '\r') i++;
    k = 0; while (buf[i] && buf[i] != '\n' && buf[i] != '\r' && k < 55) g_title[k++] = buf[i++];
    g_title[k] = 0;
    while (buf[i] == '\n' || buf[i] == '\r') i++;
    g_tools = Starts(buf + i, "tools");                       // line 3 "tools": the Test window's "Test tools in the game" (2026-12-07)
    return g_scene[0] != 0;
}

bool AliveObj(u8* o) {
    if (!Ok(o)) return false;
    int idx = *reinterpret_cast<int*>(o + 0xc);
    u8** chunks = *reinterpret_cast<u8***>(exl::util::modules::GetTargetOffset(uec::kObjChunks));
    int num = *reinterpret_cast<int*>(exl::util::modules::GetTargetOffset(uec::kObjNum));
    if (!Ok(chunks) || idx < 0 || idx >= num) return false;
    u8* chunk = chunks[idx >> 16]; if (!Ok(chunk)) return false;
    u8* item = chunk + (idx & 0xffff) * 0x18;
    return *reinterpret_cast<u8**>(item) == o && !(*reinterpret_cast<u32*>(item + 8) & 0x30000000u);
}
void NameStr(u32 idx, char* out, int cap) {          // an FName's text (the game's name pool; warp pilot, proven 2026-11-21)
    out[0] = 0;
    u8** blocks = reinterpret_cast<u8**>(exl::util::modules::GetTargetOffset(kNamePool));
    u8* blk = blocks[(idx >> 16) & 0xffff]; if (!blk) return;
    u8* e = blk + (idx & 0xffff) * 2; u16 hdr = *reinterpret_cast<u16*>(e); int len = hdr >> 6;
    if ((hdr & 1) || len <= 0 || len >= cap) return;
    for (int i = 0; i < len; i++) out[i] = static_cast<char>(e[2 + i]);
    out[len] = 0;
}
bool OwnClass(u8* o, u8* fn) {                       // a function is only called on an object of its own class (or a child of it)
    u8* owner = uec::OuterOf(fn); if (!Ok(owner)) return true;
    for (u8* k = uec::ClassOf(o); Ok(k); k = *reinterpret_cast<u8**>(k + 0x40)) if (k == owner) return true;
    return false;
}
// (Kid / SetText: the title button label, removed 2026-12-08)
u8* Mgr() {
    void* gi = *reinterpret_cast<void**>(exl::util::modules::GetTargetOffset(kGameInstance)); if (!Ok(gi)) return nullptr;
    u8* m = *reinterpret_cast<u8**>(static_cast<u8*>(gi) + 0x1b0); return Ok(m) ? m : nullptr;
}

u64 s_since = 0; void* s_last = nullptr; char s_name[64] = {0};
char s_label[96];
void Tick() {
    Ensure();
    if (!g_have) return;
    u64 now = Ms();
    // (1. the title's main button text "Test: <level>" - removed 2026-12-08: the instant start never shows the title, and finding the
    //  title widget searched every object twice a second for the whole game)
    // 2. the save's world is up: one jump to the test level (the scene is followed always: the Test tools need it too, 2026-12-07)
    u8* mgr = Mgr(); if (!mgr) return;
    void* cur = *reinterpret_cast<void**>(mgr + 0x80);
    if (cur != s_last) { s_last = cur; s_since = now; s_name[0] = 0; if (Ok(cur)) NameStr(uec::NameOf(static_cast<u8*>(cur)), s_name, 64); Logging.Log("[testlevel] scene now %s", s_name[0] ? s_name : "?"); ToolsScene(); }
    AutoTick(now);
    if (g_tools) ToolsTick(now);
    if (g_jumped || g_swapHook) return;          // (with the scene hook the game's own first ask is turned into the test level: no jump here)
    if (!Ok(cur) || now - s_since < 8000 || !(Starts(s_name, "SD_Area") || Starts(s_name, "SD_Cave") || Starts(s_name, "SD_Hero"))) return;
    g_jumped = true;
    if (Starts(s_name, "SD_") && Same(s_name + 3, g_scene)) { Logging.Log("[testlevel] already in %s: no jump", g_scene); return; }
    char16_t w[64]; int n = 0; for (; g_scene[n] && n < 63; n++) w[n] = static_cast<char16_t>(g_scene[n]); w[n] = 0;
    struct FStr { const char16_t* data; s32 num, max; } s{w, n + 1, n + 1};
    typedef bool (*JumpFn)(void* mgr, FStr* name, u32 flag);
    bool ok = reinterpret_cast<JumpFn>(exl::util::modules::GetTargetOffset(kSceneJumpFromStr))(mgr, &s, 1);
    Logging.Log("[testlevel] jump from %s to %s: %s", s_name, g_scene, ok ? "asked" : "NOT FOUND (is the level in this mod?)");
}

// ---- the test save E (user 2026-12-06: "when you click it you get loaded into the level in a new save. It is always save E and it can be wiped
// every time you reload the game with the test mod"). The editor puts a template save into rom:/testlevel/save/ (files.txt = its files, folders
// end with '/'): a copy of the player's save C with every Pikmin type, 100 of each in the Onions, Oatchi's size, no map generation (gen/).
//  1. the first time the game mounts "save" (its own MountSaveData call, right after it succeeded - the only safe moment, mod menu lesson),
//     save:/E/ is emptied and filled from the template, one Commit per file;
//  2. while this mod is installed EVERY save path of the game goes to E: save:/A/.. save:/F/.. -> save:/E/.., save:/config* -> save:/E/config*
//     (the nn::fs calls that take a path: OpenFile, CreateFile, DeleteFile, RenameFile, GetEntryType, OpenDirectory, CreateDirectory,
//     DeleteDirectory, DeleteDirectoryRecursively). The real saves A-C are never read or written, so they can not be harmed;
//  3. the game starts save E by itself: see 'instant start' below (nothing is pressed).
// Log lines: "[testlevel] save E: ...". Game-tested by the user 2026-12-08.
extern "C" Result _ZN2nn2fs8OpenFileEPNS0_10FileHandleEPKci(void* fh, const char* path, int mode);
extern "C" Result _ZN2nn2fs10CreateFileEPKcl(const char* path, s64 size);
extern "C" Result _ZN2nn2fs10DeleteFileEPKc(const char* path);
extern "C" Result _ZN2nn2fs10RenameFileEPKcS2_(const char* a, const char* b);
extern "C" Result _ZN2nn2fs12GetEntryTypeEPNS0_18DirectoryEntryTypeEPKc(void* type, const char* path);
extern "C" Result _ZN2nn2fs13OpenDirectoryEPNS0_15DirectoryHandleEPKci(void* dh, const char* path, int mode);
extern "C" Result _ZN2nn2fs15CreateDirectoryEPKc(const char* path);
extern "C" Result _ZN2nn2fs15DeleteDirectoryEPKc(const char* path);
extern "C" Result _ZN2nn2fs26DeleteDirectoryRecursivelyEPKc(const char* path);
extern "C" Result _ZN2nn2fs13MountSaveDataEPKcRKNS_7account3UidE(const char* name, const void* uid);
extern "C" Result _ZN2nn2fs9WriteFileENS0_10FileHandleElPKvmRKNS0_11WriteOptionE(u64 fh, s64 off, const void* buf, u64 size, const int* opt);
extern "C" Result _ZN2nn2fs9FlushFileENS0_10FileHandleE(u64 fh);
extern "C" void _ZN2nn2fs9CloseFileENS0_10FileHandleE(u64 fh);
extern "C" Result _ZN2nn2fs11GetFileSizeEPlNS0_10FileHandleE(s64* size, u64 fh);
extern "C" Result _ZN2nn2fs6CommitEPKc(const char* name);
struct NpadAny;
extern "C" void _ZN2nn3hid12GetNpadStateEPNS0_16NpadFullKeyStateERKj(NpadAny* out, const u32& id);
extern "C" void _ZN2nn3hid12GetNpadStateEPNS0_16NpadJoyDualStateERKj(NpadAny* out, const u32& id);
extern "C" void _ZN2nn3hid12GetNpadStateEPNS0_17NpadHandheldStateERKj(NpadAny* out, const u32& id);

bool g_saveE = false, g_restored = false;
volatile bool g_bypass = false;
char g_rp[16][300]; u32 g_ri = 0;
const char* Redirect(const char* p) {
    if (!g_saveE || g_bypass || !p || !Starts(p, "save:/")) return p;
    const char* r = p + 6;
    while (*r == '/') r++;
    const char* rest = nullptr;
    if (r[0] >= 'A' && r[0] <= 'F' && (r[1] == 0 || r[1] == '/')) rest = r + 1;             // a slot folder (or inside one)
    else if (Starts(r, "config")) rest = nullptr;                                                // the config save: into E too
    else return p;
    char* o = g_rp[__atomic_fetch_add(&g_ri, 1u, __ATOMIC_RELAXED) & 15];
    int k = 0; const char* pre = "save:/E";
    while (*pre) o[k++] = *pre++;
    if (rest) { while (*rest && k < 298) o[k++] = *rest++; }
    else { o[k++] = '/'; while (*r && k < 298) o[k++] = *r++; }
    o[k] = 0;
    return o;
}
HOOK_DEFINE_TRAMPOLINE(FsOpenFile) { static Result Callback(void* fh, const char* p, int m) { return Orig(fh, Redirect(p), m); } };
HOOK_DEFINE_TRAMPOLINE(FsCreateFile) { static Result Callback(const char* p, s64 n) { return Orig(Redirect(p), n); } };
HOOK_DEFINE_TRAMPOLINE(FsDeleteFile) { static Result Callback(const char* p) { return Orig(Redirect(p)); } };
HOOK_DEFINE_TRAMPOLINE(FsRenameFile) { static Result Callback(const char* a, const char* b) { const char* ra = Redirect(a); return Orig(ra, Redirect(b)); } };
HOOK_DEFINE_TRAMPOLINE(FsEntryType) { static Result Callback(void* t, const char* p) { return Orig(t, Redirect(p)); } };
HOOK_DEFINE_TRAMPOLINE(FsOpenDir) { static Result Callback(void* d, const char* p, int m) { return Orig(d, Redirect(p), m); } };
HOOK_DEFINE_TRAMPOLINE(FsCreateDir) { static Result Callback(const char* p) { return Orig(Redirect(p)); } };
HOOK_DEFINE_TRAMPOLINE(FsDeleteDir) { static Result Callback(const char* p) { return Orig(Redirect(p)); } };
HOOK_DEFINE_TRAMPOLINE(FsDeleteDirRec) { static Result Callback(const char* p) { return Orig(Redirect(p)); } };

alignas(16) u8 g_copy[65536];
char g_list[8192];
bool CopyFile(const char* src, const char* dst) {
    u64 in = 0; if (_ZN2nn2fs8OpenFileEPNS0_10FileHandleEPKci(&in, src, ::nn::fs::OpenMode_Read) != 0) return false;
    s64 size = 0; _ZN2nn2fs11GetFileSizeEPlNS0_10FileHandleE(&size, in);
    _ZN2nn2fs10DeleteFileEPKc(dst);
    bool ok = _ZN2nn2fs10CreateFileEPKcl(dst, size) == 0;
    u64 out = 0;
    if (ok) ok = _ZN2nn2fs8OpenFileEPNS0_10FileHandleEPKci(&out, dst, ::nn::fs::OpenMode_Write) == 0;
    int opt = 0;
    for (s64 off = 0; ok && off < size; ) {
        ulong got = 0; ulong want = static_cast<ulong>(size - off) < sizeof(g_copy) ? static_cast<ulong>(size - off) : sizeof(g_copy);
        ::nn::fs::FileHandle ih; *reinterpret_cast<u64*>(&ih) = in;
        if (_ZN2nn2fs8ReadFileEPmNS0_10FileHandleElPvm(&got, ih, off, g_copy, want) != 0 || got == 0) { ok = false; break; }
        if (_ZN2nn2fs9WriteFileENS0_10FileHandleElPKvmRKNS0_11WriteOptionE(out, off, g_copy, got, &opt) != 0) { ok = false; break; }
        off += static_cast<s64>(got);
    }
    if (out) { _ZN2nn2fs9FlushFileENS0_10FileHandleE(out); _ZN2nn2fs9CloseFileENS0_10FileHandleE(out); }
    _ZN2nn2fs9CloseFileENS0_10FileHandleE(in);
    return ok;
}
void RestoreE() {
    g_bypass = true;
    u64 fh = 0; s64 size = 0; ulong got = 0;
    if (_ZN2nn2fs8OpenFileEPNS0_10FileHandleEPKci(&fh, "rom:/testlevel/save/files.txt", ::nn::fs::OpenMode_Read) == 0) {
        _ZN2nn2fs11GetFileSizeEPlNS0_10FileHandleE(&size, fh);
        ::nn::fs::FileHandle h; *reinterpret_cast<u64*>(&h) = fh;
        if (size > 0 && size < static_cast<s64>(sizeof(g_list))) _ZN2nn2fs8ReadFileEPmNS0_10FileHandleElPvm(&got, h, 0, g_list, static_cast<ulong>(size));
        _ZN2nn2fs9CloseFileENS0_10FileHandleE(fh);
    }
    g_list[got] = 0;
    Result del = _ZN2nn2fs26DeleteDirectoryRecursivelyEPKc("save:/E");
    Result mk = _ZN2nn2fs15CreateDirectoryEPKc("save:/E");
    _ZN2nn2fs6CommitEPKc("save");
    int files = 0, bad = 0, dirs = 0;
    char src[300], dst[300], line[200];
    for (char* q = g_list; *q; ) {
        int n = 0; while (*q && *q != '\n' && *q != '\r' && n < 199) line[n++] = *q++;
        line[n] = 0; while (*q == '\n' || *q == '\r') q++;
        if (!n) continue;
        int a = 0; for (const char* x = "save:/E/"; *x; ) dst[a++] = *x++; for (int i = 0; i < n; i++) dst[a++] = line[i]; dst[a] = 0;
        if (line[n - 1] == '/') { dst[a - 1] = 0; _ZN2nn2fs15CreateDirectoryEPKc(dst); dirs++; continue; }
        int b = 0; for (const char* x = "rom:/testlevel/save/"; *x; ) src[b++] = *x++; for (int i = 0; i < n; i++) src[b++] = line[i]; src[b] = 0;
        if (CopyFile(src, dst)) files++; else { bad++; Logging.Log("[testlevel] save E: COULD NOT copy %s", line); }
        _ZN2nn2fs6CommitEPKc("save");
    }
    g_bypass = false;
    Logging.Log("[testlevel] save E: wiped (0x%x) and filled from the template: %d files, %d folders, %d failed (made 0x%x)", del, files, dirs, bad, mk);
}
HOOK_DEFINE_TRAMPOLINE(MountSave) {
    static Result Callback(const char* name, const void* uid) {
        Result rc = Orig(name, uid);
        if (rc == 0) Ensure();
        if (rc == 0 && g_saveE && !g_restored && name && Same(name, "save")) { g_restored = true; RestoreE(); }
        return rc;
    }
};
bool g_swapHook = false;
int b_state = 0; u64 b_first = 0;
// ---- instant start, round 27 (user 2026-12-08: "I end it every time I see the title screen"). The title is a game flow object (C++,
// vtable 1.1.1 0x89c0590, tick = slot +0x28 0x1f2f0e0(this, message, type, dt), step at +0xd4, chosen slot at +0xe0). Its steps, read in
// the ELF: 22 opens the title screen (0x1f308b0), 23 waits for the press -> 24 opens the file screen (0x1f30950) -> 25 waits for its answer;
// the file screen's Yes writes the slot into +0xe0 (0x1f312a8 / 0x1f33004 ...) and the answer moves the flow to 19 -> 19 loads that slot by
// name (0x20b3510; every slot is save E while this mod is on) -> 20 applies it (0x1ebbdc0 / 0x1ebc280) and the game goes to the saved
// level, which SceneSwap turns into the test level. Here: the first time the flow is at 22..25, +0xe0 = 0 (A) and the step = 19, before
// the tick runs - the title and file screens are never opened. Once per start of the game (again after Test tools' reset). Log
// "[testlevel] boot: ...". User-confirmed 2026-12-08 (run 01:2x: step 24 -> 19, the game asked for the test area itself).
// (Rounds 19-26: the file screen object, the in-game menu 0x5b and the in-game rewind request - none of them the title's own way.)
constexpr uintptr_t kTitleFlowTick = 0x1f2f0e0, kTitleFlowVt = 0x89c0590;
bool b_done = false;
void AutoTick(u64 now) {
    if (b_state >= 9 || !Starts(s_name, "SD_Title")) return;
    if (!b_first) b_first = now;
    if (!b_done && now - b_first > 20000) {
        b_state = 9;
        Logging.Log("[testlevel] boot: FAILED - the title flow never reached its title step in 20 s (title flow hook not called?)");
    }
}
HOOK_DEFINE_TRAMPOLINE(TitleFlowTick) {
    static u32 Callback(u8* self, u64 msg, u32 type, float dt) {
        if (!b_done && g_have && self && *reinterpret_cast<uintptr_t*>(self) == exl::util::modules::GetTargetOffset(kTitleFlowVt)) {
            s32* step = reinterpret_cast<s32*>(self + 0xd4);
            if (*step >= 22 && *step <= 25) {
                s32 was = *step;
                *reinterpret_cast<s32*>(self + 0xe0) = 0;
                *step = 19;
                b_done = true;
                Logging.Log("[testlevel] boot: title flow %p was at step %d - set to load slot A (= save E) now (step 19), no title or file screen", self, was);
            }
        }
        return Orig(self, msg, type, dt);
    }
};
// ---- Test tools (user 2026-12-07: "an extra setting when testing a mod"; the Test window's "Test tools in the game" writes line 3 "tools").
// Our own code, written for this editor. Hold L + R and press Minus: a one-line tool belt opens at the bottom of the screen.
//   One list 1-9 (2026-12-07): D-pad Left / Right (or Up / Down) = tool, A = use, B (or Minus) = close. While it is open the game does not see A, B, Minus, D-pad.
//   MOVE    Fly (captain's collision off, moved every frame: left stick along the camera, ZR up, ZL down, X fast; the game does not see ZL ZR X)
//           Save this spot / Back to the saved spot (AActor::K2_SetActorLocation's body, module 0x5096910, teleport, no sweep - as practice-kit)
//           Next landing spot (every live actor whose class starts with GOnyonCamp / GPodCamp, one after another)
//           Next floor / Previous floor (caves: SD_<Cave>_Fnn -> <Cave>_F(nn+-1)) and Restart the level - GameSceneMgr::SceneJumpFromStr
//   OATCHI  Grow Oatchi: StorySummary.PlayerGameInfo.GCPermanentGrowUp.GrowStep (1 pup .. 3 full grown, DT_HappySkillGroup rows; the field the
//           editor's test save sets) + 1 in every live CarrotSaveGame_Story, found by property name (UStruct SuperStruct +0x40, ChildProperties
//           +0x50; FProperty Next +0x20, Name +0x28, ElementSize +0x3c, Offset +0x4c, FStructProperty::Struct +0x78), then the level loads again
//           Reset the map save: the game's own way back to the title (SceneJumpFromStr "Title", as the game's code at 1.0 0x19b9a10 does), save E is
//           filled from the template again at the next save mount (no gen/: every map fresh), the instant start loads it again (no title, no
//           presses) and the usual swap brings you back into the level
// Log lines "[tools] ...". GAME-untested.
constexpr u64 kBA = 1ull << 0, kBB = 1ull << 1, kBX = 1ull << 2, kBL = 1ull << 6, kBR = 1ull << 7, kBZL = 1ull << 8, kBZR = 1ull << 9,
              kBMinus = 1ull << 11, kBLeft = 1ull << 12, kBUp = 1ull << 13, kBRight = 1ull << 14, kBDown = 1ull << 15;
constexpr uintptr_t kSetLocation = 0x5096910;
typedef bool (*SetLocFn)(float x, float y, float z, void* actor, bool sweep, void* hit, bool teleport);
bool t_locOk = false;
volatile u64 t_raw = 0; volatile s64 t_stick = 0; volatile s32 t_lx = 0, t_ly = 0;
u64 t_prev = 0;
bool t_open = false, t_fly = false, t_saved = false;
int t_group = 0, t_item = 0, t_camp = 0, t_reset = 0;
u64 t_msgUntil = 0, t_drawn = 0;
float t_fx = 0, t_fy = 0, t_fz = 0, t_sx = 0, t_sy = 0, t_sz = 0;
u8 *t_flyCap = nullptr, *t_widget = nullptr, *t_text = nullptr;
char t_msg[96] = {0};
alignas(16) u8 t_hit[0x100];

void ToolsPad(NpadAny* out) {
    if (!g_tools) return;
    u8* o = reinterpret_cast<u8*>(out);
    u64& b = *reinterpret_cast<u64*>(o + 8);
    s32 lx = *reinterpret_cast<s32*>(o + 0x10), ly = *reinterpret_cast<s32*>(o + 0x14);
    t_raw = t_raw | b;                                          // what the player pressed (the tick reads and clears it)
    s64 m = static_cast<s64>(lx) * lx + static_cast<s64>(ly) * ly;
    if (m > t_stick) { t_stick = m; t_lx = lx; t_ly = ly; }
    if ((b & kBL) && (b & kBR)) b &= ~kBMinus;                  // the open combo: the game never sees Minus while L + R are held
    if (t_open) b &= ~(kBA | kBB | kBMinus | kBLeft | kBUp | kBRight | kBDown);
    if (t_fly) b &= ~(kBZL | kBZR | kBX);
}

void Msg(const char* s) {
    int i = 0; for (; s[i] && i < 94; i++) t_msg[i] = s[i]; t_msg[i] = 0;
    t_msgUntil = Ms() + 2500; t_drawn = 0;
    Logging.Log("[tools] %s", t_msg);
}
void Cat(char* d, int& k, int cap, const char* s) { while (*s && k < cap - 1) d[k++] = *s++; d[k] = 0; }
void CatNum(char* d, int& k, int cap, int n) {
    char t[12]; int j = 0; if (n < 0) { Cat(d, k, cap, "-"); n = -n; } if (!n) t[j++] = '0';
    while (n > 0 && j < 11) { t[j++] = static_cast<char>('0' + n % 10); n /= 10; }
    while (j > 0 && k < cap - 1) d[k++] = t[--j];
    d[k] = 0;
}

// small sine / cosine (no maths library in the module): range [-pi, pi] folded to [-pi/2, pi/2], Taylor to x^9
float Sin(float x) {
    const float P = 3.14159265f;
    while (x > P) x -= 2 * P;
    while (x < -P) x += 2 * P;
    if (x > P / 2) x = P - x; else if (x < -P / 2) x = -P - x;
    float x2 = x * x;
    return x * (1 - x2 / 6 * (1 - x2 / 20 * (1 - x2 / 42 * (1 - x2 / 72))));
}
float Cos(float x) { return Sin(x + 1.57079633f); }

u32 t_av[3] = {0, 0, 0};
u8* Captain() {
    if (!t_av[0]) { const char16_t* n[] = {u"GAvatar_C", u"GAvatarOlimar_C", u"GAvatarLouie_C"}; for (int i = 0; i < 3; i++) t_av[i] = static_cast<u32>(uec::Name(n[i])); }
    u8* hit = nullptr;
    uec::EachObject([&](u8* o) {
        if (*reinterpret_cast<u32*>(o + 0x8) & 0x30) return false;
        u32 c = uec::NameOf(uec::ClassOf(o));
        if (c && (c == t_av[0] || c == t_av[1] || c == t_av[2]) && Ok(*reinterpret_cast<u8**>(o + 0x130))) { hit = o; return true; }
        return false;
    });
    return hit;
}
const float* Where(u8* a) { u8* root = *reinterpret_cast<u8**>(a + 0x130); return Ok(root) ? reinterpret_cast<const float*>(root + 0x1d0) : nullptr; }
bool MoveTo(u8* a, float x, float y, float z) {
    if (!t_locOk || !AliveObj(a)) return false;
    return reinterpret_cast<SetLocFn>(exl::util::modules::GetTargetOffset(kSetLocation))(x, y, z, a, false, t_hit, true);
}
void Collision(u8* a, bool on) {
    static u8* f = nullptr; if (!f) f = uec::FindFunction(u"Actor", u"SetActorEnableCollision");
    if (!f || !AliveObj(a) || !OwnClass(a, f)) return;
    alignas(16) u8 p[0x10] = {}; p[0] = on ? 1 : 0; uec::Call(a, f, p);
}
float CameraYaw(u8* ctx, bool& ok) {
    static u8 *gs = nullptr, *fPcm = nullptr, *fRot = nullptr;
    if (!gs) { gs = uec::FindObject(u"Default__GameplayStatics"); fPcm = uec::FindFunction(u"GameplayStatics", u"GetPlayerCameraManager"); fRot = uec::FindFunction(u"PlayerCameraManager", u"GetCameraRotation"); }
    ok = false;
    if (!gs || !fPcm || !fRot) return 0;
    int oc = uec::ParamOffset(fPcm, u"WorldContextObject"), oi = uec::ParamOffset(fPcm, u"PlayerIndex"), orr = uec::ParamOffset(fPcm, u"ReturnValue");
    int ro = uec::ParamOffset(fRot, u"ReturnValue");
    if (oc < 0 || oi < 0 || orr < 0 || ro < 0) return 0;
    alignas(16) u8 a[0x40] = {}; *reinterpret_cast<void**>(a + oc) = ctx; *reinterpret_cast<int*>(a + oi) = 0;
    uec::Call(gs, fPcm, a);
    u8* pcm = *reinterpret_cast<u8**>(a + orr);
    if (!AliveObj(pcm)) return 0;
    alignas(16) u8 r[0x40] = {}; uec::Call(pcm, fRot, r);
    ok = true;
    return reinterpret_cast<const float*>(r + ro)[1];               // FRotator: Pitch, Yaw, Roll (degrees)
}

void FlyStop(const char* why) {
    if (!t_fly) return;
    t_fly = false;
    if (AliveObj(t_flyCap)) Collision(t_flyCap, true);
    t_flyCap = nullptr;
    if (why) Msg(why);
}
void FlyFrame(u64 raw, s32 lx, s32 ly) {
    u8* cap = t_flyCap;
    if (!AliveObj(cap)) { t_fly = false; t_flyCap = nullptr; return; }
    bool ok = false; float yaw = CameraYaw(cap, ok) * 0.0174532925f;
    float f = ly / 32767.0f, r = lx / 32767.0f;
    if (f > -0.15f && f < 0.15f) f = 0;
    if (r > -0.15f && r < 0.15f) r = 0;
    float dt = g_dt > 0.1f ? 0.1f : g_dt < 0 ? 0 : g_dt;
    float sp = (raw & kBX) ? 2600.0f : 900.0f;                      // cm per second
    float c = Cos(yaw), s = Sin(yaw);
    t_fx += (f * c - r * s) * sp * dt;
    t_fy += (f * s + r * c) * sp * dt;
    t_fz += (((raw & kBZR) ? 1.0f : 0.0f) - ((raw & kBZL) ? 1.0f : 0.0f)) * 700.0f * dt;
    MoveTo(cap, t_fx, t_fy, t_fz);                                  // every frame: gravity never gets to pull the captain down
}

// landing spots: actors whose class name starts with GOnyonCamp / GPodCamp (class names looked at once each)
u32 t_campYes[128], t_campNo[512]; int t_campYesN = 0, t_campNoN = 0;
bool IsCamp(u32 c) {
    for (int i = 0; i < t_campYesN; i++) if (t_campYes[i] == c) return true;
    for (int i = 0; i < t_campNoN; i++) if (t_campNo[i] == c) return false;
    char n[64]; NameStr(c, n, 64);
    bool yes = Starts(n, "GOnyonCamp") || Starts(n, "GPodCamp");
    if (yes) { if (t_campYesN < 128) t_campYes[t_campYesN++] = c; } else if (t_campNoN < 512) t_campNo[t_campNoN++] = c;
    return yes;
}
void NextCamp() {
    u8* cap = Captain(); if (!cap) { Msg("No captain here"); return; }
    u8* camps[32]; int n = 0;
    uec::EachObject([&](u8* o) {
        if (*reinterpret_cast<u32*>(o + 0x8) & 0x30) return false;
        if (IsCamp(uec::NameOf(uec::ClassOf(o))) && Where(o) && n < 32) camps[n++] = o;
        return false;
    });
    if (!n) { Msg("No landing spot in this level"); return; }
    int i = t_camp % n; t_camp++;
    const float* p = Where(camps[i]);
    float x = p[0] + 250.0f, y = p[1], z = p[2] + 60.0f;              // beside the Onion / pod, not inside it
    bool ok = MoveTo(cap, x, y, z);
    if (t_fly) { t_fx = x; t_fy = y; t_fz = z; }
    char m[96]; int k = 0; Cat(m, k, 96, ok ? "Landing spot " : "Could not move to landing spot "); CatNum(m, k, 96, i + 1); Cat(m, k, 96, " of "); CatNum(m, k, 96, n);
    Msg(m);
}

bool JumpScene(const char* scene) {
    u8* mgr = Mgr(); if (!mgr) return false;
    char16_t w[64]; int n = 0; for (; scene[n] && n < 63; n++) w[n] = static_cast<char16_t>(scene[n]); w[n] = 0;
    struct FStr { const char16_t* data; s32 num, max; } s{w, n + 1, n + 1};
    typedef bool (*JumpFn)(void* mgr, FStr* name, u32 flag);
    bool ok = reinterpret_cast<JumpFn>(exl::util::modules::GetTargetOffset(kSceneJumpFromStr))(mgr, &s, 1);
    Logging.Log("[tools] jump from %s to %s: %s", s_name, scene, ok ? "asked" : "not found");
    return ok;
}
bool FloorName(int delta, char* out) {                       // SD_Cave001_F02 + 1 -> Cave001_F03
    if (!Starts(s_name, "SD_")) return false;
    const char* n = s_name + 3; int len = 0; while (n[len]) len++;
    int at = -1; for (int i = len - 2; i > 0; i--) if (n[i] == '_' && n[i + 1] == 'F') { at = i; break; }
    if (at < 0 || at + 2 >= len) return false;
    int num = 0; for (int i = at + 2; i < len; i++) { if (n[i] < '0' || n[i] > '9') return false; num = num * 10 + (n[i] - '0'); }
    num += delta; if (num < 0 || num > 99) return false;
    int k = 0; for (; k < at + 2 && k < 56; k++) out[k] = n[k];
    out[k++] = static_cast<char>('0' + num / 10); out[k++] = static_cast<char>('0' + num % 10); out[k] = 0;
    return true;
}
void Floor(int delta) {
    char f[64];
    if (!FloorName(delta, f)) { Msg("Floors: only in a cave"); return; }
    if (!JumpScene(f)) { Msg(delta > 0 ? "No next floor" : "No floor before this one"); return; }
    FlyStop(nullptr); t_open = false;
}
void Restart() {
    if (!Starts(s_name, "SD_")) { Msg("Not in a level"); return; }
    FlyStop(nullptr);
    if (JumpScene(s_name + 3)) { t_open = false; Logging.Log("[tools] restart of %s asked", s_name + 3); }
    else Msg("The level could not be loaded again");
}

// Grow Oatchi (2026-12-07 fix: the old way looked for a live CarrotSaveGame_Story object - there is none while playing, the log said "not found"
// every time). Now the live dog: every GenseiControlComponent (or child, e.g. ChappyControlComponent) has PermanentGrowUp (GCPermanentGrowUp,
// the same struct the save keeps in StorySummary.PlayerGameInfo) with GrowStep (+116); found by property name. GrowStep + 1 (at most 3), then the
// game's own "apply the step" function (1.0 FUN_014de8b0 -> 1.1.1 module 0x1413b10, ported by masked byte match, the only hit): it reads the
// step's GCGrowStepRow (Scale, Size) and sets them on the actor. Its 9th word is "ldr w1, [x0, #step]" - called only when that offset is the
// one found by name (1.1.1: 0x1514; 1.0: 0x1504). No level reload. Log "[tools] grow: ...".
u8* PropOf(u8* st, const char16_t* name) {
    u32 n = static_cast<u32>(uec::Name(name)); if (!n) return nullptr;
    for (u8* s = st; Ok(s); s = *reinterpret_cast<u8**>(s + 0x40))
        for (u8* p = *reinterpret_cast<u8**>(s + 0x50); Ok(p); p = *reinterpret_cast<u8**>(p + 0x20))
            if (*reinterpret_cast<u32*>(p + 0x28) == n) return p;
    return nullptr;
}
void GrowOatchi() {
    static u32 gensei = 0; if (!gensei) gensei = static_cast<u32>(uec::Name(u"GenseiControlComponent"));
    if (!gensei) { Msg("Oatchi's growth: class not found"); return; }
    int found = 0, grown = 0, full = 0, now = 0, bad = 0;
    const u32* fn = reinterpret_cast<const u32*>(exl::util::modules::GetTargetOffset(kGrowApply));
    static const u32 kHead[8] = {0xd10283ff, 0x6d0433ed, 0x6d052beb, 0x6d0623e9, 0xa90757f6, 0xa9084ff4, 0xa9097bfd, 0x910243fd};
    bool headOk = true; for (int i = 0; i < 8; i++) if (fn[i] != kHead[i]) headOk = false;
    uec::EachObject([&](u8* o) {
        if (*reinterpret_cast<u32*>(o + 0x8) & 0x30) return false;
        bool is = false; for (u8* c = uec::ClassOf(o); Ok(c) && !is; c = *reinterpret_cast<u8**>(c + 0x40)) if (uec::NameOf(c) == gensei) is = true;
        if (!is || !AliveObj(o)) return false;
        u8* p = PropOf(uec::ClassOf(o), u"PermanentGrowUp"); if (!p) return false;
        u8* st = *reinterpret_cast<u8**>(p + 0x78); if (!Ok(st)) return false;
        u8* g = PropOf(st, u"GrowStep"); if (!g) return false;
        int off = *reinterpret_cast<int*>(p + 0x4c) + *reinterpret_cast<int*>(g + 0x4c);
        int* step = reinterpret_cast<int*>(o + off);
        found++;
        char cn[64]; cn[0] = 0; NameStr(uec::NameOf(uec::ClassOf(o)), cn, 64);
        u32 want = 0xb9400001u | (static_cast<u32>(off / 4) << 10);
        if (!headOk || fn[8] != want || (off & 3)) { bad++; Logging.Log("[tools] grow: %s step at +0x%x but the apply function reads %08x (want %08x, head %d): not changed", cn, off, fn[8], want, headOk); return false; }
        int was = *step; *step = (was < 1 || was >= 3) ? 1 : was + 1; now = *step;          // full grown -> small again (user 2026-12-07)
        if (was >= 3) full++;
        reinterpret_cast<void (*)(u8*)>(fn)(o);
        grown++;
        Logging.Log("[tools] grow: %s %p step %d -> %d (offset +0x%x), size applied", cn, o, was, *step, off);
        return false;
    });
    if (grown && full && now == 1) Msg("Oatchi is small again (size 1 of 3)");
    else if (grown) { char m[96]; int k = 0; Cat(m, k, 96, "Oatchi grows to size "); CatNum(m, k, 96, now); Cat(m, k, 96, " of 3"); Msg(m); }
    else if (bad) Msg("Grow Oatchi: a game function differs (log)");
    else Msg(found ? "Oatchi could not grow" : "No Oatchi here");
}
void ResetMap() {
    if (!g_saveE) { Msg("Needs the test save (build with Test this level)"); return; }
    FlyStop(nullptr);
    if (!JumpScene("Title")) { Msg("Could not go to the title"); return; }
    t_reset = 1; t_open = false;
    Logging.Log("[tools] reset: to the title, then save E from the template again");
}
void ResetTick(u64 now) {                                    // runs on the title too: the title flow hook (instant start) runs again
    if (t_reset == 1 && Starts(s_name, "SD_Title")) {
        g_restored = false; g_jumped = false; t_reset = 2; b_state = 0; b_first = 0; b_done = false;
        Logging.Log("[tools] reset: title is up; save E is filled again at the next save mount");
    }
    if (t_reset == 2 && g_jumped) { t_reset = 0; Logging.Log("[tools] reset done"); }
    (void)now;
}

struct ToolDef { const char* name; int id; };
// one list 1-9 (user 2026-12-07: "Just make everything test and not the seperate second menu. so just 1-9")
const ToolDef kTools[] = {{"Fly", 1}, {"Save this spot", 2}, {"Back to the saved spot", 3}, {"Next landing spot", 4}, {"Next floor", 5}, {"Previous floor", 6},
                          {"Restart the level", 7}, {"Grow Oatchi", 8}, {"Reset the map save", 9}};
const ToolDef* Group(int, int& n, const char*& label) { n = 9; label = ""; return kTools; }
void Use(int id) {
    u8* cap = Captain();
    switch (id) {
    case 1:
        if (t_fly) { FlyStop("Fly off"); break; }
        if (!cap || !Where(cap)) { Msg("No captain here"); break; }
        if (!t_locOk) { Msg("Fly is off: a game function differs"); break; }
        { const float* p = Where(cap); t_fx = p[0]; t_fy = p[1]; t_fz = p[2] + 30.0f; }
        t_flyCap = cap; t_fly = true; Collision(cap, false);
        Msg("Fly on: stick moves, ZR up, ZL down, X fast");
        break;
    case 2:
        if (!cap || !Where(cap)) { Msg("No captain here"); break; }
        { const float* p = Where(cap); t_sx = p[0]; t_sy = p[1]; t_sz = p[2]; t_saved = true; }
        Msg("Spot saved");
        break;
    case 3:
        if (!t_saved) { Msg("No spot saved yet"); break; }
        if (!cap) { Msg("No captain here"); break; }
        if (t_fly) { t_fx = t_sx; t_fy = t_sy; t_fz = t_sz + 20.0f; }
        Msg(MoveTo(cap, t_sx, t_sy, t_sz + 20.0f) ? "Back at the saved spot" : "Could not move the captain");
        break;
    case 4: NextCamp(); break;
    case 5: Floor(1); break;
    case 6: Floor(-1); break;
    case 7: Restart(); break;
    case 8: GrowOatchi(); break;
    case 9: ResetMap(); break;
    }
}

void BeltWidget() {
    if (AliveObj(t_widget) && AliveObj(t_text)) return;
    t_widget = nullptr; t_text = nullptr;
    if (!Ok(g_gm)) return;
    u8* cls = uec::FindObject(u"WBP_ui_Info_PA_Text_C", u"WidgetBlueprintGeneratedClass");
    if (!cls) {
        u8* load = uec::FindFunction(u"KismetSystemLibrary", u"LoadAsset_Blocking");
        u8* cdo = uec::FindObject(u"Default__KismetSystemLibrary");
        struct { int wi, ws, tag, pad; u64 path; uec::FString sub; u8* ret; } p{};
        p.wi = -1; p.path = uec::Name(u"/Game/Carrot4/UI/OutGame/Information/Parts/WBP_ui_Info_PA_Text.WBP_ui_Info_PA_Text_C", 1);
        if (load && cdo && p.path) { uec::Call(cdo, load, &p); cls = p.ret; }
    }
    u8* create = uec::FindFunction(u"WidgetBlueprintLibrary", u"Create");
    u8* wbl = uec::FindObject(u"Default__WidgetBlueprintLibrary");
    u8* add = uec::FindFunction(u"UserWidget", u"AddToViewport");
    u8* pos = uec::FindFunction(u"UserWidget", u"SetPositionInViewport");
    if (!cls || !create || !wbl || !add) { Logging.Log("[tools] belt: widget parts missing"); return; }
    struct { void* ctx; void* cls; void* owner; u8* ret; } c{g_gm, cls, nullptr, nullptr};
    uec::Call(wbl, create, &c);
    if (!Ok(c.ret)) return;
    t_widget = c.ret;
    struct { int z; } z{80};
    uec::Call(t_widget, add, &z);
    if (pos) { struct { uec::FVector2D p; bool dpi; u8 pad[3]; } q{{240.0f, 985.0f}, true, {}}; uec::Call(t_widget, pos, &q); }     // a strip at the bottom
    { u8* pivot = uec::FindFunction(u"Widget", u"SetRenderTransformPivot"); u8* scale = uec::FindFunction(u"Widget", u"SetRenderScale");
      if (pivot) { struct { uec::FVector2D p; } pv{{0.0f, 0.0f}}; uec::Call(t_widget, pivot, &pv); }
      if (scale) { struct { uec::FVector2D s; } sc{{0.62f, 0.62f}}; uec::Call(t_widget, scale, &sc); } }
    u32 rt = static_cast<u32>(uec::Name(u"CarrotRichTextBlock"));
    uec::EachObject([&](u8* o) {
        if (uec::NameOf(uec::ClassOf(o)) != rt) return false;
        u8* tree = uec::OuterOf(o);
        if (Ok(tree) && uec::OuterOf(tree) == t_widget) { t_text = o; return true; }
        return false;
    });
    Logging.Log("[tools] belt: widget %p text %p", t_widget, t_text);
}
void BeltShow(bool on) {
    static u8* op = nullptr; if (!op) op = uec::FindFunction(u"Widget", u"SetRenderOpacity");
    if (!AliveObj(t_widget) || !op) return;
    struct { float v; } p{on ? 1.0f : 0.0f}; uec::Call(t_widget, op, &p);
}
char16_t t_w16[200];
void BeltDraw(u64 now) {
    if (!t_open) return;
    BeltWidget();
    if (!t_text) return;
    if (now - t_drawn < 120) return;                           // a few times a second is enough (and after every press, t_drawn = 0)
    t_drawn = now;
    int n = 0; const char* label = ""; const ToolDef* g = Group(t_group, n, label);
    if (t_item >= n) t_item = n - 1;
    if (t_item < 0) t_item = 0;
    const ToolDef& d = g[t_item];
    char s[200]; int k = 0;
    Cat(s, k, 200, "TEST  "); Cat(s, k, 200, label);
    CatNum(s, k, 200, t_item + 1); Cat(s, k, 200, " / "); CatNum(s, k, 200, n); Cat(s, k, 200, "  <  ");
    Cat(s, k, 200, d.name);
    if (d.id == 1) Cat(s, k, 200, t_fly ? ": ON" : ": off");
    if (d.id == 3 && !t_saved) Cat(s, k, 200, " (none yet)");
    if ((d.id == 5 || d.id == 6) && !Starts(s_name, "SD_Cave")) Cat(s, k, 200, " (caves only)");
    Cat(s, k, 200, "  >     ");
    if (t_msg[0] && now < t_msgUntil) Cat(s, k, 200, t_msg);
    else Cat(s, k, 200, "A use   Left/Right (or Up/Down) choose   B close");
    for (int i = 0; i <= k && i < 199; i++) t_w16[i] = static_cast<char16_t>(static_cast<u8>(s[i]));
    static u8 *fR = nullptr, *fT = nullptr; if (!fR) { fR = uec::FindFunction(u"CarrotRichTextBlock", u"SetText"); fT = uec::FindFunction(u"TextBlock", u"SetText"); }
    u8* fn = fR && OwnClass(t_text, fR) ? fR : fT && OwnClass(t_text, fT) ? fT : nullptr; if (!fn) return;
    uec::FText tx; if (!uec::MakeText(t_w16, tx)) return;
    struct { uec::FText t; } p{tx}; uec::Call(t_text, fn, &p);
}

void ToolsScene() {                                          // a new scene: the belt, the flight and the widget belong to the old one
    t_open = false; t_fly = false; t_flyCap = nullptr; t_widget = nullptr; t_text = nullptr; t_camp = 0;
}
void ToolsTick(u64 now) {
    ResetTick(now);
    u64 raw = t_raw; t_raw = 0;
    s32 lx = t_lx, ly = t_ly; t_lx = 0; t_ly = 0; t_stick = 0;
    u64 down = raw & ~t_prev; t_prev = raw;
    if ((raw & kBL) && (raw & kBR) && (down & kBMinus)) {
        if (!t_open && !Captain()) { Logging.Log("[tools] belt: no captain here (title / loading)"); }
        else { t_open = !t_open; t_drawn = 0; t_msg[0] = 0; if (t_open) { BeltWidget(); BeltShow(true); } else BeltShow(false); Logging.Log("[tools] belt %s", t_open ? "open" : "closed"); }
    } else if (t_open) {
        int n = 0; const char* label = ""; const ToolDef* g = Group(t_group, n, label);
        if (down & (kBB | kBMinus)) { t_open = false; BeltShow(false); }
        else if (down & kBRight) { t_item = (t_item + 1) % n; t_drawn = 0; }
        else if (down & kBLeft) { t_item = (t_item + n - 1) % n; t_drawn = 0; }
        else if (down & kBDown) { t_item = (t_item + 1) % n; t_drawn = 0; }
        else if (down & kBUp) { t_item = (t_item + n - 1) % n; t_drawn = 0; }
        else if (down & kBA) { t_drawn = 0; Use(g[t_item].id); if (!t_open) BeltShow(false); }
    }
    if (t_fly) FlyFrame(raw, lx, ly);
    BeltDraw(now);
}

void Pad(NpadAny* o) { ToolsPad(o); }

// the game's first ask for a level after the file load (from the title, or after the Reset tool) becomes the test level: the ask is dropped and
// the test level asked for instead (colossal-live's way: GameSceneMgr update, mgr +0x78 = the next scene's data, cleared, SceneJumpFromStr).
// Log "[testlevel] start: the game asked for SD_Area001 - Area006 instead".
HOOK_DEFINE_TRAMPOLINE(SceneSwap) {
    static void Callback(u8* mgr) {
        if (g_have && !g_jumped && Ok(mgr)) {
            u8* req = *reinterpret_cast<u8**>(mgr + 0x78);
            if (Ok(req)) {
                char nm[64]; nm[0] = 0; NameStr(uec::NameOf(req), nm, 64);
                if (Starts(nm, "SD_Area") || Starts(nm, "SD_Cave") || Starts(nm, "SD_Hero")) {
                    g_jumped = true;
                    if (Same(nm + 3, g_scene)) { Logging.Log("[testlevel] start: the game asked for %s - the test level itself", nm); }
                    else {
                        *reinterpret_cast<u8**>(mgr + 0x78) = nullptr;
                        char16_t w[64]; int n = 0; for (; g_scene[n] && n < 63; n++) w[n] = static_cast<char16_t>(g_scene[n]); w[n] = 0;
                        struct FStr { const char16_t* data; s32 num, max; } fs{w, n + 1, n + 1};
                        typedef bool (*JumpFn)(void* mgr, FStr* name, u32 flag);
                        bool ok = reinterpret_cast<JumpFn>(exl::util::modules::GetTargetOffset(kSceneJumpFromStr))(mgr, &fs, 1);
                        Logging.Log("[testlevel] start: the game asked for %s - %s instead: %s", nm, g_scene, ok ? "asked" : "NOT FOUND (is the level in this mod?)");
                        if (!ok) *reinterpret_cast<u8**>(mgr + 0x78) = req;          // the game's own level then
                        return;
                    }
                }
            }
        }
        Orig(mgr);
    }
};
HOOK_DEFINE_TRAMPOLINE(PadFull) { static void Callback(NpadAny* o, const u32& id) { Orig(o, id); Pad(o); } };
HOOK_DEFINE_TRAMPOLINE(PadDual) { static void Callback(NpadAny* o, const u32& id) { Orig(o, id); Pad(o); } };
HOOK_DEFINE_TRAMPOLINE(PadHand) { static void Callback(NpadAny* o, const u32& id) { Orig(o, id); Pad(o); } };

HOOK_DEFINE_TRAMPOLINE(GameModeTick) {
    static void Callback(void* gm, float dt) { Orig(gm, dt); g_gm = gm; g_dt = dt; Tick(); }
};

extern "C" __attribute__((used)) const char kCredit_x_test_level[] = "Pikmin 4: Test level mod by Piook8, Applesaus88 and K";
extern "C" __attribute__((used)) const char kCreditAgain_x_test_level[] = "Pikmin 4: Test level mod by Piook8, Applesaus88 and K";
__attribute__((used)) const unsigned char kCreditKey[] = {0xf5, 0xc5, 0xd8, 0xd7, 0xa8, 0xa6, 0xef, 0xe2, 0xe7, 0xc4, 0xbf, 0x97, 0x8a, 0x74, 0x27, 0x62, 0x70, 0x6a, 0x46, 0x46, 0x11, 0x55, 0x50, 0x22, 0x6d, 0x36, 0x22, 0x42, 0x39, 0x19, 0x18, 0x11, 0xee, 0xb4, 0xbf, 0xba, 0xe0, 0xd8, 0xdf, 0xda, 0xd8, 0xb7, 0xaa, 0xa7, 0xaa, 0xd8, 0xdf, 0xce, 0x94, 0x92, 0x67, 0x2a, 0x5a};
bool CreditsIntact() {
    const volatile char* a = kCredit_x_test_level; const volatile char* b = kCreditAgain_x_test_level; const volatile unsigned char* k = kCreditKey;
    unsigned n = sizeof(kCreditKey);
    for (unsigned i = 0; i < n; i++) {
        char c = static_cast<char>(k[i] ^ static_cast<unsigned char>(0xA5 + 7 * i));
        if (a[i] != c || b[i] != c) return false;
    }
    return a[n] == 0 && b[n] == 0;
}
// the files of the test (rom:/testlevel/level.txt, rom:/testlevel/save/files.txt): read once the game's file system is up - at its first
// save mount or frame tick (a try that finds no file is repeated on every call, up to 600 calls - about 10 s of frames - then given up)
bool g_ensured = false; int g_ensureTries = 0;
void Ensure() {
    if (g_ensured) return;
    g_have = ReadLevel();
    if (!g_have) {
        if (++g_ensureTries >= 600) { g_ensured = true; Logging.Log("[testlevel] no rom:/testlevel/level.txt: nothing to do"); }
        return;
    }
    g_ensured = true;
    { int i = 0; const char* p = "Test: "; for (; *p; p++) s_label[i++] = *p; const char* t = g_title[0] ? g_title : g_scene; for (; *t && i < 90; t++) s_label[i++] = *t; s_label[i] = 0; }
    {   // the test save E: only with a template in the mod
        ::nn::fs::FileHandle th;
        if (::nn::fs::OpenFile(&th, "rom:/testlevel/save/files.txt", ::nn::fs::OpenMode_Read) == 0) { ::nn::fs::CloseFile(th); g_saveE = true; }
    }
    Logging.Log("[testlevel] level %s (\"%s\"), read after %d tries", g_scene, g_title, g_ensureTries + 1);
    if (g_saveE) Logging.Log("[testlevel] save E: on - every save of the game goes to save:/E (wiped from the template at the first save mount)");
    if (g_tools) Logging.Log("[tools] on: hold L + R and press Minus in a level (teleport %s)", t_locOk ? "ok" : "OFF - other code at 0x5096910");
    Logging.Log("[testlevel] installed: the game starts save E by itself (no title, no file screen); first level becomes %s", g_scene);
}

}  // namespace

void Install(void* x0, void* x1) {
    if (!CreditsIntact()) return;
    Logging.Log("[testlevel] %s", kCredit_x_test_level);
    // (2026-12-07 crash: reading rom:/testlevel/level.txt HERE crashed in nn::fs MountTable::Find - this runs at module start, before the game
    // has set up its file system.) Here only the game code is checked and the hooks go in (each does nothing until its switch is set);
    // level.txt and the save template are read by Ensure() at the game's first save mount (or its first frame tick), like new-levels.cpp.
    const u32* tick = reinterpret_cast<const u32*>(exl::util::modules::GetTargetOffset(kGameModeTick));
    const u32* jump = reinterpret_cast<const u32*>(exl::util::modules::GetTargetOffset(kSceneJumpFromStr));
    bool hooked = (tick[0] & 0xfc000000u) == 0x14000000u || (tick[0] == 0x58000051u && tick[1] == 0xd61f0220u);
    bool tickOk = (tick[0] == 0xd10143ffu && tick[1] == 0xfd000be8u) || (hooked && tick[2] == 0xa90257f6u && tick[3] == 0xa9034ff4u) || (hooked && tick[3] == 0xa9034ff4u);
    bool jumpOk = jump[0] == 0xd100c3ffu && jump[1] == 0xa9014ff4u;
    Logging.Log("[testlevel] game functions: tick %d%s, scene jump %d", tickOk, hooked ? " (chained after another mod)" : "", jumpOk);
    if (!tickOk || !jumpOk) { Logging.Log("[testlevel] NOT installed: a game function differs (other game version?)"); return; }

    GameModeTick::InstallAtOffset(kGameModeTick);
    {
        const u32* w = reinterpret_cast<const u32*>(exl::util::modules::GetTargetOffset(kTitleFlowTick));
        if (w[0] == 0xd10643ff && w[1] == 0xfd0093e8 && w[2] == 0xa9136ffc && w[3] == 0xa91467fa) TitleFlowTick::InstallAtOffset(kTitleFlowTick);
        else { b_done = true; Logging.Log("[testlevel] boot: FAILED - the title flow code differs (other game version?), no instant start"); }
    }
    FsOpenFile::InstallAtPtr(reinterpret_cast<uintptr_t>(&_ZN2nn2fs8OpenFileEPNS0_10FileHandleEPKci));
    FsCreateFile::InstallAtPtr(reinterpret_cast<uintptr_t>(&_ZN2nn2fs10CreateFileEPKcl));
    FsDeleteFile::InstallAtPtr(reinterpret_cast<uintptr_t>(&_ZN2nn2fs10DeleteFileEPKc));
    FsRenameFile::InstallAtPtr(reinterpret_cast<uintptr_t>(&_ZN2nn2fs10RenameFileEPKcS2_));
    FsEntryType::InstallAtPtr(reinterpret_cast<uintptr_t>(&_ZN2nn2fs12GetEntryTypeEPNS0_18DirectoryEntryTypeEPKc));
    FsOpenDir::InstallAtPtr(reinterpret_cast<uintptr_t>(&_ZN2nn2fs13OpenDirectoryEPNS0_15DirectoryHandleEPKci));
    FsCreateDir::InstallAtPtr(reinterpret_cast<uintptr_t>(&_ZN2nn2fs15CreateDirectoryEPKc));
    FsDeleteDir::InstallAtPtr(reinterpret_cast<uintptr_t>(&_ZN2nn2fs15DeleteDirectoryEPKc));
    FsDeleteDirRec::InstallAtPtr(reinterpret_cast<uintptr_t>(&_ZN2nn2fs26DeleteDirectoryRecursivelyEPKc));
    MountSave::InstallAtPtr(reinterpret_cast<uintptr_t>(&_ZN2nn2fs13MountSaveDataEPKcRKNS_7account3UidE));
    PadFull::InstallAtPtr(reinterpret_cast<uintptr_t>(&_ZN2nn3hid12GetNpadStateEPNS0_16NpadFullKeyStateERKj));
    PadDual::InstallAtPtr(reinterpret_cast<uintptr_t>(&_ZN2nn3hid12GetNpadStateEPNS0_16NpadJoyDualStateERKj));
    PadHand::InstallAtPtr(reinterpret_cast<uintptr_t>(&_ZN2nn3hid12GetNpadStateEPNS0_17NpadHandheldStateERKj));
    // building in the test save (2026-12-06, user: edited bridges could not be built): the game's "can build" check (module 0x180ea80,
    // build-unlock.cpp) says no until the story quest Unlock_BuildGimmick and, in New Game+, until 3 castaways are rescued - the test save is
    // made from save C (New Game+, day 2). It returns true here; raw material is still needed and used as in the game. (This extra is only
    // in Test this level builds, so it is set at start, with the other code changes.)
    {
        const u32* w = reinterpret_cast<const u32*>(exl::util::modules::GetTargetOffset(0x180ea80));
        if (w[0] == 0xf81c0ff7 && w[1] == 0xa90157f6) {
            exl::patch::CodePatcher(0x180ea80).Write<u32>(0x52800020);
            exl::patch::CodePatcher(0x180ea84).Write<u32>(0xd65f03c0);
            Logging.Log("[testlevel] building allowed from the start (the story / New Game+ build lock is off)");
        } else if (w[0] == 0x52800020 && w[1] == 0xd65f03c0) Logging.Log("[testlevel] building allowed from the start (the lock was already off)");
        else Logging.Log("[testlevel] build lock NOT changed (other code at 0x180ea80: %08x %08x)", w[0], w[1]);
    }
    if (uec::HookOk(kSceneApply, {0xd103c3ff, 0xa9096ffc, 0xa90a67fa, 0xa90b5ff8})) { SceneSwap::InstallAtOffset(kSceneApply); g_swapHook = true; }
    Logging.Log("[testlevel] start: %s", g_swapHook ? "the save's first level is swapped for the test level (scene hook in)" : "scene hook NOT in (other code there): the jump runs 8 s after the save's level is up");
    t_locOk = uec::HookOk(kSetLocation, {0xd10303ff, 0xa90b7bfd, 0x9102c3fd, 0xf9409800});      // AActor::K2_SetActorLocation's body (1.1.1)
    Logging.Log("[testlevel] hooks in; the level file is read at the first save mount");
}



}  // namespace x_test_level

// ===== New levels (new-levels.cpp) =====
namespace x_new_levels {




/*
 * Pikmin 4 v1.1.1 code extra "new-levels" of the map editor (user 2026-11-30: "make it so that players can make a new level ... a duplicate
 * from an old level or just an empty plane" + "in the world area I can connect a warp to the new level").
 *
 * Why code is needed: the game finds a level by its scene name ("SD_" + the portal's level name, e.g. SD_Cave900_F00) in ONE list,
 * GameSceneMgr.GameSceneLib, which it fills once from the cooked asset registry (UObjectLibrary over every GameSceneData asset:
 * LoadGameSceneLibrary, Ghidra 0x2045030; FindGameScene 0x2044a50 fills mgr+0x90 from it on its first call, flag mgr+0xa0). A mod's new
 * scene files are not in that registry, so a warp to them finds nothing. This extra adds them to the list right after the game builds it.
 *
 * Which scenes: the editor writes one text file per hack, rom:/newlevels/<mod>.txt, one scene object path per line, e.g.
 *   /Game/Carrot4/GameScene/Game/Cave/CaveArea900/SD_Cave900.SD_Cave900
 *   /Game/Carrot4/GameScene/Game/Cave/CaveArea900/Cave900/SD_Cave900_F00.SD_Cave900_F00
 * Every .txt in rom:/newlevels/ is read (several hacks side by side: the emulator / Atmosphere merges their romfs folders).
 *
 * Game code (1.1.1 module offsets), each checked by its first instructions - if anything differs NOTHING is installed:
 *   0x1f45030  LoadGameSceneLibrary (static): returns TArray<UGameSceneData*> through x8 (the caller's memory, like every UE TArray)
 *   apex_sigs: StaticLoadObject (0x39b9b30), MakeNode -> GMalloc (vtable [5] Realloc, [7] Free)
 *
 * Log lines (one start of the game proves it): "[newlevels] installed", "[newlevels] list file <name>: <n> scene(s)",
 * "[newlevels] level list: <game> game scenes + <k> new", "[newlevels] added SD_..." / "[newlevels] NOT FOUND <path>". GAME-untested.
 */
typedef uint8_t u8; typedef uint16_t u16; typedef uint32_t u32; typedef uint64_t u64; typedef int32_t s32; typedef int64_t s64;

extern "C" Result _ZN2nn2fs8ReadFileEPmNS0_10FileHandleElPvm(ulong* bytesRead, ::nn::fs::FileHandle handle, long position, void* buffer, ulong size);

namespace {
int StrCmp(const char* a, const char* b) { while (*a && *a == *b) { a++; b++; } return static_cast<unsigned char>(*a) - static_cast<unsigned char>(*b); }
bool Ends(const char* s, const char* e) { int a = 0, b = 0; while (s[a]) a++; while (e[b]) b++; if (b > a) return false; return !StrCmp(s + a - b, e); }

constexpr uintptr_t kLoadLib = 0x1f45030;
constexpr u32 kLoadLibWords[8] = {0xd10383ffu, 0xa9086ffcu, 0xa90967fau, 0xa90a5ff8u, 0xa90b57f6u, 0xa90c4ff4u, 0xa90d7bfdu, 0x910343fdu};
constexpr u32 LOAD_NoWarn = 0x2, LOAD_Quiet = 0x2000;
constexpr int kMaxScenes = 128;
constexpr int kPathLen = 200;

typedef void* (*StaticLoadObjectFn)(void* cls, void* outer, const char16_t* name, const char16_t* file, u32 flags, void* sandbox, bool reconcile, void* inst);
StaticLoadObjectFn g_load = nullptr; void** g_gmalloc = nullptr;
int g_logs = 0;
#define NL_LOG(...) do { if (g_logs < 400) { g_logs++; Logging.Log(__VA_ARGS__); } } while (0)

bool Match(const u32* p, const u32* w, int n) { for (int i = 0; i < n; i++) if (p[i] != w[i]) return false; return true; }
const u32* At111(uintptr_t off) { return reinterpret_cast<const u32*>(exl::util::modules::GetTargetOffset(off)); }
void* SigAt(apex_sigs::Id id) {
    const apex_sigs::Sig& s = apex_sigs::kSigs[id];
    const u32* p = At111(s.hint);
    for (int i = 0; i < s.n; i++) if ((p[i] & s.masks[i]) != s.words[i]) return nullptr;
    return const_cast<u32*>(p);
}
void** FindGMalloc() {                       // p3-portals.cpp: GMalloc from MakeNode's adrp/ldr pair, checked against the 1.1.1 address
    const apex_sigs::DataRef* d = nullptr;
    for (const auto& x : apex_sigs::kData) if (!StrCmp(x.name, "GMalloc")) d = &x;
    if (!d) return nullptr;
    const u32* f = static_cast<const u32*>(SigAt(static_cast<apex_sigs::Id>(d->sig)));
    if (!f) return nullptr;
    u32 w = f[d->adrp];
    if ((w & 0x9f000000) != 0x90000000) return nullptr;
    s64 imm = ((w >> 5) & 0x7ffff) << 2 | ((w >> 29) & 3);
    if (imm & (1 << 20)) imm -= (1 << 21);
    u64 pc = reinterpret_cast<u64>(f + d->adrp);
    u64 page = (pc & ~0xfffull) + (static_cast<u64>(imm) << 12);
    u32 w2 = f[d->adrp + d->k];
    u64 low = d->kind == 0 ? ((w2 >> 10) & 0xfff) : (((w2 >> 10) & 0xfff) << ((w2 >> 30) & 3));
    uintptr_t addr = page + low;
    if (addr != exl::util::modules::GetTargetOffset(d->expect - 0x100000)) return nullptr;
    return reinterpret_cast<void**>(addr);
}
void* Realloc(void* p, u64 size) {
    void* gm = g_gmalloc ? *g_gmalloc : nullptr; if (!gm) return nullptr;
    typedef void* (*ReallocFn)(void*, void*, u64, u32);
    return reinterpret_cast<ReallocFn*>(*reinterpret_cast<void**>(gm))[5](gm, p, size, 0);
}

// ---- the list files
char g_paths[kMaxScenes][kPathLen];
int g_n = 0;
char g_file[32 * 1024];
::nn::fs::DirectoryEntry g_dir[16];

bool ReadText(const char* path, char* buf, int cap) {
    ::nn::fs::FileHandle fh;
    if (::nn::fs::OpenFile(&fh, path, ::nn::fs::OpenMode_Read) != 0) return false;
    s64 size = 0; ulong got = 0;
    bool ok = ::nn::fs::GetFileSize(&size, fh) == 0 && size > 0 && size < cap && _ZN2nn2fs8ReadFileEPmNS0_10FileHandleElPvm(&got, fh, 0, buf, static_cast<ulong>(size)) == 0;
    ::nn::fs::CloseFile(fh);
    if (ok) buf[got] = 0;
    return ok;
}
void TakeFile(const char* name) {
    char path[400] = "rom:/newlevels/"; int n = 15;
    for (int i = 0; name[i] && n < 390; i++) path[n++] = name[i];
    path[n] = 0;
    if (!ReadText(path, g_file, sizeof(g_file))) { NL_LOG("[newlevels] could not read %s", path); return; }
    int k = 0;
    for (const char* s = g_file; *s;) {
        const char* e = s; while (*e && *e != '\n' && *e != '\r') e++;
        if (e - s > 6 && e - s < kPathLen - 1 && s[0] == '/' && g_n < kMaxScenes) {
            bool dup = false;
            for (int i = 0; i < g_n && !dup; i++) { int j = 0; while (j < e - s && g_paths[i][j] == s[j]) j++; dup = j == e - s && g_paths[i][j] == 0; }
            if (!dup) { int j = 0; for (; j < e - s; j++) g_paths[g_n][j] = s[j]; g_paths[g_n][j] = 0; g_n++; k++; }
        }
        s = e; while (*s == '\n' || *s == '\r') s++;
    }
    NL_LOG("[newlevels] list file %s: %d scene(s)", name, k);
}
void ReadLists() {
    g_n = 0;
    ::nn::fs::DirectoryHandle dh;
    if (::nn::fs::OpenDirectory(&dh, "rom:/newlevels", ::nn::fs::OpenDirectoryMode_File) != 0) {
        NL_LOG("[newlevels] no rom:/newlevels folder: no new levels in the enabled mods");
        return;
    }
    for (;;) {
        s64 got = 0;
        if (::nn::fs::ReadDirectory(&got, g_dir, dh, 16) != 0 || got <= 0) break;
        for (s64 i = 0; i < got; i++) {
            g_dir[i].m_Name[::nn::fs::MaxDirectoryEntryNameSize] = 0;
            if (Ends(g_dir[i].m_Name, ".txt")) TakeFile(g_dir[i].m_Name);
        }
        if (got < 16) break;
    }
    ::nn::fs::CloseDirectory(dh);
}

// TArray<UGameSceneData*> as the game returns it: a user destructor makes the compiler pass it through x8 like the game does (an
// aggregate of 16 bytes would come back in x0/x1). The destructor frees nothing: the caller owns the memory.
struct SceneArr {
    void** data; s32 num, max;
    SceneArr() : data(nullptr), num(0), max(0) {}
    SceneArr(const SceneArr& o) : data(o.data), num(o.num), max(o.max) {}
    ~SceneArr() {}
};

bool g_listed = false;
void AddNew(SceneArr& a) {
    if (!g_listed) { ReadLists(); g_listed = true; }
    if (g_n == 0) return;
    if (a.num <= 0 || !a.data || !a.data[0]) { NL_LOG("[newlevels] the game's level list is empty: nothing added"); return; }
    void* cls = *reinterpret_cast<void**>(static_cast<u8*>(a.data[0]) + 0x10);      // UObject::ClassPrivate = UGameSceneData
    int game = a.num, added = 0;
    for (int i = 0; i < g_n; i++) {
        char16_t w[kPathLen];
        int j = 0; for (; g_paths[i][j] && j < kPathLen - 1; j++) w[j] = static_cast<char16_t>(static_cast<u8>(g_paths[i][j]));
        w[j] = 0;
        void* o = g_load(cls, nullptr, w, nullptr, LOAD_NoWarn | LOAD_Quiet, nullptr, true, nullptr);
        if (!o) { NL_LOG("[newlevels] NOT FOUND %s", g_paths[i]); continue; }
        bool have = false;
        for (int k = 0; k < a.num && !have; k++) have = a.data[k] == o;
        if (have) continue;
        if (a.num >= a.max) {
            int nm = a.num + 16;
            void** d = static_cast<void**>(Realloc(a.data, static_cast<u64>(nm) * 8));
            if (!d) { NL_LOG("[newlevels] out of memory growing the level list"); break; }
            a.data = d; a.max = nm;
        }
        a.data[a.num++] = o;
        added++;
        const char* nm = g_paths[i]; for (const char* p = g_paths[i]; *p; p++) if (*p == '.') nm = p + 1;
        NL_LOG("[newlevels] added %s", nm);
    }
    NL_LOG("[newlevels] level list: %d game scenes + %d new", game, added);
}

HOOK_DEFINE_TRAMPOLINE(LoadLib) {
    static SceneArr Callback() {
        SceneArr r = Orig();
        AddNew(r);
        return r;
    }
};

extern "C" __attribute__((used)) const char kCredit_x_new_levels[] = "Pikmin 4: New levels mod by Piook8, Applesaus88 and K";
extern "C" __attribute__((used)) const char kCreditAgain_x_new_levels[] = "Pikmin 4: New levels mod by Piook8, Applesaus88 and K";
__attribute__((used)) const unsigned char kCreditKey[] = {0xf5, 0xc5, 0xd8, 0xd7, 0xa8, 0xa6, 0xef, 0xe2, 0xe7, 0xc4, 0xa5, 0x97, 0x8e, 0x20, 0x6b, 0x6b, 0x63, 0x79, 0x4f, 0x59, 0x11, 0x55, 0x50, 0x22, 0x6d, 0x36, 0x22, 0x42, 0x39, 0x19, 0x18, 0x11, 0xee, 0xb4, 0xbf, 0xba, 0xe0, 0xd8, 0xdf, 0xda, 0xd8, 0xb7, 0xaa, 0xa7, 0xaa, 0xd8, 0xdf, 0xce, 0x94, 0x92, 0x67, 0x2a, 0x5a};
bool CreditsIntact() {
    const volatile char* a = kCredit_x_new_levels; const volatile char* b = kCreditAgain_x_new_levels; const volatile unsigned char* k = kCreditKey;
    unsigned n = sizeof(kCreditKey);
    for (unsigned i = 0; i < n; i++) {
        char c = static_cast<char>(k[i] ^ static_cast<unsigned char>(0xA5 + 7 * i));
        if (a[i] != c || b[i] != c) return false;
    }
    return a[n] == 0 && b[n] == 0;
}
}  // namespace

void Install(void* x0, void* x1) {
    if (!CreditsIntact()) return;
    Logging.Log("[newlevels] %s", kCredit_x_new_levels);
    g_load = reinterpret_cast<StaticLoadObjectFn>(SigAt(apex_sigs::StaticLoadObject));
    g_gmalloc = FindGMalloc();
    const u32* lib = At111(kLoadLib);
    bool hooked = (lib[0] & 0xfc000000u) == 0x14000000u || (lib[0] == 0x58000051u && lib[1] == 0xd61f0220u);
    bool libOk = Match(lib, kLoadLibWords, 8) || (hooked && Match(lib + 2, kLoadLibWords + 2, 6));
    Logging.Log("[newlevels] game functions: load %d allocator %d level list %d%s", g_load != nullptr, g_gmalloc != nullptr, libOk,
                hooked ? " (already hooked by another mod: chained)" : "");
    if (!g_load || !g_gmalloc || !libOk) {
        Logging.Log("[newlevels] NOT installed: a game function differs (other game version?)");
        return;
    }

    LoadLib::InstallAtOffset(kLoadLib);
    Logging.Log("[newlevels] installed: new levels of the enabled mods join the game's level list");
}



}  // namespace x_new_levels

// ===== Building lock off (build-lock-off.cpp) =====
namespace x_build_lock_off {


/*
 * Pikmin 4 v1.1.1 code extra "build-lock-off" (user 2026-12-06: "Always ship the game with the building lock off as an option").
 * Only the building lock: Pikmin may build bridges / walls / slopes from the start of every save. Raw material is still needed and
 * used as normal; build speed and Oatchi's skills are untouched (that is the separate build-unlock extra).
 *
 * The "can build" check is FUN_0190ea80 (module 0x180ea80): the build object AI and the Pikmin AI ask it before building. It returns
 * false while the quest ActionLock_BuildGimmick runs (first game, until Unlock_BuildGimmick after a story quest) and in New Game+ while
 * fewer than 3 castaways are rescued (save +0x9b8 RescuerNum). Patch: it returns true straight away (mov w0, #1; ret).
 * Both original words are checked first; already patched (build-unlock or the test save also on) counts as done.
 */
constexpr uintptr_t kCanBuild = 0x180ea80;

// Credits: twice in plain form and once scrambled (byte i ^ (0xA5 + 7 i)); nothing is installed unless all three match.
extern "C" __attribute__((used)) const char kCredit_x_build_lock_off[] = "Pikmin 4: Building lock off by Piook8, Applesaus88 and K";
extern "C" __attribute__((used)) const char kCreditAgain_x_build_lock_off[] = "Pikmin 4: Building lock off by Piook8, Applesaus88 and K";
namespace {
__attribute__((used)) const unsigned char kCreditKey[] = {0xf5, 0xc5, 0xd8, 0xd7, 0xa8, 0xa6, 0xef, 0xe2, 0xe7, 0xc4, 0xa9, 0x87, 0x90, 0x6c, 0x63, 0x67, 0x7b, 0x7b, 0x03, 0x46, 0x5e, 0x5b, 0x54, 0x66, 0x22, 0x32, 0x3d, 0x42, 0x0b, 0x09, 0x57, 0x2e, 0xec, 0xe3, 0xfc, 0xf1, 0x99, 0x84, 0x8f, 0xf7, 0xcd, 0xb4, 0xa7, 0xb7, 0xaa, 0x81, 0x92, 0x9d, 0xcd, 0xc4, 0x23, 0x6b, 0x7f, 0x7c, 0x3f, 0x6d};
bool CreditsIntact() {
    const volatile char* a = kCredit_x_build_lock_off;
    const volatile char* b = kCreditAgain_x_build_lock_off;
    const volatile unsigned char* k = kCreditKey;
    unsigned n = sizeof(kCreditKey);
    for (unsigned i = 0; i < n; i++) {
        char c = static_cast<char>(k[i] ^ static_cast<unsigned char>(0xA5 + 7 * i));
        if (a[i] != c || b[i] != c) return false;
    }
    return a[n] == 0 && b[n] == 0;
}
}  // namespace

void Install(void* x0, void* x1) {
    if (!CreditsIntact()) return;
    Logging.Log("[buildlock] %s", kCredit_x_build_lock_off);

    const u32* w = reinterpret_cast<const u32*>(exl::util::modules::GetTargetOffset(kCanBuild));
    if (w[0] == 0x52800020 && w[1] == 0xd65f03c0) {
        Logging.Log("[buildlock] installed: building allowed from the start (the lock was already off)");
    } else if (w[0] == 0xf81c0ff7 && w[1] == 0xa90157f6) {
        exl::patch::CodePatcher(kCanBuild).Write<u32>(0x52800020);
        exl::patch::CodePatcher(kCanBuild + 4).Write<u32>(0xd65f03c0);
        Logging.Log("[buildlock] installed: building allowed from the start (story / New Game+ building lock off)");
    } else {
        Logging.Log("[buildlock] NOT installed: other code at 0x180ea80 (%08x %08x, other game version?)", w[0], w[1]);
    }
}



}  // namespace x_build_lock_off


extern "C" void exl_main(void* x0, void* x1) {
    { const volatile char* mw = kMadeWith; if (!mw[0]) return; }     // read at run time: the line stays in every build
    Logging.Log("[OnionWorks] %s", kMadeWith);
    exl::hook::Initialize();
    if (kP4Extras[9 + 0]) x_no_type_limit::Install(x0, x1);     // no-type-limit
    if (kP4Extras[9 + 1]) x_pikmin100::Install(x0, x1);     // pikmin100
    if (kP4Extras[9 + 2]) x_raw_material_100::Install(x0, x1);     // raw-material-100
    if (kP4Extras[9 + 3]) x_build_unlock::Install(x0, x1);     // build-unlock
    if (kP4Extras[9 + 4]) x_gear_items::Install(x0, x1);     // gear-items
    if (kP4Extras[9 + 5]) x_aim_fix::Install(x0, x1);     // aim-fix
    if (kP4Extras[9 + 6]) x_unlock_npcs::Install(x0, x1);     // unlock-npcs
    if (kP4Extras[9 + 7]) x_test_level::Install(x0, x1);     // test-level
    if (kP4Extras[9 + 8]) x_new_levels::Install(x0, x1);     // new-levels
    if (kP4Extras[9 + 9]) x_build_lock_off::Install(x0, x1);     // build-lock-off
}

extern "C" NORETURN void exl_exception_entry() {
    EXL_ABORT("");
}
