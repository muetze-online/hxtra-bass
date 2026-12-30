// floor_di_blend.asm - DI Blend on the Helix Floor: the unprocessed input added wherever an Output block sends to. The HX Stomp's
// src/sharc/di_blend.asm has one Output block (Main) and one DSP; the Floor has four Output blocks (path 1A, 1B on DSP 0, 2A, 2B on
// DSP 1), each with its own target, and two DSPs booting this same code.
// Everything is added on DSP 0: path 1's input runs there, and the buses every target goes through are read there once a block
// (0x261a stereo 0..9, 0x2618 mono 0..3) and linked on to DSP 1, whose own Output blocks feed the same buses there. On DSP 1 the
// code never captures, so it adds nothing.
// Capture: the mono bus writer 0x25e6 with bus 8 (one instance, in DSP 0's root graph right before Input 1A's composite) arms
// the input's meters, primitive 0x2390, on L and R; they leave (L + R) / 2 in DB_CAP: the input as selected, before its gate.
// Add: each bus reader runs its stock code, then, for each Output block that feeds the bus and isn't Off, adds the block's gain
// times the capture DB_DLY[o] samples back to what it wrote at I2 (stereo 2 x 16 samples, mono 16), once for each capture and bus
// (DB_DONE): with Input 1A not running (the tuner) nothing is added.
// Load: DDR2 is slow to read word by word, and beside NAM this code runs from there too (tools/floor_sharc.py), on a DSP two NAM
// blocks nearly fill. So DB_CAP, on chip, holds the block the buses add, DB_HELD says which: a bus only goes to the ring for a
// delay other than the last one's. DB_ON has the buses an Output block that isn't Off feeds; without any nothing is captured,
// and beside NAM the guards (tools/patch_floor_diblend.py) send only those buses, bus 8's writer and armed meters here.
// DI Delay: the first add after a whole capture (DB_HELD < 0) puts it into a ring of RING_N samples in DDR2, as on the HX Stomp
// (DB_RING, RING_N, DL_MAX: di_blend.asm's, which tools/patch_floor_diblend.py checks; free between Heap 6's end 0x325df4 and
// Heap c 0x328000, zero-filled by the build): once per capture whatever buses follow, so a second capture before an add (a silent
// one) doesn't step the ring. Each block reads its 16 samples DB_DLY[o] back from the capture just written, through circular
// addressing (B4/L4); 0 is the capture itself, still in DB_CAP. While every Output block is Off nothing is captured and the ring
// stands still, so the control function that turns the last one off empties it (DB_WPOS < 0): on again, a delay starts with silence
// and not with what was played before.
// Level and target: USB Input Trim (usbInGain0_1, pid 1 of two Level gains 0x80 of DSP 0) carries a code for each Output block o,
//   2^21 + (o << 19 | select << 15 | n),  n = 0 Off, else 100 * dB + 16001 (dB -160..+40)
// select the block's target as its hidden parameter counts it (DB_TARGET: the buses it feeds), dB the DI Blend knob plus Output
// Level (src/m4/floor/floor_di_blend.s). 0x80's control function, outermost, takes every value of [2^21, 2^22) and hands none of
// it on; the gain is 2^y, y = dB * log2(10) / 20, by its Taylor series as on the Stomp (below 0.00003 dB), kept with the buses the
// target feeds (DB_OUT). The delay rides in a band of its own, every value of [2^22, 2^23):
//   2^22 + (o << 19 | D),  D the block's delay in samples (0..DL_MAX, more is DL_MAX)
// taken into DB_DLY[o] and handed on neither. Everything else goes on to NEXT_CTRL_80 as it came.
// tools/patch_floor_diblend.py places it in Block 3 (DB_DM_BASE, DB_PM_BASE) and gives NEXT_* what the registry held before.

