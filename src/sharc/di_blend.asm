// di_blend.asm - DI Blend: the unprocessed input added to the Main bus, as a second DI under the processed sound.
// Capture: USB out's writer, primitive 0x2aac, with channel 5 (USB 6, the dry input to the computer) runs only in the I/O
// composite 0x600000, before the Input block's meters, primitive 0x2390, on L and R; it arms them, and they leave (L + R) / 2,
// the input the mono path takes, in DB_CAP: whether a cable is plugged in or not, whatever input is selected.
// Add: the stereo bus reader, primitive 0x261a, with bus 2 (the Main bus, one instance in the app, before USB 1/2, Global EQ,
// Main and the phones) runs its stock code, then adds DB_GAIN * DB_CAP into both halves of the 32 words it wrote at I2
// (L: 16 samples, R: 16 samples), once for each capture.
// The wrappers hand on to NEXT_2AAC and NEXT_2390, what the registry held before (tools/patch_diblend.py: stock or an earlier
// feature's wrapper), so they chain with USB monitoring's and Gate Sidechain's. DB_GAIN is linear; 0 is Off.
// tools/patch_diblend.py places it in Block 3 (DB_DM_BASE, DB_PM_BASE).

.equ PEYEN,   0x200000
.equ BDCST9,  0x400000
.equ NEXT_2AAC, 0x8ce11                 // what USB out's writer entered before (stock process code by default)
.equ NEXT_2390, 0x8da6a                 // the meter's
.equ ORIG_261A, 0x8d88a                 // the stereo bus reader's stock process code
.equ DB_CH,   5                         // USB out's channel 5: USB 6, the dry input, only in the I/O composite
.equ MAIN_BUS, 2                        // the stereo bus the Output block's 0x25e8 feeds for Main
.equ HALF,    0x3F000000
.equ BLOCK,   16                        // samples a call

.section dm DB_DM_BASE
DB_GAIN:  .word GAIN_INIT               // linear, 0 = Off
DB_ARM:   .space 1                      // the Input block's meters still to come: 2 (L), 1 (R)
DB_SEQ:   .space 1                      // whole captures so far
DB_USED:  .space 1                      // DB_SEQ at the last add
DB_I0:    .space 1
DB_I2:    .space 1
DB_SAVE:  .space 9
DB_CAP:   .space 16

.section pm DB_PM_BASE
ENTRY_2AAC:                             // I0 the instance, DM(0, I0) its channel
    DM(DB_SAVE + 0) = MODE1;
    BIT CLR MODE1 PEYEN | BDCST9;
    NOP;
    DM(DB_SAVE + 1) = R0;
    DM(DB_SAVE + 2) = R1;
    R0 = DM(0, I0);
    R1 = DB_CH;
    COMP(R0, R1);
    IF NE JUMP a_out;
    R0 = 2;
    DM(DB_ARM) = R0;
a_out:
    R0 = DM(DB_SAVE + 1);
    R1 = DM(DB_SAVE + 2);
    MODE1 = DM(DB_SAVE + 0);
    NOP;
    JUMP NEXT_2AAC;

ENTRY_2390:                             // I1 the meter's 16 samples
    DM(DB_SAVE + 0) = MODE1;
    BIT CLR MODE1 PEYEN | BDCST9;
    NOP;
    DM(DB_SAVE + 1) = R0;
    R0 = DM(DB_ARM);
    R0 = PASS R0;
    IF EQ JUMP m_none;
    DM(DB_SAVE + 2) = R1;
    DM(DB_SAVE + 3) = R2;
    DM(DB_SAVE + 4) = R3;
    DM(DB_SAVE + 5) = I4;
    DM(DB_SAVE + 6) = I5;
    DM(DB_SAVE + 7) = L4;
    DM(DB_SAVE + 8) = L5;
    L4 = 0;
    L5 = 0;
    R1 = R0 - 1;
    DM(DB_ARM) = R1;
    I4 = I1;
    I5 = DB_CAP;
    R3 = HALF;
    R1 = 1;
    COMP(R0, R1);
    IF EQ JUMP m_r;
    LCNTR = BLOCK, DO m_l UNTIL LCE;    // L: half of it
      F1 = DM(I4, 1);
      F1 = F1 * F3;
