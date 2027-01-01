# 模型目录分类说明

| 路径 | 说明 |
|---|---|
| `model/big_model.json` | 通用大模型（全部训练好的小模型合并，默认加载，含字形/噪点/轨迹原型）；本地完整工作副本 |
| `model/big_model.json.gz` | **原始通用大模型的 gzip 无损压缩包（随仓库托管，约 47MB）**；因 GitHub 100MB 单文件限制不直接存未压缩 JSON，需要时执行 `gunzip -c model/big_model.json.gz > model/big_model.json` 还原 |
| `web/big_model_data.bin.gz` | 前端运行用大模型数据包（原始大模型 + 噪点/轨迹/规则包/专家编组，gzip 无损，约 47MB） |
| `model/glyph/` | 字形原型模型分类目录（可丢入自定义字形模型自动并入） |
| `model/noise/` | 噪点与去噪轨迹模型 |
| `model/imported/` | 已导入的教师/合成模型 |
| `model/opensource/` | 开源权重（ddddocr ONNX 等教师模型） |
| `model/weights/` | 外部权重文件（.npy/.npz/.onnx/.pt 等），前端不能直跑时交后端 |
| `model/categories.json` | 模型分类清单 |
| `model/models_manifest.json` | 模型扫描清单（自动合并用） |
| `model/glyph_model.json`、`glyph_model_sans/serif/kai.json` | 分风格字形基模型（已并入 big_model，保留源文件） |
| 后端 `backend/teachers.json`、`backend/adapters/` | 原生教师模型登记与开源权重适配钩子 |
