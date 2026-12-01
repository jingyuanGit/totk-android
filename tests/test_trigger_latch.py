"""Analog triggers as Switch buttons (games/totk/runtime/trigger_latch.h) through the production Android input handler.

frontend_android.c's input section (handle_input, runtime_gamepad_read, runtime_gamepad_clear) is extracted unchanged
and driven with synthetic Android key and motion events, so the test covers the real wiring and not a copy of the
rule. A long-travel analog trigger - the GameSir G8+ Hall-effect triggers - is held at whatever depth the finger
rests at: ZR used to release at the same 50 % level that pressed it, so a trigger held at half travel let go and
pressed again, and Tears of the Kingdom reads that release as the shot leaving the bow while the bow is still drawn
(user report, 2026-12, GameSir G8+). The press level is unchanged; a pressed button now stays down until the axis is
back under the release level, and either the digital key or the axis holds it.

CC accepts a shell-quoted compiler command; TMPDIR selects scratch output.
"""
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / 'games/totk/runtime'
SOURCE = RUNTIME / 'frontend_android.c'

PRELUDE = r'''
#define _POSIX_C_SOURCE 200809L
#include <assert.h>
#include <pthread.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include "overlay_chord.h"
#include "trigger_latch.h"

typedef struct { uint64_t buttons; int32_t lx, ly, rx, ry; int connected; } RuntimeGamepadState;
typedef struct AInputEvent {
    int type, source, keycode, action, flags, repeat;
    int64_t time, down;
    float axis[32];
} AInputEvent;
enum { AINPUT_EVENT_TYPE_KEY = 1, AINPUT_EVENT_TYPE_MOTION = 2 };
enum { AINPUT_SOURCE_GAMEPAD = 0x401, AINPUT_SOURCE_JOYSTICK = 0x01000010, AINPUT_SOURCE_DPAD = 0x201 };
/* Android's own axis and key ids, so the fixture reads like a dumpsys of the pad (axis order matters only here). */
enum {
    AMOTION_EVENT_AXIS_X = 0, AMOTION_EVENT_AXIS_Y = 1, AMOTION_EVENT_AXIS_RX = 2, AMOTION_EVENT_AXIS_RY = 3,
    AMOTION_EVENT_AXIS_Z = 11, AMOTION_EVENT_AXIS_RZ = 14, AMOTION_EVENT_AXIS_HAT_X = 15, AMOTION_EVENT_AXIS_HAT_Y = 16,
    AMOTION_EVENT_AXIS_LTRIGGER = 17, AMOTION_EVENT_AXIS_RTRIGGER = 18, AMOTION_EVENT_AXIS_GAS = 22,
    AMOTION_EVENT_AXIS_BRAKE = 23
};
enum {
    AKEYCODE_BACK = 4, AKEYCODE_DPAD_UP = 19, AKEYCODE_DPAD_DOWN = 20, AKEYCODE_DPAD_LEFT = 21,
    AKEYCODE_DPAD_RIGHT = 22, AKEYCODE_BUTTON_A = 96, AKEYCODE_BUTTON_B = 97, AKEYCODE_BUTTON_X = 99,
    AKEYCODE_BUTTON_Y = 100, AKEYCODE_BUTTON_L1 = 102, AKEYCODE_BUTTON_R1 = 103, AKEYCODE_BUTTON_L2 = 104,
    AKEYCODE_BUTTON_R2 = 105, AKEYCODE_BUTTON_THUMBL = 106, AKEYCODE_BUTTON_THUMBR = 107,
    AKEYCODE_BUTTON_START = 108, AKEYCODE_BUTTON_SELECT = 109
};
enum { AKEY_EVENT_ACTION_DOWN = 0, AKEY_EVENT_ACTION_UP = 1, AKEY_EVENT_FLAG_CANCELED = 0x20 };
static int paused;
static int runtime_android_game_paused(void) { return paused; }
static int AInputEvent_getType(AInputEvent *e) { return e->type; }
static int AInputEvent_getSource(AInputEvent *e) { return e->source; }
static int64_t AKeyEvent_getEventTime(AInputEvent *e) { return e->time; }
static int64_t AKeyEvent_getDownTime(AInputEvent *e) { return e->down; }
static int AKeyEvent_getKeyCode(AInputEvent *e) { return e->keycode; }
static int AKeyEvent_getAction(AInputEvent *e) { return e->action; }
static int AKeyEvent_getFlags(AInputEvent *e) { return e->flags; }
static int AKeyEvent_getRepeatCount(AInputEvent *e) { return e->repeat; }
static int64_t AMotionEvent_getEventTime(AInputEvent *e) { return e->time; }
static float AMotionEvent_getAxisValue(AInputEvent *e, int axis, size_t pointer) {
    (void)pointer; return axis >= 0 && axis < 32 ? e->axis[axis] : 0.0f;
}
static int vk_overlay_cycle(void) { return 0; }
'''

