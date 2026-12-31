// floor_io_meter.asm - the I/O meters' DSP side on the Helix Floor: sample peak and K-weighted sum of squares (ITU-R BS.1770) of the input
// and of one output, sent to the M4 (src/m4/floor/floor_io_meter.s). The HX Stomp's src/sharc/io_meter.asm measures both on its one DSP;
// here both DSPs boot this code, and each measures what only it has:
//   DSP 0  Input 1A as selected, before its gate: the two meters 0x2390 (L, R) of its composite, which run right after the root graph's one
//          mono bus writer 0x25e6 with bus 8 (as src/sharc/floor_di_blend.asm finds them)
//   DSP 1  the output that Meters I/O names, by its stereo bus: 2 the 1/4" one, 3 XLR, 4 Digital, 7 USB 1/2; Multi feeds them all. DSP 1
//          reads each output bus once a block, by then holding path 1's part from DSP 0 and its own path 2's, behind the Output blocks' Level
// The bus is IO_BUS, 0 for Off: both apps have a parameter for it (tools/patch_floor_iometer.py, app_blobs) that writes control BUS_PID of
// their reader of bus 2 (0x261a), whose stock control function knows control 1 alone; ENTRY_CTRL_261A keeps the value. At 0 nothing is measured.
// Each DSP reads that bus once a block (0x261a), and that is the window's clock on both. After WINDOW blocks a DSP writes four words into both of
// its outgoing frames: TAG | the bus << 16 | the window's count, the peak, the sum over L and R, and the XOR of the three; under the Overload
// Guard's word 252, and only when the frame's messages stop before them.
// Registers: the stock's graph runner (0x8cbd1) loads all it uses again after each process call but I7, B7, L7 and the loop stack, and hands on
// only I0, I1, I2 and I8. The stock process code uses R0..R15 and I4 on without saving them, in SISD mode, and so does this.
// It calls process code in the first instruction of a counted loop, so what goes back to it does so with RTS (LR), loop reentry, as
// the stock process code; ssim runs both forms alike.
// No word but IO_BUS (0: the boot's zeros, and the parameter's default) needs a boot value: a wrong count ends its window at once, and a sum that is no number clears the filters.
// The //@ lines are where a new piece may start: on the stock base all is one, beside NAM each lies over dead stock code of its
// own (NAM_PIECES), with a jump to `from`'s label where the code before runs on into it.
// tools/patch_floor_iometer.py puts the K filter's KW_ constants and the data's addresses in front (Block 3, or beside NAM what is free there).

.equ NEXT_25E6, 0x8dc1f                 // what the four entered before: stock process code by default
.equ NEXT_2390, 0x8db5f
.equ NEXT_261A, 0x8d953
.equ NEXT_CTRL_261A, 0x610f4f           // 0x261a's control function (compiled C, VISA code in DDR2)
.equ ARM_BUS, 8
.equ BUS_PID, 100
.equ BLOCK,   16
.equ WINDOW,  75                        // blocks a window: 1200 samples, 25 ms, so 16 make the 400 ms of momentary loudness
.equ ROLE,    0xc7360                   // 0: DSP 0, else DSP 1
.equ FRAME0,  0xc745d                   // the first outgoing SPI frame, 0 until the link is set up
.equ FRAME_STEP, 0xc745f                // the second's distance from the first
.equ WORD,    248                       // the first of the four frame words
.equ TAG,     0x4E000000
.equ IRPTEN,  0x1000                    // MODE1: interrupts on

.section pm IO_PM_BASE
ENTRY_25E6:                             // I0 the instance, DM(0, I0) its bus
    R0 = DM(0, I0);
    R1 = ARM_BUS;
    R0 = R0 XOR R1;
    R1 = DM(ROLE);                      // DSP 1's filters are the output's, whatever its own path's Input writes
    R0 = R0 OR R1;
    IF NE JUMP NEXT_25E6;
    R0 = 2;
    R1 = DM(IO_BUS);
    R0 = MIN(R0, R1);                   // Off (0) arms nothing; every output's bus is 2 or more
    DM(IO_ARM) = R0;
    JUMP NEXT_25E6;

ENTRY_2390:                             // I1 the meter's 16 samples
    R0 = DM(IO_ARM);
    R0 = R0 - 1;
    IF LT JUMP NEXT_2390;               // not Input 1A's
    DM(IO_ARM) = R0;
    I4 = I1;
    R1 = IO_K + 4;                      // R's filter state for the second meter (R0 0), L's for the first (1)
    R0 = LSHIFT R0 BY 2;
    R0 = R1 - R0;
    CALL kw;
    JUMP NEXT_2390;

//@ entry
ENTRY_261A:                             // I0 the instance (DM(0, I0) its bus), I2 its 2 x 16 output words, L then R
    R1 = DM(IO_BUS);
    R1 = PASS R1;
    IF EQ JUMP NEXT_261A;               // Off
    R0 = DM(0, I0);
    COMP(R0, R1);
    IF NE JUMP NEXT_261A;
    DM(IO_I2) = I2;
    CALL NEXT_261A;
    R0 = DM(ROLE);
    R0 = PASS R0;
    IF EQ JUMP b_tick;
    I4 = DM(IO_I2);
    R0 = IO_K;
    CALL kw;
    R0 = IO_K + 4;
    CALL kw;
