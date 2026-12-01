/* Analog triggers (L2/R2 -> ZL/ZR) as one Switch button, for frontend_android.c and tests/test_trigger_latch.py.
   Android describes a trigger either as a digital key (KEYCODE_BUTTON_L2/R2), as an analog axis (AXIS_LTRIGGER /
   RTRIGGER, or AXIS_BRAKE / GAS), or as both. A short-travel pad's trigger reads 0 or 1 and a single threshold is
   enough; a long-travel analog trigger - the GameSir G8+ Hall-effect triggers, an Xbox pad - is held at whatever
   depth the finger rests at, and then any single threshold chatters: ZR held at half travel fell under 50 % and
   pressed again on the next sample, and Tears of the Kingdom reads that release as the arrow leaving the bow while
   the bow is still drawn (user report, GameSir G8+).
   The press level stays at half travel, the level this port has always used; once down, the button stays down until
   the level is back under a quarter, so every depth in between holds and only a real release reaches the game as a
   release. The digital key is part of the same button - either one holds it - so a pad whose key lifts while its
   axis still reads a held trigger (a turbo repeat, a key bound to an earlier travel point) cannot release it either.
   Pure C: the Android build compiles it into frontend_android.c and the host test drives it through that handler. */
#pragma once

#define TRIGGER_PRESS_LEVEL 0.5f      /* the axis level that presses ZL/ZR (the threshold this port has always used) */
#define TRIGGER_RELEASE_LEVEL 0.25f   /* a pressed ZL/ZR stays down until the axis is back under this level */

/* One trigger's button; all zero is released. */
typedef struct { unsigned down; } trigger_latch;

/* The button after one sample: level is the trigger's axis (0 at rest .. 1 fully pressed), key is its digital key
   (KEYCODE_BUTTON_L2/R2). The caller serialises calls and keeps the level that a key-only event resolves against. */
static inline int trigger_sample(trigger_latch *latch, float level, int key) {
    if (key || level >= TRIGGER_PRESS_LEVEL) latch->down = 1;
    else if (level <= TRIGGER_RELEASE_LEVEL) latch->down = 0;
    return (int)latch->down;
}
