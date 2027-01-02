// settings_window.m - the window "Global Settings" of a patched HX Edit (tools/hxedit_settings.py builds it into the copy).
//
// HX Edit loads this library with its program. It adds the item "Global Settings..." to HX Edit's menu and talks to the unit through
// HX Edit's own connection, with commands of the unit's editor service HX Edit has functions for but no window:
//   0x55                       all settings: MessagePack {store: [{ID: value}, ...]}
//   0x19 {0x76: ID, 0x77: v}   sets one setting at once; an error changes nothing
// Every setting goes with 0x19, in the type the unit gave it; a restore sends those that differ, one after the other. There is a command
// for all of them at once (0x56), but the unit then applies about 140 settings in one go, and an HX Stomp hung in that until it was
// switched off. HXtra's virtual settings on the HX Stomp are bits of a record the stock 0x19 refuses: HXtra's engine takes it
// (virt_one in src/m4/virtual_settings.s). Each write is read back and every other record compared with before.
//
// The names of HXtra's seven instruments have a command of their own (src/m4/inst_names_usb.inc), as neither unit keeps them where 0x19
// reaches; its number is in the catalog, which has it only from an image with the command.
//
// HX Edit's functions are found by name in its program's symbol table, in either code. Without one of them there is no menu item.
// The settings' names and values are in hxtra_settings.json, from the image the copy was made for.
#import <Cocoa/Cocoa.h>
#import <mach-o/dyld.h>
#import <mach-o/loader.h>
#import <mach-o/nlist.h>
#import <objc/runtime.h>

// ---------------------------------------------------------------- HX Edit's side

typedef struct { int type; int pad; void *p; } Variant;             // L6Variant: 9 empty, 10..14 objects behind p
typedef struct { void **vtable; void *flag, *capacity; uint8_t *data; void *allocated; size_t length; } Buffer;    // L6Buffer
enum { EMPTY = 9, STRING = 10, ARRAY = 12, DICT = 13, BUFFER = 14 };
typedef struct AppNode { void *vtable; uint32_t handle; void *app; struct AppNode *left, *right; } AppNode;    // L6Dictionary's tree
typedef struct { void *vtable; AppNode *root; } SuperApp;           // HX Edit has a window for each connected unit: handle -> its app
enum { APPS_MUTEX = 0x10, LIBRARIAN_SERVICE = 0x260, SERVICE_MUTEX = 0x10, SERVICE_DEVICE = 0x30, SERVICE_DISPATCHER = 0x58, EDITOR = 6 };
enum { ERR_SYMBOLS = -20001, ERR_OFFLINE, ERR_DEVICE, ERR_ANSWER, ERR_OLD, ERR_START = -116, ERR_REFUSED = -21 };

static struct {
    void *(*librarian)(SuperApp *apps, uint32_t handle);            // NULL until the unit's window is ready
    void (*lock)(void *mutex);
    bool (*connected)(void *librarian);
    bool (*native)(void *service);
    bool (*online)(void *service, bool lock);                       // true: the service's mutex is held
    void (*unlock)(void *mutex);
    int (*dispatch)(void *dispatcher, uint16_t service, uint8_t command, const Variant *params, Variant *result);
    size_t (*deserialize)(const void *data, size_t length, Variant *out, bool);
} hx;

static const struct { const char *name; void **slot; } NAMES[] = {
    {"__ZN10HXSuperApp8getEdLibEj", (void **)&hx.librarian},
    {"__ZN7L6Mutex4lockEv", (void **)&hx.lock},
    {"__ZNK20HelixEditorLibrarian11isConnectedEv", (void **)&hx.connected},
    {"__ZNK16HelixServiceBase8isNativeEv", (void **)&hx.native},
    {"__ZN16HelixServiceBase15isServiceOnlineEb", (void **)&hx.online},
    {"__ZN7L6Mutex6unlockEv", (void **)&hx.unlock},
    {"__ZN18HelixCmdDispatcher15DispatchCommandEthRK9L6VariantRS0_", (void **)&hx.dispatch},
    {"__ZN16MsgPackL6Variant11DeserializeEPKvmR9L6Variantb", (void **)&hx.deserialize},
};
enum { NAME_COUNT = sizeof NAMES / sizeof *NAMES };

// The address of a symbol of HX Edit's program, a local one too, or NULL
static void *symbol(const char *name) {
    const struct mach_header_64 *mh = (const void *)_dyld_get_image_header(0);
    intptr_t slide = _dyld_get_image_vmaddr_slide(0);
    const struct load_command *lc = (const void *)(mh + 1);
    const struct symtab_command *st = NULL;
    const uint8_t *linkedit = NULL;
    for (uint32_t i = 0; i < mh->ncmds; i++, lc = (const void *)((const uint8_t *)lc + lc->cmdsize)) {
        if (lc->cmd == LC_SYMTAB) st = (const void *)lc;
        if (lc->cmd == LC_SEGMENT_64) {
            const struct segment_command_64 *sg = (const void *)lc;
            if (!strcmp(sg->segname, SEG_LINKEDIT)) linkedit = (const uint8_t *)(sg->vmaddr + slide - sg->fileoff);
        }
    }
    if (!st || !linkedit) return NULL;
    const struct nlist_64 *sym = (const void *)(linkedit + st->symoff);
    const char *strings = (const char *)(linkedit + st->stroff);
    for (uint32_t i = 0; i < st->nsyms; i++)
        if ((sym[i].n_type & N_TYPE) == N_SECT && !(sym[i].n_type & N_STAB) && !strcmp(strings + sym[i].n_un.n_strx, name))
            return (void *)(sym[i].n_value + slide);
    return NULL;
}

static bool find_functions(void) {
    static int found = -1;
    if (found < 0) {
        found = 1;
        for (int i = 0; i < NAME_COUNT; i++)
            if (!(*NAMES[i].slot = symbol(NAMES[i].name))) { NSLog(@"hxtra settings: no %s", NAMES[i].name); found = 0; }
    }
    return found;
}

static void drop(Variant *v) {                                      // ~L6Variant: an object's deleting destructor
    if (v->p && (v->type == STRING || (v->type >= ARRAY && v->type <= BUFFER))) (*(void (***)(void *))v->p)[1](v->p);
    v->type = EMPTY;
    v->p = NULL;
}

static int handles(AppNode *n, uint32_t *out, int most) {           // the connected units' handles
    if (!n || most < 1) return 0;
    out[0] = n->handle;
    int count = 1 + handles(n->left, out + 1, most - 1);
    return count + handles(n->right, out + count, most - count);
}

// HX Edit's editor service of the connected unit with the ID DEVICE, or NULL; OTHERS: how many other units are connected
static void *service(uint32_t device, int *others) {
    id delegate = NSApp.delegate;
    Ivar iv = delegate ? class_getInstanceVariable([delegate class], "_superApp") : NULL;
    *others = 0;
    if (!iv) return NULL;
    SuperApp *apps = (SuperApp *)((uint8_t *)(__bridge void *)delegate + ivar_getOffset(iv));
    uint32_t all[8];
    hx.lock((uint8_t *)apps + APPS_MUTEX);
    int count = handles(apps->root, all, 8);
    hx.unlock((uint8_t *)apps + APPS_MUTEX);
    for (int i = 0; i < count; i++) {
        void *lib = hx.librarian(apps, all[i]);
        uint8_t *sv = lib && hx.connected(lib) ? *(void **)((uint8_t *)lib + LIBRARIAN_SERVICE) : NULL;
        if (sv && *(uint32_t *)(sv + SERVICE_DEVICE) == device) return sv;
        *others += sv != NULL;
    }
    return NULL;
}

