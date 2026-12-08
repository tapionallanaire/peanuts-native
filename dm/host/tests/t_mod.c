// Mod libraries (hle_mod.c, dm_mod.h) against the CTGP mod library built for this machine (DM_MOD_LIBS=<its path>, the Makefile builds it from dm/mods/ctgp):
// a run whose modules name none of its gates (any other game) opens nothing and every hook gives the host's own answer; a run that names a gate no library
// lists opens nothing either; a run that names its gates opens it once, its gates registered by name and number (a gate a part of the host serves stays the
// host's) and its hooks then answer.
#include "../dm_mod.h"
#include <assert.h>
#include <dlfcn.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>

enum { OBS_UE_REGION = 26, OBS_SEAD_RATE = 27, OBS_MAX = 37 };   // dm.h's (which brings the platform's headers)
void dm_mod_load(void);   // hle_mod.c, as dm.h declares them
const char *dm_mod_rom_redirect(const char *rest);
void dm_mod_save_commit_extra(const char *name, const char *work_dir);
int dm_mod_save_hidden(const char *file);
int gate_obs_max(void) { return OBS_MAX; }
uint8_t *dm_module_base(const char *name, uint64_t *size) { (void)name; if (size) *size = 0; return NULL; }
static int present[OBS_MAX]; static void (*attached[OBS_MAX])(uint64_t *, int);
int gate_obs_present(int id) { return id > 0 && id < OBS_MAX && present[id]; }
int gate_obs_attached(int id) { return id > 0 && id < OBS_MAX && attached[id]; }
void gate_obs_set(int id, void (*fn)(uint64_t *, int)) { assert(id > 0 && id < OBS_MAX); attached[id] = fn; }
uint64_t dm_guest_x18(void) { return 0; }
void dm_pad_raw(uint32_t *npad, uint64_t *buttons, int32_t axes[4]) { (void)npad; (void)axes; if (buttons) *buttons = 0; }
int dm_aoc_usable(int index) { (void)index; return 0; }
static void builtin(uint64_t *regs, int param) { (void)regs; (void)param; }

static int is_open(const char *path) { void *h = dlopen(path, RTLD_NOW | RTLD_NOLOAD); if (h) dlclose(h); return h != NULL; }
static void host_answers(const char *dir) {   // the host's own answers: nothing redirected, nothing hidden, nothing written into a save
    assert(!dm_mod_rom_redirect("UI/EUen/message.sarc") && !dm_mod_rom_redirect("/Audio/Resource/Stream/pBGM_WU_OCEAN_N.bfstm"));
    assert(!dm_mod_save_hidden("peanuts_extra_cups.bin") && !dm_mod_save_hidden("sg109.dat") && !dm_mod_save_hidden("userdata.dat"));
    dm_mod_save_commit_extra("UserSave", dir);
    char p[700]; snprintf(p, sizeof p, "%s/peanuts_extra_cups.bin", dir); assert(access(p, F_OK) != 0);
}

int main(void) {
    const char *lib = getenv("DM_MOD_LIBS");
    assert(lib && *lib);
    char dir[512]; snprintf(dir, sizeof dir, "%s/t_mod.XXXXXX", getenv("TMPDIR") ? getenv("TMPDIR") : "/tmp"); assert(mkdtemp(dir));
    // another game: its modules name none of the library's gates (a gate a part of the host serves is no reason either)
    present[OBS_SEAD_RATE] = 1; attached[OBS_SEAD_RATE] = builtin;
    dm_mod_load(); assert(!is_open(lib)); host_answers(dir);
    // a gate nothing serves that the library does not list: still nothing opened
    present[OBS_UE_REGION] = 1;
    dm_mod_load(); assert(!is_open(lib) && !attached[35] && !attached[36]); host_answers(dir);
    present[OBS_UE_REGION] = 0;
    // the library's two gates (35 and 36, peanuts/obs-gates.tsv), the first already served by a part of the host: that one stays the host's
    present[35] = present[36] = 1; attached[35] = builtin;
    dm_mod_load();
    assert(is_open(lib) && attached[35] == builtin && attached[36] && attached[36] != builtin);
    assert(dm_mod_save_hidden("peanuts_extra_cups.bin") && !dm_mod_save_hidden("userdata.dat"));   // its hooks answer now
    assert(!dm_mod_rom_redirect("UI/EUen/message.sarc"));   // no extra track raced: the path as asked
    dm_mod_save_commit_extra("UserSave", dir);   // no cups table: nothing of its own to write
    char p[700]; snprintf(p, sizeof p, "%s/peanuts_extra_cups.bin", dir); assert(access(p, F_OK) != 0);
    // its init refuses a host table of another ABI
    void *h = dlopen(lib, RTLD_NOW | RTLD_NOLOAD); assert(h);
    dm_mod_init_t init = (dm_mod_init_t)dlsym(h, DM_MOD_INIT); const int *gates = dlsym(h, DM_MOD_GATES);
    assert(init && gates && gates[0] == 35 && gates[1] == 36 && !gates[2]);
    dm_mod_host_t other = {.abi = DM_MOD_ABI + 1, .size = sizeof other}; assert(init(&other) < 0);
    dlclose(h); rmdir(dir);
    puts("t_mod: ok");
    return 0;
}
