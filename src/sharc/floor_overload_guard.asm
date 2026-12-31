// floor_overload_guard.asm - Overload Guard's DSP side on the Helix Floor: overload_guard.asm (the HX Stomp's; how the bucket works is
// written there) at the Floor's addresses. The audio task's wait for its semaphore (the CJUMP at VISA 0x177d33, which
// tools/patch_floor_overload.py points here) in place of the stock one: a block is dropped when the tasks under the audio task are
// owed time and the link task has messages from the M4 to take, and the blocks right after it while somebody still waits; with
// nothing held one waiting block in 512. So the link to the M4 keeps going. Each drop is counted, and the count goes to the M4
// (src/m4/floor/floor_overload.s). Both DSPs boot this code, each has its own link and counts its own. DSP 1 gets its audio from
// DSP 0 over the link port, a packet a block in a ring of two, and its audio code releases one packet a block: a dropped block
// releases what waits there too (ay_flush), or the ring would stay full and the port would write into the packet being read. A
// block DSP 0 drops brings DSP 1 no packet: the stock code there passes over such a block (it counts them in 0xc74c6).
// Return addresses are written as `label - 1`, so the code runs as 48-bit code in Block 3 and as VISA in DDR2. Beside NAM
// the three code sections go to three places (floor_sharc.DEAD); on the stock base they follow on, their two lines left out.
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
.equ RX_ARG,     0xc7461                // the receive callback's argument: the link's state, 0 until the link is set up
.equ RX_FREE,    24                     // there: the count the callback takes 1 off for each message it queues (0x17525f)
.equ TAG,        0x0F5A0000             // word WORD: TAG | the count's low 16 bits
.equ LATCH,      0x40000                // cycles of debt from which a block is dropped whatever the count says
.equ FILL,       460000                 // cycles of sleep that end the debt: 3 blocks and a little
.equ NET_BITS,   9                      // of the blocks with somebody waiting and nothing held, one in 512 goes: the one whose wait
.equ NET_AT,     4                      // ended with EMUCLK's bits NET_AT.. all 0
.equ ROLE,       0xc7360                // 0: DSP 0 (input and output), else DSP 1
.equ PACKETS,    0xc487a                // packets of the link port that wait
.equ RELEASE,    0x174bc9               // releases the oldest: counts it off, moves the read index on
.equ IRPTEN,     0x1000                 // MODE1: interrupts on

.section dm AY_DM_BASE
AY_T:   .space 1                        // EMUCLK when the wait began
AY_L:   .space 1                        // and when the last one ended
AY_B:   .space 1                        // needs no boot value: clamped above, and reset whenever nobody waits
AY_N:   .space 1                        // blocks dropped
AY_M:   .space 1                        // the most free receive buffers seen

.section pm AY_PM_BASE
ay_wait:
    R0 = EMUCLK;
    DM(AY_T) = R0;
    R1 = DM(WORKER_Q);
    DM(I7, M7) = R1;                    // on the stack: the slot beside NAM has five data words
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
    R1 = DM(1, I7);                     // DM(WORKER_Q) when the wait began
    MODIFY(I7, 1);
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
    R1 = -LATCH;
    COMP(R0, R1);
    IF LT JUMP ay_drop;                 // in debt past LATCH: somebody still waits after the blocks dropped just before
    R1 = DM(RX_ARG);                    // the bucket is empty and somebody waits: has the link task messages to take?
    R1 = PASS R1;
    IF EQ JUMP ay_drop;                 // no link yet: nothing to read
    I4 = R1;
    R0 = DM(RX_FREE, I4);               // the receive buffers the link's callback has left
    R2 = DM(AY_M);
    R2 = MAX(R0, R2);
    DM(AY_M) = R2;                      // the most ever seen: all of them
    COMP(R0, R2);
    IF LT JUMP ay_fill;                 // some hold messages from the M4 that the link task has not taken
    R0 = DM(AY_L);                      // EMUCLK when this wait ended
    R0 = FEXT R0 BY NET_AT:NET_BITS;
    IF SZ JUMP ay_fill;                 // none held, somebody waiting: the net's block goes to them all the same
    DM(AY_B) = M5;                      // none held: run the block; 0, so no debt builds up while nothing is dropped
    JUMP WAIT_RET;
ay_fill:
    R0 = -(LATCH + FILL);
    DM(AY_B) = R0;
ay_drop:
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
    IF NE JUMP ay_flush;
ay_again:
    JUMP ay_wait (DB);
    R0 = 0;
    DM(SEM) = R0;                       // a later release already counted is dropped too: sleep to the next one

.section pm AY_FLUSH_BASE
ay_flush:
    R0 = DM(PACKETS);
    R0 = PASS R0;
    IF LE JUMP ay_again;
    CJUMP RELEASE (DB);
    DM(I7, M7) = R2;
    DM(I7, M7) = ay_flush - 1;

.section pm AY_FRAME_BASE
ay_frame:                               // the frame at R1: word WORD = R0, unless its payload (word 1's low half, from word 2)
    I4 = R1;                            // reaches it; uses R2, R4, I4
    R2 = DM(1, I4);
    R2 = FEXT R2 BY 0:16;
    R4 = WORD - 2;
    COMP(R2, R4);
    IF GT RTS;
    DM(WORD, I4) = R0;
    RTS;