#ifdef SELFTEST                                                     // tests/hxedit_settings_unit.m has a unit of its own
static int command(uint8_t cmd, NSData *params, uint32_t device, NSData **reply);
#else
// Send a command of the editor service with MessagePack PARAMS; a Buffer in the answer goes to REPLY. Below 0: an error
static int command(uint8_t cmd, NSData *params, uint32_t device, NSData **reply) {
    if (!find_functions()) return ERR_SYMBOLS;
    int others;
    uint8_t *sv = service(device, &others);
    if (!sv) return others ? ERR_DEVICE : ERR_OFFLINE;
    if (hx.native(sv)) return ERR_OFFLINE;
    Variant in = {EMPTY, 0, NULL}, out = {EMPTY, 0, NULL};
    if (hx.deserialize(params.bytes, params.length, &in, false) != params.length || in.type != DICT) { drop(&in); return ERR_ANSWER; }
    int rc = ERR_OFFLINE;
    if (hx.online(sv, true)) {
        rc = hx.dispatch(*(void **)(sv + SERVICE_DISPATCHER), EDITOR, cmd, &in, &out);
        hx.unlock(sv + SERVICE_MUTEX);
        if (rc >= 0 && reply) {
            Buffer *b = out.type == BUFFER ? out.p : NULL;
            if (b && b->data && b->length) *reply = [NSData dataWithBytes:b->data length:b->length];
            else rc = ERR_ANSWER;
        }
    }
    drop(&in);
    drop(&out);
    return rc;
}
#endif

// ---------------------------------------------------------------- MessagePack: only what the settings use

typedef struct { const uint8_t *p, *end; } Cursor;

static uint64_t big(const uint8_t *p, int n) { uint64_t v = 0; while (n--) v = v << 8 | *p++; return v; }

static bool skip(Cursor *c);

static bool skip_items(Cursor *c, uint64_t n) { while (n--) if (!skip(c)) return false; return true; }

static bool skip(Cursor *c) {                                       // past one object
    if (c->p >= c->end) return false;
    uint8_t t = *c->p++;
    size_t left = c->end - c->p, n = 0;
    if (t < 0x80 || t >= 0xe0 || t == 0xc0 || t == 0xc2 || t == 0xc3) return true;
    if (t < 0x90) return skip_items(c, 2 * (t & 15));
    if (t < 0xa0) return skip_items(c, t & 15);
    if (t < 0xc0) n = t & 31;
    else if (t >= 0xc4 && t <= 0xc6) { int w = 1 << (t - 0xc4); if (left < w) return false; n = big(c->p, w) + w; }
    else if (t == 0xca || t == 0xce || t == 0xd2) n = 4;
    else if (t == 0xcb || t == 0xcf || t == 0xd3) n = 8;
    else if (t == 0xcc || t == 0xd0) n = 1;
    else if (t == 0xcd || t == 0xd1) n = 2;
    else if (t >= 0xd9 && t <= 0xdb) { int w = 1 << (t - 0xd9); if (left < w) return false; n = big(c->p, w) + w; }
    else if (t >= 0xdc && t <= 0xdf) {
        int w = t & 1 ? 4 : 2;
        if (left < w) return false;
        uint64_t count = big(c->p, w);
        c->p += w;
        return count <= left && skip_items(c, t < 0xde ? count : 2 * count);
    } else return false;
    if (left < n) return false;
    c->p += n;
    return true;
}

static bool head(Cursor *c, bool map, uint64_t *n) {                // an array's or a map's count
    if (c->p >= c->end) return false;
    uint8_t t = *c->p++, fix = map ? 0x80 : 0x90, wide = map ? 0xde : 0xdc;
    if ((t & 0xf0) == fix) { *n = t & 15; return true; }
    int w = t == wide ? 2 : t == wide + 1 ? 4 : 0;
    if (!w || c->end - c->p < w) return false;
    *n = big(c->p, w);
    c->p += w;
    return true;
}

static bool integer(Cursor *c, int64_t *v) {
    if (c->p >= c->end) return false;
    uint8_t t = *c->p;
    int w = 0;
    if (t < 0x80) *v = t;
    else if (t >= 0xe0) *v = (int8_t)t;
    else if (t >= 0xcc && t <= 0xcf) w = 1 << (t - 0xcc);
    else if (t >= 0xd0 && t <= 0xd3) w = 1 << (t - 0xd0);
    else return false;
    if (c->end - c->p < 1 + w) return false;
    if (w) {
        uint64_t u = big(c->p + 1, w);
        *v = t < 0xd0 ? (int64_t)u : w == 1 ? (int8_t)u : w == 2 ? (int16_t)u : w == 4 ? (int32_t)u : (int64_t)u;
    }
    c->p += 1 + w;
    return true;
}

static NSData *pack_int(int64_t v) {
    uint8_t b[5];
    int n = 0;
    if (v >= 0 && v < 0x80) b[n++] = v;
    else if (v < 0 && v >= -32) b[n++] = (uint8_t)v;
    else { b[n++] = v < 0 ? 0xd2 : 0xce; for (int s = 24; s >= 0; s -= 8) b[n++] = (uint64_t)v >> s; }
    return [NSData dataWithBytes:b length:n];
}

static NSData *pack_float(float f) {
    uint32_t u;
    memcpy(&u, &f, 4);
    uint8_t b[5] = {0xca, u >> 24, u >> 16, u >> 8, u};
    return [NSData dataWithBytes:b length:5];
}

// One setting in the unit's answer
@interface HXRecord : NSObject
@property int store, sid;
@property NSRange range;                                            // its value's bytes
@property char type;                                                // 'b' on/off, 'i' integer, 'f' float, 'n' nothing, '?' else
@property double value;
@end
@implementation HXRecord
@end

// Every setting of an answer to 0x55, in its order; nil if it does not read as one
static NSArray<HXRecord *> *records(NSData *all) {
    Cursor c = {all.bytes, (const uint8_t *)all.bytes + all.length};
    const uint8_t *start = c.p;
    uint64_t stores, count, one;
    NSMutableArray *out = [NSMutableArray array];
    if (!head(&c, true, &stores)) return nil;
    while (stores--) {
        int64_t store, sid;
        if (!integer(&c, &store)) return nil;
        Cursor list = c;
        if (!skip(&c)) return nil;
        if (!head(&list, false, &count)) continue;                  // a store of another shape: only a backup's bytes hold it
        while (count--) {
            if (!head(&list, true, &one) || one != 1 || !integer(&list, &sid)) return nil;
            HXRecord *r = [HXRecord new];
            const uint8_t *at = list.p;
            if (!skip(&list)) return nil;
            r.store = (int)store;
            r.sid = (int)sid;
            r.range = NSMakeRange(at - start, list.p - at);
            Cursor v = {at, list.p};
            int64_t i;
            if (*at == 0xc2 || *at == 0xc3) { r.type = 'b'; r.value = *at & 1; }
            else if (*at == 0xca) { uint32_t u = (uint32_t)big(at + 1, 4); float f; memcpy(&f, &u, 4); r.type = 'f'; r.value = f; }
            else if (*at == 0xcb) { uint64_t u = big(at + 1, 8); double d; memcpy(&d, &u, 8); r.type = 'f'; r.value = d; }
            else if (integer(&v, &i)) { r.type = 'i'; r.value = i; }
            else r.type = *at == 0xc0 ? 'n' : '?';
            [out addObject:r];
        }
    }
    return c.p == c.end && out.count ? out : nil;
}

enum { MAIN = 2, TEMPO = 15, PRESET = 28 };                                                  // stores 0 (I/O), 1 and 2 have IDs of one numbering; 3 and 4 their own

// May the window write it? 0x19 names a setting by its ID alone, which is one of stores 0 to 2. Whether an ID of the others can be
// written at all is not known: a restore leaves them and says so
static bool writable(HXRecord *r) { return r.store <= MAIN; }

static NSString *named(NSArray<HXRecord *> *some) {                 // "20, 105 in store 3"
    NSMutableArray *out = [NSMutableArray array];
    for (HXRecord *r in some) [out addObject:writable(r) ? @(r.sid).stringValue : [NSString stringWithFormat:@"%d in store %d", r.sid, r.store]];
    return [out componentsJoinedByString:@", "];
}

