"""Exercise GC5035's actual C control flow with host-side stubs, without hardware."""
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory

source = (Path(__file__).resolve().parents[1] / "sensors/gc5035.c").read_text()


def function(name):
    start = source.index("static int " + name + "(")
    end = source.index("\n}", start)
    return source[start:end + 2] + "\n"


stubs = r"""
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>

typedef unsigned char u8;
struct device { int refs; };
struct client { struct device dev; };
struct v4l2_subdev { int unused; };
struct gc5035_power_ctrl { int reset_gpio, pwren_gpio, pled_gpio; };
struct mode { const int *reg_list; int num_regs; };
struct gc5035 {
    struct client *client;
    struct gc5035_power_ctrl power;
    int supplies[3], mclk, mutex, ctrl_handler;
    bool clock_enabled, streaming, otp_read;
    struct mode *cur_mode;
    u8 otp_id[1], otp_regs, dpc;
};
static struct client sensor;
static struct mode mode;
static struct gc5035 cam = {
    .client = &sensor, .cur_mode = &mode, .power = {1, 2, 3}
};
static int rails, clk, step, fail, cleanup_error;
static int gc5035_global_regs[1], gc5035_otp_init_regs[1], gc5035_otp_exit_regs[1];
#define GC5035_OTP_ID_SIZE 1
#define GC5035_OTP_ID_DATA_OFFSET 0
#define GC5035_PAGE_REG 0xfe
#define GC5035_REG_CTRL_MODE 0x3e
#define GC5035_MODE_STREAMING 0x91
#define GC5035_MODE_SW_STANDBY 1
#define dev_err(dev, ...) ((void)(dev))
#define dev_dbg(...) ((void)0)
#define dev_warn(...) ((void)0)
#define mutex_lock(x) assert(!(*(x))++)
#define mutex_unlock(x) assert( (*(x))-- == 1)
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define to_gc5035(x) (&cam)
static int next_op(void) { return ++step == fail ? -EIO : 0; }
static int regulator_bulk_enable(int n, int *s) {
    assert(!rails && !clk && n == 3);
    if (next_op()) return -EIO;
    rails = n;
    return 0;
}
static int regulator_bulk_disable(int n, int *s) {
    assert(rails == n && !clk);
    rails = 0;
    return 0;
}
static int clk_prepare_enable(int c) {
    assert(rails && !clk);
    if (next_op()) return -EIO;
    clk = 1;
    return 0;
}
static void clk_disable_unprepare(int c) { assert(clk && rails); clk = 0; }
static int gpiod_set_value_cansleep(int pin, int value) {
    assert(clk && rails);
    return next_op();
}
static int gc5035_write_array(struct gc5035 *c, const void *a, int n) {
    assert(rails && clk);
    if (a == gc5035_otp_exit_regs && cleanup_error) return -ETIMEDOUT;
    return next_op();
}
#define gc5035_otp_read_data(...) next_op()
#define gc5035_otp_read_sensor_info(...) next_op()
#define gc5035_otp_update(...) next_op()
#define gc5035_write_reg(...) next_op()
#define __v4l2_ctrl_handler_setup(...) next_op()
"""
pm = r"""
static int pm_runtime_resume_and_get(struct device *d) {
    assert(!d->refs);
    int ret = gc5035_runtime_resume(d);
    if (!ret) d->refs++;
    return ret;
}
static int pm_runtime_put_sync_suspend(struct device *d) {
    assert(d->refs-- == 1);
    return gc5035_runtime_suspend(d);
}
"""
test = r"""
static void idle(void) {
    assert(!sensor.dev.refs && !cam.streaming && !cam.mutex);
    assert(!rails && !clk && !cam.clock_enabled);
}
static int start(int error_at) {
    fail = error_at;
    step = 0;
    cam.otp_read = false;
    return gc5035_s_stream(NULL, 1);
}
int main(void) {
    assert(!start(0));
    int n = step;
    assert(sensor.dev.refs == 1 && cam.streaming);
    assert(!gc5035_s_stream(NULL, 1) && step == n);
    assert(!gc5035_s_stream(NULL, 0));
    assert(!gc5035_s_stream(NULL, 0));
    idle();
    for (int i = 1; i <= n; i++) {
        assert(start(i) == -EIO);
        idle();
        assert(!start(0));
        assert(!gc5035_s_stream(NULL, 0));
        idle();
    }
    for (int i = 1; i <= 2; i++) {
        assert(!start(n+i));
        assert(gc5035_s_stream(NULL, 0) == -EIO);
        idle();
    }
    cleanup_error = 1;
    /* Rails, clock, three GPIOs, global table, OTP init, then OTP ID. */
    assert(start(8) == -EIO);
    idle();
    assert(start(0) == -ETIMEDOUT);
    idle();
    printf("PASS: %d startup failures, retries, two stop failures, OTP cleanup, repeated calls\n", n);
}
"""
power = function("gc5035_runtime_suspend") + function("gc5035_runtime_resume")
stream = "".join(function(name) for name in (
    "gc5035_set_otp_config", "__gc5035_start_stream",
    "__gc5035_stop_stream", "gc5035_s_stream",
))
with TemporaryDirectory() as tmp:
    exe = Path(tmp) / "faults"
    run(["cc", "-std=gnu11", "-Wall", "-Werror", "-x", "c", "-", "-o", exe],
        input=stubs + power + pm + stream + test, text=True, check=True)
    run([exe], check=True)
