// Android arm64 only. Buffers are in memory, including the RGB screenshot.
#include <jni.h>
#include <malloc.h>
#include <atomic>
#include <chrono>
#include <memory>
#include <mutex>
#include <string>
#include <vector>
#include "llama.h"
#include "mtmd.h"
#include "mtmd-helper.h"

namespace {
std::once_flag init;
std::mutex lock;
std::atomic<int> generation{0};
using Clock = std::chrono::steady_clock;
struct Limit {
    int id;
    Clock::time_point end;
};
bool interrupted(void *p) {
    auto limit = static_cast<Limit *>(p);
    return limit->id != generation.load() || Clock::now() > limit->end;
}
std::string bytes(JNIEnv *env, jbyteArray input) {
    std::string out(env->GetArrayLength(input), 0);
    env->GetByteArrayRegion(input, 0, out.size(), reinterpret_cast<jbyte *>(out.data()));
    return out;
}

std::string infer(const std::string &root, const std::string &text,
                  const std::string &pixels, int w, int h, Limit &limit) {
    if (w < 32 || h < 32 || w > 1280 || h > 1280 || pixels.size() != size_t(w*h*3)
        || text.empty() || text.size() > 12000 || interrupted(&limit)) return {};
    std::call_once(init, []{ llama_backend_init(); });
    auto mp = llama_model_default_params();
    mp.n_gpu_layers = 0;
    mp.load_mode = LLAMA_LOAD_MODE_MMAP;
    mp.progress_callback = [](float, void *p) { return !interrupted(p); };
    mp.progress_callback_user_data = &limit;
    std::unique_ptr<llama_model, decltype(&llama_model_free)> model(
        llama_model_load_from_file((root + "/vision.gguf").c_str(), mp), llama_model_free);
    if (!model || interrupted(&limit)) return {};
    auto params = llama_context_default_params();
    params.n_ctx = 3072;
    params.n_batch = 256;
    params.n_ubatch = 128;
    params.n_threads = params.n_threads_batch = 4;
    params.abort_callback = interrupted;
    params.abort_callback_data = &limit;
    std::unique_ptr<llama_context, decltype(&llama_free)> ctx(
        llama_init_from_model(model.get(), params), llama_free);
    if (!ctx || interrupted(&limit)) return {};
    auto vp = mtmd_context_params_default();
    vp.use_gpu = false;
    // One request per context. A full-size dummy encode wastes the deadline.
    vp.warmup = false;
    vp.n_threads = 4;
    vp.image_min_tokens = 64;
    vp.image_max_tokens = 384;
    std::unique_ptr<mtmd_context, decltype(&mtmd_free)> vision(
        mtmd_init_from_file((root+"/projection.gguf").c_str(), model.get(), vp), mtmd_free);
    if (!vision || interrupted(&limit)) return {};
    std::unique_ptr<mtmd_bitmap, decltype(&mtmd_bitmap_free)> picture(
        mtmd_bitmap_init(w, h, reinterpret_cast<const unsigned char *>(pixels.data())), mtmd_bitmap_free);
    std::unique_ptr<mtmd_input_chunks, decltype(&mtmd_input_chunks_free)> chunks(
        mtmd_input_chunks_init(), mtmd_input_chunks_free);
    if (!picture || !chunks) return {};
    const mtmd_bitmap *image = picture.get();
    std::string prompt = std::string("<|im_start|>user\n") + mtmd_default_marker()
                       + text + "<|im_end|>\n<|im_start|>assistant\n";
    mtmd_input_text input{prompt.c_str(), prompt.size(), true, true};
    if (mtmd_tokenize(vision.get(), chunks.get(), &input, &image, 1) ||
        mtmd_helper_get_n_tokens(chunks.get()) > 2020 || interrupted(&limit)) return {};
    llama_pos pos = 0;
    if (mtmd_helper_eval_chunks(vision.get(), ctx.get(), chunks.get(), 0, 0, 256, true, &pos)) return {};
    const auto vocab = llama_model_get_vocab(model.get());
    std::unique_ptr<llama_sampler, decltype(&llama_sampler_free)> sampler(
        llama_sampler_init_greedy(), llama_sampler_free);
    std::unique_ptr<llama_batch_ext, decltype(&llama_batch_ext_free)> batch(
        llama_batch_ext_init(ctx.get()), llama_batch_ext_free);
    if (!sampler || !batch) return {};
    std::string result;
    bool quoted = false, escape = false;
    int depth = 0;
    for (int i = 0; i < 1024 && !interrupted(&limit); ++i) {
        auto token = llama_sampler_sample(sampler.get(), ctx.get(), -1);
        if (llama_vocab_is_eog(vocab, token)) break;
        char piece[1024];
        int len = llama_token_to_piece(vocab, token, piece, sizeof(piece), 0, false);
        if (len < 0) return {};
        for (int j = 0; j < len; ++j) {
            char c = piece[j];
            if (!depth && c != '{') continue;
            result += c;
            if (escape) { escape = false; continue; }
            if (quoted && c == '\\') { escape = true; continue; }
            if (c == '"') quoted = !quoted;
            if (!quoted && c == '{') ++depth;
            if (!quoted && c == '}' && --depth == 0) return result;
        }
        llama_batch_ext_clear(batch.get());
        int idx = llama_batch_ext_add_token(batch.get(), 0, token);
        if (idx < 0 || !llama_batch_ext_set_pos(batch.get(), idx, &pos)
            || !llama_batch_ext_set_output_logits(batch.get(), idx, true)
            || llama_process(ctx.get(), LLAMA_PROCESS_TYPE_DECODE, batch.get())) return {};
        ++pos;
    }
    return {};
}
}

extern "C" JNIEXPORT void JNICALL
Java_tw_hsr_dispatch_DeviceVision_cancel(JNIEnv *, jobject) { ++generation; }

extern "C" JNIEXPORT jbyteArray JNICALL
Java_tw_hsr_dispatch_DeviceVision_read(JNIEnv *env, jobject, jbyteArray folder, jbyteArray prompt,
                                     jbyteArray pixels, jint w, jint h) {
    std::unique_lock<std::mutex> guard(lock, std::try_to_lock);
    if (!guard.owns_lock() || !folder || !prompt || !pixels) return nullptr;
    // Destroy after infer() has released the model, including early returns.
    struct Purge { ~Purge() { mallopt(M_PURGE, 0); } } purge;
    try {
        Limit limit{generation.load(), Clock::now() + std::chrono::seconds(85)};
        auto output = infer(bytes(env, folder), bytes(env, prompt), bytes(env, pixels), w, h, limit);
        if (output.empty() || interrupted(&limit)) return nullptr;
        auto result = env->NewByteArray(output.size());
        if (result) env->SetByteArrayRegion(result, 0, output.size(),
                                             reinterpret_cast<const jbyte *>(output.data()));
        return result;
    } catch (...) { return nullptr; }
}