// A record the unit keeps its instruments' names in (HX Stomp): it writes them by itself after a rename, and takes them from no one
static bool holds_names(HXRecord *r, NSDictionary *catalog) {
    return r.store == MAIN && [catalog[@"names"][@"records"] containsObject:@(r.sid)];
}

static HXRecord *record_of(NSArray<HXRecord *> *all, int sid) {
    for (HXRecord *r in all) if (writable(r) && r.sid == sid) return r;
    return nil;
}

// What may change by itself between two answers: the tempo, the footswitches' view, the preset and setlist, the volume knob; 30 and 134
// come with the preset
static bool moves(HXRecord *r) {
    if (r.store == 0) return r.sid == 0x9d;
    return r.store == MAIN && (r.sid == 15 || r.sid == 16 || r.sid == 21 || r.sid == 28 || r.sid == 29 || r.sid == 30 || r.sid == 134);
}

// A record of virtual settings: HXtra's, by the image the copy was made for
static bool holds_fields(HXRecord *r, NSDictionary *catalog) {
    return r.store == MAIN && catalog[@"containers"][@(r.sid).stringValue] != nil;
}

static uint32_t field_bits(HXRecord *r, NSDictionary *catalog);

// What the status line adds if the unit went to another preset: an HX Stomp does when Ring Polarity changes
static NSString *preset_note(NSData *before, NSData *after) {
    HXRecord *x = record_of(records(before), PRESET), *y = record_of(records(after), PRESET);
    return x && y && x.value != y.value ? @" The unit went to another preset." : @"";
}

// Equal in value; a unit may give a float back with another last digit (USB In 1/2 Trim)
static bool same(NSData *a, HXRecord *x, NSData *b, HXRecord *y, NSDictionary *catalog) {
    if (holds_fields(x, catalog)) return field_bits(x, catalog) == field_bits(y, catalog);
    return [[a subdataWithRange:x.range] isEqual:[b subdataWithRange:y.range]] || (x.type == y.type && (x.value == y.value || (x.type == 'f' && fabs(x.value - y.value) <= 1e-5 * fmax(1, fabs(x.value)))));
}

// The settings that differ between two answers, but for ONLY; nil if they have not the same settings
static NSArray<HXRecord *> *differences(NSData *a, NSData *b, int only, NSDictionary *catalog) {
    NSArray<HXRecord *> *x = records(a), *y = records(b);
    if (!x || x.count != y.count) return nil;
    NSMutableArray *out = [NSMutableArray array];
    for (NSUInteger i = 0; i < x.count; i++) {
        if (x[i].store != y[i].store || x[i].sid != y[i].sid) return nil;
        if (moves(x[i]) || holds_names(x[i], catalog) || (writable(x[i]) && x[i].sid == only)) continue;
        if (!same(a, x[i], b, y[i], catalog)) [out addObject:x[i]];
    }
    return out;
}

// ---------------------------------------------------------------- one setting's value

static const int64_t ONE = 0x1000000;                               // the HX Stomp's record of a virtual setting that would hold 1

// The bits in a virtual setting's record; the record's defaults where HXtra has stored none yet. On the HX Stomp that is every record
// that is no int, whatever it holds (float 1.0 from stock): the unit reads it as unset, so the window does
static uint32_t field_bits(HXRecord *r, NSDictionary *catalog) {
    NSNumber *unset = catalog[@"containers"][@(r.sid).stringValue];
    if (![catalog[@"floats"] boolValue]) return (uint32_t)(int64_t)r.value;
    return r.type == 'i' ? (uint32_t)(int64_t)r.value & (ONE - 1) : unset.unsignedIntValue;
}

static NSNumber *value_of(NSDictionary *item, NSArray<HXRecord *> *all, NSDictionary *catalog) {
    NSArray *field = item[@"field"];
    HXRecord *r = record_of(all, field ? [field[0] intValue] : [item[@"id"] intValue]);
    if (!r || r.type == 'n' || r.type == '?') return nil;
    if (!field) return @(r.value);
    return item[@"reads"][field_bits(r, catalog) >> [field[1] intValue] & ((1u << [field[2] intValue]) - 1)];
}

static NSData *pack_bits(uint32_t bits, NSDictionary *catalog) {
    if ([catalog[@"floats"] boolValue]) return pack_int(bits == 1 ? (1 | ONE) : bits);
    return pack_int((int32_t)bits);
}

// The MessagePack value the item's record needs for VALUE, in the type the record has
static NSData *packed(NSDictionary *item, HXRecord *r, double value, NSDictionary *catalog) {
    NSArray *field = item[@"field"];
    if (!field) {
        uint8_t onoff = value != 0 ? 0xc3 : 0xc2;
        return r.type == 'b' ? [NSData dataWithBytes:&onoff length:1] : r.type == 'f' ? pack_float(value) : r.type == 'i' ? pack_int(value) : nil;
    }
    NSNumber *stored = nil;
    for (NSUInteger i = 0; i < [item[@"choices"] count]; i++)
        if ([item[@"choices"][i][0] doubleValue] == value) stored = item[@"stores"][i];
    if (!stored) return nil;
    uint32_t mask = ((1u << [field[2] intValue]) - 1) << [field[1] intValue];
    uint32_t bits = (field_bits(r, catalog) & ~mask) | (stored.unsignedIntValue << [field[1] intValue] & mask);
    return pack_bits(bits, catalog);
}

static int read_all(uint32_t device, NSData **all) {
    const uint8_t none = 0x80;
    int rc = command(0x55, [NSData dataWithBytes:&none length:1], device, all);
    return rc < 0 ? rc : records(*all) ? 0 : ERR_ANSWER;
}

// An HX Stomp that is asked for its settings (0x55) right after a change has hung until it was switched off, also after it had said that
// it was done. So nothing is sent to it for this long after a change (seconds). Copies with this 1 s changed, backed up and restored
// settings on a unit; the shortest rest that is safe was not measured
static double rest_one = 1;
// After ERR_LATE the unit may still be at it, for how long is not known: no question before this, and none but the user's. Not measured
static double rest_late = 10;
enum { ERR_LATE = -28 };                                            // HX Edit has waited 5 s for the unit's word

static int write_one(uint32_t device, int sid, NSData *value) {
    uint8_t start[] = {0x82, 0x76, 0xcd, sid >> 8, sid, 0x77};
    NSMutableData *params = [NSMutableData dataWithBytes:start length:sizeof start];
    [params appendData:value];
    return command(0x19, params, device, NULL);
}

// ---- the instruments' names: one command reads them all and sets one

enum { NAME_LENGTH = 8 };

static NSString *name_of(NSDictionary *catalog, id text) {          // TEXT as a name the unit can show, or nil: "" is the default
    if (![text isKindOfClass:NSString.class] || [text length] > NAME_LENGTH) return nil;
    NSCharacterSet *other = [NSCharacterSet characterSetWithCharactersInString:catalog[@"names"][@"characters"]].invertedSet;
    if ([text rangeOfCharacterFromSet:other].length) return nil;
    NSUInteger n = [text length];
    while (n && [text characterAtIndex:n - 1] == ' ') n--;
    return [text substringToIndex:n];
}

static NSString *shown_name(NSString *name, int n) { return name.length ? name : [NSString stringWithFormat:@"Inst %d", n + 1]; }

// Gives instrument N (0...) the NAME, or only reads with a NAME of nil; the unit's names after it go to NAMES
static int name_command(uint32_t device, NSDictionary *catalog, int n, NSString *name, NSArray<NSString *> **names) {
    uint8_t params[] = {0x81, n, 0xcf, ' ', ' ', ' ', ' ', ' ', ' ', ' ', ' '}, none[] = {0x81, 0x7f, 0x00};
    for (NSUInteger i = 0; i < name.length; i++) params[3 + i] = [name characterAtIndex:i];
    NSData *all = nil;
    int rc = command([catalog[@"names"][@"command"] intValue], name ? [NSData dataWithBytes:params length:sizeof params]
                                                                    : [NSData dataWithBytes:none length:sizeof none], device, &all);
    if (rc < 0) return rc;
    NSMutableArray *out = [NSMutableArray array];
    for (NSUInteger at = 0; at + NAME_LENGTH <= all.length; at += NAME_LENGTH) {
        const char *p = (const char *)all.bytes + at;
        [out addObject:[[NSString alloc] initWithBytes:p length:strnlen(p, NAME_LENGTH) encoding:NSISOLatin1StringEncoding]];
    }
    if (all.length % NAME_LENGTH || out.count != [catalog[@"names"][@"count"] unsignedIntegerValue]) return ERR_ANSWER;
    *names = out;
    return 0;
}