m_l:  DM(I5, 1) = F1;
    JUMP m_out;
m_r:
    LCNTR = BLOCK, DO m_rl UNTIL LCE;   // R: plus half of it, and the capture is whole
      F1 = DM(I4, 1);
      F1 = F1 * F3;
      F2 = DM(0, I5);
      F1 = F1 + F2;
m_rl: DM(I5, 1) = F1;
    R1 = DM(DB_SEQ);
    R1 = R1 + 1;
    DM(DB_SEQ) = R1;
m_out:
    R1 = DM(DB_SAVE + 2);
    R2 = DM(DB_SAVE + 3);
    R3 = DM(DB_SAVE + 4);
    I4 = DM(DB_SAVE + 5);
    I5 = DM(DB_SAVE + 6);
    L4 = DM(DB_SAVE + 7);
    L5 = DM(DB_SAVE + 8);
m_none:
    R0 = DM(DB_SAVE + 1);
    MODE1 = DM(DB_SAVE + 0);
    NOP;
    JUMP NEXT_2390;

ENTRY_261A:                             // I0 the instance (DM(0, I0) its bus), I2 its 2 x 16 output words
    DM(DB_I0) = I0;
    DM(DB_I2) = I2;
    CALL ORIG_261A;
    DM(DB_SAVE + 0) = MODE1;
    BIT CLR MODE1 PEYEN | BDCST9;
    NOP;
    DM(DB_SAVE + 1) = R0;
    DM(DB_SAVE + 2) = R1;
    DM(DB_SAVE + 3) = R2;
    DM(DB_SAVE + 4) = R3;
    DM(DB_SAVE + 5) = I4;
    DM(DB_SAVE + 6) = I5;
    DM(DB_SAVE + 7) = L4;
    DM(DB_SAVE + 8) = L5;
    I4 = DM(DB_I0);
    R0 = DM(0, I4);
    R1 = MAIN_BUS;
    COMP(R0, R1);
    IF NE JUMP b_out;                   // the phones' bus: as stock
    R0 = 0;
    DM(DB_ARM) = R0;                    // an arm the meters didn't take must not catch a later meter
    R0 = DM(DB_SEQ);
    R1 = DM(DB_USED);
    COMP(R0, R1);
    IF EQ JUMP b_out;                   // no capture since the last add
    DM(DB_USED) = R0;
    F3 = DM(DB_GAIN);
    R3 = PASS R3;
    IF EQ JUMP b_out;                   // Off
    L4 = 0;
    L5 = 0;
    I4 = DB_CAP;
    I5 = DM(DB_I2);
    LCNTR = BLOCK, DO b_l UNTIL LCE;    // L half
      F1 = DM(I4, 1);
      F1 = F1 * F3;
      F2 = DM(0, I5);
      F2 = F2 + F1;
b_l:  DM(I5, 1) = F2;
    I4 = DB_CAP;
    LCNTR = BLOCK, DO b_r UNTIL LCE;    // R half
      F1 = DM(I4, 1);
      F1 = F1 * F3;
      F2 = DM(0, I5);
      F2 = F2 + F1;
b_r:  DM(I5, 1) = F2;
b_out:
    R0 = DM(DB_SAVE + 1);
    R1 = DM(DB_SAVE + 2);
    R2 = DM(DB_SAVE + 3);
    R3 = DM(DB_SAVE + 4);
    I4 = DM(DB_SAVE + 5);
    I5 = DM(DB_SAVE + 6);
    L4 = DM(DB_SAVE + 7);
    L5 = DM(DB_SAVE + 8);
    MODE1 = DM(DB_SAVE + 0);
    NOP;
    RTS;