.equ PEYEN,   0x200000
.equ BDCST9,  0x400000
.equ NEXT_25E6, 0x8dc1f                 // the mono bus writer
.equ NEXT_2390, 0x8db5f                 // the meter
.equ NEXT_261A, 0x8d953                 // the stereo bus reader
.equ NEXT_2618, 0x8d93b                 // the mono bus reader
.equ NEXT_CTRL_80, 0x61095d             // the Level gain's control function
.equ ARM_BUS, 8
.equ STEREO, 10                         // stereo buses 0..9 can be a target; bus bits 0..9
.equ MONO, 4                            // mono buses 0..3 (Send 1/2, 3/4); bus bits 10..13
.equ GAIN_PID, 1
.equ BAND_LO,  0x49FFFFFC               // 2^21 - 0.5
.equ BAND_HI,  0x4A7FFFFE               // 2^22 - 0.5
.equ CODE,     0x200000                 // 2^21
.equ N_0DB,    16001
.equ K,        0x3AD9B4B5               // log2(10) / 20 / 100: y per code step
.equ C1,       0x3F317218               // ln(2)^k / k!
.equ C2,       0x3E75FDF0
.equ C3,       0x3D635847
.equ C4,       0x3C1D955B
.equ C5,       0x3AAEC3FF
.equ C6,       0x39218489
.equ C7,       0x377FE5FE
.equ ONE,      0x3F800000
.equ EXP_BIAS, 127
.equ HALF,    0x3F000000
.equ BLOCK,   16                        // samples a call
.equ DL_HI,   0x4AFFFFFF                // 2^23 - 0.5: the delay band's top
.equ DB_RING, 0x327800                  // the delay ring in DDR2 (di_blend.asm's)
.equ RING_N,  976                       // 61 blocks: DL_MAX + BLOCK, so a capture never wraps
.equ DL_MAX,  960                       // 20 ms at 48 kHz
.equ EMPTY,   0xFFFFFC30                // -RING_N
.equ ALL_BUSES, 0x3FFF

.section dm DB_DM_BASE
DB_ARM:    .space 1                     // Input 1A's meters still to come: 2 (L), 1 (R)
DB_DONE:   .word 0x3FFF                 // the buses that have this capture (bit = DB_BUS index); all: none waits
DB_I0:     .space 1
DB_I2:     .space 1
DB_HELD:   .space 1                     // what DB_CAP holds: the DI this many samples late; < 0 a whole capture not in the ring yet
DB_WPOS:   .space 1                     // where the next capture goes in the ring (a multiple of BLOCK); less RING_N in the first turn
                                        // after EMPTY, when only what is before it was written since
DB_SAVE:   .space 11
DB_ON:     .space 1                     // the buses an Output block that isn't Off feeds
DB_OUT:    .space 8                     // Output blocks 1A 1B 2A 2B: {linear gain, the buses it feeds}
DB_DLY:    .space 4                     // their delays, samples
DB_TARGET:                              // select -> the buses it feeds (Multi and Digital without the stock's bus 6, which no
                                        // output reads and tools/patch_floor_phones.py takes for the headphones)
    .word 0, 0xBC, 0x1, 0x2, 0x3, 0x4, 0x8, 0xC00, 0x3000, 0x30, 0x80, 0x100, 0x200, 0, 0, 0
DB_CAP:    .space 16

.section pm DB_PM_BASE
ENTRY_25E6:                             // I0 the instance, DM(0, I0) its bus
    DM(DB_SAVE + 0) = MODE1;
    BIT CLR MODE1 PEYEN | BDCST9;
    NOP;
    DM(DB_SAVE + 1) = R0;
    DM(DB_SAVE + 2) = R1;
    R0 = DM(0, I0);
    R1 = ARM_BUS;
    COMP(R0, R1);
    IF NE JUMP a_out;
    R0 = DM(DB_ON);
    R0 = PASS R0;
    IF EQ JUMP a_out;
    R0 = 2;
    DM(DB_ARM) = R0;
a_out:
    R0 = DM(DB_SAVE + 1);
    R1 = DM(DB_SAVE + 2);
    MODE1 = DM(DB_SAVE + 0);
    NOP;
    JUMP NEXT_25E6;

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
    R1 = RING_N;                        // DB_CAP holds no delay's block from here on
    DM(DB_HELD) = R1;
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
    R1 = 0;
    DM(DB_DONE) = R1;
    R1 = R1 - 1;
    DM(DB_HELD) = R1;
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
    CALL NEXT_261A;
    CALL b_save;
    R1 = STEREO;
    COMP(R0, R1);
    IF GE JUMP b_out;
    JUMP b_add;

ENTRY_2618:                             // the same with 16 output words
    DM(DB_I0) = I0;
    DM(DB_I2) = I2;
    CALL NEXT_2618;
    CALL b_save;
    R1 = MONO;
    COMP(R0, R1);
    IF GE JUMP b_out;
    R1 = STEREO;
    R0 = R0 + R1;
b_add:                                  // R0 the bus as its bit counts it
    R1 = 0;
    DM(DB_ARM) = R1;                    // an arm the meters didn't take must not catch a later meter
    R4 = 1;
    R4 = LSHIFT R4 BY R0;
    R2 = DM(DB_DONE);
    R3 = R2 AND R4;
    IF NE JUMP b_out;                   // it has this capture
    R2 = R2 OR R4;
    DM(DB_DONE) = R2;
    L4 = 0;
    L5 = 0;
    R1 = DM(DB_OUT + 1);                // 1A
    R1 = R1 AND R4;
    IF EQ JUMP b_1b;
    R3 = DM(DB_OUT + 0);
    R3 = PASS R3;
    IF EQ JUMP b_1b;                    // Off
    R2 = DM(DB_DLY + 0);
    CALL b_mix;