static NSString *error_text(int rc, NSString *device) {
    switch (rc) {
        case ERR_SYMBOLS: return @"This HX Edit is not the version the window was made for.";
        case ERR_OFFLINE: return @"No unit connected.";
        case ERR_DEVICE: return [NSString stringWithFormat:@"The connected unit is not the %@ this copy was made for.", device];
        case ERR_ANSWER: return @"The unit's answer does not read as its Global Settings.";
        case ERR_OLD: return @"The LoXtra on the unit takes its own settings only from the unit's menu. A newer LoXtra takes them from here.";
        case ERR_START: return @"The unit is still starting up and refuses this for the first minutes. Try again in a while.";
        case ERR_LATE: return @"The unit has not said that it is done. Refresh shows what it has.";
        default: return [NSString stringWithFormat:@"The unit refused it (error %d).", rc];
    }
}

// ---------------------------------------------------------------- the window

@interface HXPage : NSStackView                                     // starts at the top
@end
@implementation HXPage
- (BOOL)isFlipped { return YES; }
@end

@interface HXNameFormat : NSFormatter                               // lets only a name of an instrument be typed
@property NSDictionary *catalog;
@end
// VALUE as a number field shows it: the unit's own text at the minimum if it has one (Mic In Low Cut's Off), a frequency without ".0"
static NSString *shown_number(NSDictionary *item, double value) {
    if (item[@"low_text"] && value < [item[@"min"] doubleValue] + 0.001) return item[@"low_text"];
    NSString *text = [NSString stringWithFormat:@"%.1f", value];
    return [item[@"unit"] isEqual:@"Hz"] && [text hasSuffix:@".0"] ? [text substringToIndex:text.length - 2] : text;
}

@implementation HXNameFormat
- (NSString *)stringForObjectValue:(id)v { return [v isKindOfClass:NSString.class] ? v : @""; }
- (BOOL)getObjectValue:(id *)v forString:(NSString *)s errorDescription:(NSString **)e { *v = s; return YES; }
- (BOOL)isPartialStringValid:(NSString *)s newEditingString:(NSString **)new errorDescription:(NSString **)e { return name_of(self.catalog, s) != nil; }
@end

@interface HXSettings : NSObject <NSTableViewDataSource, NSTableViewDelegate, NSWindowDelegate>
@property NSDictionary *catalog;
@property NSData *all;                                              // the unit's last answer
@property NSArray<NSString *> *names;                               // the instruments', read with it; nil: the unit gives none
@property int nameless;                                             // the error it gave instead, 0: none
@property NSMutableDictionary<NSNumber *, NSString *> *waiting;      // names typed that are not on the unit yet
@property NSWindow *window;
@property NSTableView *pages;
@property NSScrollView *scroll;
@property NSTextField *status;
@property NSButton *backUp, *restore;
@property (nonatomic) CGFloat width;                                // of every list and number field
@property NSInteger shown;                                          // the page drawn
@property NSArray *half;                                            // an entry half typed whose field let go of it: action, tag, text (null: as drawn), selection
@property (nonatomic) BOOL resting;                                 // the unit takes over a change: ask it nothing, and the page is locked
@property NSArray<NSControl *> *locked;                             // what the page lets the user change again after that
@property NSDate *quiet;                                            // ask it nothing before this, resting or not
@property BOOL late;                                                // it never said that it was done: only the user has it asked again
@property BOOL saved;                                               // a safety copy was made since the window opened
@end

@implementation HXSettings

- (NSString *)device { return self.catalog[@"device"]; }
- (uint32_t)deviceID { return [self.catalog[@"device_id"] unsignedIntValue]; }
- (NSArray *)items {
    NSInteger page = self.pages.selectedRow;
    return page < 0 ? @[] : self.catalog[@"pages"][page][@"items"];
}

- (void)setResting:(BOOL)on {                                       // an entry made meanwhile would be lost
    _resting = on;
    if (on) { [self lock]; return; }
    for (NSControl *c in self.locked) c.enabled = YES;
    self.locked = nil;
    [self goOn];
}

- (void)lock {
    if (self.edited.action == @selector(typed:)) [self letGo:self.edited];      // a field that is off loses what is half typed
    NSMutableArray *found = [NSMutableArray arrayWithArray:self.locked ?: @[]];
    NSMutableArray<NSView *> *todo = [NSMutableArray array];
    if (self.scroll.documentView) [todo addObject:self.scroll.documentView];
    while (todo.count) {
        NSView *v = todo.lastObject;
        [todo removeLastObject];
        [todo addObjectsFromArray:v.subviews];
        NSControl *c = (NSControl *)v;
        if (![v isKindOfClass:NSControl.class] || c.target != self || !c.enabled || c.action == @selector(named:)) continue;      // names wait their turn
        [found addObject:c];
        c.enabled = NO;
    }
    self.locked = found;
}

- (void)say:(NSString *)text error:(BOOL)error {
    self.status.stringValue = text;
    self.status.textColor = error ? NSColor.systemRedColor : NSColor.secondaryLabelColor;
}

- (void)alert:(NSString *)title text:(NSString *)text {
    NSAlert *a = [NSAlert new];
    a.messageText = title;
    a.informativeText = text;
    [a beginSheetModalForWindow:self.window completionHandler:nil];
}

- (BOOL)marks {                                                     // does any setting of this unit carry LoXtra's mark
    for (NSDictionary *page in self.catalog[@"pages"])
        for (NSDictionary *item in page[@"items"])
            if ([item[@"ours"] boolValue]) return YES;
    return NO;
}

- (void)build {
    NSWindow *w = [[NSWindow alloc] initWithContentRect:NSMakeRect(0, 0, 750, 560)
        styleMask:NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskResizable | NSWindowStyleMaskMiniaturizable
        backing:NSBackingStoreBuffered defer:YES];
    w.title = [@"Global Settings: " stringByAppendingString:self.device];
    w.releasedWhenClosed = NO;
    w.delegate = self;
    w.contentMinSize = NSMakeSize(590, 320);
    NSView *root = w.contentView;

    NSTableView *t = [NSTableView new];
    [t addTableColumn:[[NSTableColumn alloc] initWithIdentifier:@"page"]];
    t.headerView = nil;
    t.dataSource = self;
    t.delegate = self;
    t.rowHeight = 24;
    self.pages = t;
    NSScrollView *left = [NSScrollView new], *right = [NSScrollView new];
    left.documentView = t;
    left.hasVerticalScroller = right.hasVerticalScroller = YES;
    right.drawsBackground = NO;
    self.scroll = right;

    self.status = [NSTextField wrappingLabelWithString:@""];
    NSButton *reload = [NSButton buttonWithTitle:@"Refresh" target:self action:@selector(refresh:)];
    self.backUp = [NSButton buttonWithTitle:@"Back Up…" target:self action:@selector(backUp:)];
    self.restore = [NSButton buttonWithTitle:@"Restore…" target:self action:@selector(restore:)];
    NSStackView *buttons = [NSStackView stackViewWithViews:@[reload, self.backUp, self.restore]];
    NSTextField *legend = [NSTextField labelWithString:@"Teal: added by LoXtra"];
    legend.textColor = NSColor.systemTealColor;
    legend.hidden = ![self marks];
    NSDictionary *v = @{@"left": left, @"right": right, @"status": self.status, @"buttons": buttons, @"legend": legend};
    for (NSView *view in v.allValues) { view.translatesAutoresizingMaskIntoConstraints = NO; [root addSubview:view]; }
    for (NSString *f in @[@"H:|[left(230)][right]|", @"H:|-12-[status]-12-[buttons]-12-|", @"V:|[left]-8-[legend]-6-[status(>=32)]-10-|", @"H:|-12-[legend]",
                          @"V:|[right]-10-[buttons]-10-|"])
        [root addConstraints:[NSLayoutConstraint constraintsWithVisualFormat:f options:0 metrics:nil views:v]];
    [self.status setContentHuggingPriority:1 forOrientation:NSLayoutConstraintOrientationHorizontal];
    [self.status setContentCompressionResistancePriority:1 forOrientation:NSLayoutConstraintOrientationHorizontal];
    self.window = w;
    [w center];
    w.frameAutosaveName = @"HXtraGlobalSettings";
    [t reloadData];
    [t selectRowIndexes:[NSIndexSet indexSetWithIndex:0] byExtendingSelection:NO];
}

