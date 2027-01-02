// The window of src/hxedit/settings_window.m on a unit made of a file (tests/test_hxedit_settings.py runs it):
//   hxedit_settings_unit CATALOG.json SETTINGS FOLDER < commands
// SETTINGS is the unit's answer to 0x55; FOLDER takes the safety copies. One command a line: set PAGE ITEM VALUE; save FILE; restore FILE;
// spoil ID (the next write also changes that setting); refuse CODE (the next write answers CODE); preset N (the next write brings preset N); lose N (after the next write the unit is gone for N
// questions); old (an HXtra that refuses the records of its settings); off (no unit); show PAGE FILE.png; touch (somebody changes a
// setting at the unit or in HX Edit's Preferences); front, back (the window is the key window, or no longer); refresh (the button);
// unnamed CODE N (the next N times the names are asked for, the unit answers CODE);
// name N TEXT (typed in the field of instrument N, 0...); nameless (a firmware older than the copy: no command for the names);
// tab N (the cursor goes to the name of instrument N, or to none), keys TEXT (typed there), settle (until all names are on the unit);
// field N (the cursor goes to the number of item N of the page), enter, leave (the cursor goes nowhere); pick N CHOICE (the pop-up button
// of item N);
// turn PAGE (the user goes to that page while the unit takes over the next change); wait SECONDS (of the unit's time); menu TITLE|TITLE|... (a
// menu bar whose Window menu has these items, - is a line; the answer's "menu" has them with the window's own).
// After each a line of JSON: the status line, an alert, the writes, the unit's settings, the page's values, how often the unit was
// asked for all settings, how wide the page's lists and numbers are ("widths"), the page's texts ("labels"), the window's teal ones ("teal"), whether it fits in the window's width ("fits"), how many of the page's controls can be used ("usable") and how many could at any time while the unit took over
// a change ("loose"), and how often it was asked something while it still took over a change (that hangs an HX Stomp).
// How long the unit takes is this file's own, not the window's: a window that waits less than that is caught. The times are a guess
// too (no unit was measured), a little below what the window waits. Both run at a tenth of their time.
#define SELFTEST
#include "../src/hxedit/settings_window.m"

static NSMutableData *unit;
static NSMutableArray *writes;
static int spoil = -1, preset = -1, refuse, offline, lose, gone;
static NSMutableArray<NSString *> *instruments;                      // their names, nil: none to ask for
static BOOL floats, old;                                          // old: an HXtra whose 0x19 refuses the records of virtual settings
static NSDate *busy;                                                // until then the unit takes over a change
static int early, reads, loose, turn = -1, unnamed, unnamed_for;
static const double SCALE = 0.1, TAKES = 0.9 * SCALE, TAKES_LATE = 9 * SCALE;   // a change it confirms, and one it does not in time

static void busy_for(double seconds) { busy = [NSDate dateWithTimeIntervalSinceNow:seconds]; }

static NSData *name_bytes(void) {                                   // the command's answer
    NSMutableData *out = [NSMutableData dataWithLength:56];
    for (int i = 0; i < 7; i++) memcpy((char *)out.mutableBytes + 8 * i, instruments[i].UTF8String, instruments[i].length);
    return out;
}

