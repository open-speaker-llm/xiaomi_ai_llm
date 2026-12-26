/* Separate translation unit for the opt-in ROM 1.94.14 experiment. Keep the
 * stock build and its signed-off inputs unchanged. */
#define register_data_upload_callback register_original_upload
#include "base_asr.c"
#undef register_data_upload_callback
#include "lx06_pcm.h"
#if NATIVE_LX06_ROUTE_EVENTS
#include "lx06_duplex.h"
#endif

typedef void (*pcm_callback)(void *, void *, unsigned);
static pcm_callback original_pcm;
static void doubao_pcm(void *ctx, void *pcm, unsigned bytes) {
    int saved = errno;
    doubao_forward(pcm, bytes);
    errno = saved;
    pcm_callback original = __atomic_load_n(&original_pcm, __ATOMIC_ACQUIRE);
    original(ctx, pcm, bytes);
}

int register_data_upload_callback(void *asr, ivw_fn ivw, void *ctx, unsigned mode, unsigned flag) {
    if (role == 1 && (uintptr_t)asr == 0x19740u) {
        __atomic_store_n(&original_pcm, (pcm_callback)asr, __ATOMIC_RELEASE);
        asr = (void *)doubao_pcm;
    }
    return register_original_upload(asr, ivw, ctx, mode, flag);
}
