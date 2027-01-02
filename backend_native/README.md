# 霜迹原生后端库（Rust · CPU / GPU / NPU 插件 ABI）

纯后端原生实现：热点路径（图像解码、20×20 特征提取、原型余弦打分、批量并行）全部在 Rust 中完成，不经过 JS/Python 解释层；既可独立运行 HTTP 服务，也可作为 `cdylib` 原生库被现有 Python 后端通过 C ABI 直接加载，复用现有全部后端路由。

## 构建与运行

```bash
# 方式一：一键安装/构建（自动补齐 Rust 工具链与系统构建前置，产物复制到 backend_native/bin/）
python3 install.py --native-only
python3 tools/native_setup.py --status
python3 tools/native_setup.py --build

# 方式二：手动 cargo
cd backend_native && cargo build --release

# 独立原生 API 服务（API-only，不托管静态前端）
./backend_native/bin/shuangji-backend-native --host 0.0.0.0 --port 8787 --root . --provider cpu

# 现有 Python 后端自动联动原生库（start.py 默认开启）
python3 start.py                 # 自动构建/检查原生库并设置 SHUANGJI_NATIVE_BACKEND=1
python3 start.py --native-standalone --native-provider cpu
python3 start.py --no-native     # 关闭原生联动，纯旧 Python 路径
```

环境变量：`SHUANGJI_NATIVE_BACKEND=0|1` 开关联动、`SHUANGJI_ACCEL_PROVIDER=auto|cpu|gpu|npu` 选择设备、`SHUANGJI_ACCEL_LIB=/path/plugin.so` 显式指定加速插件、`SHUANGJI_NATIVE_MODEL=/path/big_model_runtime.bin.gz` 覆盖模型包。也可在 `config.json → backend.native` 配置（enabled/provider/plugin/model/fallbackToPython/routes）。

## 模型与数据格式

- 默认读取 `web/big_model_runtime.bin.gz`（SJRP v1 运行时包，gzip 内解压约 290MB，加载约 1 秒）。
- 只加载主质心库 + `extraLists` 专家（当前 69,427 字、400 维、25 组：1 主库 + 24 专家）。
- 对齐口径：当前 v0.1 等价于旧 `backend/model_file_engine.py` 的原始原型余弦打分（不含前端 dataset bank / codec / 重排完整链路）。

## 路由（HTTP 与 C ABI 统一分发）

`GET /api/health`、`/api/state`、`/api/load_models`、`/api/providers`、`/api/native_accel/providers`、`/api/native_accel/status`；`POST /api/load_models`、`/api/native_accel/score`、`/api/model_file_predict`、`/api/predict_multi`、`/api/predict_batch`（单次最多 512 张，批内 Rayon 并行）。

现有 Python 后端可用 `/api/native/<路径>` 访问同名原生路由，并在 `/api/model_file_predict`、`/api/native_accel/score`、`/api/predict_batch`、`/api/predict_multi`（大模型部分）优先走原生库，失败自动回退旧 Python。

## C ABI（`src/ffi.rs`，`libshuangji_backend_native.so`）

```c
const char *shuangji_native_version(void);
void       *shuangji_native_create(const char *config_json);   // {root, model, provider, plugin, api_key}
void        shuangji_native_destroy(void *handle);
const char *shuangji_native_call(void *handle, const char *method, const char *endpoint, const char *body_json);
void        shuangji_native_free_string(const char *s);
const char *shuangji_native_last_error(void);
```

`shuangji_native_call` 返回 `{"status":200,"ok":true,"body":{...}}` 或 `{"status":...,"ok":false,"error":"..."}`。Python 桥接层：`backend/native_runtime.py`（纯 stdlib ctypes，可 `python3 backend/native_runtime.py --create` 自检）。

## 加速插件 ABI（`plugins/shuangji_accel_plugin.h`）

`ShuangjiAccel v1` C ABI：插件导出 `shuangji_accel_provider()`（返回 `gpu:...`/`npu:...`/`cpu:...`）、`shuangji_accel_info()`、`shuangji_accel_score(query, corpus, norms, count, dim, topk, out_indices, out_scores)`。没有真实 GPU/NPU 插件或硬件时自动回退到内置 `cpu-rust`（Rayon 并行内核），并在 `selection_note` 中如实说明。`plugins/example_gpu_plugin.c` 只是 ABI 冒烟用的参考 shim（`gpu:reference-cpu-shim`），默认不要放进自动加载目录。

## 基准与验证

- 942 张基准（`manifest_v25_final.json`）原生 CPU 批量实测：Top1 逐字准确率 57.11%（单字裁剪 66.09%；整图/方形整图不在原生单字原型路径内），2 核下平均 54.9ms/张（批量按图像并行 + 组内不嵌套调度 + 4 路展开点积；优化前 88.9ms/张），单图约 77ms（特征 3ms + 打分 74ms，优化前约 130ms）；结果在 `reports/native_cpu_bench_942.json`（本机报告，不入库）。
- 单图自测结果与旧 Python `model_file_engine.py` 原始打分一致（样本“雪”→ 暮 0.7281）；完整前端链路因含 dataset bank/专家/重排，输出不同。
- 当前 4GB 云主机无真实 GPU/NPU 硬件（仅探测到 OpenCL/Vulkan/DRI 运行库），真实 GPU/NPU 插件性能需在有硬件机器上验证；参考插件仅验证 ABI 加载/选择/回退。
- `/api/state` 已用运行时包轻量元数据避免重复解析大 JSON，OOM 问题已验证修复。

## 教师模型策略

检测到的后端教师模型只用于**教师打分/打标/难例挖掘与训练辅助**（`/api/teacher_score`、`/api/onnx_distill`、`/api/distill_ddddocr` 等显式调用），默认 `prefer_teacher_by_default=false`，不直接输出运行时识别结果；主识别始终由自研统一大模型 + 专家 + 规则决定。