DRIVER = r'''
static int64_t now_ns = 1000;
static RuntimeGamepadState read_pad(void) {
    RuntimeGamepadState s; memset(&s, 0, sizeof s); runtime_gamepad_read(&s); return s;
}
static int zl(const RuntimeGamepadState *s) { return (int)((s->buttons >> SW_ZL) & 1); }
static int zr(const RuntimeGamepadState *s) { return (int)((s->buttons >> SW_ZR) & 1); }
static void motion_begin(AInputEvent *e) {
    memset(e, 0, sizeof *e);
    e->type = AINPUT_EVENT_TYPE_MOTION; e->source = AINPUT_SOURCE_GAMEPAD; e->time = ++now_ns;
}
/* One gamepad motion sample: the trigger axes as the pad reports them. */
static void motion(AInputEvent *e, float lt, float rt) {
    motion_begin(e);
    e->axis[AMOTION_EVENT_AXIS_LTRIGGER] = lt; e->axis[AMOTION_EVENT_AXIS_RTRIGGER] = rt;
    assert(handle_input(e) == 1);
}
static void key(AInputEvent *e, int code, int action) {
    memset(e, 0, sizeof *e);
    e->type = AINPUT_EVENT_TYPE_KEY; e->source = AINPUT_SOURCE_GAMEPAD; e->time = e->down = ++now_ns;
    e->keycode = code; e->action = action;
    assert(handle_input(e) == 1);
}
static void key_cancel(AInputEvent *e, int code) {
    memset(e, 0, sizeof *e);
    e->type = AINPUT_EVENT_TYPE_KEY; e->source = AINPUT_SOURCE_GAMEPAD; e->time = e->down = ++now_ns;
    e->keycode = code; e->action = AKEY_EVENT_ACTION_UP; e->flags = AKEY_EVENT_FLAG_CANCELED;
    assert(handle_input(e) == 1);
}
int main(void) {
    AInputEvent e; RuntimeGamepadState s;

    /* A pad that reports only the analog axis (no KEYCODE_BUTTON_R2): a trigger held part-way must not let go. */
    motion(&e, 0, 0.90f); s = read_pad(); assert(zr(&s));
    motion(&e, 0, 0.45f); s = read_pad(); assert(zr(&s));   /* the regression: this dropped ZR and fired the arrow */
    motion(&e, 0, 0.30f); s = read_pad(); assert(zr(&s));
    motion(&e, 0, 0.26f); s = read_pad(); assert(zr(&s));
    motion(&e, 0, 0.25f); s = read_pad(); assert(!zr(&s));  /* a real release */
    motion(&e, 0, 0.00f); s = read_pad(); assert(!zr(&s));
    motion(&e, 0, 0.49f); s = read_pad(); assert(!zr(&s));  /* under the press level: no press from the axis alone */
    motion(&e, 0, 0.50f); s = read_pad(); assert(zr(&s));   /* the press level itself still presses */
    motion(&e, 0, 0.00f); s = read_pad(); assert(!zr(&s));

    /* ZL through the brake axis some pads use for it: the same rule for both triggers. */
    runtime_gamepad_clear();
    motion_begin(&e); e.axis[AMOTION_EVENT_AXIS_BRAKE] = 0.60f; assert(handle_input(&e) == 1);
    s = read_pad(); assert(zl(&s));
    motion_begin(&e); e.axis[AMOTION_EVENT_AXIS_BRAKE] = 0.40f; assert(handle_input(&e) == 1);
    s = read_pad(); assert(zl(&s));
    motion_begin(&e); e.axis[AMOTION_EVENT_AXIS_BRAKE] = 0.05f; assert(handle_input(&e) == 1);
    s = read_pad(); assert(!zl(&s));

    /* A pad that reports only the digital key (Switch-style triggers): the key alone presses and releases, and a
       stick motion sample with the axis at rest must not disturb it. */
    runtime_gamepad_clear();
    key(&e, AKEYCODE_BUTTON_R2, AKEY_EVENT_ACTION_DOWN); s = read_pad(); assert(zr(&s));
    motion(&e, 0, 0.00f); s = read_pad(); assert(zr(&s));
    key(&e, AKEYCODE_BUTTON_R2, AKEY_EVENT_ACTION_UP); s = read_pad(); assert(!zr(&s));

    /* The key lets go while the axis still reads the trigger held (a turbo repeat, or a key bound to an earlier
       travel point): the axis holds the button. */
    runtime_gamepad_clear();
    motion(&e, 0, 1.00f); key(&e, AKEYCODE_BUTTON_R2, AKEY_EVENT_ACTION_DOWN); s = read_pad(); assert(zr(&s));
    key(&e, AKEYCODE_BUTTON_R2, AKEY_EVENT_ACTION_UP); s = read_pad(); assert(zr(&s));
    motion(&e, 0, 0.40f); s = read_pad(); assert(zr(&s));
    motion(&e, 0, 0.10f); s = read_pad(); assert(!zr(&s));

    /* A hair-trigger pad whose key presses at 30 % of travel: the button follows the key down, stays while the
       trigger is still held, and gives the game its release once the trigger is back at rest. */
    runtime_gamepad_clear();
    motion(&e, 0, 0.30f); s = read_pad(); assert(!zr(&s));
    key(&e, AKEYCODE_BUTTON_R2, AKEY_EVENT_ACTION_DOWN); s = read_pad(); assert(zr(&s));
    key(&e, AKEYCODE_BUTTON_R2, AKEY_EVENT_ACTION_UP); s = read_pad(); assert(zr(&s));
    motion(&e, 0, 0.00f); s = read_pad(); assert(!zr(&s));

    /* Losing the window drops everything held, latch included: the next sample cannot keep a stale button down. */
    runtime_gamepad_clear();
    motion(&e, 0, 0.80f); s = read_pad(); assert(zr(&s));
    runtime_gamepad_clear();
    motion(&e, 0, 0.30f); s = read_pad(); assert(!zr(&s));
    motion(&e, 0, 0.80f); s = read_pad(); assert(zr(&s));

    /* Android's cancelled release (the pad went away) drops a latched trigger: it cannot outlive its device. */
    key_cancel(&e, AKEYCODE_BUTTON_R2);
    s = read_pad(); assert(!zr(&s));
    motion(&e, 0, 0.00f); s = read_pad(); assert(!zr(&s));

    /* A press shorter than one read still reaches the game (the press edge), then the release. */
    runtime_gamepad_clear();
    motion(&e, 0, 0.90f); motion(&e, 0, 0.00f);
    s = read_pad(); assert(zr(&s));
    s = read_pad(); assert(!zr(&s));

    /* The other buttons are untouched by the trigger rule. */
    runtime_gamepad_clear();
    key(&e, AKEYCODE_BUTTON_A, AKEY_EVENT_ACTION_DOWN);
    motion(&e, 0, 0.00f);
    s = read_pad(); assert((s.buttons >> SW_A) & 1); assert(!zr(&s)); assert(!zl(&s));
    key(&e, AKEYCODE_BUTTON_A, AKEY_EVENT_ACTION_UP);
    s = read_pad(); assert(!((s.buttons >> SW_A) & 1));
    return 0;
}
'''


