# 后端权重适配器钩子（backend/adapters）

把任意开源模型/权重接进霜迹后端：在本目录新建 `xxx_adapter.py`（不要以下划线开头），重启后端即自动加载。

## 适配器格式

```python
NAME = "my_adapter"
EXTENSIONS = [".bin", ".dat"]   # 或 None 表示由 matches 判断

def matches(path, info):
    """可选：返回 True 表示这个文件交给我处理"""
    return path.endswith(".bin")

def handle(path, info):
    """
    path: 已保存到 model/weights/ 的文件绝对路径
    info: {"filename": 原文件名, "ext": 扩展名, "root": 项目根目录, "model_dir": model目录}
    返回 dict: 可含
      ok: bool
      note: 给前端显示的说明
      model_path: 若转换成了霜迹原型模型 json 的路径（会自动并入大模型）
      merged: bool 是否已自行完成合并
    """
    return {"ok": True, "note": "已由 my_adapter 处理"}
```

也可以直接参考 `_example_adapter.py.tpl` 复制改名。