b_1b:
    R1 = DM(DB_OUT + 3);
    R1 = R1 AND R4;
    IF EQ JUMP b_2a;
    R3 = DM(DB_OUT + 2);
    R3 = PASS R3;
    IF EQ JUMP b_2a;
    R2 = DM(DB_DLY + 1);
    CALL b_mix;
b_2a:
    R1 = DM(DB_OUT + 5);
    R1 = R1 AND R4;
    IF EQ JUMP b_2b;
    R3 = DM(DB_OUT + 4);
    R3 = PASS R3;
    IF EQ JUMP b_2b;
    R2 = DM(DB_DLY + 2);
    CALL b_mix;
b_2b:
    R1 = DM(DB_OUT + 7);
    R1 = R1 AND R4;
    IF EQ JUMP b_out;
    R3 = DM(DB_OUT + 6);
    R3 = PASS R3;
    IF EQ JUMP b_out;
    R2 = DM(DB_DLY + 3);
    CALL b_mix;
b_out:
    R0 = DM(DB_SAVE + 1);
    R1 = DM(DB_SAVE + 2);
    R2 = DM(DB_SAVE + 3);
    R3 = DM(DB_SAVE + 4);
    R4 = DM(DB_SAVE + 9);
    L4 = DM(DB_SAVE + 7);
    L5 = DM(DB_SAVE + 8);
    B4 = DM(DB_SAVE + 10);              // sets I4 too: I4 goes back after it
    I4 = DM(DB_SAVE + 5);
    I5 = DM(DB_SAVE + 6);
    MODE1 = DM(DB_SAVE + 0);
    NOP;
    RTS (LR);                           // as the stock kernels return

b_mix:                                  // F3 a block's gain, R2 its delay: its DI onto the words at DB_I2; R0 the bus
    R1 = DM(DB_HELD);
    COMP(R1, R2);
    IF EQ JUMP b_held;
    DM(DB_HELD) = R2;
    R1 = PASS R1;
    IF GE JUMP b_load;
    I4 = DB_CAP;                        // the capture into the ring, once
    R1 = DM(DB_WPOS);
    R2 = RING_N;
    R1 = PASS R1;
    IF LT R1 = R1 + R2;
    R2 = DB_RING;
    R2 = R1 + R2;
    I5 = R2;
    LCNTR = BLOCK, DO b_w UNTIL LCE;
      F2 = DM(I4, 1);
b_w:  DM(I5, 1) = F2;
    R1 = DM(DB_WPOS);
    R2 = BLOCK;
    R1 = R1 + R2;
    R2 = RING_N;
    COMP(R1, R2);
    IF GE R1 = R1 - R1;
    DM(DB_WPOS) = R1;
    R2 = DM(DB_HELD);
    R2 = PASS R2;
    IF EQ JUMP b_held;                  // no delay: the capture itself
b_load:                                 // the ring's block R2 samples before the last capture, which starts at WPOS - BLOCK
    R1 = DM(DB_WPOS);
    R2 = R1 - R2;
    R1 = BLOCK;
    R2 = R2 - R1;
    IF GE JUMP b_pos;
    R1 = RING_N;
b_turn:                                 // once, or twice in the first turn
    R2 = R2 + R1;
    IF LT JUMP b_turn;
b_pos:
    R1 = DB_RING;
    R2 = R2 + R1;
    B4 = R1;
    L4 = RING_N;
    I4 = R2;
    I5 = DB_CAP;
    LCNTR = BLOCK, DO b_r1 UNTIL LCE;
      F2 = DM(I4, 1);
b_r1: DM(I5, 1) = F2;
    L4 = 0;
    R1 = DM(DB_WPOS);
    R1 = PASS R1;
    IF GE JUMP b_held;
    R2 = DM(DB_HELD);                   // the first turn: the samples from before it, R2 + BLOCK - (WPOS + RING_N) of them, are 0
    R2 = R2 - R1;
    R1 = DL_MAX;
    R2 = R2 - R1;
    IF LE JUMP b_held;
    R1 = BLOCK;
    COMP(R2, R1);
    IF GT R2 = PASS R1;
    I4 = DB_CAP;
    R1 = 0;
    LCNTR = R2, DO b_z UNTIL LCE;
      NOP;
b_z:  DM(I4, 1) = R1;
b_held:
    I4 = DB_CAP;
    I5 = DM(DB_I2);
    LCNTR = BLOCK, DO b_l UNTIL LCE;    // L half, or the mono bus
      F1 = DM(I4, 1);
      F1 = F1 * F3;
      F2 = DM(0, I5);
      F2 = F2 + F1;