def section(source, start, end):
    return source[source.index(start):source.index(end, source.index(start))]


class AndroidTriggerLatch(unittest.TestCase):
    """The production handler: the press level, the release level and the key/axis interplay."""

    @classmethod
    def setUpClass(cls):
        compiler = shlex.split(os.environ.get('CC', 'cc'))
        if not compiler or not shutil.which(compiler[0]):
            raise unittest.SkipTest('A native C compiler is required')
        scratch = Path(os.environ.get('TMPDIR', ROOT / '.scratch'))
        scratch.mkdir(parents=True, exist_ok=True)
        cls.temp = tempfile.TemporaryDirectory(prefix='trigger-latch-', dir=scratch)
        cls.addClassCleanup(cls.temp.cleanup)
        work = Path(cls.temp.name)
        source_text = SOURCE.read_text()
        input_section = section(source_text, '/* ---------- input ----------', 'int runtime_front_request_close(void)')
        probe = work / 'probe.c'
        probe.write_text(PRELUDE + input_section + DRIVER)
        binary = work / 'probe'
        result = subprocess.run([*compiler, '-std=gnu11', '-Wall', '-Wextra', '-Werror', '-I', str(RUNTIME),
                                 str(probe), '-o', str(binary)], capture_output=True, text=True)
        if result.returncode:
            raise AssertionError(result.stdout + result.stderr)
        cls.binary = binary

    def test_trigger_holds_through_the_analog_band_and_releases_at_the_release_level(self):
        result = subprocess.run([str(self.binary)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_the_diagnostic_names_each_change_with_the_levels_behind_it(self):
        result = subprocess.run([str(self.binary)], capture_output=True, text=True,
                                env={**os.environ, 'TOTK_INPUT_LOG': '1'})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('[totk-input] trigger ZR down (axis 0.90, key 0)', result.stderr)
        self.assertIn('[totk-input] trigger ZR up (axis 0.25, key 0)', result.stderr)
        self.assertIn('[totk-input] trigger ZL down (axis 0.60, key 0)', result.stderr)


if __name__ == '__main__':
    unittest.main()
