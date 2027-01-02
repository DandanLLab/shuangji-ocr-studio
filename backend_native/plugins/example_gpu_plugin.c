/*
 * ShuangjiAccel v1 参考插件（ABI 冒烟/接入模板，不是真实 GPU 加速实现）。
 *
 * 默认导出 gpu:reference-cpu-shim：用 CPU 循环实现与内置内核完全一致的原型余弦 top-k，
 * 只用于验证 dlopen 加载、provider 路由、插件评分结果一致性、失败回退等链路。
 * 真实 GPU/NPU 插件（CUDA/OpenCL/Vulkan/Metal/昇腾 ACL/高通 QNN/NNAPI 等）可复制本文件，
 * 把 shuangji_accel_score 内部替换为设备端 kernel + 异步传输即可，ABI 保持不变。
 *
 * 编译：
 *   gcc -O3 -shared -fPIC -I. -o libshuangji_accel_gpu.so example_gpu_plugin.c
 *   gcc -O3 -shared -fPIC -I. -DSHUANGJI_EXAMPLE_KIND='"npu:reference-cpu-shim"' -o libshuangji_accel_npu.so example_gpu_plugin.c
 */
#include "shuangji_accel_plugin.h"
#include <float.h>
#include <math.h>
#include <stddef.h>

#ifndef SHUANGJI_EXAMPLE_KIND
#define SHUANGJI_EXAMPLE_KIND "gpu:reference-cpu-shim"
#endif

const char *shuangji_accel_provider(void) {
    return SHUANGJI_EXAMPLE_KIND;
}

const char *shuangji_accel_info(void) {
    return "ShuangjiAccel v1 reference shim (CPU scoring; replace with real device kernel)";
}

int32_t shuangji_accel_score(
    const float *query,
    const uint8_t *corpus,
    const float *norms,
    uint32_t count,
    uint32_t dim,
    uint32_t topk,
    uint32_t *out_indices,
    float *out_scores
) {
    if (!query || !corpus || !norms || !out_indices || !out_scores) return -1;
    if (dim == 0 || topk == 0 || topk > count) return -2;

    for (uint32_t k = 0; k < topk; ++k) {
        out_indices[k] = 0;
        out_scores[k] = -FLT_MAX;
    }
    for (uint32_t i = 0; i < count; ++i) {
        const uint8_t *row = corpus + (size_t)i * (size_t)dim;
        float dot = 0.0f;
        for (uint32_t j = 0; j < dim; ++j) {
            dot += (float)row[j] * query[j];
        }
        float n = norms[i];
        if (!(n > 0.0f) || !isfinite(n)) n = 1.0f;
        float sc = dot / n;
        if (!isfinite(sc)) sc = -FLT_MAX;
        if (sc <= out_scores[topk - 1]) continue;
        uint32_t pos = topk - 1;
        while (pos > 0 && sc > out_scores[pos - 1]) {
            out_scores[pos] = out_scores[pos - 1];
            out_indices[pos] = out_indices[pos - 1];
            --pos;
        }
        out_scores[pos] = sc;
        out_indices[pos] = i;
    }
    return 0;
}