static int command(uint8_t cmd, NSData *params, uint32_t device, NSData **reply) {
    if (offline) return ERR_OFFLINE;
    if (gone) { gone--; return ERR_OFFLINE; }
    if (busy.timeIntervalSinceNow > 0) early++;
    if (cmd == 0x55) { reads++; *reply = [unit copy]; return 0; }
    const uint8_t *p = params.bytes;
    BOOL names = instruments && cmd == 0x2c;
    if (cmd == 0x2c && !names) return ERR_REFUSED;
    if (names && p[1] >= 7 && unnamed_for) {
        unnamed_for--;
        if (unnamed == ERR_LATE) busy_for(TAKES_LATE);
        return unnamed;
    }
    if (names && p[1] >= 7) { *reply = name_bytes(); return 0; }
    NSMutableString *hex = [NSMutableString stringWithFormat:@"%02x:", cmd];
    for (NSUInteger i = 0; i < MIN(params.length, 12); i++) [hex appendFormat:@"%02x", ((const uint8_t *)params.bytes)[i]];
    [writes addObject:hex];
    busy_for(refuse == ERR_LATE ? TAKES_LATE : TAKES);
    if (refuse) { int rc = refuse; refuse = 0; return rc; }
    if (names) {
        NSString *name = [[[NSString alloc] initWithBytes:p + 3 length:8 encoding:NSASCIIStringEncoding] stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceCharacterSet];
        instruments[p[1]] = name.length ? name : [NSString stringWithFormat:@"Inst %d", p[1] + 1];
        HXRecord *r = record_of(records(unit), 40);                 // the HX Stomp's: one of the records that hold them
        ((uint8_t *)unit.mutableBytes)[r.range.location] ^= 1;
        *reply = name_bytes();
        return 0;
    }
    int sid = p[3] << 8 | p[4];
    HXRecord *r = record_of(records(unit), sid);
    if (cmd != 0x19 || !r || (floats && sid >= 105 && sid <= 116 && (old || p[6] == 0xca))) return ERR_REFUSED;
    [unit replaceBytesInRange:r.range withBytes:p + 6 length:params.length - 6];
    if (spoil >= 0) { HXRecord *r = record_of(records(unit), spoil); ((uint8_t *)unit.mutableBytes)[r.range.location] ^= 1; spoil = -1; }
    if (preset >= 0) { HXRecord *r = record_of(records(unit), PRESET); ((uint8_t *)unit.mutableBytes)[r.range.location] = preset; preset = -1; }
    gone = lose;
    lose = 0;
    return 0;
}

@interface Tested : HXSettings
@property (readonly) NSArray *rows;                                 // what the page's fields and pop-up buttons show; a field that is off as null
@property NSURL *folder;
@property NSString *alerted;
@end
@implementation Tested
- (NSArray *)rows {
    NSMutableArray *out = [NSMutableArray array], *todo = [NSMutableArray arrayWithObject:self.scroll.documentView];
    while (todo.count) {
        NSView *v = todo[0];
        [todo removeObjectAtIndex:0];
        if ([v isKindOfClass:NSPopUpButton.class]) [out addObject:((NSPopUpButton *)v).titleOfSelectedItem ?: @""];
        else if ([v isKindOfClass:NSTextField.class] && ((NSTextField *)v).editable) [out addObject:((NSTextField *)v).enabled ? (id)((NSTextField *)v).stringValue : NSNull.null];
        [todo addObjectsFromArray:v.subviews];
    }
    return out;
}
- (id)control:(SEL)action tag:(int)n {                              // of the page; nil: none of them, as after a click elsewhere
    NSMutableArray<NSView *> *todo = [@[self.scroll.documentView] mutableCopy];
    for (NSView *v; (v = todo.lastObject);) {
        [todo removeLastObject];
        if ([v isKindOfClass:NSControl.class] && ((NSControl *)v).action == action && v.tag == n) return v;
        [todo addObjectsFromArray:v.subviews];
    }
    return nil;
}
- (NSURL *)safetyFolder { return self.folder; }
- (void)alert:(NSString *)title text:(NSString *)text { self.alerted = [NSString stringWithFormat:@"%@: %@", title, text]; }
@end

static NSArray<NSString *> *labels_of(NSView *v) {
    if ([v isKindOfClass:NSTextField.class] && ![(NSTextField *)v isEditable]) return @[[(NSTextField *)v stringValue]];
    NSMutableArray *out = [NSMutableArray array];
    for (NSView *s in v.subviews) [out addObjectsFromArray:labels_of(s)];
    return out;
}

static NSArray<NSString *> *teal_of(NSView *v) {                    // the texts drawn in teal: LoXtra's names and the legend
    if (v.hidden) return @[];
    if ([v isKindOfClass:NSTextField.class] && ![(NSTextField *)v isEditable])
        return [[(NSTextField *)v textColor] isEqual:NSColor.systemTealColor] ? @[[(NSTextField *)v stringValue]] : @[];
    NSMutableArray *out = [NSMutableArray array];
    for (NSView *s in v.subviews) [out addObjectsFromArray:teal_of(s)];
    return out;
}

