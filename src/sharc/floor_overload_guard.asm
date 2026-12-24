// floor_overload_guard.asm - Overload Guard's DSP side on the Helix Floor: overload_guard.asm (the HX Stomp's; how the bucket works is
// written there) at the Floor's addresses. The audio task's wait for its semaphore (the CJUMP at VISA 0x177d33, which
// tools/patch_floor_overload.py points here) in place of the stock one: a block is dropped whenever the tasks under the audio task are
// owed time, so the link to the M4 keeps going. Each drop is counted, and the count goes to the M4 (src/m4/floor/floor_overload.s).
// Both DSPs boot this code and each counts its own. DSP 1 gets its audio from DSP 0 over the link port, a packet a block in a ring of
// two, and its audio code releases one packet a block: a dropped block releases what waits there too (ay_flush), or the ring would
// stay full and the port would write into the packet being read. A block DSP 0 drops brings DSP 1 no packet: the stock code
// there passes over such a block (it counts them in 0xc74c6).
// Return addresses are written as `label - 1`, so the code runs as 48-bit code in Block 3 and as VISA in DDR2.
.equ SEM,        0xc74d4                // the audio task's semaphore
.equ READY,      0xe4159                // the RTOS's ready list: head {first, last}; a node is TCB + 2
.equ WAIT,       0x8ebe3                // the stock wait
.equ WAIT_RET,   0x8ec00                // the stock wait's own return
.equ WORKER_Q,   0xc74ca                // its own address while nobody waits on the FFT worker's semaphore 0xc74c7
.equ SHARE,      -4                     // the lower tasks are owed 1/16 of the time the audio task is busy
.equ BMAX,       1280000                // 128 blocks' worth: what a healthy load fills it to
.equ BSERVED,    160000                 // 16 blocks' worth: at least this once nobody waits any more
.equ FRAME0,     0xc745d                // the first outgoing SPI frame, 0 until the link is set up
.equ FRAME_STEP, 0xc745f                // the second's distance from the first
.equ WORD,       252                    // the frame word the count goes in, under the trailer's 255
.equ TAG,        0x0F5A0000             // word WORD: TAG | the count's low 16 bits
.equ ROLE,       0xc7360                // 0: DSP 0 (input and output), else DSP 1
.equ PACKETS,    0xc487a                // packets of the link port that wait
.equ RELEASE,    0x174bc9               // releases the oldest: counts it off, moves the read index on
.equ IRPTEN,     0x1000                 // MODE1: interrupts on

.section dm AY_DM_BASE
AY_T:   .space 1                        // EMUCLK when the wait began
AY_L:   .space 1                        // and when the last one ended
AY_F:   .space 1                        // DM(WORKER_Q) when the wait began
AY_B:   .space 1                        // needs no boot value: clamped above, and reset whenever nobody waits
AY_N:   .space 1                        // blocks dropped

.section pm AY_PM_BASE
ay_wait:
    R0 = EMUCLK;
    DM(AY_T) = R0;
    R1 = DM(WORKER_Q);
    DM(AY_F) = R1;
    R4 = SEM;
    CJUMP WAIT (DB);
    DM(I7, M7) = R2;
    DM(I7, M7) = ay_woke - 1;
ay_woke:
    R0 = EMUCLK;
    R1 = DM(AY_T);
    R2 = DM(AY_L);
    DM(AY_L) = R0;
    R0 = R0 - R1;                       // the cycles the lower tasks had
    R2 = R1 - R2;                       // the cycles this task was busy before
    R1 = DM(AY_F);
    R8 = WORKER_Q;
    COMP(R1, R8);
    IF EQ R0 = R0 - R0;                 // the FFT worker was at work: the time was its own
    R2 = LSHIFT R2 BY SHARE;
    R0 = R0 - R2;
    R1 = DM(AY_B);
    R0 = R0 + R1;
    R1 = BMAX;
    R0 = MIN(R0, R1);
    I4 = DM(READY);
    I4 = DM(M5, I4);
    R2 = DM(M5, I4);                    // the list's third entry, or its head: audio and idle only
    R1 = BSERVED;
    R1 = MAX(R0, R1);
    R8 = READY;
    COMP(R2, R8);
    IF EQ R0 = PASS R1;
    DM(AY_B) = R0;
    R0 = PASS R0;
    IF GT JUMP WAIT_RET;                // run this block
    R0 = DM(AY_N);                      // drop it
    R0 = R0 + 1;
    DM(AY_N) = R0;
    R1 = DM(FRAME0);
    R1 = PASS R1;
    IF EQ JUMP ay_sleep;                // no link yet: word WORD of address 0 is an IOP register
    R0 = FEXT R0 BY 0:16;
    R2 = TAG;
    R0 = R0 OR R2;
    R8 = MODE1;
    BIT CLR MODE1 IRPTEN;               // no refill between the length check and the write
    NOP;
    CALL ay_frame;
    R2 = DM(FRAME_STEP);
    R1 = R1 + R2;
    CALL ay_frame;
    MODE1 = R8;
ay_sleep:
    R0 = DM(ROLE);
    R0 = PASS R0;
    IF EQ JUMP ay_again;
ay_flush:
    R0 = DM(PACKETS);
    R0 = PASS R0;
    IF LE JUMP ay_again;
    CJUMP RELEASE (DB);
    DM(I7, M7) = R2;
    DM(I7, M7) = ay_flush - 1;
ay_again:
    JUMP ay_wait (DB);
    R0 = 0;
    DM(SEM) = R0;                       // a later release already counted is dropped too: sleep to the next one

ay_frame:                               // the frame at R1: word WORD = R0, unless its payload (word 1's low half, from word 2)
    I4 = R1;                            // reaches it; uses R2, R4, I4
    R2 = DM(1, I4);
    R2 = FEXT R2 BY 0:16;
    R4 = WORD - 2;
    COMP(R2, R4);
    IF GT RTS;
    DM(WORD, I4) = R0;
    RTS;