- (void)show:(id)sender {
    if (!self.window) [self build];
    self.saved = NO;
    [self say:self.late ? error_text(ERR_LATE, self.device) : @"" error:self.late];
    [self.window makeKeyAndOrderFront:nil];
    [self readSoon];
}

// ---- reading. The window in front reads the unit by itself, but not at once: the user may come from a change in HX Edit's Preferences
// or at the unit a moment ago. Every 0x55 goes through read:, which waits for what is left of a rest

- (void)windowDidBecomeKey:(NSNotification *)n { [self readSoon]; }

- (void)windowDidResignKey:(NSNotification *)n {                    // the user goes to change something elsewhere
    [NSObject cancelPreviousPerformRequestsWithTarget:self selector:@selector(readByItself) object:nil];
}

- (void)readSoon {
    if (self.resting || self.late || self.window.attachedSheet) return;
    [self keepQuiet:rest_one];
    [NSObject cancelPreviousPerformRequestsWithTarget:self selector:@selector(readByItself) object:nil];
    [self performSelector:@selector(readByItself) withObject:nil afterDelay:rest_one];
}

- (void)readByItself {
    if (self.resting || self.late || self.window.attachedSheet) return;
    if ([self.window.firstResponder isKindOfClass:NSTextView.class]) { [self readSoon]; return; }     // a number half typed: later
    NSString *told = self.all && self.status.textColor != NSColor.systemRedColor ? self.status.stringValue : @"";
    [self refresh:nil];
    if (self.all && told.length) [self say:told error:NO];          // what the last change or backup came to
}

- (void)keepQuiet:(double)seconds {
    NSDate *end = [NSDate dateWithTimeIntervalSinceNow:seconds];
    self.quiet = self.quiet ? [self.quiet laterDate:end] : end;
}

- (int)read:(NSData **)all {
    double left = self.quiet.timeIntervalSinceNow;
    if (left > 0) {
        self.resting = YES;
        [self say:@"Waiting for the unit…" error:NO];
        [self pass:left];
        self.resting = NO;
    }
    int rc = read_all(self.deviceID, all);
    NSArray *names = nil;
    self.nameless = rc >= 0 && self.catalog[@"names"] ? name_command(self.deviceID, self.catalog, 0, nil, &names) : 0;
    self.names = names;
    if (self.nameless == ERR_LATE || self.nameless == ERR_OFFLINE || self.nameless == ERR_DEVICE) rc = self.nameless;      // the unit is at it or gone
    self.late = rc == ERR_LATE;
    if (self.late) [self keepQuiet:rest_late];
    return rc;
}

// Write and leave the unit alone for a while. The run loop goes on: HX Edit takes the unit's messages about the new values
- (int)rest:(double)seconds after:(int (^)(void))write {
    self.resting = YES;
    self.backUp.enabled = self.restore.enabled = NO;
    [self say:@"The unit takes it over…" error:NO];                 // about a second for each setting
    [self.window displayIfNeeded];
    int rc = write();
    self.late = rc == ERR_LATE;
    if (self.late) [self keepQuiet:rest_late];
    else if (rc < ERR_SYMBOLS || rc > ERR_DEVICE) [self pass:seconds];      // else nothing was sent
    self.resting = NO;
    return rc;
}

- (void)pass:(double)seconds {
    for (NSDate *end = [NSDate dateWithTimeIntervalSinceNow:seconds]; end.timeIntervalSinceNow > 0;)
        if (![NSRunLoop.currentRunLoop runMode:NSDefaultRunLoopMode beforeDate:end]) [NSThread sleepUntilDate:end];
}

// ASK, and again for up to 40 s while HX Edit has lost the unit: it connects anew by itself, in half a minute at most
- (int)patiently:(int (^)(void))ask {
    int rc = ask();
    for (int i = 0; i < 40 && rc == ERR_OFFLINE; i++) {
        self.resting = YES;
        [self say:@"Waiting for the unit…" error:NO];
        [self pass:rest_one];
        self.resting = NO;
        rc = ask();
    }
    return rc;
}

// The unit's settings after a change; the page shows them
- (int)readBack {
    __block NSData *all = nil;
    int rc = [self patiently:^{ return [self read:&all]; }];
    [self take:rc < 0 ? nil : all];
    return rc;
}

- (void)take:(NSData *)all {                                        // the unit's settings, nil: not known
    self.all = all;
    self.backUp.enabled = self.restore.enabled = all != nil;
    [self showPage];
}

- (void)refresh:(id)sender {
    if (self.resting) return;
    NSData *all = nil;
    int rc = [self read:&all];
    if (rc < 0) [self say:error_text(rc, self.device) error:YES];
    else [self say:@"A change is on the unit at once." error:NO];
    [self take:rc < 0 ? nil : all];
}

- (NSInteger)numberOfRowsInTableView:(NSTableView *)t { return [self.catalog[@"pages"] count]; }

- (NSView *)tableView:(NSTableView *)t viewForTableColumn:(NSTableColumn *)c row:(NSInteger)row {
    NSTextField *f = [NSTextField labelWithString:self.catalog[@"pages"][row][@"title"]];
    f.lineBreakMode = NSLineBreakByTruncatingTail;
    return f;
}

- (void)tableViewSelectionDidChange:(NSNotification *)n { [self showPage]; }

// The page is locked during a change and drawn anew after it, and a name or a number may be half typed by then. A field taken away while
// it is typed in sends its action, and the number would be a change of its own in the middle of the other. So the field lets go of the
// entry first, and the one that stands there afterwards goes on with it. A field with the cursor and nothing typed gets the cursor only:
// its old text would undo a change that came meanwhile. What a field was drawn with is its cell's representedObject
- (NSTextField *)edited {                                           // the page's field with the cursor
    NSText *editor = (NSText *)self.window.firstResponder;
    NSTextField *f = [editor isKindOfClass:NSText.class] ? (NSTextField *)editor.delegate : nil;
    return [f isKindOfClass:NSTextField.class] && (f.action == @selector(named:) || f.action == @selector(typed:)) ? f : nil;
}

- (void)letGo:(NSTextField *)f {
    NSText *editor = (NSText *)self.window.firstResponder;
    SEL action = f.action;
    self.half = @[NSStringFromSelector(action), @(f.tag), [editor.string isEqual:[f.cell representedObject]] ? NSNull.null : [editor.string copy],
                  [NSValue valueWithRange:editor.selectedRange]];
    f.action = nil;                                                 // not done with it
    [f abortEditing];
    f.action = action;
}

- (void)goOn {
    NSArray *half = self.half;
    self.half = nil;
    if (!half || self.edited || !self.scroll.documentView) return;  // edited: the user types elsewhere by now
    NSMutableArray<NSView *> *todo = [NSMutableArray arrayWithObject:self.scroll.documentView];
    for (NSView *v; (v = todo.lastObject);) {
        [todo removeLastObject];
        [todo addObjectsFromArray:v.subviews];
        NSTextField *f = (NSTextField *)v;
        if (![v isKindOfClass:NSTextField.class] || f.action != NSSelectorFromString(half[0]) || f.tag != [half[1] integerValue]) continue;
        if (!f.enabled || ![self.window makeFirstResponder:f]) return;
        if (half[2] == NSNull.null) return;
        NSTextView *editor = (NSTextView *)f.currentEditor;
        if (![editor.string isEqual:half[2]]) [editor insertText:half[2] replacementRange:NSMakeRange(0, editor.string.length)];
        editor.selectedRange = [half[3] rangeValue];
        return;
    }
}

