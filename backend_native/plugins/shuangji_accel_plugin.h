/*
 * 霜迹 OCR 工坊 · 原生加速插件 ABI（ShuangjiAccel v1）
 *
 * 插件是一个普通动态库（Linux .so / macOS .dylib / Windows .dll），
 * 由纯原生后端 backend_native 在启动时 dlopen 加载。
 * 后端自身负责模型包解压、特征提取、CPU/Rayon 内核与结果去重；
 * GPU / NPU 插件只需实现下面的原型矩阵余弦 top-k 评分接口：
 *
 *   shuangji_accel_provider() -> "gpu:xxx" 或 "npu:xxx" 或 "cpu:xxx"
 *   shuangji_accel_score(query, corpus, norms, count, dim, topk,
 *                        out_indices, out_scores) -> 0 表示成功
 *
 * corpus: 按行存放的“量化 u8 原型”矩阵，count 行，每行 dim 字节
 *         （与 web/big_model_runtime.bin.gz 中列表的字节区完全一致）。
 * norms:  count 个 f32 原型范数（来自模型包 norms 区）。
 * 语义：  score_i = dot(query, corpus[i] as f32) / norms[i]
 *         输出 top-k（按分数降序）的行号与分数；分数必须是有限 f32。
 * 任何非 0 返回码、越界行号或非有限分数都会让后端诚实回退 CPU 并在响应里记录原因。
 *
 * 插件的 GPU/NPU 内存分配、流/队列、异步拷贝、批量流水线都在插件内部完成；
 * 后端通过 C ABI 直接 native call，不经过 JS/Python 解释层。
 */
#ifndef SHUANGJI_ACCEL_PLUGIN_H
#define SHUANGJI_ACCEL_PLUGIN_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* 必须导出：返回插件提供者标识，前缀必须是 "gpu:"、"npu:" 或 "cpu:"。 */
const char *shuangji_accel_provider(void);

/* 可选导出：返回插件版本/硬件后端说明字符串。 */
const char *shuangji_accel_info(void);

/* 必须导出：原型余弦 top-k 评分。返回 0 成功，非 0 失败。 */
int32_t shuangji_accel_score(
    const float *query,
    const uint8_t *corpus,
    const float *norms,
    uint32_t count,
    uint32_t dim,
    uint32_t topk,
    uint32_t *out_indices,
    float *out_scores
);

#ifdef __cplusplus
}
#endif

#endif /* SHUANGJI_ACCEL_PLUGIN_H */