b_l:  DM(I5, 1) = F2;
    R1 = STEREO;
    COMP(R0, R1);
    IF GE JUMP b_mixed;
    I4 = DB_CAP;
    LCNTR = BLOCK, DO b_r UNTIL LCE;    // R half
      F1 = DM(I4, 1);
      F1 = F1 * F3;
      F2 = DM(0, I5);
      F2 = F2 + F1;
b_r:  DM(I5, 1) = F2;
b_mixed:
    RTS;

b_save:                                 // the registers the add takes; R0 the instance's bus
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
    DM(DB_SAVE + 9) = R4;
    DM(DB_SAVE + 10) = B4;
    I4 = DM(DB_I0);
    R0 = DM(0, I4);
    RTS;

CTRL_80:                                // (pid R4, the value at R8, the gain's state R12): a C function, scratch R0-R2 R4 R8 R12 I4 I12
    R2 = GAIN_PID;
    COMP(R4, R2);
    IF NE JUMP NEXT_CTRL_80;
    I4 = R8;
    R0 = DM(0, I4);
    R2 = BAND_LO;
    COMP(F0, F2);
    IF LT JUMP NEXT_CTRL_80;
    R2 = BAND_HI;
    COMP(F0, F2);
    IF GE JUMP c_delay;
    R12 = FIX F0;
    R1 = 0;                             // the gain: Off
    R0 = FEXT R12 BY 0:15;              // n
    R0 = PASS R0;
    IF EQ JUMP c_set;
    R2 = N_0DB;
    R0 = R0 - R2;
    F0 = FLOAT R0;
    R2 = K;
    F0 = F0 * F2;                       // y
    R1 = TRUNC F0;
    F2 = FLOAT R1;
    F0 = F0 - F2;                       // f = y - TRUNC y, in (-1, 1)
    R4 = C7;
    R8 = C6;
    F4 = F4 * F0;
    F4 = F4 + F8;
    R8 = C5;
    F4 = F4 * F0;
    F4 = F4 + F8;
    R8 = C4;
    F4 = F4 * F0;
    F4 = F4 + F8;
    R8 = C3;
    F4 = F4 * F0;
    F4 = F4 + F8;
    R8 = C2;
    F4 = F4 * F0;
    F4 = F4 + F8;
    R8 = C1;
    F4 = F4 * F0;
    F4 = F4 + F8;
    R8 = ONE;
    F4 = F4 * F0;
    F4 = F4 + F8;                       // 2^f
    R2 = EXP_BIAS;
    R1 = R1 + R2;
    R1 = LSHIFT R1 BY 23;               // 2^(TRUNC y)
    F1 = F4 * F1;
c_set:
    R2 = FEXT R12 BY 15:4;              // select
    R0 = DB_TARGET;
    R0 = R0 + R2;
    I4 = R0;
    R4 = DM(0, I4);                     // the buses it feeds
    R0 = FEXT R12 BY 19:2;              // the Output block
    R0 = R0 + R0;
    R2 = DB_OUT;
    R0 = R0 + R2;
    I4 = R0;
    DM(0, I4) = R1;
    DM(1, I4) = R4;
    R0 = 0;                             // the buses of the blocks that aren't Off
    I4 = DB_OUT;
    LCNTR = 4, DO c_on UNTIL LCE;
      R1 = DM(I4, 1);
      R2 = DM(I4, 1);
      R1 = PASS R1;
c_on: IF NE R0 = R0 OR R2;
    DM(DB_ON) = R0;
    R0 = PASS R0;
    IF NE JUMP c_ret;
    DM(DB_ARM) = R0;                    // all Off: no capture is left for the next On, not in the ring either
    R0 = ALL_BUSES;
    DM(DB_DONE) = R0;
    R0 = EMPTY;
    DM(DB_WPOS) = R0;
c_ret:
    R0 = 0;
    I12 = DM(M7, I6);
    JUMP (M14, I12) (DB);
    NOP;
    RFRAME;

c_delay:                                // above the level band: the delay band, or not ours
    R2 = DL_HI;
    COMP(F0, F2);
    IF GE JUMP NEXT_CTRL_80;
    R12 = FIX F0;
    R1 = FEXT R12 BY 0:10;              // D
    R2 = DL_MAX;
    COMP(R1, R2);
    IF GT R1 = PASS R2;
    R0 = FEXT R12 BY 19:2;              // the Output block
    R2 = DB_DLY;
    R0 = R0 + R2;
    I4 = R0;
    DM(0, I4) = R1;
    JUMP c_ret;