- (CGFloat)width {                                                  // the widest list's of all pages, a name of eight broad letters in it
    if (_width) return _width;
    NSPopUpButton *b = [NSPopUpButton new];
    NSMutableSet *titles = [NSMutableSet setWithArray:self.catalog[@"names"] ? @[@"WWWWWWWW"] : @[]];
    for (NSDictionary *page in self.catalog[@"pages"])
        for (NSDictionary *item in page[@"items"])
            for (NSArray *choice in item[@"choices"]) [titles addObject:choice[1]];
    for (NSString *title in titles) [b.menu addItem:[[NSMenuItem alloc] initWithTitle:title action:nil keyEquivalent:@""]];
    return _width = ceil(MAX(b.intrinsicContentSize.width, 80));
}

- (void)showPage {
    BOOL stays = self.shown == self.pages.selectedRow;
    NSTextField *edited = self.edited;
    if (edited && (stays || edited.action == @selector(typed:))) [self letGo:edited];       // a name goes to the unit from any page
    if (!stays) self.half = nil;
    NSArray<HXRecord *> *all = self.all ? records(self.all) : nil;
    NSMutableArray *rows = [NSMutableArray array];
    NSUInteger tag = 0;
    for (NSDictionary *item in self.items) {
        NSNumber *value = all ? value_of(item, all, self.catalog) : nil;
        NSTextField *name = [NSTextField labelWithString:item[@"name"]];
        if ([item[@"ours"] boolValue]) name.textColor = NSColor.systemTealColor;     // as the unit draws LoXtra's names
        NSView *control;
        if (item[@"choices"]) {
            NSPopUpButton *b = [NSPopUpButton new];
            NSInteger at = -1;
            for (NSArray *choice in item[@"choices"]) {
                int n = [choice[0] intValue];
                NSString *title = item[@"instruments"] && n >= 0 && n < (int)self.names.count ? self.names[n] : choice[1];
                [b.menu addItem:[[NSMenuItem alloc] initWithTitle:title action:nil keyEquivalent:@""]];
                b.lastItem.representedObject = choice[0];
                if (value && [choice[0] doubleValue] == value.doubleValue) at = b.numberOfItems - 1;
            }
            if (value && at < 0) {
                [b.menu addItem:[[NSMenuItem alloc] initWithTitle:[NSString stringWithFormat:@"(%@)", value] action:nil keyEquivalent:@""]];
                at = b.numberOfItems - 1;
            }
            [b selectItemAtIndex:at];
            b.target = self;
            b.action = @selector(picked:);
            b.enabled = value != nil;
            b.tag = tag;
            [b.widthAnchor constraintEqualToConstant:self.width].active = YES;
            control = b;
            if (item[@"instruments"])                               // once, above the names: beside each it would not fit in the window
                control = [NSStackView stackViewWithViews:@[b, [NSTextField labelWithString:[NSString stringWithFormat:@"Names: up to %d characters", NAME_LENGTH]]]];
            if (item[@"instrument"]) {
                int n = [item[@"instrument"] intValue];
                NSTextField *f = [NSTextField textFieldWithString:all && n < (int)self.names.count ? self.waiting[@(n)] ?: self.names[n] : @""];
                [f.cell setRepresentedObject:f.stringValue];
                HXNameFormat *format = [HXNameFormat new];
                format.catalog = self.catalog;
                f.formatter = format;
                [f.widthAnchor constraintEqualToConstant:110].active = YES;
                f.target = self;
                f.action = @selector(named:);
                f.enabled = all && self.names;
                f.tag = n;
                if (all && !self.names) f.toolTip = self.nameless == ERR_REFUSED ? @"The unit's firmware does not give its names: it is older than this copy."
                                                                                 : error_text(self.nameless, self.device);
                [f.cell setSendsActionOnEndEditing:YES];
                control = [NSStackView stackViewWithViews:@[b, [NSTextField labelWithString:@"Name"], f]];
            }
        } else {
            NSTextField *f = [NSTextField textFieldWithString:value ? shown_number(item, value.doubleValue) : @""];
            [f.cell setRepresentedObject:f.stringValue];
            [f.widthAnchor constraintEqualToConstant:self.width].active = YES;
            f.target = self;
            f.action = @selector(typed:);
            f.enabled = value != nil;
            f.tag = tag;
            [f.cell setSendsActionOnEndEditing:YES];
            NSString *low = item[@"low_text"] ? [item[@"low_text"] stringByAppendingString:@", "] : @"";
            NSString *range = [NSString stringWithFormat:@"%@ (%@%.0f to %.0f)", item[@"unit"], low, [item[@"min"] doubleValue], [item[@"max"] doubleValue]];
            control = [NSStackView stackViewWithViews:@[f, [NSTextField labelWithString:range]]];
        }
        [rows addObject:@[name, control]];
        tag++;
    }
    NSGridView *g = [NSGridView gridViewWithViews:rows];
    g.rowSpacing = 10;
    g.columnSpacing = 12;
    g.rowAlignment = NSGridRowAlignmentFirstBaseline;
    if (rows.count) [g columnAtIndex:0].xPlacement = NSGridCellPlacementTrailing;
    NSPoint at = self.scroll.documentView && stays ? self.scroll.contentView.bounds.origin : NSZeroPoint;
    self.shown = self.pages.selectedRow;
    HXPage *page = [HXPage stackViewWithViews:@[g]];
    page.edgeInsets = NSEdgeInsetsMake(20, 20, 20, 20);
    page.translatesAutoresizingMaskIntoConstraints = NO;
    self.scroll.documentView = page;
    [page.topAnchor constraintEqualToAnchor:self.scroll.contentView.topAnchor].active = YES;
    [page.leadingAnchor constraintEqualToAnchor:self.scroll.contentView.leadingAnchor].active = YES;
    [self.scroll layoutSubtreeIfNeeded];
    [page scrollPoint:at];
    if (self.resting) [self lock];                                  // the user went to another page meanwhile
    else [self goOn];
}

- (void)picked:(NSPopUpButton *)b {
    if (b.selectedItem.representedObject) [self set:self.items[b.tag] to:[b.selectedItem.representedObject doubleValue]];
}

- (void)typed:(NSTextField *)f {
    NSDictionary *item = self.items[f.tag];
    NSNumber *was = self.all ? value_of(item, records(self.all), self.catalog) : nil;
    NSString *text = [f.stringValue stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceCharacterSet];
    BOOL lowest = item[@"low_text"] && [text caseInsensitiveCompare:item[@"low_text"]] == NSOrderedSame;
    NSScanner *s = [NSScanner scannerWithString:[f.stringValue stringByReplacingOccurrencesOfString:@"," withString:@"."]];
    double v;
    if (lowest) v = [item[@"min"] doubleValue];
    BOOL fits = lowest || [s scanDouble:&v] && s.atEnd && v >= [item[@"min"] doubleValue] && v <= [item[@"max"] doubleValue];
    if (!was) return;
    if (!fits) NSBeep();
    if (!fits || fabs(v - was.doubleValue) < 0.05) { f.stringValue = shown_number(item, was.doubleValue); return; }
    f.action = nil;                                                 // typed to the end: nothing to go on with when the page is drawn anew
    [self set:item to:v];
    f.action = @selector(typed:);
}

- (void)named:(NSTextField *)f {
    NSString *name = name_of(self.catalog, f.stringValue), *was = f.tag < (NSInteger)self.names.count ? self.names[f.tag] : nil;
    was = self.waiting[@(f.tag)] ?: was;
    if (!was || [name isEqual:was]) return;
    if (!name) { NSBeep(); f.stringValue = was; return; }
    if (!self.waiting) self.waiting = [NSMutableDictionary dictionary];
    self.waiting[@(f.tag)] = name;
    [self performSelector:@selector(writeWaiting) withObject:nil afterDelay:0];     // the next field gets the cursor first
}

