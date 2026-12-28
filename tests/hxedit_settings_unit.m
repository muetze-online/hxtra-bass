// The window of src/hxedit/settings_window.m on a unit made of a file (tests/test_hxedit_settings.py runs it):
//   hxedit_settings_unit CATALOG.json SETTINGS FOLDER < commands
// SETTINGS is the unit's answer to 0x55; FOLDER takes the safety copies. One command a line: set PAGE ITEM VALUE; save FILE; restore FILE;
// spoil ID (the next write also changes that setting); refuse CODE (the next write answers CODE); off (no unit); show PAGE FILE.png.
// After each a line of JSON: the status line, an alert, the writes, the unit's settings, the page's values.
#define SELFTEST
#include "../src/hxedit/settings_window.m"

static NSMutableData *unit;
static NSMutableArray *writes;
static int spoil = -1, refuse, offline;
static BOOL upload;

static int command(uint8_t cmd, NSData *params, uint32_t device, NSData **reply) {
    if (offline) return ERR_OFFLINE;
    if (cmd == 0x55) { *reply = [unit copy]; return 0; }
    NSMutableString *hex = [NSMutableString stringWithFormat:@"%02x:", cmd];
    for (NSUInteger i = 0; i < MIN(params.length, 12); i++) [hex appendFormat:@"%02x", ((const uint8_t *)params.bytes)[i]];
    [writes addObject:hex];
    if (refuse) { int rc = refuse; refuse = 0; return rc; }
    if (cmd == 0x56) unit = [[params subdataWithRange:NSMakeRange(5, params.length - 5)] mutableCopy];
    else {
        const uint8_t *p = params.bytes;
        int sid = p[3] << 8 | p[4];
        HXRecord *r = record_of(records(unit), sid);
        if (!r || (upload && sid >= 105 && sid <= 116)) return -21;
        [unit replaceBytesInRange:r.range withBytes:p + 6 length:params.length - 6];
    }
    if (spoil >= 0) { HXRecord *r = record_of(records(unit), spoil); ((uint8_t *)unit.mutableBytes)[r.range.location] ^= 1; spoil = -1; }
    return 0;
}

@interface Tested : HXSettings
@property NSURL *folder;
@property NSString *alerted;
@end
@implementation Tested
- (NSURL *)safetyFolder { return self.folder; }
- (void)alert:(NSString *)title text:(NSString *)text { self.alerted = [NSString stringWithFormat:@"%@: %@", title, text]; }
@end

int main(int argc, char **argv) {
    @autoreleasepool {
        [NSApplication sharedApplication];
        Tested *w = [Tested new];
        w.catalog = [NSJSONSerialization JSONObjectWithData:[NSData dataWithContentsOfFile:@(argv[1])] options:0 error:nil];
        w.folder = [NSURL fileURLWithPath:@(argv[3])];
        unit = [NSMutableData dataWithContentsOfFile:@(argv[2])];
        upload = [w.catalog[@"upload"] boolValue];
        [w build];
        [w refresh:nil];
        char line[2000], file[1500];
        while (fgets(line, sizeof line, stdin)) {
            int page = 0, item = 0;
            double value;
            writes = [NSMutableArray array];
            w.alerted = nil;
            if (sscanf(line, "set %d %d %lf", &page, &item, &value) == 3) {
                [w.pages selectRowIndexes:[NSIndexSet indexSetWithIndex:page] byExtendingSelection:NO];
                [w set:w.items[item] to:value];
            } else if (sscanf(line, "save %1499[^\n]", file) == 1) [w save:unit to:[NSURL fileURLWithPath:@(file)]];
            else if (sscanf(line, "restore %1499[^\n]", file) == 1) [w restoreFrom:[NSURL fileURLWithPath:@(file)]];
            else if (sscanf(line, "show %d %1499[^\n]", &page, file) == 2) {
                [w.pages selectRowIndexes:[NSIndexSet indexSetWithIndex:page] byExtendingSelection:NO];
                NSView *v = w.window.contentView;
                [w.window layoutIfNeeded];
                NSBitmapImageRep *rep = [v bitmapImageRepForCachingDisplayInRect:v.bounds];
                [v cacheDisplayInRect:v.bounds toBitmapImageRep:rep];
                [[rep representationUsingType:NSBitmapImageFileTypePNG properties:@{}] writeToFile:@(file) atomically:YES];
            } else if (sscanf(line, "spoil %d", &spoil) == 1 || sscanf(line, "refuse %d", &refuse) == 1) continue;
            else if (!strncmp(line, "off", 3)) { offline = 1; [w refresh:nil]; }
            NSMutableArray *values = [NSMutableArray array];
            for (NSDictionary *i in w.items) [values addObject:(w.all ? value_of(i, records(w.all), w.catalog) : nil) ?: NSNull.null];
            NSDictionary *out = @{@"status": w.status.stringValue, @"alert": w.alerted ?: @"", @"writes": writes, @"values": values,
                                  @"unit": [unit base64EncodedStringWithOptions:0]};
            printf("%s\n", [[NSString alloc] initWithData:[NSJSONSerialization dataWithJSONObject:out options:0 error:nil] encoding:NSUTF8StringEncoding].UTF8String);
        }
    }
    return 0;
}