b_tick:
    R0 = 0;
    DM(IO_ARM) = R0;                    // an arm no meter took must not catch a later meter
    R0 = DM(IO_CNT);                    // windows << 8 | blocks into this one
    R0 = R0 + 1;
    DM(IO_CNT) = R0;
    R1 = FEXT R0 BY 0:8;
    R2 = WINDOW;
    COMP(R1, R2);
    IF LT RTS (LR);                     // back into the graph runner's loop, where a plain RTS may not work
//@ window from b_window
b_window:                               // a window is full
    R0 = R0 - R1;
    R1 = 256;
    R0 = R0 + R1;
    DM(IO_CNT) = R0;
    R0 = FEXT R0 BY 8:16;
    R1 = DM(IO_BUS);
    R1 = LSHIFT R1 BY 16;
    R0 = R0 OR R1;
    R1 = TAG;
    R0 = R0 OR R1;
    R1 = DM(IO_PEAK);
    R2 = DM(IO_SUM);
    R3 = R0 XOR R1;
    R3 = R3 XOR R2;
    R4 = 0;
    DM(IO_PEAK) = R4;
    DM(IO_SUM) = R4;
    R5 = FEXT R2 BY 23:8;
    R6 = 255;
    COMP(R5, R6);
    IF LT JUMP b_send;                  // a number
    L4 = 0;
    I4 = IO_K;
    LCNTR = 8, DO b_clear UNTIL LCE;
b_clear: DM(I4, 1) = R4;
b_send:
    R4 = DM(FRAME0);
    R4 = PASS R4;
    IF EQ RTS (LR);                     // no link yet
    R8 = MODE1;
    BIT CLR MODE1 IRPTEN;               // no refill between the length check and the writes
    NOP;
    CALL b_frame;
    R5 = DM(FRAME_STEP);
    R4 = R4 + R5;
    CALL b_frame;
    MODE1 = R8;
    RTS (LR);

//@ frame
b_frame:                                // the frame at R4: R0..R3 in its words WORD.., unless its payload (word 1's low half, from word 2)
    I4 = R4;                            // reaches them; uses R5, R6, I4
    R5 = DM(1, I4);
    R5 = FEXT R5 BY 0:16;
    R6 = WORD - 2;
    COMP(R5, R6);
    IF GT RTS;
    DM(WORD, I4) = R0;
    DM(WORD + 1, I4) = R1;
    DM(WORD + 2, I4) = R2;
    DM(WORD + 3, I4) = R3;
    RTS;

//@ kw
kw:                                     // I4 16 samples, left past them; R0 a channel's state: w1, w2, s1, s2; uses R0..R15, I5
    I5 = R0;
    L4 = 0;
    L5 = 0;
    R8 = KW_NA1;                        // the shelf over b0 (the M4 adds b0 squared back): w = x - a1 w1 - a2 w2, y = x + G1 w1 + G2 w2
    R9 = KW_NA2;
    R10 = KW_G1;
    R11 = KW_G2;
    R12 = KW_NC1;                       // the high-pass, transposed so its state stays near the signal's size: v = y + s1,
    R13 = KW_NC2;                       // s1 = s2 - 2 y - c1 v, s2 = y - c2 v
    F2 = DM(0, I5);
    F3 = DM(1, I5);
    F6 = DM(2, I5);
    F7 = DM(3, I5);
    F14 = DM(IO_SUM);
    R4 = DM(IO_PEAK);
    LCNTR = BLOCK, DO k_loop UNTIL LCE;
      F0 = DM(I4, 1);
      R15 = BCLR R0 BY 31;
      R4 = MAX(R4, R15);                // |x| float bits order as the magnitudes do
      F1 = F2 * F10;
      F5 = F0 + F1;
      F1 = F3 * F11;
      F5 = F5 + F1;
      F1 = F2 * F8;
      F0 = F0 + F1;
      F1 = F3 * F9;
      F3 = PASS F2;
      F2 = F0 + F1;
      F0 = F5 + F6;
      F1 = F0 * F12;
      F6 = F7 - F5;
      F6 = F6 - F5;
      F6 = F6 + F1;
      F1 = F0 * F13;
      F7 = F5 + F1;
      F0 = F0 * F0;
k_loop: F14 = F14 + F0;
//@ kw_end from kw_end
kw_end:
    DM(0, I5) = F2;
    DM(1, I5) = F3;
    DM(2, I5) = F6;
    DM(3, I5) = F7;
    DM(IO_SUM) = F14;
    DM(IO_PEAK) = R4;
    RTS;

//@ ctrl
ENTRY_CTRL_261A:                        // R4 the control, R8 its value's address, R12 the instance's, all handed on
    R1 = BUS_PID;
    COMP(R4, R1);
    IF NE JUMP NEXT_CTRL_261A;
    I4 = R8;
    R1 = DM(0, I4);
    DM(IO_BUS) = R1;
    JUMP NEXT_CTRL_261A;                // it leaves a control it does not know alone, and returns as the compiled C does