// The names typed go to the unit one after the other. A change takes it a second, and who names seven instruments is faster
- (void)writeWaiting {
    [NSObject cancelPreviousPerformRequestsWithTarget:self selector:@selector(writeWaiting) object:nil];
    while (self.waiting.count && !self.resting) {
        NSNumber *n = [self.waiting.allKeys sortedArrayUsingSelector:@selector(compare:)].firstObject;
        NSString *name = self.waiting[n];
        [self.waiting removeObjectForKey:n];
        if (![self setName:n.intValue to:name]) {                   // why is in the status line
            [self.waiting removeAllObjects];
            [self showPage];
        }
    }
    if (self.waiting.count) [self performSelector:@selector(writeWaiting) withObject:nil afterDelay:rest_one / 10];
}

- (BOOL)setName:(int)n to:(NSString *)name {
    if (self.resting) return NO;
    NSData *before = nil;
    int rc = [self read:&before];
    if (rc >= 0 && !self.names) rc = self.nameless == ERR_REFUSED ? ERR_OLD : self.nameless;
    if (rc >= 0 && ![self safetyCopy:before]) return NO;
    if (rc >= 0) rc = [self rest:rest_one after:^{ NSArray *now; return name_command(self.deviceID, self.catalog, n, name, &now); }];
    int back = rc;
    if (rc == ERR_OFFLINE) [self refresh:nil];
    else if (rc == ERR_LATE) [self take:nil];
    else back = [self readBack];
    if (rc < 0 || back < 0) { [self say:error_text(rc < 0 ? rc : back, self.device) error:YES]; return NO; }
    NSArray<HXRecord *> *others = differences(before, self.all, -1, self.catalog);
    if (!others || others.count)
        [self alert:@"Other settings changed too" text:[NSString stringWithFormat:@"Settings %@ are not as before. The settings from before "
            "the first change are in %@: Restore… brings them back.", others ? named(others) : @"?", self.safetyFolder.path]];
    BOOL is = [self.names[n] isEqual:shown_name(name, n)];
    if (is) [self say:[NSString stringWithFormat:@"Instrument %d is %@.", n + 1, self.names[n]] error:NO];
    else [self say:[NSString stringWithFormat:@"Instrument %d: the unit kept another name.", n + 1] error:YES];
    return is;
}

- (void)set:(NSDictionary *)item to:(double)value {
    if (self.resting) return;                                       // the page is drawn anew after it
    NSData *before = nil;
    int rc = [self read:&before];                                   // the unit's knobs may have moved since the page was drawn
    NSArray *field = item[@"field"];
    HXRecord *r = rc < 0 ? nil : record_of(records(before), field ? [field[0] intValue] : [item[@"id"] intValue]);
    NSData *bytes = r ? packed(item, r, value, self.catalog) : nil;
    if (rc >= 0 && !bytes) rc = ERR_ANSWER;
    if (rc >= 0 && ![self safetyCopy:before]) return;
    if (rc >= 0) rc = [self rest:rest_one after:^{ return write_one(self.deviceID, r.sid, bytes); }];
    if (rc == ERR_REFUSED && field) rc = ERR_OLD;
    int back = rc;
    if (rc == ERR_OFFLINE) [self refresh:nil];
    else if (rc == ERR_LATE) [self take:nil];                       // Refresh asks it, when the user wants
    else back = [self readBack];
    NSData *after = self.all;
    if (rc < 0 || back < 0) { [self say:error_text(rc < 0 ? rc : back, self.device) error:YES]; return; }
    NSNumber *now = value_of(item, records(after), self.catalog);
    NSArray<HXRecord *> *others = differences(before, after, r.sid, self.catalog);
    if (!others || others.count)
        [self alert:@"Other settings changed too" text:[NSString stringWithFormat:@"Settings %@ are not as before. The settings from before "
            "the first change are in %@: Restore… brings them back.", others ? named(others) : @"?", self.safetyFolder.path]];
    if (!now || fabs(now.doubleValue - value) > 0.01) [self say:[item[@"name"] stringByAppendingString:@": the unit kept another value."] error:YES];
    else [self say:[NSString stringWithFormat:@"%@ is set.%@", item[@"name"], preset_note(before, after)] error:NO];
}

// ---- back up and restore: the unit's whole answer, byte for byte, so nothing is left out

- (NSURL *)safetyFolder {
    NSURL *base = [NSFileManager.defaultManager URLsForDirectory:NSApplicationSupportDirectory inDomains:NSUserDomainMask].firstObject;
    return [base URLByAppendingPathComponent:@"LoXtra Edit/Global Settings" isDirectory:YES];
}

- (NSString *)fileName {
    NSDateFormatter *f = [NSDateFormatter new];
    f.locale = [NSLocale localeWithLocaleIdentifier:@"en_US_POSIX"];
    f.dateFormat = @"yyyy-MM-dd HH.mm.ss";
    return [NSString stringWithFormat:@"%@ %@.hxglobals", self.device, [f stringFromDate:NSDate.date]];
}

- (NSError *)save:(NSData *)all names:(NSArray *)names to:(NSURL *)url {
    NSError *e = nil;
    NSMutableDictionary *d = [@{@"format": @"hxtra global settings 1", @"device": self.device, @"image": self.catalog[@"image"] ?: @"",
                                @"settings": [all base64EncodedStringWithOptions:0]} mutableCopy];
    d[@"names"] = names;                                            // the instruments'; none from a unit that gives none
    NSData *json = [NSJSONSerialization dataWithJSONObject:d options:NSJSONWritingPrettyPrinted | NSJSONWritingSortedKeys error:&e];
    [json writeToURL:url options:NSDataWritingAtomic error:&e];
    return e;
}

- (BOOL)safetyCopy:(NSData *)all {                                  // before the first change since the window was opened
    if (self.saved) return YES;
    NSError *e = nil;
    [NSFileManager.defaultManager createDirectoryAtURL:self.safetyFolder withIntermediateDirectories:YES attributes:nil error:&e];
    if (!e) e = [self save:all names:self.names to:[self.safetyFolder URLByAppendingPathComponent:self.fileName]];
    if (e) [self alert:@"Nothing changed" text:[@"The copy of the settings before the change could not be saved: " stringByAppendingString:e.localizedDescription]];
    self.saved = e == nil;
    [self showPage];
    return self.saved;
}

- (void)backUp:(id)sender {
    [self refresh:nil];
    if (!self.all || self.resting) return;
    NSSavePanel *p = [NSSavePanel savePanel];
    p.nameFieldStringValue = self.fileName;
    NSData *all = self.all;
    NSArray *names = self.names;
    [p beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse r) {
        if (r != NSModalResponseOK) return;
        NSError *e = [self save:all names:names to:p.URL];
        [self say:e ? e.localizedDescription : [@"Saved: " stringByAppendingString:p.URL.lastPathComponent] error:e != nil];
    }];
}

- (void)restore:(id)sender {
    NSOpenPanel *p = [NSOpenPanel openPanel];
    p.directoryURL = nil;
    [p beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse r) {
        if (r != NSModalResponseOK) return;
        [self performSelector:@selector(restoreFrom:) withObject:p.URL afterDelay:0];
    }];
}

// Why a file's settings can't go to the unit that gave NOW, or nil: every setting has to be there in the unit's type, but for the
// records that are a float until HXtra stores in them
static NSString *unfit(NSData *file, NSData *now, NSDictionary *catalog) {
    NSArray<HXRecord *> *x = file ? records(file) : nil, *y = records(now);
    if (!x) return @"It holds no Global Settings.";
    if (x.count != y.count) return @"It has another number of settings than the unit.";
    for (NSUInteger i = 0; i < x.count; i++) {
        BOOL container = x[i].store == MAIN && [catalog[@"float_or_int"] containsObject:@(x[i].sid)] && strchr("if", x[i].type) && strchr("if", y[i].type);
        container = container || holds_names(y[i], catalog);        // a number once a name was given
        if (x[i].store != y[i].store || x[i].sid != y[i].sid || (x[i].type != y[i].type && !container))
            return [NSString stringWithFormat:@"Setting %d does not fit the unit's.", y[i].sid];
    }
    return nil;
}

