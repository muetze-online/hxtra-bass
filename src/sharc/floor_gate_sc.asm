// floor_gate_sc.asm - Input Sidechain on the Helix Floor's Noise Gate block: its gate keyed by the input, as the Input block's gate
// hears it. The HX Stomp's src/sharc/gate_sc.asm has one DSP whose Input blocks run a jack reader (primitive 0x2a94) ahead of
// their meters; the Floor has two DSPs booting this same code, and only DSP 0's Input blocks (HD2_AppDSPFlow1Input, paths 1A and
// 1B) have jack readers. DSP 1's (HD2_AppDSPFlow2Input, paths 2A and 2B) take what they bring in over buses, and add path 1's
// output to it when path 1 feeds them; they meter each of the two on L and R, four meters.
// The key, so, comes from each DSP's own Input block A: Input 1A on DSP 0 (for Noise Gates on paths 1A and 1B), Input 2A on DSP 1
// (paths 2A and 2B), (L + R) / 2 of what its gate gets, before it, whether Input Gate is on or off.
// Arm: the mono bus writer, primitive 0x25e6, runs in each DSP's root graph right before Input xA's composite: DSP 0 with bus 8
// (two meters to come: L, R), DSP 1 with bus 7 (four: L, link L, R, link R). DSP 0 writes bus 7 too, three records before its
// bus 8 and no meter between, so bus 8 re-arms it; DSP 1 has no bus 8 writer. Capture: the next SC_N meters, primitive 0x2390,
// leave half the sum of what they meter in SC_CAP; the last one makes the capture whole (SC_SEQ).
// Gate: the gate core, primitive 0x2720, gates the 16 samples at I1 by the key at I1 + 16 into I2. Its control function takes the
// Noise Gate's Input Sidechain knob (tools/patch_floor_sidechain.py's writers, pid SC_PID) into a table by core instance (its
// state: I0 here, R12's first word there); a core with the knob On gets SC_CAP as its key, if a capture came since its last
// block (else its own key, as stock). Every other core, meter and bus writer runs as stock.
// tools/patch_floor_sidechain.py places it in Block 3 (SC_DM_BASE, SC_PM_BASE) and gives NEXT_* what the registry held before
// (DI Blend's wrappers around 0x25e6 and 0x2390, or the stock code).

.equ PEYEN,   0x200000
.equ BDCST9,  0x400000
.equ NEXT_2720, 0x8e9e7                 // the gate core's process code
.equ NEXT_CTRL_2720, 0x616135           // and its control function (compiled C, VISA code in DDR2)
.equ NEXT_25E6, 0x8dc1f                 // the mono bus writer
.equ NEXT_2390, 0x8db5f                 // the meter
.equ HALF,    0x3F000000
.equ ARM_A,   8                         // DSP 0: the bus written right before Input 1A
.equ ARM_B,   7                         // DSP 1: the bus written right before Input 2A
.equ SC_PID,  100                       // Input Sidechain (0 or 1)
.equ N_INST,  16                        // cores tracked a DSP: eight stereo Noise Gates
.equ ENT,     4                         // an entry: state, Input Sidechain, last call's tick, captures seen
.equ BLOCK,   16                        // samples a call

.section dm SC_DM_BASE
SC_SAVE:  .space 9
SC_ARM:   .space 1                      // Input xA's meters still to come
SC_N:     .space 1                      // its meters: 2 (DSP 0) or 4 (DSP 1)
SC_TICK:  .space 1                      // calls of any tracked core: entries' ages, for reuse
SC_SEQ:   .space 1                      // captures so far
SC_CTMP:  .space 1
SC_CAP:   .space 16
SC_TAB:   .space 64                     // N_INST entries of ENT words
SC_END:   .space 5                      // the search's sentinel entry, and the word it reads past it

.section pm SC_PM_BASE
ENTRY_2720:
    DM(SC_SAVE + 0) = MODE1;
    BIT CLR MODE1 PEYEN | BDCST9;
    NOP;
    DM(SC_SAVE + 1) = R0;
    DM(SC_SAVE + 2) = R1;
    DM(SC_SAVE + 3) = R2;
    DM(SC_SAVE + 4) = I4;
    DM(SC_SAVE + 5) = I5;
    DM(SC_SAVE + 6) = M4;
    DM(SC_SAVE + 7) = L4;
    DM(SC_SAVE + 8) = L5;
    L4 = 0;
    R0 = I0;
    DM(SC_END) = R0;
    I4 = SC_TAB;
    M4 = ENT;
    R1 = DM(I4, M4);
s_find:
    COMP(R1, R0), R1 = DM(I4, M4);
    IF NE JUMP s_find;
    MODIFY(I4, -2 * ENT);
    R1 = I4;
    R2 = SC_END;
    COMP(R1, R2);
    IF EQ JUMP s_out;                   // no knob writes seen: as stock
    R1 = 0;                             // a Noise Gate: meters still armed for didn't run
    DM(SC_ARM) = R1;
    R1 = DM(SC_TICK);
    R1 = R1 + 1;
    DM(SC_TICK) = R1;
    DM(2, I4) = R1;
    R1 = DM(1, I4);
    R1 = PASS R1;
    IF EQ JUMP s_out;                   // Input Sidechain Off
    R1 = DM(SC_SEQ);
    R2 = DM(3, I4);
    COMP(R1, R2);
    IF EQ JUMP s_out;                   // nothing captured since its last block: its own key
    DM(3, I4) = R1;
    I4 = SC_CAP;
    I5 = I1;
    L5 = 0;
    MODIFY(I5, BLOCK);
    LCNTR = BLOCK, DO s_c UNTIL LCE;
      R1 = DM(I4, 1);