static int usable(NSView *v, id target) {
    NSControl *c = (NSControl *)v;
    int n = [v isKindOfClass:NSControl.class] && c.target == target && c.enabled && c.action != @selector(named:);      // names wait their turn
    for (NSView *s in v.subviews) n += usable(s, target);
    return n;
}

int main(int argc, char **argv) {
    @autoreleasepool {
        [NSApplication sharedApplication];
        Tested *w = [Tested new];
        w.catalog = [NSJSONSerialization JSONObjectWithData:[NSData dataWithContentsOfFile:@(argv[1])] options:0 error:nil];
        w.folder = [NSURL fileURLWithPath:@(argv[3])];
        unit = [NSMutableData dataWithContentsOfFile:@(argv[2])];
        floats = [w.catalog[@"floats"] boolValue];
        if (w.catalog[@"names"]) instruments = [@[@"Inst 1", @"Inst 2", @"Inst 3", @"Inst 4", @"Inst 5", @"Inst 6", @"Inst 7"] mutableCopy];
        rest_one *= SCALE;
        rest_late *= SCALE;
        [w build];
        // What a user does meanwhile: another window in front and back, a click
        [NSTimer scheduledTimerWithTimeInterval:0.03 repeats:YES block:^(NSTimer *t) { 
            if (!w.resting) return;
            if (turn >= 0) { [w.pages selectRowIndexes:[NSIndexSet indexSetWithIndex:turn] byExtendingSelection:NO]; turn = -1; }
            loose = MAX(loose, usable(w.scroll.documentView, w));
            [w windowDidBecomeKey:nil];
            [w set:w.items[0] to:0];
        }];
        [w refresh:nil];
        reads = 0;
        char line[2000], file[1500];
        NSMenu *shown = nil;
        while (fgets(line, sizeof line, stdin)) {
            int page = 0, item = 0;
            double value, seconds;
            writes = [NSMutableArray array];
            w.alerted = nil;
            if (sscanf(line, "set %d %d %lf", &page, &item, &value) == 3) {
                [w.pages selectRowIndexes:[NSIndexSet indexSetWithIndex:page] byExtendingSelection:NO];
                [w set:w.items[item] to:value];
            } else if (sscanf(line, "save %1499[^\n]", file) == 1) [w save:unit names:w.names to:[NSURL fileURLWithPath:@(file)]];
            else if (sscanf(line, "restore %1499[^\n]", file) == 1) [w restoreFrom:[NSURL fileURLWithPath:@(file)]];
            else if (sscanf(line, "show %d %1499[^\n]", &page, file) == 2) {
                [w.pages selectRowIndexes:[NSIndexSet indexSetWithIndex:page] byExtendingSelection:NO];
                NSView *v = w.window.contentView;
                [w.window layoutIfNeeded];
                NSBitmapImageRep *rep = [v bitmapImageRepForCachingDisplayInRect:v.bounds];
                [v cacheDisplayInRect:v.bounds toBitmapImageRep:rep];
                [[rep representationUsingType:NSBitmapImageFileTypePNG properties:@{}] writeToFile:@(file) atomically:YES];
            } else if (sscanf(line, "spoil %d", &spoil) == 1 || sscanf(line, "refuse %d", &refuse) == 1
                       || sscanf(line, "preset %d", &preset) == 1 || sscanf(line, "lose %d", &lose) == 1 || sscanf(line, "turn %d", &turn) == 1
                       || sscanf(line, "unnamed %d %d", &unnamed, &unnamed_for) == 2) continue;
            else if (sscanf(line, "wait %lf", &seconds) == 1) [w pass:seconds * SCALE];
            else if (!strncmp(line, "touch", 5)) { busy_for(TAKES); continue; }
            else if (!strncmp(line, "front", 5)) [w windowDidBecomeKey:nil];
            else if (!strncmp(line, "back", 4)) [w windowDidResignKey:nil];
            else if (!strncmp(line, "refresh", 7)) [w refresh:nil];
            else if (!strncmp(line, "nameless", 8)) { instruments = nil; [w refresh:nil]; }
            else if (sscanf(line, "name %d%1499[^\n]", &item, file) == 2) {
                NSTextField *f = [NSTextField textFieldWithString:@(file + 1)];
                f.tag = item;
                [w named:f];
                [w writeWaiting];
            }
            else if (sscanf(line, "tab %d", &item) == 1) [w.window makeFirstResponder:[w control:@selector(named:) tag:item]];
            else if (sscanf(line, "field %d", &item) == 1) [w.window makeFirstResponder:[w control:@selector(typed:) tag:item]];
            else if (!strncmp(line, "enter", 5)) [(NSTextView *)w.window.firstResponder insertNewline:nil];
            else if (!strncmp(line, "leave", 5)) [w.window makeFirstResponder:nil];
            else if (sscanf(line, "pick %d %d", &page, &item) == 2) {
                NSPopUpButton *b = [w control:@selector(picked:) tag:page];
                [b selectItemAtIndex:item];
                [b sendAction:b.action to:b.target];
            }
            else if (sscanf(line, "keys %1499[^\n]", file) == 1) [(NSTextView *)w.window.firstResponder insertText:@(file) replacementRange:NSMakeRange(NSNotFound, 0)];
            else if (!strncmp(line, "settle", 6)) { [w pass:0.01]; while (w.waiting.count || w.resting) [w pass:0.01]; }
            else if (!strncmp(line, "old", 3)) { old = YES; continue; }
            else if (sscanf(line, "menu %1499[^\n]", file) == 1) {
                NSMenu *bar = [NSMenu new];
                shown = [[NSMenu alloc] initWithTitle:@"Window"];
                for (NSString *title in @[@"HX Edit", @"Window"]) {
                    NSMenuItem *top = [bar addItemWithTitle:title action:nil keyEquivalent:@""];
                    top.submenu = [title isEqual:@"Window"] ? shown : [[NSMenu alloc] initWithTitle:title];
                }
                for (NSString *title in [@(file) componentsSeparatedByString:@"|"])
                    [shown addItem:[title isEqual:@"-"] ? NSMenuItem.separatorItem : [[NSMenuItem alloc] initWithTitle:title action:nil keyEquivalent:@""]];
                NSApp.mainMenu = bar;
                NSApp.windowsMenu = shown;
                [w addItem];
                [w addItem];                                        // the timer asks every second
            }
            else if (!strncmp(line, "off", 3)) { offline = 1; [w refresh:nil]; }
            NSMutableArray *values = [NSMutableArray array];
            for (NSDictionary *i in w.items) [values addObject:(w.all ? value_of(i, records(w.all), w.catalog) : nil) ?: NSNull.null];
            [w.window layoutIfNeeded];
            NSMutableArray *widths = [NSMutableArray array];        // of the page's lists and numbers
            for (int i = 0; i < (int)w.items.count; i++) {
                NSView *c = [w control:@selector(picked:) tag:i] ?: [w control:@selector(typed:) tag:i];
                [widths addObject:@([c alignmentRectForFrame:c.frame].size.width)];
            }
            NSMutableArray *titles = [NSMutableArray array];
            for (NSMenuItem *i in shown.itemArray) [titles addObject:i.separatorItem ? @"-" : i.title];
            NSDictionary *out = @{@"menu": titles, @"status": w.status.stringValue, @"alert": w.alerted ?: @"", @"writes": writes, @"values": values, @"names": w.names ?: @[], @"typing": [w.window.firstResponder isKindOfClass:NSText.class] ? @[@([(id)[(NSText *)w.window.firstResponder delegate] tag]), [(NSText *)w.window.firstResponder string]] : @[], @"rows": w.rows, @"widths": widths, @"labels": labels_of(w.scroll.documentView), @"teal": teal_of(w.window.contentView), @"fits": @(w.scroll.documentView.fittingSize.width <= w.scroll.contentView.bounds.size.width), @"tip": [[w control:@selector(named:) tag:0] toolTip] ?: @"", @"early": @(early), @"reads": @(reads), @"loose": @(loose), @"usable": @(usable(w.scroll.documentView, w)),
                                  @"unit": [unit base64EncodedStringWithOptions:0]};
            printf("%s\n", [[NSString alloc] initWithData:[NSJSONSerialization dataWithJSONObject:out options:0 error:nil] encoding:NSUTF8StringEncoding].UTF8String);
        }
    }
    return 0;
}