// Every setting of FILE that differs from BEFORE, one after the other. A setting the unit refuses is left out: the comparison names it
- (int)write:(NSData *)file over:(NSData *)before {
    NSArray<HXRecord *> *x = records(file), *y = records(before);
    NSMutableArray *todo = [NSMutableArray array];
    for (NSUInteger i = 0; i < x.count; i++) {
        if (!writable(x[i]) || holds_names(x[i], self.catalog) || (moves(x[i]) && x[i].sid != TEMPO) || same(file, x[i], before, y[i], self.catalog)) continue;
        [todo addObject:@[@(x[i].sid), holds_fields(x[i], self.catalog) && x[i].type != 'i' ? pack_bits(field_bits(x[i], self.catalog), self.catalog)
                                                                        : [file subdataWithRange:x[i].range]]];
    }
    for (NSArray *one in todo) {
        int rc = [self patiently:^{ return [self rest:rest_one after:^{ return write_one(self.deviceID, [one[0] intValue], one[1]); }]; }];
        if (rc < 0 && rc != ERR_REFUSED) return rc;
    }
    return 0;
}

// The names of FILE that the unit has not. A file without names, or from a unit with others, leaves the unit's
- (int)writeNames:(NSArray *)file {
    NSArray *now = self.names;
    for (int i = 0; file && i < (int)now.count; i++) {
        NSString *name = name_of(self.catalog, file[i]);
        if (!name || [shown_name(name, i) isEqual:now[i]]) continue;
        int rc = [self patiently:^{ return [self rest:rest_one after:^{ NSArray *got; return name_command(self.deviceID, self.catalog, i, name, &got); }]; }];
        if (rc < 0 && rc != ERR_REFUSED) return rc;
    }
    return 0;
}

- (NSArray *)namesIn:(NSDictionary *)file {
    NSArray *names = file[@"names"];
    return [names isKindOfClass:NSArray.class] && names.count == [self.catalog[@"names"][@"count"] unsignedIntegerValue] ? names : nil;
}

- (void)restoreFrom:(NSURL *)url {
    if (self.resting) return;
    NSData *raw = [NSData dataWithContentsOfURL:url], *before = nil;
    NSDictionary *d = raw ? [NSJSONSerialization JSONObjectWithData:raw options:0 error:nil] : nil;
    BOOL ours = [d isKindOfClass:NSDictionary.class] && [d[@"format"] isEqual:@"hxtra global settings 1"] && [d[@"settings"] isKindOfClass:NSString.class];
    if (!ours) { [self alert:@"Nothing restored" text:@"That is no file of this window."]; return; }
    if (![d[@"device"] isEqual:self.device]) {
        [self alert:@"Nothing restored" text:[NSString stringWithFormat:@"It is from another unit (%@).", d[@"device"]]];
        return;
    }
    NSData *file = [[NSData alloc] initWithBase64EncodedString:d[@"settings"] options:0];
    int rc = [self read:&before];
    NSString *why = rc < 0 ? error_text(rc, self.device) : unfit(file, before, self.catalog);
    if (why) { [self alert:@"Nothing restored" text:why]; return; }
    self.saved = NO;                                                // always a copy of what a restore replaces
    if (![self safetyCopy:before]) return;
    NSArray *names = [self namesIn:d];
    rc = [self write:file over:before];
    if (rc >= 0) rc = [self writeNames:names];
    if (rc == ERR_OFFLINE) [self refresh:nil];
    else if (rc == ERR_LATE) { [self take:nil]; [self say:error_text(rc, self.device) error:YES]; }
    else [self readBack];
    NSData *after = self.all;
    if (rc < 0) {
        [self alert:@"Not everything restored" text:[error_text(rc, self.device) stringByAppendingString:@" Restore… again sends what is missing."]];
        return;
    }
    NSArray<HXRecord *> *others = after ? differences(file, after, -1, self.catalog) : nil;
    NSPredicate *sent = [NSPredicate predicateWithBlock:^(HXRecord *r, NSDictionary *b) { return (BOOL)writable(r); }];
    NSArray *kept = [others filteredArrayUsingPredicate:sent], *left = [others filteredArrayUsingPredicate:[NSCompoundPredicate notPredicateWithSubpredicate:sent]];
    NSString *rest = left.count ? [NSString stringWithFormat:@" Not restored: %@.", named(left)] : @"", *from = d[@"image"];
    BOOL lost = d[@"names"] && (!names || !self.names);
    for (int i = 0; names && i < (int)self.names.count; i++) {
        NSString *name = name_of(self.catalog, names[i]);
        lost = lost || !name || ![shown_name(name, i) isEqual:self.names[i]];
    }
    if (lost) rest = [rest stringByAppendingString:@" The instruments' names are not as in the file."];
    BOOL other = [from isKindOfClass:NSString.class] && from.length && ![from isEqual:self.catalog[@"image"] ?: @""];
    if (other) rest = [rest stringByAppendingFormat:@" The file is from another build (%@).", from];
    if (!others) [self say:@"Restored, but the unit's settings could not be read back." error:YES];
    else if (kept.count) [self alert:@"Restored, but not all" text:[NSString stringWithFormat:@"These settings are not as in the file: %@%@",
        named(kept), rest.length ? [@"." stringByAppendingString:rest] : @""]];
    else [self say:[NSString stringWithFormat:@"Restored: every setting%@ is as in the file. Settings of LoXtra may show on the unit after a "
        "restart.%@%@", left.count ? @" the window can write" : @"", preset_note(before, after), rest] error:NO];
}

// ---- the menu item

- (void)addItem {                                                   // HX Edit changes its menu bar with the unit
    for (NSMenuItem *top in NSApp.mainMenu.itemArray)
        for (NSMenuItem *i in top.submenu.itemArray) if (i.action == @selector(show:) && i.target == self) return;
    NSMenu *menu = nil;
    NSInteger at = 0;
    for (NSString *title in @[@"Command Center", @"Global EQ"]) {     // below the one, or above the other where a menu bar lacks the first
        for (NSMenuItem *top in NSApp.mainMenu.itemArray)
            for (NSMenuItem *i in top.submenu.itemArray)
                if (!menu && [i.title localizedCaseInsensitiveContainsString:title]) {
                    menu = top.submenu;
                    at = [menu indexOfItem:i] + [title isEqual:@"Command Center"];
                }
    }
    if (!menu) {
        menu = NSApp.windowsMenu ?: NSApp.mainMenu.itemArray.firstObject.submenu;
        at = menu.numberOfItems;
    }
    if (!menu) return;
    NSMenuItem *item = [[NSMenuItem alloc] initWithTitle:@"Global Settings…" action:@selector(show:) keyEquivalent:@""];
    item.target = self;
    [menu insertItem:item atIndex:at];
}
@end

static HXSettings *settings;

#ifndef SELFTEST
__attribute__((constructor)) static void start(void) {
    NSURL *url = [NSBundle.mainBundle URLForResource:@"hxtra_settings" withExtension:@"json"];
    NSData *raw = url ? [NSData dataWithContentsOfURL:url] : nil;
    NSDictionary *catalog = raw ? [NSJSONSerialization JSONObjectWithData:raw options:0 error:nil] : nil;
    if (![catalog isKindOfClass:NSDictionary.class] || !find_functions()) return;
    settings = [HXSettings new];
    settings.catalog = catalog;
    dispatch_async(dispatch_get_main_queue(), ^{
        NSTimer *t = [NSTimer scheduledTimerWithTimeInterval:1 repeats:YES block:^(NSTimer *timer) { [settings addItem]; }];
        t.tolerance = 0.5;
    });
}
#endif