s_c:  DM(I5, 1) = R1;
s_out:
    R0 = DM(SC_SAVE + 1);
    R1 = DM(SC_SAVE + 2);
    R2 = DM(SC_SAVE + 3);
    I4 = DM(SC_SAVE + 4);
    I5 = DM(SC_SAVE + 5);
    M4 = DM(SC_SAVE + 6);
    L4 = DM(SC_SAVE + 7);
    L5 = DM(SC_SAVE + 8);
    MODE1 = DM(SC_SAVE + 0);
    NOP;
    JUMP NEXT_2720;

ENTRY_25E6:                             // I0 the instance, DM(0, I0) its bus
    DM(SC_SAVE + 0) = MODE1;
    BIT CLR MODE1 PEYEN | BDCST9;
    NOP;
    DM(SC_SAVE + 1) = R0;
    DM(SC_SAVE + 2) = R1;
    R0 = DM(0, I0);
    R1 = ARM_A;
    COMP(R0, R1);
    R1 = 2;
    IF EQ JUMP a_set;
    R1 = ARM_B;
    COMP(R0, R1);
    R1 = 4;
    IF NE JUMP a_out;
a_set:
    DM(SC_ARM) = R1;
    DM(SC_N) = R1;
a_out:
    R0 = DM(SC_SAVE + 1);
    R1 = DM(SC_SAVE + 2);
    MODE1 = DM(SC_SAVE + 0);
    NOP;
    JUMP NEXT_25E6;

ENTRY_2390:                             // I1 the meter's 16 samples
    DM(SC_SAVE + 0) = MODE1;
    BIT CLR MODE1 PEYEN | BDCST9;
    NOP;
    DM(SC_SAVE + 1) = R0;
    R0 = DM(SC_ARM);
    R0 = PASS R0;
    IF EQ JUMP m_none;
    DM(SC_SAVE + 2) = R1;
    DM(SC_SAVE + 3) = R2;
    DM(SC_SAVE + 4) = R3;
    DM(SC_SAVE + 5) = I4;
    DM(SC_SAVE + 6) = I5;
    DM(SC_SAVE + 7) = L4;
    DM(SC_SAVE + 8) = L5;
    L4 = 0;
    L5 = 0;
    R1 = R0 - 1;
    DM(SC_ARM) = R1;
    I4 = I1;
    I5 = SC_CAP;
    R3 = HALF;
    R1 = DM(SC_N);
    COMP(R0, R1);
    IF NE JUMP m_add;
    LCNTR = BLOCK, DO m_s UNTIL LCE;    // the first: half of it
      F1 = DM(I4, 1);
      F1 = F1 * F3;
m_s:  DM(I5, 1) = F1;
    JUMP m_end;
m_add:
    LCNTR = BLOCK, DO m_a UNTIL LCE;    // the others: plus half of it
      F1 = DM(I4, 1);
      F1 = F1 * F3;
      F2 = DM(0, I5);
      F1 = F1 + F2;
m_a:  DM(I5, 1) = F1;
m_end:
    R0 = R0 - 1;
    IF NE JUMP m_out;
    R1 = DM(SC_SEQ);                    // the last: the capture is whole
    R1 = R1 + 1;
    DM(SC_SEQ) = R1;
m_out:
    R1 = DM(SC_SAVE + 2);
    R2 = DM(SC_SAVE + 3);
    R3 = DM(SC_SAVE + 4);
    I4 = DM(SC_SAVE + 5);
    I5 = DM(SC_SAVE + 6);
    L4 = DM(SC_SAVE + 7);
    L5 = DM(SC_SAVE + 8);
m_none:
    R0 = DM(SC_SAVE + 1);
    MODE1 = DM(SC_SAVE + 0);
    NOP;
    JUMP NEXT_2390;

CTRL_2720:                              // (pid R4, the value at R8, the core's state R12): a C function
    R1 = SC_PID;
    COMP(R4, R1);
    IF NE JUMP NEXT_CTRL_2720;
    I4 = R8;
    R1 = 1;
    R8 = DM(0, I4);
    R8 = PASS R8;
    IF NE R8 = PASS R1;
    I4 = R12;
    R0 = DM(0, I4);
    I4 = SC_TAB;
    R2 = N_INST;
sc_find:                                // counted, as the process code may move the sentinel under it
    R1 = DM(0, I4);
    COMP(R1, R0);
    IF EQ JUMP sc_set;
    MODIFY(I4, ENT);
    R2 = R2 - 1;
    IF NE JUMP sc_find;
    DM(SC_CTMP) = R0;                   // a new core: the entry idle longest
    R0 = DM(SC_TICK);
    R4 = 0;
    I4 = SC_TAB;
    R12 = I4;
    R2 = N_INST;
sc_old:
    R1 = DM(0, I4);
    R1 = PASS R1;
    IF EQ JUMP sc_new;                  // a free one
    R1 = DM(2, I4);
    R1 = R0 - R1;
    COMPU(R1, R4);
    IF LE JUMP sc_next;
    R4 = PASS R1;
    R12 = I4;
sc_next:
    MODIFY(I4, ENT);
    R2 = R2 - 1;
    IF NE JUMP sc_old;
    I4 = R12;
sc_new:
    R1 = DM(SC_CTMP);
    DM(0, I4) = R1;
    R1 = DM(SC_SEQ);
    DM(3, I4) = R1;
sc_set:
    DM(1, I4) = R8;
    R0 = DM(SC_TICK);                   // the knob counts as a call: a new preset's cores each keep their entry, and no two
    R0 = R0 + 1;                        // entries share a stamp
    DM(SC_TICK) = R0;
    DM(2, I4) = R0;
    R0 = 0;
    I12 = DM(M7, I6);
    JUMP (M14, I12) (DB);
    NOP;
    RFRAME;
